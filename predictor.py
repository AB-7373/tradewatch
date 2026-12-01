import hashlib
import json
import os
import time

import pandas as pd
import requests

import config
from features import describe


class OpenJevPredictor:
    """Asks OpenJev for P(up), P(down) and P(flat) for each bar.

    Every answer is saved in sample_data/jev_answers.json, so a bar is only ever
    paid for once and the dashboard can replay results without an API key.
    """

    def __init__(self, path=None):
        self.path = path or config.ANSWERS_FILE
        self.cache = {}
        self.new_calls = 0
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.cache = json.load(f)

    @staticmethod
    def key(ts, row):
        # Include a hash of the prompt text so a changed prompt never reuses old answers.
        digest = hashlib.md5(describe(row).encode()).hexdigest()[:12]
        return f"{config.MODEL}|{ts}|{config.HORIZON}|{config.FLAT_BAND}|{digest}"

    def missing(self, feats):
        """How many bars have no saved answer yet and would need an API call."""
        return sum(self.key(ts, row) not in self.cache for ts, row in feats.iterrows())

    def saved_range(self):
        """First and last bar time with a saved answer for the current model, or None."""
        times = [pd.Timestamp(k.split("|")[1]) for k in self.cache
                 if k.startswith(f"{config.MODEL}|")]
        return (min(times), max(times)) if times else None

    def _ask(self, state):
        if not config.API_KEY:
            raise RuntimeError("Some of these hours have no saved OpenJev answer, and no API key "
                               "is set (TYPESAFE_API_KEY in .streamlit/secrets.toml).")
        h, b = config.HORIZON, config.FLAT_BAND * 100
        body = {
            "model": config.MODEL,
            "state": state,
            "questions": {"direction": {
                "type": "choice",
                "instructions": f"Over the next {h} hourly bars, will the index close up, down, or flat?",
                "criteria": {
                    "up": f"rises by more than {b:.1f}%",
                    "down": f"falls by more than {b:.1f}%",
                    "flat": f"moves less than {b:.1f}% either way",
                }}},
        }
        headers = {"Authorization": f"Bearer {config.API_KEY}"}
        for attempt in range(6):
            try:
                r = requests.post(f"{config.BASE_URL}/v1/systemone", json=body,
                                  headers=headers, timeout=60)
            except requests.RequestException:
                time.sleep(5 * (attempt + 1))         # network hiccup, try again
                continue
            if r.status_code in (429, 500, 502, 503, 529):   # busy or rate-limited
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("OpenJev kept failing or returning busy errors. Try again later; "
                           "answers received so far are saved.")

    @staticmethod
    def _parse(resp):
        probs = resp["answers"]["direction"]["probabilities"]
        if isinstance(probs, list):                # in the order up, down, flat
            probs = dict(zip(config.CLASSES, probs, strict=True))
        return {f"p_{c}": float(probs.get(c, 0.0)) for c in config.CLASSES}

    def predict(self, ts, row):
        key = self.key(ts, row)
        if key not in self.cache:
            self.cache[key] = self._parse(self._ask(describe(row)))
            self.new_calls += 1
            if self.new_calls % 20 == 0:
                self.flush()
        return self.cache[key]

    def flush(self):
        if self.new_calls:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.cache, f, indent=0, sort_keys=True)
            os.replace(tmp, self.path)             # never leave a half-written file
