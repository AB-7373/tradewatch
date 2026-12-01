import os

import pandas as pd
import yfinance as yf

from config import TICKER

MARKET_TZ = "Asia/Kolkata"
BAR_LENGTH = pd.Timedelta(hours=1)


def get_bars(start, end, ticker=TICKER):
    """Hourly price bars. start/end are 'YYYY-MM-DD' (end is exclusive)."""
    df = yf.download(ticker, start=str(start), end=str(end), interval="1h",
                     auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    if df.empty:
        raise RuntimeError("No data returned. Hourly data only goes back ~730 days, "
                           "markets are closed on weekends, and end must be after start.")
    if df.index.tz is None:
        df.index = df.index.tz_localize(MARKET_TZ)
    return df.tz_convert(MARKET_TZ)


SAMPLE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data", "nifty_1h.csv")


def load_sample(start=None, end=None, path=SAMPLE_FILE):
    """Saved NIFTY hourly bars, used when Yahoo is unreachable
    (it often rate-limits shared cloud servers)."""
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True).tz_convert(MARKET_TZ)
    if start is not None:
        df = df[df.index >= pd.Timestamp(str(start), tz=MARKET_TZ)]
    if end is not None:
        df = df[df.index < pd.Timestamp(str(end), tz=MARKET_TZ)]
    return df


def load_bars(start, end):
    """Try Yahoo first; fall back to the bundled sample. Returns (bars, source)."""
    try:
        return get_bars(start, end), "yahoo"
    except Exception as e:
        sample = load_sample(start, end)
        if len(sample) < 30:
            raise RuntimeError(f"Yahoo Finance failed ({e}) and the bundled sample has no data "
                               f"for {start} to {end}.") from e
        return sample, "sample"


def save_sample(bars, path=SAMPLE_FILE):
    """Add finished bars to the saved price file (used by collect.py), so the
    dashboard can replay every hour that has a saved OpenJev answer."""
    bars = drop_unfinished(bars)[["Open", "High", "Low", "Close"]].round(2)
    if os.path.exists(path):
        bars = pd.concat([load_sample(path=path), bars])
        bars = bars[~bars.index.duplicated(keep="last")].sort_index()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bars.to_csv(path)
    return len(bars)


def drop_unfinished(bars, now=None):
    """Remove bars whose hour has not finished yet.

    Yahoo labels each bar by its start time, so the 14:15 bar is complete at 15:15.
    A half-finished bar's close is just the latest price, and since the live poll
    never revisits a bar, it has to wait until the bar is done.

    NIFTY's last bar starts at 15:15 and the market closes at 15:30, so that bar
    is only 15 minutes long. This rule accepts it at 16:15: late, but safe.
    """
    now = pd.Timestamp.now(tz=MARKET_TZ) if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize(MARKET_TZ)
    return bars[bars.index + BAR_LENGTH <= now]
