import numpy as np
import pandas as pd


def add_features(bars):
    """Features for each bar, computed from that bar and earlier ones only."""
    c = bars["Close"]
    logc = np.log(c)
    r = logc.diff()
    f = pd.DataFrame(index=bars.index)
    f["open"] = bars["Open"]                    # used for order fills, not sent to the model
    f["close"] = c
    f["ret_1h"] = r
    f["ret_5h"] = logc.diff(5)
    f["ret_20h"] = logc.diff(20)
    f["vol_20h"] = r.rolling(20).std()
    f["trend"] = c / c.rolling(20).mean() - 1   # price vs its 20-hour average
    return f.dropna()


def describe(row):
    """The text the model receives for one bar.

    It leaves out the date and the index name on purpose: a language model may
    remember news from that week, which would tell it what happened next.
    """
    return (f"An equity index, hourly bars. Last 1h return {row.ret_1h*100:.2f}%, "
            f"5h return {row.ret_5h*100:.2f}%, 20h return {row.ret_20h*100:.2f}%, "
            f"hourly volatility {row.vol_20h*100:.2f}%, price vs 20h average {row.trend*100:.2f}%.")
