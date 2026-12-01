"""Live poll must ignore bars whose hour is still in progress."""
import pandas as pd
from helpers import fake_bars

from data import drop_unfinished


def test_drop_unfinished_keeps_only_complete_bars():
    bars = fake_bars(5, start="2026-11-11 09:15")      # 09:15 ... 13:15
    now = pd.Timestamp("2026-11-11 12:40", tz="Asia/Kolkata")
    kept = drop_unfinished(bars, now)
    # 11:15 bar ends at 12:15 (done); 12:15 bar ends at 13:15 (not done yet)
    assert kept.index[-1] == pd.Timestamp("2026-11-11 11:15", tz="Asia/Kolkata")
    assert len(kept) == 3


def test_drop_unfinished_boundary_and_timezones():
    bars = fake_bars(3, start="2026-11-11 09:15")
    exactly_done = pd.Timestamp("2026-11-11 10:15", tz="Asia/Kolkata")
    assert len(drop_unfinished(bars, exactly_done)) == 1
    # Same moment expressed in UTC must give the same answer
    assert len(drop_unfinished(bars, exactly_done.tz_convert("UTC"))) == 1


def test_save_sample_merges_with_existing_file(tmp_path):
    from data import load_sample, save_sample
    path = str(tmp_path / "bars.csv")
    bars = fake_bars(30, start="2026-01-05 09:15")
    save_sample(bars.iloc[:20], path=path)
    save_sample(bars.iloc[10:], path=path)
    saved = load_sample(path=path)
    assert len(saved) == 30 and saved.index.is_monotonic_increasing
