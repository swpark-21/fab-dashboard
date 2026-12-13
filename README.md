# Fab Tool Monitoring Dashboard

A Streamlit dashboard for real-time monitoring of semiconductor etch tools, built on 30 years of experience in equipment software and factory automation (SECS/GEM, EDA, recipe management, MTTR reduction) at Applied Materials (1995–2025).

The dashboard reads live data from **[FabLink](https://github.com/swpark-21/fablink)**, a SECS/GEM equipment simulator + host (HSMS) that models four etch tools (ETCH-01 – ETCH-04) with alarms, wafer events, remote commands, status variables, and recipe management. When the FabLink database is not available, the dashboard falls back to sample data so the UI can be explored standalone.

## Features

- **Communication status strip** — per-tool connection state pinned under the title, driven by host heartbeats and connection events (Disconnected / Alarm / Running / Stopped / Idle)
- **Overview** — all four tools at a glance: status, active alarms, availability, MTTR
- **Per-tool pages** — live alarms with severity, wafer events, remote-command history, and process-value trends (chamber pressure, RF power)
- **Current Status (S1F3)** — latest status-variable snapshot per tool (equipment state, chamber pressure, RF power, active alarm count)
- **Recipes (S7)** — process program list (S7F19/F20), recipe bodies (S7F5/F6), downloads (S7F3/F4), and deletes (S7F17/F18) recorded by the host
- **Availability analytics** — computed as the union of alarm intervals over connected time only, with session boundaries from connection events (clamped to 0–100%)
- **5-second live refresh** — fragments update in place without full page reloads

## Tech Stack

- Python 3.14
- Streamlit
- Pandas
- Altair
- SQLite (FabLink event store)

## How to Run

```
python3 -m venv venv
source venv/bin/activate
pip install streamlit pandas altair
streamlit run app.py
```

For live data, start the FabLink equipment simulators and host first (they write to `data/fablink.db`); the dashboard picks the data up automatically. Without the database, it runs on sample data.

## Background

This project pairs a SECS/GEM equipment simulator and host (FabLink) with this monitoring dashboard — a small, working slice of fab automation: HSMS communication, GEM event/alarm reporting, remote commands (S2F41), status variables (S1F3), and recipe management (S7), with the operational analytics (availability, MTTR) that fab teams actually watch.
