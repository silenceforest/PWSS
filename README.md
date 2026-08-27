# PWSS

`PWSS` stands for `Prosumer What-If Scenario Service`.

![PWSS screenshot](assets/pwss-screenshot.jpg)

This repository contains a small `Streamlit` prototype for `ODEON Challenge 10`.
It is a simple `what-if` tool for residential energy scenarios.

Live demo:

- https://pwss-app.streamlit.app/

The user changes a few inputs:

- cooling setpoint
- air-conditioner active hours
- shading level
- shutter closed hours
- day and night tariff prices

The app then compares:

- a fixed baseline scenario
- the current user scenario

The output is shown as:

- total energy cost
- cooling cost share
- thermal discomfort indicator
- expensive-hour share
- hourly and cumulative time series

## Why this project exists

The goal is not to build a smart-home control system.
The goal is to build a transparent `what-if` scenario layer for prosumers.

This is important for the grant direction behind the project:

- simple user-facing logic
- explainable outputs
- low implementation risk
- easy future integration with external pilot data and APIs

## Run locally

Requirements:

- Python 3
- `streamlit`
- `pandas`
- `requests`

Run:

```bash
streamlit run app.py
```

Or:

```bash
task dev
```

## Model design

The model is intentionally simple.
It is not trained on private user data.
It does not use black-box machine learning.

It is a transparent scenario model with explicit assumptions.

The current version combines:

- fixed baseline assumptions
- simple weather inputs
- a few hand-set coefficients
- direct scenario comparison

This makes the prototype easy to inspect and easy to change.

## Baseline assumptions

The baseline is fixed in code.
Right now it assumes:

- cooling setpoint: `24 C`
- AC active hours: `12:00-22:00`
- shading: `Medium`
- shutters closed: `10:00-18:00`
- one simple household profile where someone is always at home
- day tariff `VT` and night tariff `NT`

These assumptions are not presented as universal truth.
They are just a stable reference scenario for comparison.

## Inputs

The model uses:

- hourly outdoor temperature
- hourly solar radiation
- a simple tariff schedule
- user scenario parameters

Weather data is requested from `Open-Meteo`.
If weather data is missing or incomplete, the app stops and shows an error.

## Core logic

The model works hour by hour.

For each hour it calculates:

1. base household load
2. AC power
3. total power
4. energy cost
5. thermal discomfort

### 1. Base household load

The base household load is a fixed simple profile.
It has small bumps in the morning, midday, and evening.

This is only a proxy for normal home activity.

### 2. AC power

The AC power depends on:

- outdoor temperature
- solar radiation
- cooling setpoint
- shading level
- shutters closed or open
- whether AC is on in that hour

In simple form:

```text
AC power = AC base power * (1 + weather load + setpoint penalty) * shutter factor
```

Where:

- `weather load` grows when temperature is above the reference temperature
- `weather load` also grows when solar radiation is higher
- `setpoint penalty` grows when stronger cooling is needed
- `shutter factor` reduces load when shutters are closed

More explicitly:

```text
weather load = temperature effect + solar effect

temperature effect = max(0, outdoor temperature - reference temperature) * temperature coefficient

solar effect = solar radiation * solar coefficient * shading multiplier
```

This is not a physics-grade building model.
It is a simple directional model:

- hotter weather -> more cooling load
- more sun -> more cooling load
- stronger shading -> less cooling load
- closed shutters -> less cooling load

### 3. Total power

For each hour:

```text
total power = base household load + AC power
```

### 4. Energy cost

Energy cost is calculated from:

```text
energy = power * timestep
cost = energy * tariff price
```

The model supports a constant hourly timestep.
If the input time series is not regular, the model raises an error.

### 5. Thermal discomfort indicator

The thermal discomfort indicator is also a simple proxy.

It increases when:

- outdoor temperature is higher
- solar radiation is higher
- cooling is weaker

It decreases when:

- AC is active
- shading is stronger
- shutters are closed

In simple form:

```text
thermal discomfort =
heat pressure
+ solar pressure
+ setpoint penalty
- cooling benefit
- shading benefit
- shutter benefit
```

This value is not a medical or certified comfort metric.
It is only a transparent relative indicator for scenario comparison.

## Output metrics

The app summarizes the scenario with:

- total cost
- total energy
- cooling cost
- cooling cost share
- expensive-hour share
- average thermal discomfort
- peak thermal discomfort
- delta versus baseline

## Important assumptions

This prototype makes strong simplifications.

It does not model:

- indoor thermal mass
- wall materials
- exact window geometry
- humidity
- occupancy changes during the day
- real smart-meter history
- device-level efficiency curves
- exact appliance schedules

It also does not optimize or control the home.
It only compares scenarios.

## What this model is good for

This model is useful for:

- fast prototyping
- user-facing `what-if` comparison
- explaining the logic of a prosumer scenario service
- preparing a later integration with real pilot data

## What this model is not

This model is not:

- a digital twin
- a calibrated building simulation
- a forecasting engine trained on real household history
- an automatic control system
- a personalized recommendation engine

## Why the simplicity is intentional

The current project stage needs:

- a clear baseline
- low engineering risk
- explainable outputs
- easy future calibration

The model can later be improved with:

- real pilot data
- coefficient calibration
- better household load profiles
- more realistic comfort logic
- additional asset types

But for now, clarity is more important than complexity.

## Repository structure

- [app.py](app.py) - `Streamlit` user interface
- [scenario_model.py](scenario_model.py) - scenario model and KPI logic
- [Taskfile.yml](Taskfile.yml) - local task runner commands

## Status

Current status:

- MVP prototype
- public weather data
- explicit household baseline assumptions
- transparent scenario calculations
- ready for further refinement
