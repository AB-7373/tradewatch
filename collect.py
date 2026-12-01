"""Ask OpenJev about every finished hour in a date range and save the answers.

Answers go into sample_data/jev_answers.json and the prices into
sample_data/nifty_1h.csv, so the dashboard and the report can replay them
later without an API key. Hours that already have an answer are skipped, so
the run can be stopped (Ctrl+C) and started again at any time.

    python collect.py --limit 20     # small test: at most 20 new API calls
    python collect.py                # everything Yahoo has (about the last 2 years)
    python collect.py --start 2026-06-01 --end 2026-12-01
"""
import argparse
import sys
import time

import pandas as pd

import config
from data import MARKET_TZ, drop_unfinished, get_bars, save_sample
from features import add_features
from predictor import OpenJevPredictor


def main(argv=None):
    today = pd.Timestamp.now(tz=MARKET_TZ).normalize()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=str((today - pd.Timedelta(days=728)).date()),
                    help="YYYY-MM-DD (default: as far back as Yahoo allows)")
    ap.add_argument("--end", default=str((today + pd.Timedelta(days=1)).date()),
                    help="YYYY-MM-DD, exclusive (default: today)")
    ap.add_argument("--limit", type=int, default=None, help="stop after this many new API calls")
    a = ap.parse_args(argv)

    if not config.API_KEY:
        sys.exit("No OpenJev API key found. Put TYPESAFE_API_KEY in .streamlit/secrets.toml "
                 "or set it as an environment variable.")

    print(f"Downloading NIFTY hourly prices {a.start} -> {a.end} ...")
    bars = drop_unfinished(get_bars(a.start, a.end))
    save_sample(bars)
    feats = add_features(bars)

    jev = OpenJevPredictor()
    todo = [(ts, row) for ts, row in feats.iterrows() if jev.key(ts, row) not in jev.cache]
    if a.limit is not None:
        todo = todo[:a.limit]
    print(f"{len(feats)} hours in range, {len(feats) - jev.missing(feats)} already answered, "
          f"{len(todo)} to ask now.")

    started = time.time()
    try:
        for i, (ts, row) in enumerate(todo, 1):
            jev.predict(ts, row)
            if i % 20 == 0 or i == len(todo):
                per_call = (time.time() - started) / i
                left = per_call * (len(todo) - i) / 60
                print(f"  {i}/{len(todo)} done  (last: {ts:%d %b %Y %H:%M}, "
                      f"about {left:.0f} min left)", flush=True)
    except KeyboardInterrupt:
        print("\nStopped. Answers so far are saved; run the same command again to continue.")
    finally:
        jev.flush()
    print(f"Saved {len(jev.cache)} answers in {config.ANSWERS_FILE}. New API calls this run: "
          f"{jev.new_calls}.")


if __name__ == "__main__":
    main()
