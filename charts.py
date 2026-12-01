"""Altair charts for the dashboard."""
import altair as alt
import pandas as pd

from data import MARKET_TZ
from pipeline import equity_curve

INK, RUST, GREEN, MUTED, GRID = "#24446b", "#b04a32", "#2f7a55", "#8a8478", "#e7e3da"


def naive_ist(idx):
    """Charts show market (IST) clock time no matter where the viewer is."""
    return pd.DatetimeIndex(idx).tz_convert(MARKET_TZ).tz_localize(None)


def reliability_chart(cls, v):
    t = v["table"]
    diag = alt.Chart(pd.DataFrame({"x": [0, 1], "y": [0, 1]})).mark_line(
        strokeDash=[4, 4], color=MUTED, strokeWidth=1).encode(x="x:Q", y="y:Q")
    ax = dict(scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%", tickCount=5, gridColor=GRID))
    base = alt.Chart(t).encode(
        x=alt.X("avg_predicted:Q", title="OpenJev said", **ax),
        y=alt.Y("actual_freq:Q", title="Actually happened", **ax))
    line = base.mark_line(color=INK, strokeWidth=1.4)
    dots = base.mark_circle(color=INK, opacity=0.9).encode(
        size=alt.Size("count:Q", scale=alt.Scale(range=[25, 420]), legend=None),
        tooltip=[alt.Tooltip("avg_predicted:Q", title="OpenJev said", format=".0%"),
                 alt.Tooltip("actual_freq:Q", title="happened", format=".0%"),
                 alt.Tooltip("count:Q", title="bars")])
    title = alt.TitleParams(cls.capitalize(), subtitle=f"Brier skill {v['skill']:+.2f}",
                            anchor="start", fontSize=15, subtitleColor="#6f6b62")
    return (diag + line + dots).properties(height=250, title=title)


def price_chart(feats, trades):
    px = pd.DataFrame({"time": naive_ist(feats.index), "close": feats["close"].values})
    line = alt.Chart(px).mark_line(color="#5d5a53", strokeWidth=1.1).encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%d %b", gridColor=GRID)),
        y=alt.Y("close:Q", title="NIFTY 50", scale=alt.Scale(zero=False),
                axis=alt.Axis(gridColor=GRID)),
        tooltip=[alt.Tooltip("time:T", format="%d %b %H:%M"), alt.Tooltip("close:Q", format=",.0f")])
    layers = [line]
    if trades:
        t = pd.DataFrame(trades)
        seg = pd.DataFrame({
            "t0": naive_ist(pd.to_datetime(t["entry_time"])), "p0": t["entry_price"],
            "t1": naive_ist(pd.to_datetime(t["exit_time"])), "p1": t["exit_price"],
            "side": t["side"], "ret": t["ret"], "status": t["status"]})
        color = alt.Color("side:N", scale=alt.Scale(domain=["long", "short"], range=[GREEN, RUST]),
                          legend=alt.Legend(title=None, orient="top"))
        tip = [alt.Tooltip("side:N"), alt.Tooltip("t0:T", title="entry", format="%d %b %H:%M"),
               alt.Tooltip("t1:T", title="exit", format="%d %b %H:%M"),
               alt.Tooltip("ret:Q", title="return", format="+.2%"), alt.Tooltip("status:N")]
        layers += [
            alt.Chart(seg).mark_rule(strokeWidth=2.5, opacity=0.8).encode(
                x="t0:T", x2="t1:T", y="p0:Q", y2="p1:Q", color=color, tooltip=tip),
            alt.Chart(seg).mark_point(filled=True, size=70).encode(
                x="t0:T", y="p0:Q", color=color, tooltip=tip,
                shape=alt.Shape("side:N", scale=alt.Scale(domain=["long", "short"],
                                range=["triangle-up", "triangle-down"]), legend=None)),
            alt.Chart(seg).mark_point(size=45, strokeWidth=1.5).encode(
                x="t1:T", y="p1:Q", color=color, tooltip=tip),
        ]
    return alt.layer(*layers).properties(height=300)


def equity_chart(run):
    feats, cap = run["feats"], run["start_capital"]
    times = naive_ist(feats.index)
    bh = pd.DataFrame({"time": times, "value": cap * feats["close"].values / feats["open"].iloc[0],
                       "line": "Buy and hold"})
    strat = pd.DataFrame({"time": times, "line": "Strategy (paper)",
                          "value": equity_curve(feats, run["trades"], cap).values})
    df = pd.concat([bh, strat])
    return alt.Chart(df).mark_line(strokeWidth=1.6).encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%d %b", gridColor=GRID)),
        y=alt.Y("value:Q", title="Account (₹)", scale=alt.Scale(zero=False),
                axis=alt.Axis(format=",.0f", gridColor=GRID)),
        color=alt.Color("line:N", scale=alt.Scale(domain=["Strategy (paper)", "Buy and hold"],
                        range=[INK, "#b9b4a8"]), legend=alt.Legend(title=None, orient="top")),
        tooltip=[alt.Tooltip("line:N", title=""), alt.Tooltip("time:T", format="%d %b %H:%M"),
                 alt.Tooltip("value:Q", format=",.0f")],
    ).properties(height=220)
