"""No-lookahead features, an anonymous prompt, and a prompt-aware cache."""
import pandas as pd
import pytest
from helpers import fake_bars

from features import add_features, describe
from predictor import OpenJevPredictor


def test_features_do_not_change_when_future_bars_are_added():
    bars = fake_bars(120)
    past_only = add_features(bars.iloc[:80])
    with_future = add_features(bars)
    pd.testing.assert_frame_equal(past_only, with_future.loc[past_only.index])


def test_describe_leaks_no_date_or_name():
    feats = add_features(fake_bars(60))
    ts, row = next(feats.iterrows())
    text = describe(row)
    assert "NIFTY" not in text.upper()
    assert str(ts.year) not in text
    assert ts.strftime("%Y-%m-%d") not in text
    assert "return" in text and "volatility" in text


def test_jev_cache_key_depends_on_prompt_text(tmp_path, monkeypatch):
    calls = []

    def fake_ask(self, state):
        calls.append(state)
        return {"answers": {"direction": {"probabilities": {"up": 0.5, "down": 0.3, "flat": 0.2}}}}

    monkeypatch.setattr(OpenJevPredictor, "_ask", fake_ask)
    feats = add_features(fake_bars(60))
    (ts, row_a), (_, row_b) = list(feats.iterrows())[:2]

    jev = OpenJevPredictor(path=str(tmp_path / "answers.json"))
    jev.predict(ts, row_a)
    jev.predict(ts, row_a)          # same timestamp + same text -> cached, no new call
    assert len(calls) == 1
    jev.predict(ts, row_b)          # same timestamp, different text -> must ask again
    assert len(calls) == 2


def _fake_answers(monkeypatch, fail_after=None):
    calls = []

    def fake_ask(self, state):
        if fail_after is not None and len(calls) >= fail_after:
            raise RuntimeError("API down")
        calls.append(state)
        return {"answers": {"direction": {"probabilities": [0.2, 0.5, 0.3]}}}

    monkeypatch.setattr(OpenJevPredictor, "_ask", fake_ask)
    return calls


def test_saved_answers_are_reused_after_restart(tmp_path, monkeypatch):
    calls = _fake_answers(monkeypatch)
    path = str(tmp_path / "answers.json")
    feats = add_features(fake_bars(60))
    first = OpenJevPredictor(path)
    for ts, row in feats.iterrows():
        first.predict(ts, row)
    first.flush()
    again = OpenJevPredictor(path)
    assert again.missing(feats) == 0
    assert again.predict(*next(feats.iterrows())) == {"p_up": 0.2, "p_down": 0.5, "p_flat": 0.3}
    assert len(calls) == len(feats)
    lo, hi = again.saved_range()
    assert (lo, hi) == (feats.index[0], feats.index[-1])


def test_answers_are_kept_when_the_api_fails_midway(tmp_path, monkeypatch):
    import pipeline
    _fake_answers(monkeypatch, fail_after=7)
    path = str(tmp_path / "answers.json")
    feats = add_features(fake_bars(60))
    with pytest.raises(RuntimeError):
        pipeline.predict_frame(feats, OpenJevPredictor(path))
    assert len(OpenJevPredictor(path).cache) == 7
