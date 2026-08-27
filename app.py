from functools import lru_cache

import pandas as pd
import requests
import streamlit as st

from scenario_model import build_energy_scenario_timeseries, summarize_energy_timeseries

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_LATITUDE = 42.453
DEFAULT_LONGITUDE = 18.537

st.set_page_config(
    page_title="PWSS",
    page_icon="",
    layout="centered",
)

st.title("PWSS")
st.write(
    "Prosumer What-If Scenario Service: a minimal prototype for exploring "
    "cooling, shading, and day-vs-night energy use scenarios."
)


@lru_cache(maxsize=8)
def load_weekly_weather_forecast(latitude: float, longitude: float) -> pd.DataFrame:
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "temperature_2m,shortwave_radiation,rain",
        "forecast_days": 7,
        "timezone": "GMT",
    }
    response = requests.get(FORECAST_URL, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()
    df = pd.DataFrame(payload.get("hourly", {}))
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


st.header("Scenario controls")

cooling_temp = st.slider(
    "Cooling setpoint (°C)",
    min_value=16,
    max_value=30,
    value=24,
    step=1,
    help="Lower values mean stronger cooling demand.",
)

aircon_hours = st.slider(
    "AC active interval (24h clock)",
    min_value=0,
    max_value=24,
    value=(12, 22),
    step=1,
    help="Select the start and stop hour when the air conditioner is on.",
)

shading_level = st.radio(
    "Shading level",
    options=["None", "Medium", "Full"],
    index=1,
    horizontal=True,
)

shutter_hours = st.slider(
    "Shutter closed interval (24h clock)",
    min_value=0,
    max_value=24,
    value=(10, 18),
    step=1,
    help="Select the start and stop hour when shutters stay closed.",
)

st.subheader("Tariff context")
vt_col, nt_col = st.columns(2)
with vt_col:
    vt_price = st.text_input(
        "VT price (EUR/kWh)",
        value="0.3566",
        help="Day tariff price used for the scenario baseline.",
    )
with nt_col:
    nt_price = st.text_input(
        "NT price (EUR/kWh)",
        value="0.1370",
        help="Night tariff price used for the scenario baseline.",
    )

try:
    forecast_df = load_weekly_weather_forecast(DEFAULT_LATITUDE, DEFAULT_LONGITUDE)
    scenario_df = build_energy_scenario_timeseries(
        forecast_df=forecast_df,
        cooling_setpoint=float(cooling_temp),
        aircon_hours=aircon_hours,
        shading_level=shading_level,
        shutter_hours=shutter_hours,
        vt_price=vt_price,
        nt_price=nt_price,
    )
except Exception as exc:
    st.error(f"Failed to build scenario from weather forecast: {exc}")
    st.stop()

summary = summarize_energy_timeseries(scenario_df)

st.divider()

st.subheader("Current scenario")
st.write(f"Cooling setpoint: {cooling_temp} °C")
st.write(f"AC active from {aircon_hours[0]:02d}:00 to {aircon_hours[1]:02d}:00")
st.write(f"Shading level: {shading_level}")
st.write(
    f"Shutters closed from {shutter_hours[0]:02d}:00 to {shutter_hours[1]:02d}:00"
)
st.write(f"VT price: {vt_price} EUR/kWh")
st.write(f"NT price: {nt_price} EUR/kWh")

st.divider()

st.subheader("Scenario summary")
metric_cols = st.columns(4)
metric_cols[0].metric(
    "Current total cost",
    f"€{summary['current_total_cost_eur']:.2f}",
    f"€{summary['cost_delta_eur']:.2f} vs baseline",
)
metric_cols[1].metric(
    "Cooling cost share",
    f"{summary['current_cooling_cost_share'] * 100:.1f}%",
    f"{(summary['current_cooling_cost_share'] - summary['baseline_cooling_cost_share']) * 100:+.1f} pp vs baseline",
)
metric_cols[2].metric(
    "Thermal discomfort",
    f"{summary['current_avg_discomfort']:.2f}",
    f"avg baseline {summary['baseline_avg_discomfort']:.2f}",
)
metric_cols[3].metric(
    "Expensive-hour share",
    f"{summary['expensive_hours_share'] * 100:.1f}%",
    f"{(summary['expensive_hours_share'] - summary['baseline_expensive_hours_share']) * 100:+.1f} pp vs baseline",
)

delta_cols = st.columns(3)
delta_cols[0].metric(
    "Energy delta",
    f"{summary['energy_delta_kwh']:.2f} kWh",
    f"current total {summary['current_total_energy_kwh']:.2f} kWh",
)
delta_cols[1].metric(
    "Peak discomfort",
    f"{summary['current_max_discomfort']:.2f}",
    f"baseline peak {summary['baseline_max_discomfort']:.2f}",
)
delta_cols[2].metric(
    "Cooling cost",
    f"€{summary['current_cooling_cost_eur']:.2f}",
    f"share of total cost",
)

with st.expander("Model assumptions", expanded=False):
    st.write("Baseline: 24°C setpoint, 12:00-22:00 AC window, medium shading, 10:00-18:00 shutters.")
    st.write("Day tariff: VT. Night tariff: NT. The model uses hourly prices from the current day/night schedule.")
    st.write("Solar irradiance is used as a transparent proxy for passive heat gains.")

st.divider()

st.subheader("Cost over time")
st.caption("Baseline uses the default settings. Scenario uses the current controls.")
st.line_chart(
    scenario_df.set_index("time")[
        ["baseline_cumulative_cost_eur", "current_cumulative_cost_eur"]
    ],
    height=280,
)

st.subheader("Hourly cost")
st.line_chart(
    scenario_df.set_index("time")[["baseline_hourly_cost_eur", "current_hourly_cost_eur"]],
    height=280,
)

st.subheader("Thermal discomfort")
st.line_chart(
    scenario_df.set_index("time")[
        ["baseline_thermal_discomfort", "current_thermal_discomfort"]
    ],
    height=280,
)

st.subheader("Power demand")
st.line_chart(
    scenario_df.set_index("time")[["baseline_total_power_kw", "current_total_power_kw"]],
    height=280,
)

with st.expander("Weekly weather forecast", expanded=False):
    st.dataframe(forecast_df, use_container_width=True, height=360)
