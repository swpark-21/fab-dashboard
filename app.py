import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Fab Tool Monitoring Dashboard", layout="wide")
st.title("Fab Tool Monitoring Dashboard")

DB_PATH = Path.home() / "fablink" / "data" / "fablink.db"

CHART_PARAMS = {
    "pressure_mtorr": "Chamber Pressure (mTorr)",
    "rf_power_w": "RF Power (W)",
}

VIEWS = ["Overview", "Etch-01", "Etch-02", "Etch-03", "Etch-04"]
TOOL_OPTIONS = ["All Tools", "ETCH-01", "ETCH-02", "ETCH-03", "ETCH-04"]
TOOLS = ["ETCH-01", "ETCH-02", "ETCH-03", "ETCH-04"]

SAMPLE_TOOLS = [
    {"Tool": "ETCH-01", "Status": "Running", "Availability (%)": 98.2, "Alarms": 0},
    {"Tool": "ETCH-02", "Status": "Running", "Availability (%)": 96.5, "Alarms": 1},
    {"Tool": "ETCH-03", "Status": "Alarm", "Availability (%)": 87.3, "Alarms": 3},
    {"Tool": "ETCH-04", "Status": "Idle", "Availability (%)": 99.1, "Alarms": 0},
]
SAMPLE_ALARMS = [
    {"Time": "08:12", "Tool": "ETCH-03", "Severity": "Critical", "Message": "RF power out of range"},
    {"Time": "08:05", "Tool": "ETCH-03", "Severity": "Warning", "Message": "Chamber pressure high"},
    {"Time": "07:48", "Tool": "ETCH-02", "Severity": "Warning", "Message": "Gas flow unstable"},
    {"Time": "07:31", "Tool": "ETCH-03", "Severity": "Critical", "Message": "Temperature interlock"},
]

def latest_equipment_state(db_path, tool):
    """status_values에서 가장 최근 EquipmentState(SVID 101)를 읽어옵니다.
    없거나 읽을 수 없으면 None을 돌려줍니다."""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            rows = _read_tool_table(conn, "status_values", tool)
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return None
    if rows is None or rows.empty:
        return None
    rows = rows[rows["name"] == "EquipmentState"]
    if rows.empty:
        return None
    latest = str(rows.sort_values("ts").iloc[-1]["value"]).strip()
    if latest.startswith('<A "') and latest.endswith('">'):
        latest = latest[4:-2]
    return latest

def heartbeat_state(db_path, tool):
    """Freshness of the host heartbeat for a tool.

    Returns ("missing", None) when the heartbeats table does not exist yet
    (older host), ("none", None) when it exists but this tool has no rows,
    or ("ok", latest_ts) with the newest heartbeat timestamp.
    """
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT MAX(ts) FROM heartbeats WHERE tool = ?", (tool,)).fetchone()
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return ("missing", None)
    if row is None or row[0] is None:
        return ("none", None)
    return ("ok", pd.Timestamp(row[0]))


def latest_connection_event(db_path, tool):
    """Most recent connection event ("connected"/"disconnected") for a tool.

    Returns None when the table or rows do not exist yet (older DBs).
    """
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT event FROM connection_events WHERE tool = ? ORDER BY ts DESC, rowid DESC LIMIT 1",
                (tool,)).fetchone()
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def _age_text(seconds):
    """Human age: 8s, 5m, 2h 13m."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m"


def comm_status(db_path, tool):
    """Communication status for the top strip: (state, detail).

    state is "Connected", "Disconnected", or "No data". Based on host
    heartbeats (fresh = connected) with connection events as the
    fallback for older hosts without a heartbeats table.
    """
    now = pd.Timestamp.now()
    hb_state, hb_ts = heartbeat_state(db_path, tool)
    event = latest_connection_event(db_path, tool)
    if hb_state == "ok":
        age = (now - hb_ts).total_seconds()
        if event == "disconnected":
            return ("Disconnected", "host recorded disconnect")
        if age <= 75:
            return ("Connected", f"heartbeat {_age_text(age)} ago")
        return ("Disconnected", f"last heartbeat {_age_text(age)} ago")
    if hb_state == "none":
        if event == "connected":
            return ("Disconnected", "no heartbeat yet")
        if event == "disconnected":
            return ("Disconnected", "host recorded disconnect")
        return ("No data", "never connected")
    # heartbeats table missing: older host, use connection events only
    if event == "connected":
        return ("Connected", "no heartbeat (older host)")
    if event == "disconnected":
        return ("Disconnected", "host recorded disconnect")
    return ("No data", "never connected")


_COMM_COLORS = {"Connected": "#22c55e", "Disconnected": "#ef4444", "No data": "#9ca3af"}


def render_comm_strip(tools, selected=None):
    """Top communication-status line: one cell per tool.

    Rendered once, outside the tab fragments, so switching tabs never
    swaps fragment trees (which left ghost cells behind). The selected
    tool's cell is boxed when a tool tab is open.
    """
    with st.container(key="comm_strip"):
        cols = st.columns(len(tools))
        for col, tool in zip(cols, tools):
            state, detail = comm_status(DB_PATH, tool)
            color = _COMM_COLORS[state]
            cell = (
                f'<span style="color:{color};font-size:1.1em">●</span> '
                f"<b>{tool}</b> — {state}<br>"
                f'<span style="color:#9ca3af;font-size:0.85em">{detail}</span>')
            if tool == selected:
                cell = (f'<div style="border:1px solid #6b7280;border-radius:8px;'
                        f'padding:6px 10px">{cell}</div>')
            col.markdown(cell, unsafe_allow_html=True)
    st.divider()


@st.fragment(run_every=5)
def comm_strip_fragment(view):
    selected = view.upper() if view != "Overview" else None
    render_comm_strip(TOOLS, selected=selected)


def _alarm_stats(alarms_df, conn_events, first_ts, last_ts):
    """Alarm time and still-active alarms, aware of connection sessions.

    conn_events is a list of (ts, "connected"/"disconnected") for the tool.
    A disconnect (or a reconnect) ends the equipment session: the equipment
    restarts with alarms reset, so open SETs close at the boundary instead
    of leaking into the next session as phantom active alarms.
    Availability uses the union of alarm intervals over connected time,
    so overlapping alarms cannot push it below 0.
    Returns (alarm_seconds, connected_seconds, active_rows).
    """
    if not conn_events:
        periods = [(first_ts, last_ts)]
        boundaries = []
    else:
        periods = []
        boundaries = []
        start = None
        for ts, ev in conn_events:
            boundaries.append(ts)
            if ev == "connected" and start is None:
                start = ts
            elif ev == "disconnected" and start is not None:
                periods.append((start, ts))
                start = None
        if start is not None:
            periods.append((start, last_ts))
    connected_seconds = sum((b - a).total_seconds() for a, b in periods)

    def clip(a, b):
        """[a, b] intersected with the connected periods."""
        pieces = []
        for pa, pb in periods:
            lo, hi = max(a, pa), min(b, pb)
            if hi > lo:
                pieces.append((lo, hi))
        return pieces

    intervals = []
    open_sets = {}
    timeline = []
    if alarms_df is not None and len(alarms_df) > 0:
        timeline += [(row["ts"], "alarm", row) for _, row in alarms_df.iterrows()]
    timeline += [(ts, "boundary", None) for ts in boundaries]
    timeline.sort(key=lambda x: x[0])
    for ts, kind, row in timeline:
        if kind == "boundary":
            for rows in open_sets.values():
                for r in rows:
                    intervals += clip(r["ts"], ts)
            open_sets = {}
        elif row["state"] == "SET":
            open_sets.setdefault(row["alid"], []).append(row)
        elif row["state"] == "CLEAR" and open_sets.get(row["alid"]):
            start_row = open_sets[row["alid"]].pop(0)
            intervals += clip(start_row["ts"], row["ts"])
    active_rows = [r for rows in open_sets.values() for r in rows]
    for r in active_rows:
        intervals += clip(r["ts"], last_ts)

    alarm_seconds = 0.0
    if intervals:
        intervals.sort()
        cur_a, cur_b = intervals[0]
        for a, b in intervals[1:]:
            if a <= cur_b:
                cur_b = max(cur_b, b)
            else:
                alarm_seconds += (cur_b - cur_a).total_seconds()
                cur_a, cur_b = a, b
        alarm_seconds += (cur_b - cur_a).total_seconds()
    return alarm_seconds, connected_seconds, active_rows


def load_live_tool(db_path, tool):
    """Derive one tool's live state from the FabLink simulator DB.

    Returns a dict with status, active_alarms, availability, the
    currently active alarm rows and the 5 most recent alarm rows,
    or None when the simulator has not logged anything for this tool.
    """
    if not db_path.exists():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        alarms_live = pd.read_sql_query(
            "SELECT ts, alid, name, state, alcd, text FROM alarms WHERE tool = ? ORDER BY ts",
            conn, params=(tool,))
        events_live = pd.read_sql_query(
            "SELECT MIN(ts) AS first_ts, MAX(ts) AS last_ts FROM wafer_events WHERE tool = ?",
            conn, params=(tool,))
    except sqlite3.OperationalError:
        # DB written by the old host.py has no tool column: only ETCH-01 has data.
        if tool != "ETCH-01":
            conn.close()
            return None
        alarms_live = pd.read_sql_query(
            "SELECT ts, alid, name, state, alcd, text FROM alarms ORDER BY ts", conn)
        events_live = pd.read_sql_query(
            "SELECT MIN(ts) AS first_ts, MAX(ts) AS last_ts FROM wafer_events", conn)
    try:
        conn_events_df = pd.read_sql_query(
            "SELECT ts, event FROM connection_events WHERE tool = ? ORDER BY ts, rowid",
            conn, params=(tool,))
        conn_events = [(pd.to_datetime(r["ts"]), r["event"]) for _, r in conn_events_df.iterrows()]
    except sqlite3.OperationalError:
        conn_events = []
    conn.close()

    has_alarms = len(alarms_live) > 0
    has_events = len(events_live) > 0 and pd.notna(events_live["first_ts"].iloc[0])
    if not has_alarms and not has_events:
        return None

    first_ts = None
    last_ts = None
    if has_alarms:
        alarms_live["ts"] = pd.to_datetime(alarms_live["ts"])
        first_ts = alarms_live["ts"].min()
        last_ts = alarms_live["ts"].max()
    if has_events:
        event_first = pd.to_datetime(events_live["first_ts"].iloc[0])
        event_last = pd.to_datetime(events_live["last_ts"].iloc[0])
        first_ts = event_first if first_ts is None else min(first_ts, event_first)
        last_ts = event_last if last_ts is None else max(last_ts, event_last)

    # Alarm time = union of alarm intervals over connected time (see
    # _alarm_stats). Overlapping alarms and stale SETs from earlier
    # sessions no longer inflate it past 100%.
    alarm_seconds, connected_seconds, active_rows = _alarm_stats(
        alarms_live if has_alarms else None, conn_events, first_ts, last_ts)
    availability = None
    if connected_seconds >= 60:
        availability = round(max(0.0, min(100.0, (1 - alarm_seconds / connected_seconds) * 100)), 1)

    now = pd.Timestamp.now()
    hb_state, hb_ts = heartbeat_state(db_path, tool)
    # Disconnected when the host recorded a disconnect, or when heartbeats
    # stopped (host down / tool wedged). A missing heartbeats table means
    # an older host, so fall back to connection events only.
    heartbeat_stale = hb_state == "none" or (
        hb_state == "ok" and (now - hb_ts).total_seconds() > 75)
    if latest_connection_event(db_path, tool) == "disconnected" or heartbeat_stale:
        # The host lost this tool; alarm/running data would be stale.
        status = "Disconnected"
    elif len(active_rows) > 0:
        status = "Alarm"
    elif (now - last_ts).total_seconds() <= 120:
        status = "Running"
    elif latest_equipment_state(db_path, tool) == "Stopped":
        status = "Stopped"
    else:
        status = "Idle"

    # The 5 most recent alarm records (SET and CLEAR) for the Overview table.
    recent_rows = []
    if has_alarms:
        for _, row in alarms_live.sort_values("ts", ascending=False).head(5).iterrows():
            if row["state"] == "CLEAR":
                severity = "Cleared"  # a cleared alarm has no severity anymore
            else:
                category = int(row["alcd"]) & 0x7F
                severity = "Critical" if category in (1, 2, 8, 16) else "Warning"
            recent_rows.append({
                "Time": row["ts"].strftime("%H:%M"),
                "Tool": tool,
                "Severity": severity,
                "Message": f"{row['name']} {row['state']}: {row['text']}",
            })

    return {
        "status": status,
        "active_alarms": len(active_rows),
        "availability": availability,
        "recent_rows": recent_rows,
    }


def _read_tool_table(conn, table, tool):
    """Read one DB table filtered by tool. On a DB without a tool column
    (written by the old host.py), falls back to unfiltered for ETCH-01."""
    try:
        return pd.read_sql_query(
            f"SELECT * FROM {table} WHERE tool = ? ORDER BY ts DESC", conn, params=(tool,))
    except sqlite3.OperationalError:
        if tool != "ETCH-01":
            return pd.DataFrame()
        return pd.read_sql_query(f"SELECT * FROM {table} ORDER BY ts DESC", conn)


# --- Keep the sidebar Tool and the tab bar in sync ---
if "active_view" not in st.session_state:
    st.session_state.active_view = "Overview"


def _sync_tool_to_view():
    tool = st.session_state.sidebar_tool
    st.session_state.active_view = "Overview" if tool == "All Tools" else tool.replace("ETCH", "Etch")


def _sync_view_to_tool():
    view = st.session_state.active_view
    st.session_state.sidebar_tool = "All Tools" if view == "Overview" else view.replace("Etch", "ETCH")


# --- Sidebar, upper part: Fab - Overview ---
st.sidebar.header("Fab - Overview")
tool_filter = st.sidebar.selectbox("Tool", TOOL_OPTIONS, key="sidebar_tool", on_change=_sync_tool_to_view)
severity = st.sidebar.selectbox("Severity", ["All", "Critical", "Warning", "Cleared"])

# --- Sidebar, lower part: Live Chart (only while viewing a tool tab) ---
if tool_filter != "All Tools":
    st.sidebar.header("Live Chart")
    chart_param = st.sidebar.selectbox(
        "Parameter", list(CHART_PARAMS), format_func=lambda c: CHART_PARAMS[c])
else:
    chart_param = "pressure_mtorr"


@st.fragment(run_every=5)
def render_overview():
    """Overview tab. Re-reads the FabLink DB every 10 seconds so
    the tools stay live without clicking anything."""
    live_by_tool = {}
    tools = []
    for t in TOOLS:
        live = load_live_tool(DB_PATH, t)
        live_by_tool[t] = live
        sample = next(s for s in SAMPLE_TOOLS if s["Tool"] == t)
        tools.append({
            "Tool": t,
            "Status": live["status"] if live else sample["Status"],
            "Availability (%)": live["availability"] if live and live["availability"] is not None else sample["Availability (%)"],
            "Alarms": live["active_alarms"] if live else sample["Alarms"],
        })
    tools_df = pd.DataFrame(tools)

    # Live tools replace their sample alarms with real ones.
    live_tools = {t for t, live in live_by_tool.items() if live}
    alarms = [a for a in SAMPLE_ALARMS if a["Tool"] not in live_tools]
    for t, live in live_by_tool.items():
        if live:
            alarms = alarms + live["recent_rows"]
    alarms_df = pd.DataFrame(alarms, columns=["Time", "Tool", "Severity", "Message"])

    filtered = alarms_df.copy()
    if severity != "All":
        filtered = filtered[filtered["Severity"] == severity]

    connected_tools = {t for t, live in live_by_tool.items()
                       if live and live["status"] != "Disconnected"}
    if connected_tools:
        st.caption(f"{', '.join(sorted(connected_tools))} connected live. This tab refreshes every 10 seconds.")
    elif live_tools:
        st.caption("No tools connected right now — showing last recorded data. This tab refreshes every 10 seconds.")
    else:
        st.caption("FabLink simulator is not running — showing sample data. Start equipment_sim.py and host.py to connect it live.")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Tools", len(tools_df))
    col2.metric("Running", (tools_df["Status"] == "Running").sum())
    col3.metric("Active Alarms", int(tools_df["Alarms"].sum()))
    col4.metric("Avg Availability", f"{tools_df['Availability (%)'].mean():.1f}%")

    st.subheader("Tool Status")
    st.dataframe(tools_df, width="stretch", hide_index=True)

    st.subheader("Recent Alarms")
    st.write(f"Showing {len(filtered)} of {len(alarms_df)} alarms")
    st.dataframe(filtered, width="stretch", hide_index=True)

    st.subheader("Availability by Tool")
    avail_chart = (
        alt.Chart(tools_df)
        .mark_bar()
        .encode(
            x=alt.X("Tool:N", title="Tool"),
            y=alt.Y("Availability (%):Q", title="Availability (%)",
                    scale=alt.Scale(domain=[0, 100])),
            tooltip=["Tool:N", "Availability (%):Q"],
        )
        .interactive()
    )
    st.altair_chart(avail_chart, width="stretch")


def render_tool_overview(tool, note="No live data linked yet — showing sample data."):
    """Sample-data overview for a tool without live data."""
    row = next(t for t in SAMPLE_TOOLS if t["Tool"] == tool)
    st.subheader(f"{tool} Overview")
    if note:
        st.info(note)
    c1, c2, c3 = st.columns(3)
    c1.metric("Status", row["Status"])
    c2.metric("Availability", f"{row['Availability (%)']}%")
    c3.metric("Alarms", int(row["Alarms"]))
    st.subheader("Recent Alarms")
    tool_alarms = [a for a in SAMPLE_ALARMS if a["Tool"] == tool]
    if tool_alarms:
        st.dataframe(pd.DataFrame(tool_alarms), width="stretch", hide_index=True)
    else:
        st.write("No alarms for this tool.")

@st.fragment(run_every=5)
def render_tool_tab(tool):
    """One tool's tab: live overview + live SECS/GEM data, or sample overview if not linked."""
    live = load_live_tool(DB_PATH, tool)
    if not live:
        st.warning(f"FabLink simulator is not running for this tool — start equipment_sim.py --tool {tool} and host.py to see live data.")
        render_tool_overview(tool)
        return

    st.subheader(f"{tool} Overview")
    c1, c2, c3 = st.columns(3)
    c1.metric("Status", live["status"])
    c2.metric("Availability", f"{live['availability']}%" if live["availability"] is not None else "—")
    c3.metric("Active Alarms", live["active_alarms"])

    st.subheader("Current Status (S1F3)")
    st.write("Last status snapshot from the host. Type STATUS in the host terminal to refresh it.")
    status_live = pd.DataFrame()
    if DB_PATH.exists():
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                status_live = _read_tool_table(conn, "status_values", tool)
        except sqlite3.OperationalError:
            status_live = pd.DataFrame()
    if len(status_live) > 0:
        latest_ts = status_live["ts"].max()
        latest = status_live[status_live["ts"] == latest_ts].sort_values("svid")
        st.write(f"Snapshot at {latest_ts}")
        cols = st.columns(4)
        for col, (_, row) in zip(cols, latest.iterrows()):
            col.metric(row["name"], row["value"])
    else:
        st.write("No status snapshot yet. Type STATUS in the host terminal.")

    st.subheader("Recipes (S7F19 + S7F5)")
    st.write("Recipe list from the equipment. Click BODIES in the host GUI (or type RECIPE <PPID> in the host terminal) to load the bodies.")
    pp_df = pd.DataFrame()
    body_df = pd.DataFrame()
    if DB_PATH.exists():
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                pp_df = _read_tool_table(conn, "process_programs", tool)
        except sqlite3.OperationalError:
            pp_df = pd.DataFrame()
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                body_df = _read_tool_table(conn, "recipe_bodies", tool)
        except sqlite3.OperationalError:
            body_df = pd.DataFrame()
    bodies = {}
    if len(body_df) > 0:
        latest_bodies = body_df.sort_values("ts", ascending=False).drop_duplicates("ppid")
        bodies = dict(zip(latest_bodies["ppid"], latest_bodies["ppbody"]))
    if len(pp_df) > 0:
        latest_ts = pp_df["ts"].max()
        latest = pp_df[pp_df["ts"] == latest_ts]
        rows = [{"Recipe": r["ppid"], "Body": bodies.get(r["ppid"], "—")} for _, r in latest.iterrows()]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.info("No recipe list yet. Type RECIPES in the host terminal.")

    st.subheader("FabLink Live — SECS/GEM Messages")
    st.write("Shows the real messages logged by host.py into the SQLite database.")
    st.write(f"Database: `{DB_PATH}`")
    if st.button("Refresh data"):
        st.rerun()

    if not DB_PATH.exists():
        st.warning("Database not found yet. Start equipment_sim.py and host.py, wait a few seconds, then press Refresh data.")
        return
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    alarms_live = _read_tool_table(conn, "alarms", tool)
    events_live = _read_tool_table(conn, "wafer_events", tool)
    commands_live = _read_tool_table(conn, "remote_commands", tool)
    conn.close()

    alarms_live["ts"] = pd.to_datetime(alarms_live["ts"])
    events_live["ts"] = pd.to_datetime(events_live["ts"])

    # --- Pair SET/CLEAR to compute MTTR and active alarms ---
    # A disconnect/reconnect ends the equipment session (alarms reset),
    # so open SETs are dropped at the boundary: they neither pair with a
    # later CLEAR nor count as still active.
    boundary_ts = []
    if DB_PATH.exists():
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                ce_df = _read_tool_table(conn, "connection_events", tool)
            if len(ce_df) > 0:
                boundary_ts = sorted(pd.to_datetime(ce_df["ts"]))
        except sqlite3.OperationalError:
            boundary_ts = []
    open_sets = {}
    mttr_records = []
    timeline = [(row["ts"], "alarm", row) for _, row in alarms_live.iterrows()]
    timeline += [(ts, "boundary", None) for ts in boundary_ts]
    timeline.sort(key=lambda x: x[0])
    for ts, kind, row in timeline:
        if kind == "boundary":
            open_sets = {}
        elif row["state"] == "SET":
            open_sets.setdefault(row["alid"], []).append(row["ts"])
        elif row["state"] == "CLEAR" and open_sets.get(row["alid"]):
            start = open_sets[row["alid"]].pop(0)
            mttr_records.append({
                "Alarm": row["name"],
                "SET": start,
                "CLEAR": row["ts"],
                "MTTR (s)": round((row["ts"] - start).total_seconds(), 1),
            })
    active_count = sum(len(v) for v in open_sets.values())
    mttr_df = pd.DataFrame(mttr_records)

    wafers_done = (events_live["event"] == "WaferEnd").sum()
    avg_mttr = round(mttr_df["MTTR (s)"].mean(), 1) if len(mttr_df) > 0 else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Alarm SETs", int((alarms_live["state"] == "SET").sum()))
    m2.metric("Active Alarms", int(active_count))
    m3.metric("Wafers Completed", int(wafers_done))
    m4.metric("Avg MTTR (s)", avg_mttr)

    st.subheader("Alarms from Equipment (S5F1)")
    if len(alarms_live) > 0:
        alarms_view = alarms_live.head(20).copy()
        alarms_view["severity"] = [
            "Cleared" if s == "CLEAR" else ("Critical" if (int(a) & 0x7F) in (1, 2, 8, 16) else "Warning")
            for s, a in zip(alarms_view["state"], alarms_view["alcd"])
        ]
        st.dataframe(alarms_view, width="stretch", hide_index=True)
    else:
        st.write("No alarms logged yet.")

    st.subheader("MTTR by Alarm (SET to CLEAR)")
    if len(mttr_df) > 0:
        summary = mttr_df.groupby("Alarm")["MTTR (s)"].agg(["count", "mean"]).round(1)
        summary.columns = ["Occurrences", "Avg MTTR (s)"]
        st.dataframe(summary, width="stretch")
    else:
        st.write("No completed alarm cycles yet (need a SET followed by a CLEAR).")

    st.subheader("Wafer Events (S6F11)")
    if len(events_live) > 0:
        st.dataframe(events_live.head(20), width="stretch", hide_index=True)
        st.subheader(f"{CHART_PARAMS[chart_param]} Trend")
        trend = events_live.sort_values("ts").tail(100)
        values = trend[chart_param].dropna()
        lo, hi = values.min(), values.max()
        if lo == hi:  # 데이터가 한 점이거나 전부 같은 값이면
            pad = abs(lo) * 0.05 if lo != 0 else 1.0
        else:
            pad = (hi - lo) * 0.1
        chart = (
            alt.Chart(trend)
            .mark_line(point=True)
            .encode(
                x=alt.X("ts:T", title="Time"),
                y=alt.Y(
                    f"{chart_param}:Q",
                    title=CHART_PARAMS[chart_param],
                    scale=alt.Scale(domain=[lo - pad, hi + pad]),
                ),
                tooltip=["ts:T", f"{chart_param}:Q"],
            )
        )
        st.altair_chart(chart, width="stretch")
    else:
        st.write("No wafer events logged yet.")

    st.subheader("Connection Events")
    conn_events = pd.DataFrame()
    if DB_PATH.exists():
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                conn_events = _read_tool_table(conn, "connection_events", tool)
        except sqlite3.OperationalError:
            conn_events = pd.DataFrame()
    if len(conn_events) > 0:
        st.dataframe(conn_events.head(10), width="stretch", hide_index=True)
    else:
        st.write("No connection events yet (needs the updated host.py).")

    st.subheader("Remote Commands (S2F41)")
    if len(commands_live) > 0:
        st.dataframe(commands_live.head(20), width="stretch", hide_index=True)
    else:
        st.write("No remote commands sent yet. Type START or STOP in the host terminal.")


# --- Communication status: top line, always mounted (own fragment) ---
comm_strip_fragment(st.session_state.get("active_view", "Overview"))

# --- Tab bar (button-style tabs; the sidebar Tool switches them) ---
view = st.radio("View", VIEWS, horizontal=True, key="active_view",
                label_visibility="collapsed", on_change=_sync_view_to_tool)

# --- Content frame: this part scrolls on its own, so the title and
#     the tab bar above stay visible while you scroll through a tab. ---
content = st.container(height = 800)
with content:
    if view == "Overview":
        render_overview()
    elif view == "Etch-01":
        render_tool_tab("ETCH-01")
    elif view == "Etch-02":
        render_tool_tab("ETCH-02")
    elif view == "Etch-03":
        render_tool_tab("ETCH-03")
    elif view == "Etch-04":
        render_tool_tab("ETCH-04")