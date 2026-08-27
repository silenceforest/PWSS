from __future__ import annotations

from typing import Any

import pandas as pd

# ---------------------------------------------------------------------------
# Constants and assumptions
# ---------------------------------------------------------------------------

DAY_TARIFF_START_HOUR = 8
NIGHT_TARIFF_START_HOUR = 22

# Fixed baseline assumptions for the MVP.
BASELINE_SETPOINT_C = 24.0
BASELINE_AC_HOURS = (12, 22)
BASELINE_SHADING = "Medium"
BASELINE_SHUTTER_HOURS = (10, 18)

# KISS constants. These are explicit baseline coefficients, not fitted parameters.
BASE_HOME_LOAD_KW = 0.35
MORNING_LOAD_BUMP_KW = 0.10
MIDDAY_LOAD_BUMP_KW = 0.05
EVENING_LOAD_BUMP_KW = 0.15
AC_FULL_POWER_KW = 1.5
TEMP_REFERENCE_C = 24.0
TEMP_SENSITIVITY_KW = 0.12
SOLAR_SENSITIVITY_KW = 0.28
SHUTTER_SAVINGS_FACTOR = 0.90

SHADING_MULTIPLIERS = {
    "None": 1.00,
    "Medium": 0.85,
    "Full": 0.70,
}

DISCOMFORT_SHADING_BONUS = {
    "None": 0.0,
    "Medium": -0.8,
    "Full": -1.4,
}


def _parse_price(value: Any, name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a valid number") from None
    if parsed < 0:
        raise ValueError(f"{name} must be non-negative")
    return parsed


def _hour_in_window(hour: int, start: int, stop: int) -> bool:
    if start == stop:
        return True
    if start < stop:
        return start <= hour < stop
    return hour >= start or hour < stop


def _validate_time_window(window: tuple[int, int], name: str) -> tuple[int, int]:
    if len(window) != 2:
        raise ValueError(f"{name} must contain exactly two hours")
    start, stop = window
    if not (0 <= start <= 24 and 0 <= stop <= 24):
        raise ValueError(f"{name} must stay within the 0..24 hour range")
    return int(start), int(stop)


def _tariff_band_for_hour(hour: int) -> str:
    return "NT" if hour >= NIGHT_TARIFF_START_HOUR or hour < DAY_TARIFF_START_HOUR else "VT"


def _tariff_for_hour(hour: int, vt_price: float, nt_price: float) -> float:
    return nt_price if _tariff_band_for_hour(hour) == "NT" else vt_price


def _base_home_load_kw(hour: int) -> float:
    # One hardcoded occupancy profile: someone is always at home.
    load = BASE_HOME_LOAD_KW
    if 7 <= hour < 9:
        load += MORNING_LOAD_BUMP_KW
    if 13 <= hour < 15:
        load += MIDDAY_LOAD_BUMP_KW
    if 19 <= hour < 23:
        load += EVENING_LOAD_BUMP_KW
    return load


def _shading_multiplier(level: str) -> float:
    return SHADING_MULTIPLIERS.get(level, SHADING_MULTIPLIERS["Medium"])


def _solar_heat_load_kw(solar_irradiance_wm2: float, shading_level: str) -> float:
    irradiance = max(0.0, solar_irradiance_wm2)
    return (irradiance / 1000.0) * SOLAR_SENSITIVITY_KW * _shading_multiplier(shading_level)


def _weather_heat_load_kw(outdoor_temp_c: float, solar_irradiance_wm2: float, shading_level: str) -> float:
    temp_load = max(0.0, outdoor_temp_c - TEMP_REFERENCE_C) * TEMP_SENSITIVITY_KW
    solar_load = _solar_heat_load_kw(solar_irradiance_wm2, shading_level)
    return temp_load + solar_load


def _ac_power_kw(
    outdoor_temp_c: float,
    solar_irradiance_wm2: float,
    setpoint_c: float,
    ac_is_on: bool,
    shading_level: str,
    shutters_closed: bool,
) -> float:
    if not ac_is_on:
        return 0.0

    weather_load_kw = _weather_heat_load_kw(outdoor_temp_c, solar_irradiance_wm2, shading_level)
    setpoint_gap = max(0.0, outdoor_temp_c - setpoint_c)
    setpoint_penalty = setpoint_gap * TEMP_SENSITIVITY_KW
    shutter_multiplier = SHUTTER_SAVINGS_FACTOR if shutters_closed else 1.0
    return AC_FULL_POWER_KW * (1.0 + weather_load_kw + setpoint_penalty) * shutter_multiplier


def _thermal_discomfort_index(
    outdoor_temp_c: float,
    solar_irradiance_wm2: float,
    setpoint_c: float,
    ac_is_on: bool,
    shading_level: str,
    shutters_closed: bool,
) -> float:
    # Simple and transparent proxy: hotter weather and stronger solar gains increase discomfort,
    # cooling and shading reduce it.
    heat_pressure = max(0.0, outdoor_temp_c - TEMP_REFERENCE_C)
    solar_pressure = max(0.0, solar_irradiance_wm2) / 1000.0 * 1.4
    setpoint_penalty = max(0.0, setpoint_c - 22.0) * 0.4
    ac_bonus = -1.5 if ac_is_on else 0.0
    shading_bonus = DISCOMFORT_SHADING_BONUS.get(shading_level, DISCOMFORT_SHADING_BONUS["Medium"])
    shutter_bonus = -0.6 if shutters_closed else 0.0
    return max(0.0, heat_pressure + solar_pressure + setpoint_penalty + ac_bonus + shading_bonus + shutter_bonus)


def _infer_timestep_hours(times: pd.Series) -> float:
    if len(times) < 2:
        raise ValueError("Forecast time series must contain at least two timestamps")

    deltas = times.sort_values().diff().dropna().dt.total_seconds() / 3600.0
    deltas = deltas[deltas > 0]
    if deltas.empty:
        raise ValueError("Could not infer a positive timestep from the forecast time series")

    first_delta = deltas.iloc[0]
    if not deltas.sub(first_delta).abs().le(1e-6).all():
        raise ValueError("Forecast time series must have a constant timestep")
    return float(first_delta)


def _extract_solar_irradiance(row: pd.Series) -> float:
    if "solar_irradiance_wm2" in row and pd.notna(row["solar_irradiance_wm2"]):
        return float(row["solar_irradiance_wm2"])
    if "shortwave_radiation" in row and pd.notna(row["shortwave_radiation"]):
        return float(row["shortwave_radiation"])
    raise ValueError("Forecast row must contain solar_irradiance_wm2 or shortwave_radiation")


def build_energy_scenario_timeseries(
    forecast_df: pd.DataFrame,
    cooling_setpoint: float,
    aircon_hours: tuple[int, int],
    shading_level: str,
    shutter_hours: tuple[int, int],
    vt_price: Any,
    nt_price: Any,
) -> pd.DataFrame:
    vt = _parse_price(vt_price, "VT price")
    nt = _parse_price(nt_price, "NT price")
    aircon_hours = _validate_time_window(aircon_hours, "aircon_hours")
    shutter_hours = _validate_time_window(shutter_hours, "shutter_hours")

    if forecast_df.empty:
        raise ValueError("Forecast data is required to build an energy scenario")
    if "time" not in forecast_df.columns:
        raise ValueError("Forecast data must contain a time column")
    if "temperature_2m" not in forecast_df.columns:
        raise ValueError("Forecast data must contain temperature_2m")
    if "shortwave_radiation" not in forecast_df.columns and "solar_irradiance_wm2" not in forecast_df.columns:
        raise ValueError("Forecast data must contain shortwave_radiation or solar_irradiance_wm2")

    weather = forecast_df.copy()
    weather["time"] = pd.to_datetime(weather["time"], utc=True, errors="coerce")
    weather = weather.dropna(subset=["time"]).sort_values("time").reset_index(drop=True)
    if weather.empty:
        raise ValueError("Forecast data has no valid timestamps")
    if "solar_irradiance_wm2" not in weather.columns:
        weather["solar_irradiance_wm2"] = weather["shortwave_radiation"]

    timestep_hours = _infer_timestep_hours(weather["time"])

    rows = []
    for _, row in weather.iterrows():
        ts = pd.Timestamp(row["time"])
        hour = int(ts.hour)
        outdoor_temp_c = float(row["temperature_2m"])
        solar_irradiance_wm2 = _extract_solar_irradiance(row)

        price = _tariff_for_hour(hour, vt, nt)
        tariff_band = _tariff_band_for_hour(hour)
        baseline_ac_on = _hour_in_window(hour, *BASELINE_AC_HOURS)
        scenario_ac_on = _hour_in_window(hour, *aircon_hours)
        baseline_shutters_closed = _hour_in_window(hour, *BASELINE_SHUTTER_HOURS)
        scenario_shutters_closed = _hour_in_window(hour, *shutter_hours)

        base_home_load_kw = _base_home_load_kw(hour)
        baseline_ac_kw = _ac_power_kw(
            outdoor_temp_c,
            solar_irradiance_wm2,
            BASELINE_SETPOINT_C,
            baseline_ac_on,
            BASELINE_SHADING,
            baseline_shutters_closed,
        )
        scenario_ac_kw = _ac_power_kw(
            outdoor_temp_c,
            solar_irradiance_wm2,
            cooling_setpoint,
            scenario_ac_on,
            shading_level,
            scenario_shutters_closed,
        )

        baseline_total_kw = base_home_load_kw + baseline_ac_kw
        scenario_total_kw = base_home_load_kw + scenario_ac_kw
        baseline_total_kwh = baseline_total_kw * timestep_hours
        scenario_total_kwh = scenario_total_kw * timestep_hours
        baseline_ac_kwh = baseline_ac_kw * timestep_hours
        scenario_ac_kwh = scenario_ac_kw * timestep_hours

        rows.append(
            {
                "time": ts,
                "hour": hour,
                "timestep_hours": timestep_hours,
                "tariff_band": tariff_band,
                "temperature_2m": outdoor_temp_c,
                "solar_irradiance_wm2": solar_irradiance_wm2,
                "price_eur_per_kwh": price,
                "baseline_base_load_kw": base_home_load_kw,
                "baseline_ac_power_kw": baseline_ac_kw,
                "current_ac_power_kw": scenario_ac_kw,
                "baseline_total_power_kw": baseline_total_kw,
                "current_total_power_kw": scenario_total_kw,
                "baseline_total_energy_kwh": baseline_total_kwh,
                "current_total_energy_kwh": scenario_total_kwh,
                "baseline_ac_energy_kwh": baseline_ac_kwh,
                "current_ac_energy_kwh": scenario_ac_kwh,
                "baseline_hourly_cost_eur": baseline_total_kwh * price,
                "current_hourly_cost_eur": scenario_total_kwh * price,
                "baseline_cooling_cost_eur": baseline_ac_kwh * price,
                "current_cooling_cost_eur": scenario_ac_kwh * price,
                "baseline_thermal_discomfort": _thermal_discomfort_index(
                    outdoor_temp_c,
                    solar_irradiance_wm2,
                    BASELINE_SETPOINT_C,
                    baseline_ac_on,
                    BASELINE_SHADING,
                    baseline_shutters_closed,
                ),
                "current_thermal_discomfort": _thermal_discomfort_index(
                    outdoor_temp_c,
                    solar_irradiance_wm2,
                    cooling_setpoint,
                    scenario_ac_on,
                    shading_level,
                    scenario_shutters_closed,
                ),
            }
        )

    df = pd.DataFrame(rows)
    df["baseline_cumulative_cost_eur"] = df["baseline_hourly_cost_eur"].cumsum()
    df["current_cumulative_cost_eur"] = df["current_hourly_cost_eur"].cumsum()
    df["cost_delta_eur"] = df["current_cumulative_cost_eur"] - df["baseline_cumulative_cost_eur"]
    df["energy_delta_kwh"] = df["current_total_energy_kwh"] - df["baseline_total_energy_kwh"]
    return df


def summarize_energy_timeseries(df: pd.DataFrame) -> dict[str, float]:
    if df.empty:
        return {
            "baseline_total_cost_eur": 0.0,
            "current_total_cost_eur": 0.0,
            "cost_delta_eur": 0.0,
            "baseline_total_energy_kwh": 0.0,
            "current_total_energy_kwh": 0.0,
            "energy_delta_kwh": 0.0,
            "baseline_cooling_cost_eur": 0.0,
            "current_cooling_cost_eur": 0.0,
            "baseline_cooling_cost_share": 0.0,
            "current_cooling_cost_share": 0.0,
            "baseline_expensive_hours_share": 0.0,
            "baseline_avg_discomfort": 0.0,
            "current_avg_discomfort": 0.0,
            "baseline_max_discomfort": 0.0,
            "current_max_discomfort": 0.0,
            "expensive_hours_share": 0.0,
        }

    baseline_total_cost = float(df["baseline_hourly_cost_eur"].sum())
    current_total_cost = float(df["current_hourly_cost_eur"].sum())
    baseline_total_energy = float(df["baseline_total_energy_kwh"].sum())
    current_total_energy = float(df["current_total_energy_kwh"].sum())
    baseline_cooling_cost = float(df["baseline_cooling_cost_eur"].sum())
    current_cooling_cost = float(df["current_cooling_cost_eur"].sum())
    expensive_mask = df["tariff_band"].eq("VT")
    baseline_expensive_energy = float(df.loc[expensive_mask, "baseline_total_energy_kwh"].sum())
    expensive_energy = float(df.loc[expensive_mask, "current_total_energy_kwh"].sum())
    expensive_hours_share = expensive_energy / current_total_energy if current_total_energy else 0.0
    baseline_expensive_hours_share = (
        baseline_expensive_energy / baseline_total_energy if baseline_total_energy else 0.0
    )
    baseline_cooling_cost_share = (
        baseline_cooling_cost / baseline_total_cost if baseline_total_cost else 0.0
    )
    current_cooling_cost_share = current_cooling_cost / current_total_cost if current_total_cost else 0.0

    return {
        "baseline_total_cost_eur": baseline_total_cost,
        "current_total_cost_eur": current_total_cost,
        "cost_delta_eur": current_total_cost - baseline_total_cost,
        "baseline_total_energy_kwh": baseline_total_energy,
        "current_total_energy_kwh": current_total_energy,
        "energy_delta_kwh": current_total_energy - baseline_total_energy,
        "baseline_cooling_cost_eur": baseline_cooling_cost,
        "current_cooling_cost_eur": current_cooling_cost,
        "baseline_cooling_cost_share": baseline_cooling_cost_share,
        "current_cooling_cost_share": current_cooling_cost_share,
        "baseline_expensive_hours_share": baseline_expensive_hours_share,
        "baseline_avg_discomfort": float(df["baseline_thermal_discomfort"].mean()),
        "current_avg_discomfort": float(df["current_thermal_discomfort"].mean()),
        "baseline_max_discomfort": float(df["baseline_thermal_discomfort"].max()),
        "current_max_discomfort": float(df["current_thermal_discomfort"].max()),
        "expensive_hours_share": expensive_hours_share,
    }
