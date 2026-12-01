from dataclasses import dataclass

from trades import close_trade


@dataclass
class Rules:
    """Entry/exit settings. Probabilities are between 0 and 1."""
    entry: float = 0.85     # enter when the probability is at least this...
    exit: float = 0.60      # ...and leave once it drops below this (hysteresis)
    persist: int = 3        # number of consecutive bars needed at or above `entry`
    cooldown: int = 3       # bars to wait after an exit before entering again
    cost: float = 0.0005    # round-trip cost as a fraction (0.05%)

    def __post_init__(self):
        if not 0 < self.exit < self.entry <= 1:
            raise ValueError(f"Exit line ({self.exit}) must be below the entry line ({self.entry}), "
                             "otherwise every trade would close on the next bar.")
        if self.persist < 1 or self.cooldown < 0:
            raise ValueError("persist must be at least 1 and cooldown cannot be negative.")
        if not 0 <= self.cost < 0.05:
            raise ValueError("cost is a fraction per round trip, e.g. 0.0005 = 0.05%.")


class StateMachine:
    """Decides when to enter and exit for one side, based on one probability
    stream (P(up) for longs, P(down) for shorts). It does not deal with prices."""

    def __init__(self, rules):
        self.rules, self.in_pos, self.streak, self.cool = rules, False, 0, 0

    def step(self, p):
        r = self.rules
        if self.in_pos:
            if p < r.exit:
                self.in_pos, self.cool, self.streak = False, r.cooldown, 0
                return "EXIT"
            return None
        if self.cool > 0:
            self.cool -= 1
            self.streak = 0
            return None
        self.streak = self.streak + 1 if p >= r.entry else 0
        if self.streak >= r.persist:
            self.in_pos = True
            return "ENTER"
        return None

    def to_dict(self):
        return {"in_pos": self.in_pos, "streak": self.streak, "cool": self.cool}


class Runner:
    """Runs a long and a short state machine over bars and fills their orders.

    The backtest and the live poll both go through this class, so they behave
    the same way.

    A decision made on bar t uses that bar's close, so the order is filled at
    the open of bar t+1. Until then it is kept as a pending order, and pending
    orders are part of the saved state.
    """
    SIDES = ("long", "short")

    def __init__(self, rules, state=None):
        self.rules = rules
        self.m = {s: StateMachine(rules) for s in self.SIDES}
        self.open = {s: None for s in self.SIDES}
        self.pending = {s: None for s in self.SIDES}     # "ENTER", "EXIT" or None
        self.closed, self.last_ts, self.last_close = [], None, None
        if state:
            for s in self.SIDES:
                for k, v in state["machines"][s].items():
                    setattr(self.m[s], k, v)
            self.open, self.closed, self.last_ts = state["open"], state["closed"], state["last_ts"]
            self.pending = state.get("pending") or {s: None for s in self.SIDES}
            self.last_close = state.get("last_close")

    def process(self, ts, open_price, close_price, p_up, p_down):
        # Fill last bar's orders at this bar's open.
        for side in self.SIDES:
            order, self.pending[side] = self.pending[side], None
            if order == "ENTER":
                self.open[side] = {"side": side, "signal_time": self.last_ts,
                                   "entry_time": str(ts), "entry_price": float(open_price)}
            elif order == "EXIT" and self.open[side]:
                self.closed.append(close_trade(self.open[side], ts, open_price,
                                               self.rules.cost, "CLOSED"))
                self.open[side] = None
        # Then decide on this bar; the fill happens on the next one.
        for side, p in (("long", p_up), ("short", p_down)):
            event = self.m[side].step(p)
            if event:
                self.pending[side] = event
        self.last_ts, self.last_close = str(ts), float(close_price)

    def all_trades(self):
        """Closed trades plus open ones marked at the latest close.
        An entry signalled on the last bar has not been filled, so it is not included."""
        trades = list(self.closed)
        for o in self.open.values():
            if o:
                trades.append(close_trade(o, self.last_ts, self.last_close, self.rules.cost, "OPEN"))
        return trades

    def to_dict(self):
        return {"machines": {s: self.m[s].to_dict() for s in self.SIDES},
                "open": self.open, "pending": self.pending, "closed": self.closed,
                "last_ts": self.last_ts, "last_close": self.last_close}
