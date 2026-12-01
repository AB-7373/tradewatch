# TradeWatch

TradeWatch checks whether an AI model's market predictions can be trusted before anyone puts money behind them. It replays hourly NIFTY 50 prices one bar at a time, asks a model how likely the next three hours are to go up, down or stay flat, grades those probabilities against what actually happened, and paper-trades them with a fixed set of entry and exit rules. It never places a real order.

Live demo: https://tradewatch-mock.streamlit.app/ · Write-up: [REPORT.md](REPORT.md) · Original concept: [docs/concept-overview.pdf](docs/concept-overview.pdf)

![TradeWatch dashboard](docs/dashboard.png)

## Results so far

Neither predictor has shown that its confidence means anything yet.

OpenJev was tested on 89 graded hours (17 Sep – 7 Oct 2026). It got 39.3% of the outcomes right, while simply guessing "down" every time would have got 41.6%. Its probabilities were also worse than a lazy forecast that always predicts the average.

The baseline formula was tested on 411 graded hours (Aug – Nov 2026). It got 42.3% right against 41.1% for always guessing "up", and it was also worse than the lazy forecast on all three outcomes.

With the strict settings, the rules never traded the baseline at all, which is the behaviour you want from a model with no proven skill. The full numbers are in [REPORT.md](REPORT.md).

## How it works

1. `data.py` downloads hourly NIFTY 50 bars from Yahoo Finance. If Yahoo is unreachable, the app uses a one-year sample saved in `sample_data/`.
2. `features.py` turns each bar into a few numbers computed only from the past: the 1, 5 and 20 hour returns, recent volatility, and the price relative to its 20-hour average. The text sent to the model leaves out the date and the index name, so a language model can't recall what happened next from the news.
3. `predictor.py` has two predictors. `baseline` is a one-line trend formula that needs no key. `jev` calls OpenJev through api.codiv.ai and caches every answer on disk.
4. `calibration.py` grades the probabilities. An outcome counts as up or down if the price moves more than 0.1% over the next 3 bars, and flat otherwise. The report shows accuracy next to the "always guess the most common outcome" accuracy, the Brier score for each outcome (a score for probability forecasts where lower is better), and reliability tables that show whether "70% sure" comes true about 70% of the time.
5. `signals.py` holds the trading rules. Longs follow P(up) and shorts follow P(down). A position opens only after the probability stays above the entry line for several bars in a row, closes only when it falls below a lower exit line, and is followed by a short cooldown.
6. A decision made on bar *t* uses that bar's close, so the order fills at the open of bar *t+1*. A signal on the very last bar stays pending.
7. `trades.py` works out each trade's return after costs and compounds the account in rupees.

The backtest and the live check both feed bars through the same `Runner` class. A test confirms that a run split into chunks, with the state saved and restored in between, produces exactly the same trades as one continuous run.

## Setup

```bash
git clone https://github.com/AB-7373/tradewatch.git
cd tradewatch
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

OpenJev is optional and uses free-tier API tokens. To enable it:

```bash
export TYPESAFE_BASE_URL="https://api.codiv.ai"
export TYPESAFE_API_KEY="sk-codiv-..."      # never commit this
```

## Usage

```bash
# Backtest with the baseline predictor (the end date is exclusive)
python cli.py analyze --start 2026-08-11 --end 2026-11-11

# Looser rules, a different cost, or JSON output
python cli.py analyze --start 2026-08-11 --end 2026-11-11 --entry 0.55 --persist 2 --exit 0.45
python cli.py analyze --start 2026-08-11 --end 2026-11-11 --cost 0.001 --json

# OpenJev on the window with saved answers (no API calls)
python cli.py analyze --start 2026-09-14 --end 2026-10-08 --predictor jev

# Strict, Medium and Loose rules side by side, against buy-and-hold
python compare.py 2026-08-11 2026-11-11 baseline
python compare.py 2026-09-14 2026-10-08 baseline jev

# Live check: processes only new, finished hourly bars and keeps its state in state.json
python cli.py poll

# Dashboard
streamlit run app.py

# Tests (no network needed)
pytest
```

## Deployment

The dashboard runs on Streamlit Community Cloud from `app.py` on the `main` branch. Without an API key it uses the baseline formula, and OpenJev results come from the saved window, so visitors can't spend API tokens. To allow new OpenJev calls, add these under Settings → Secrets:

```toml
TYPESAFE_API_KEY = "sk-codiv-..."
TYPESAFE_BASE_URL = "https://api.codiv.ai"
JEV_PASSCODE = "something-only-you-know"   # new calls then require this passcode
```

## Project layout

```
config.py       ticker, horizon (3 bars), flat band (0.1%), API settings
data.py         Yahoo download, sample fallback, dropping unfinished bars
features.py     past-only features and the text sent to the model
predictor.py    baseline formula and the cached OpenJev client
calibration.py  labels, accuracy, Brier score and skill
signals.py      Rules, StateMachine and Runner (next-bar-open fills)
trades.py       trade returns and compounding
pipeline.py     backtest, live check, summary and equity curve
cli.py          command line (analyze, poll, --json)
compare.py      Strict / Medium / Loose against buy-and-hold
app.py          Streamlit dashboard (charts in charts.py, styling in style.css)
tests/          offline test suite
sample_data/    one year of NIFTY hourly bars and the saved OpenJev answers
```

## Limitations

- Orders fill at the next bar's open with one flat cost per round trip (0.05% by default). Real orders also pay a spread and slippage that vary.
- NIFTY trades from 9:15 to 15:30, so the last hourly bar is only 15 minutes long. Near the close, a 3-bar horizon spans the overnight gap, and a signal on the last bar fills at the next morning's open.
- The index can't be traded directly. The profit and loss assume an instrument that tracks NIFTY 50 exactly and can be shorted freely.
- Long and short trades share one account and compound in a single chain, ordered by exit time.
- A few hundred hours and a handful of trades are a demonstration, not statistical proof. One lucky trade can dominate the result, as the report shows.
- Yahoo only provides about 730 days of hourly data.
- OpenJev is an independent open-source server that copies the Jev API. These results say nothing about TypeSafe's own Jev model.
- An earlier version sent the date and index name to the model and had a wrong short-return formula. Its OpenJev numbers are kept in the report for transparency but aren't comparable.
- The JSON interface is `pipeline.summarize()` and `cli.py --json`. There is no web API server.
- The live check only runs when you ask it to. On the dashboard, its state lasts for the browser session.
