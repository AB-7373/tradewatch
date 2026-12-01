# TradeWatch

TradeWatch tests whether OpenJev's market predictions can be trusted before anyone puts money behind them. It replays hourly NIFTY 50 prices one bar at a time, asks OpenJev how likely the next three hours are to go up, down or stay flat, grades those probabilities against what actually happened, and paper-trades them with a fixed set of entry and exit rules. It never places a real order.

OpenJev is an open-source server that copies the API of Jev, TypeSafe's market model, and is hosted at api.codiv.ai.

Live demo: https://tradewatch-mock.streamlit.app/ · Write-up: [REPORT.md](REPORT.md) · Original concept: [docs/concept-overview.pdf](docs/concept-overview.pdf)

![TradeWatch dashboard](docs/dashboard.png)

## Results so far

On 89 graded hours (17 Sep – 7 Oct 2026), OpenJev got 39.3% of the outcomes right, while simply guessing "down" every time would have got 41.6%. Its probabilities were worse than a lazy forecast that always predicts the average, on all three outcomes. It was often 85–95% sure and right about as often as a coin flip. At strict settings it made two small losing paper trades. The full numbers are in [REPORT.md](REPORT.md).

## How it works

1. `data.py` downloads hourly NIFTY 50 bars from Yahoo Finance. If Yahoo is unreachable, the app uses a one-year sample saved in `sample_data/`.
2. `features.py` turns each bar into a few numbers computed only from the past: the 1, 5 and 20 hour returns, recent volatility, and the price relative to its 20-hour average. The text sent to the model leaves out the date and the index name, so a language model can't recall what happened next from the news.
3. `predictor.py` asks OpenJev through api.codiv.ai and saves every answer in `sample_data/jev_answers.json`. Each hour is only paid for once, and the dashboard can replay the saved answers without an API key. `collect.py` fills that file for a whole date range.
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

Everything works on the saved answers without a key. To ask OpenJev about new hours, put your key in `.streamlit/secrets.toml` (git-ignored); the dashboard and the command-line tools both read it from there:

```toml
TYPESAFE_API_KEY = "sk-codiv-..."
TYPESAFE_BASE_URL = "https://api.codiv.ai"
```

## Usage

```bash
# Ask OpenJev about every hour Yahoo has (about 2 years). Resumable: stop with Ctrl+C,
# run again to continue. Try --limit 20 first to check the cost per call.
python collect.py --limit 20
python collect.py

# Backtest on saved answers (the end date is exclusive)
python cli.py analyze --start 2026-09-17 --end 2026-10-08

# Looser rules, a different cost, or JSON output
python cli.py analyze --start 2026-09-17 --end 2026-10-08 --entry 0.55 --persist 2 --exit 0.45
python cli.py analyze --start 2026-09-17 --end 2026-10-08 --cost 0.001 --json

# Strict, Medium and Loose rules side by side, against buy-and-hold
python compare.py 2026-09-17 2026-10-08

# Live check: asks OpenJev about new, finished hourly bars; state kept in state.json
python cli.py poll

# Dashboard
streamlit run app.py

# Tests (no network needed)
pytest
```

## Deployment

The dashboard runs on Streamlit Community Cloud from `app.py` on the `main` branch. Without an API key it replays the saved OpenJev answers only, so visitors can't spend your tokens. To allow new OpenJev calls there, add these under Settings → Secrets:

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
predictor.py    OpenJev client with saved answers
collect.py      asks OpenJev about every hour in a date range
calibration.py  labels, accuracy, Brier score and skill
signals.py      Rules, StateMachine and Runner (next-bar-open fills)
trades.py       trade returns and compounding
pipeline.py     backtest, live check, summary and equity curve
cli.py          command line (analyze, poll, --json)
compare.py      Strict / Medium / Loose against buy-and-hold
app.py          Streamlit dashboard (charts in charts.py, styling in style.css)
tests/          offline test suite
sample_data/    saved NIFTY hourly prices and OpenJev answers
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
