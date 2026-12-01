"""TradeWatch dashboard. Run with: streamlit run app.py"""
import datetime as dt
from pathlib import Path

import pandas as pd
import streamlit as st

import config
from charts import equity_chart, price_chart, reliability_chart
from compare import PRESETS
from data import MARKET_TZ, load_bars, load_sample
from features import add_features
from pipeline import poll_step, run_analysis, summarize
from predictor import OpenJevPredictor
from signals import Rules
from trades import apply_capital

HERE = Path(__file__).parent
MAX_NEW_CALLS = 300

st.set_page_config(page_title="TradeWatch", layout="wide")


def load_secrets():
    """Read API settings from Streamlit's Secrets (never from the code).
    Returns JEV_PASSCODE if one is set: new OpenJev calls then need it."""
    try:
        secrets = dict(st.secrets)
    except Exception:            # no secrets file, e.g. when running locally
        return None
    config.API_KEY = str(secrets.get("TYPESAFE_API_KEY", config.API_KEY))
    config.BASE_URL = str(secrets.get("TYPESAFE_BASE_URL", config.BASE_URL))
    config.MODEL = str(secrets.get("JEV_MODEL", config.MODEL))
    passcode = secrets.get("JEV_PASSCODE")
    return str(passcode) if passcode else None


PASSCODE = load_secrets()
st.markdown(f"<style>{(HERE / 'style.css').read_text()}</style>", unsafe_allow_html=True)


def pct(x, signed=False):
    return "–" if x is None else (f"{x:+.2%}" if signed else f"{x:.1%}")


@st.cache_data(ttl=3600, show_spinner="Loading hourly prices…")
def fetch_bars(start, end):
    """Use the saved prices when they cover the range (same Yahoo data, no download),
    otherwise download from Yahoo."""
    saved = load_sample()
    if saved.index[0].date() <= dt.date.fromisoformat(start) and \
            saved.index[-1].date() >= dt.date.fromisoformat(end) - dt.timedelta(days=1):
        return load_sample(start, end), "saved"
    return load_bars(start, end)


@st.cache_data(show_spinner="Replaying OpenJev's answers one hour at a time…", max_entries=50)
def backtest(bars, start, rule_values, capital, answers_version):
    rules = Rules(**rule_values)
    run = run_analysis(start, None, rules, capital, bars=bars)
    return run, summarize(run, rules)


def verdict(summary, rules, who):
    acc, maj, mc = summary["accuracy"], summary["majority_accuracy"], summary["majority_class"]
    beats = sum(v["skill"] > 0 for v in summary["brier"].values())
    gap = acc - maj
    if beats == 0 and gap <= 0.02:
        head = "No evidence OpenJev's confidence can be trusted"
    elif beats == 3 and gap > 0.02:
        head = "Some evidence of skill, worth a longer test"
    else:
        head = "Mixed evidence, not enough to trust it"
    cmp = "better than" if gap > 0.02 else ("about the same as" if gap >= -0.02 else "worse than")
    lines = [
        f"Over {summary['bars_graded']} graded hours, {who} picked the right 3-hour outcome "
        f"{acc:.0%} of the time, {cmp} always guessing “{mc}” ({maj:.0%}).",
        f"Its probabilities beat a lazy “always guess the average” forecast on {beats} of 3 outcomes"
        + (", so its stated confidence is not honest." if beats == 0 else "."),
    ]
    n = summary["trades"]
    if n == 0:
        lines.append(f"The rules never fired: OpenJev was never at least {rules.entry:.0%} sure for "
                     f"{rules.persist} hours in a row. Declining to trade is the system working as intended.")
    else:
        lines.append(f"Trading on it took {n} paper trade{'s' if n != 1 else ''} ({summary['wins']} won) and "
                     f"returned {pct(summary['strategy_return'], True)}, against "
                     f"{pct(summary['buy_and_hold_return'], True)} for buy-and-hold."
                     + (" That is far too few trades to mean anything on its own." if n < 10 else ""))
    body = "".join(f"<p>{x}</p>" for x in lines)
    st.markdown(f'<div class="tw-verdict"><h3>{head}</h3>{body}</div>', unsafe_allow_html=True)


def scorecard(summary, rules):
    skills = [v["skill"] for v in summary["brier"].values()]
    cells = [
        ("Bars graded", f"{summary['bars_graded']}", "hourly, 3-hour outcome"),
        ("Accuracy", pct(summary["accuracy"]),
         f"always “{summary['majority_class']}”: {pct(summary['majority_accuracy'])}"),
        ("Brier skill", f"{sum(skills) / 3:+.2f}", "mean of up/down/flat; above 0 beats lazy"),
        ("Paper trades", f"{summary['trades']}",
         f"{summary['wins']} won" if summary["trades"] else "filter declined"),
        ("Return", pct(summary["strategy_return"], True),
         f"buy-and-hold {pct(summary['buy_and_hold_return'], True)}"),
    ]
    html = "".join(f'<div><span class="lbl">{a}</span><span class="val">{b}</span>'
                   f'<span class="sub">{c}</span></div>' for a, b, c in cells)
    st.markdown(f'<div class="tw-score">{html}</div>', unsafe_allow_html=True)


def fmt_time(col):
    return pd.to_datetime(col).dt.tz_convert(MARKET_TZ).dt.strftime("%d %b %H:%M")


def trade_table(trades):
    t = pd.DataFrame(trades)
    out = pd.DataFrame({
        "Side": t["side"].str.capitalize(),
        "Signal": fmt_time(t["signal_time"]),
        "Entry": fmt_time(t["entry_time"]), "Entry price": t["entry_price"],
        "Exit": fmt_time(t["exit_time"]), "Exit price": t["exit_price"],
        "Return": t["ret"] * 100, "P&L (₹)": t["pnl"], "Status": t["status"].str.capitalize(),
    })
    st.dataframe(out, hide_index=True, width="stretch", column_config={
        "Entry price": st.column_config.NumberColumn(format="%.1f"),
        "Exit price": st.column_config.NumberColumn(format="%.1f"),
        "Return": st.column_config.NumberColumn(format="%+.2f%%"),
        "P&L (₹)": st.column_config.NumberColumn(format="%+,.0f"),
    })


session = st.session_state
today = pd.Timestamp.now(tz=MARKET_TZ).date()
jev = OpenJevPredictor()
saved = jev.saved_range()
answers_version = Path(config.ANSWERS_FILE).stat().st_mtime if saved else 0
if saved:
    first_saved, last_saved = saved[0].date(), saved[1].date()
else:
    first_saved, last_saved = today - dt.timedelta(days=30), today
session.setdefault("start", first_saved)
session.setdefault("end", last_saved)
for k, v in next(iter(PRESETS.values())).items():
    session.setdefault(k, v)


def apply_preset():
    if session.preset in PRESETS:
        for k, v in PRESETS[session.preset].items():
            session[k] = v


def use_all_saved():
    session.start, session.end = first_saved, last_saved


with st.sidebar:
    can_spend = False
    if config.API_KEY:
        if PASSCODE is None:
            can_spend = True
        else:
            can_spend = st.text_input("Passcode for new OpenJev calls", type="password") == PASSCODE

    st.markdown("#### Hours to test")
    lo = today - dt.timedelta(days=725) if can_spend else first_saved
    hi = today if can_spend else last_saved
    session.start = min(max(session.start, lo), hi)
    session.end = min(max(session.end, lo), hi)
    c1, c2 = st.columns(2)
    start = c1.date_input("From", key="start", min_value=lo, max_value=hi)
    end = c2.date_input("To", key="end", min_value=lo, max_value=hi)
    if saved:
        st.caption(f"Saved OpenJev answers: {first_saved:%d %b %Y} – {last_saved:%d %b %Y}, "
                   f"{len(jev.cache):,} hours.")
        st.button("Use every saved hour", on_click=use_all_saved)
    capital = st.number_input("Starting capital (₹)", value=100000.0, step=10000.0, format="%.0f")

    st.markdown("#### Rules")
    st.selectbox("Preset", list(PRESETS) + ["Custom"], key="preset", on_change=apply_preset)
    st.slider("Enter when confidence ≥", 0.50, 0.99, key="entry", step=0.01)
    st.slider("Exit when confidence <", 0.30, 0.95, key="exit", step=0.01)
    st.slider("…for this many hours in a row", 1, 8, key="persist")
    st.slider("Cooldown after exit (hours)", 0, 8, key="cooldown")
    cost_pct = st.number_input("Cost per round trip (%)", value=0.05, min_value=0.0, max_value=1.0,
                               step=0.01, format="%.2f", help="Brokerage and slippage, paid once per trade.")

st.title("TradeWatch")
st.markdown('<p class="tw-lede">A shadow test of OpenJev\'s market predictions. It replays hourly '
            'NIFTY 50 prices one bar at a time, asks OpenJev how likely the next three hours are to go '
            'up, down or stay flat, grades those odds against what really happened, and paper-trades '
            'them under strict entry and exit rules. No real orders are ever placed.</p>',
            unsafe_allow_html=True)

try:
    rules = Rules(entry=session.entry, exit=session.exit, persist=session.persist,
                  cooldown=session.cooldown, cost=cost_pct / 100)
except ValueError as e:
    st.error(str(e))
    st.stop()

tab_bt, tab_live, tab_how = st.tabs(["Backtest", "Live check", "How it works"])

with tab_bt:
    if start >= end:
        st.error("“From” must be before “To”.")
        st.stop()
    try:
        bars, source = fetch_bars(str(start - dt.timedelta(days=7)), str(end + dt.timedelta(days=1)))
    except RuntimeError as e:
        st.error(str(e))
        st.stop()
    if source == "sample":
        st.markdown(f'<p class="tw-note">Yahoo Finance did not respond, so this uses the saved prices '
                    f'({bars.index[0]:%d %b %Y} – {bars.index[-1]:%d %b %Y}).</p>',
                    unsafe_allow_html=True)
    if len(bars) < 30:
        st.error("Not enough hourly bars in this range. Pick at least a week of trading days.")
        st.stop()

    # Grade from the first hour of `start` (or the first saved answer, if that is later)
    # up to the last saved answer, unless new API calls are allowed.
    start_ts = pd.Timestamp(start, tz=MARKET_TZ)
    if saved and not can_spend:
        start_ts = max(start_ts, saved[0])
        bars = bars[bars.index <= saved[1]]
    graded = add_features(bars)
    graded = graded[graded.index >= start_ts]
    need = jev.missing(graded)
    if need and not can_spend:
        st.info(f"OpenJev has not been asked about {need} of the hours in this range yet, and this "
                f"copy of the app cannot make new API calls. Pick dates between {first_saved:%d %b %Y} "
                f"and {last_saved:%d %b %Y}.")
        st.stop()
    if need > MAX_NEW_CALLS:
        st.warning(f"This range needs {need} new API calls. Pick a shorter range (at most "
                   f"{MAX_NEW_CALLS}), or run collect.py from the command line for big ranges.")
        st.stop()
    if need and not st.checkbox(f"Allow {need} new OpenJev API calls"):
        st.stop()

    try:
        run, summary = backtest(bars, str(start_ts), rules.__dict__, capital, answers_version)
    except Exception as e:                                  # API errors, parsing errors
        st.error(f"The run failed: {e}")
        st.stop()

    verdict(summary, rules, "OpenJev")
    scorecard(summary, rules)

    st.subheader("1. Is OpenJev's confidence honest?")
    st.markdown('<p class="tw-note">Hours are grouped by the probability OpenJev gave. If its '
                'confidence were honest, the dots would sit on the dashed line: when it says 70%, '
                'that outcome happens about 70% of the time. Bigger dots mean more hours.</p>',
                unsafe_allow_html=True)
    cols = st.columns(3)
    for col, (cls, v) in zip(cols, run["report"]["classes"].items(), strict=True):
        col.altair_chart(reliability_chart(cls, v), width="stretch")
    freq = ", ".join(f"{c} {v:.0%}" for c, v in summary["class_freq"].items())
    picked = ", ".join(f"{c} {v:.0%}" for c, v in summary["picked_freq"].items())
    st.markdown(f'<p class="tw-note">What actually happened: {freq}. '
                f'What OpenJev rated most likely: {picked}.</p>', unsafe_allow_html=True)

    st.subheader("2. Would trading on it have paid?")
    st.markdown(f'<p class="tw-note">Long when P(up) stays at or above {rules.entry:.0%} for {rules.persist} '
                f'hours in a row, short on the same rule for P(down); exit when it drops below '
                f'{rules.exit:.0%}, then wait {rules.cooldown} hours. Orders fill at the next hour\'s open, '
                f'minus {rules.cost:.2%} per round trip.</p>', unsafe_allow_html=True)
    st.altair_chart(price_chart(run["feats"], run["trades"]), width="stretch")
    st.altair_chart(equity_chart(run), width="stretch")

    if run["trades"]:
        trade_table(run["trades"])
    else:
        st.markdown('<p class="tw-note">No trades. The filter refused to act on this signal.</p>',
                    unsafe_allow_html=True)
    if summary["pending_orders"]:
        st.markdown(f'<p class="tw-note">A signal on the last hour has not been filled yet '
                    f'(no next bar): {summary["pending_orders"]}.</p>', unsafe_allow_html=True)

with tab_live:
    st.markdown("Checks for hourly bars that have **finished** since your last check, runs them "
                "through exactly the same rules as the backtest, and remembers any open position. "
                "Nothing runs on a schedule: a check only happens when you press the button.")
    st.markdown('<p class="tw-note">Your position is remembered for this browser session only. '
                'The command line version (<code>python cli.py poll</code>) saves it to state.json.</p>',
                unsafe_allow_html=True)
    if not can_spend:
        st.info("A live check asks OpenJev about the newest hours, which needs an API key. "
                "This copy of the app can only replay saved answers.")
    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("Check for new bars", type="primary", disabled=not can_spend):
        try:
            session.poll_out = poll_step(session.get("poll_state"), rules)
            session.poll_state = session.poll_out["state"]
        except Exception as e:
            st.error(f"Live check failed: {e}")
    if b2.button("Reset"):
        session.pop("poll_state", None)
        session.pop("poll_out", None)
    out = session.get("poll_out")
    if out:
        last = pd.Timestamp(out["last_bar"]).tz_convert(MARKET_TZ) if out["last_bar"] else None
        st.markdown(f"**{out['new_bars']} new bar{'s' if out['new_bars'] != 1 else ''}** processed. "
                    f"Latest finished bar: {last:%a %d %b, %H:%M} IST." if last else "No bars yet.")
        if "last_probs" in out:
            p = out["last_probs"]
            st.markdown(f"OpenJev's latest odds for the next 3 hours: up **{p['p_up']:.0%}**, "
                        f"down **{p['p_down']:.0%}**, flat **{p['p_flat']:.0%}**.")
        state = out["state"]
        m = state["machines"]
        st.markdown(f'<p class="tw-note">Long: {"in a position" if m["long"]["in_pos"] else "flat"}, '
                    f'streak {m["long"]["streak"]}/{rules.persist}. Short: '
                    f'{"in a position" if m["short"]["in_pos"] else "flat"}, streak '
                    f'{m["short"]["streak"]}/{rules.persist}.</p>', unsafe_allow_html=True)
        if out["positions"]:
            trade_table(apply_capital(out["positions"], capital)[0])

with tab_how:
    st.markdown("""
#### The question
Before trusting an AI with money, check two things on past data: **is its confidence honest**, and
**would acting on it have made money**? TradeWatch is a measuring instrument for both. It is not a
trading bot.

#### How a run works
1. **Prices.** Hourly NIFTY 50 bars from Yahoo Finance (about the last two years are available).
2. **What OpenJev sees.** Only past numbers: the last 1, 5 and 20 hour returns, recent volatility,
   and how far the price is from its 20-hour average. No dates and no index name, so a language model
   cannot recall what happened next from news it may have read.
3. **The question asked.** Over the next 3 hours, will the index rise more than 0.1%, fall more than
   0.1%, or stay in between? OpenJev answers with three probabilities. Every answer is saved, so
   each hour is only paid for once and this page can replay them without an API key.
4. **Grading.** The **Brier score** is a report card for probabilities (lower is better). It is
   compared with a lazy forecaster who always says the average. **Skill above 0** means better than lazy.
5. **Rules.** Enter only after the probability stays high for several hours in a row (the
   *persistence filter*). Exit only when it falls clearly lower (*hysteresis*). Then rest
   (*cooldown*). Longs watch P(up), shorts watch P(down).
6. **Money.** Each decision is filled at the **next** hour's opening price, minus a cost, and trades
   are compounded in rupees.

#### Being honest about the limits
- The result is only as strong as the number of hours tested; a handful of trades proves little.
- One flat cost per trade. Real orders also face spread and slippage.
- NIFTY itself cannot be bought directly. The P&L assumes an instrument that tracks it and can be
  shorted freely. Long and short trades share one compounded account.
- Near the 3:30 pm close, the next three hours include an overnight gap.
- OpenJev is an open-source model that copies the Jev API. It is not TypeSafe's Jev, so these
  results say nothing about the original.
""")
