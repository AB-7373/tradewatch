def close_trade(o, ts, price, cost, status):
    """Close a position at `price` and work out its return after costs.

    long:  price / entry - 1
    short: 1 - price / entry  (short at 100, price goes to 200 -> -100%)
    """
    entry = o["entry_price"]
    ret = price / entry - 1 if o["side"] == "long" else 1 - price / entry
    ret -= cost
    return {**o, "exit_time": str(ts), "exit_price": float(price),
            "ret": ret, "status": status}


def apply_capital(trades, capital):
    """Compound the account through the trades in order of exit time.
    Long and short trades share one account, each using the full balance."""
    equity = capital
    out = sorted(trades, key=lambda t: t["exit_time"])
    for t in out:
        t["pnl"] = equity * t["ret"]
        equity += t["pnl"]
        t["equity"] = equity
    return out, equity
