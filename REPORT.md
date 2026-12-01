# TradeWatch: testing whether an AI's market predictions can be trusted

## 1. Objective

The aim is to find out whether an AI model's directional confidence deserves trust before any money is put at risk. That comes down to two separate questions:

1. Calibration: when the model says 80%, does the outcome happen about 80% of the time?
2. Tradability: would a disciplined entry and exit rule built on that signal have made money after costs?

TradeWatch measures both. It is not a trading bot, and every trade in this report is a paper trade.

## 2. Method

| | |
|---|---|
| Data | NIFTY 50 hourly bars from Yahoo Finance (`^NSEI`) |
| Predictors | Baseline: a one-line trend formula. OpenJev (`openjev-latest` via api.codiv.ai): an open-source server that copies the Jev API. |
| What the model sees | Past-only numbers: the 1, 5 and 20 hour returns, 20-hour volatility, and the price relative to its 20-hour average. No date and no index name. |
| Question | Over the next 3 hourly bars, will the index rise by more than 0.1%, fall by more than 0.1%, or stay in between? |
| Grading | Accuracy compared with the real outcome frequencies, the Brier score for each outcome, and Brier skill against a lazy forecaster that always predicts the average (skill above 0 beats it) |
| Rules | Strict: enter at 85% or more for 3 bars, exit below 60%, cooldown 3. Medium: 70% / 50% / 3 bars. Loose: 55% / 45% / 2 bars. Longs follow P(up), shorts follow P(down). |
| Execution | Decide on bar *t*'s close and fill at bar *t+1*'s open. Cost 0.05% per round trip. ₹100,000 starting capital, compounded. |
| Benchmark | Buy-and-hold over the same bars, with the same cost |

The backtest and the live check share one code path, and a test confirms that a run split into chunks gives exactly the same trades as one continuous run. The 45 offline tests also cover the return maths, the state machine, the absence of lookahead, next-bar fills, and saving and restoring state.

## 3. Results

### OpenJev, 17 Sep – 7 Oct 2026 (89 graded hours, 92 API calls)

| | Value |
|---|---|
| Accuracy | 39.3% |
| Always guessing "down" (the most common outcome) | 41.6% |
| What actually happened | up 35%, down 42%, flat 24% |
| What OpenJev rated most likely | up 11%, down 49%, flat 39% |
| Brier skill (up / down / flat) | −0.17 / −0.33 / −0.42, all worse than the lazy forecast |

The clearest pattern was overconfidence. In the 15 hours where OpenJev gave about 86% for "down", the price fell only 40% of the time. In the 10 hours where it gave about 75% for "flat", the price stayed flat 20% of the time.

| Rules | Trades | Won | Return | Buy-and-hold |
|---|---|---|---|---|
| Strict | 2 | 0 | −0.26% | −3.02% |
| Medium | 3 | 1 | +0.15% | −3.02% |
| Loose | 6 | 3 | −0.28% | −3.02% |

On the same window, the baseline formula scored 40.4% accuracy with skill of −0.10 / −0.08 / −0.04. It made no trades at Strict or Medium and 3 trades at Loose (−0.32%).

### Baseline, 13 Aug – 9 Nov 2026 (411 graded hours)

| | Value |
|---|---|
| Accuracy | 42.3% |
| Always guessing "up" | 41.1% |
| What actually happened | up 41%, down 39%, flat 20% |
| What the baseline rated most likely | up 45%, down 55%, flat 0% (by design it never favours flat) |
| Brier skill (up / down / flat) | −0.06 / −0.09 / −0.06, all worse than the lazy forecast |

| Rules | Trades | Won | Return | Buy-and-hold |
|---|---|---|---|---|
| Strict | 0 | – | 0.00% | +2.79% |
| Medium | 1 | 1 | +7.27% | +2.79% |
| Loose | 14 | 5 | +7.96% | +2.79% |

The positive Medium and Loose results both come from riding one rally, when NIFTY climbed from about 23,000 to 25,000 between 30 Oct and 9 Nov. Both trades were still open at the end of the window and were valued at the last close. Medium's only trade was a long opened on 2 Nov, worth +7.27%. Loose's long from 30 Oct was worth ₹8,921, and its other 13 trades together lost about 1%. That is luck rather than skill.

### Earlier OpenJev run before the fixes (not comparable)

An earlier version of the code sent "NIFTY 50 … As of 〈date〉" to the model, used a wrong formula for short returns, and filled trades at the signal bar's own close. On 72 cached hours from the same period, OpenJev scored 38.9% accuracy against 47.2% for always guessing "down", with Brier skill around −0.45 on every outcome. It said "about 95% down" 15 times and was right 47% of the time. That version's comparison table showed one Strict trade at +1.03%, but the number came from the bugs above and has been replaced by the results in this report.

## 4. Findings

Neither predictor beat the lazy forecast on any outcome, and both were at or below the accuracy of always guessing the most common outcome. Comparing them with a 33% "random" guess would have made both look better than they are.

OpenJev is confidently wrong. It often gives probabilities of 85–95%, and those come true about as often as a coin flip. This is exactly what a calibration check is meant to catch, and accuracy alone would not have shown it.

Removing the date and index name did not change the picture. Accuracy was about the same before and after, and calibration stayed well below the lazy forecast, so the earlier result was not caused by the date leak. The two samples differ slightly in size (72 and 89 hours).

The rules behaved as intended. At Strict settings the baseline never traded, and OpenJev's two Strict trades were small losses in a falling market. Loosening the rules mostly adds noise: the extra trades are useful for checking that the mechanics work, but a single well-timed trade can swing the whole result.

Verdict: TradeWatch correctly declines to trust either model's confidence. This matches what the original concept note found with TypeSafe's Jev.

## 5. Limitations

- The samples are small: 89 hours for OpenJev and 411 for the baseline, with only a handful of trades. These are observations, not statistical proof.
- Costs are one flat amount per trade. Real spread and slippage vary, especially at the open.
- NIFTY trades from 9:15 to 15:30, so the last hourly bar is only 15 minutes long, and near the close a 3-bar horizon spans the overnight gap.
- The index can't be traded directly. The profit and loss assume an instrument that tracks NIFTY 50 exactly and can be shorted freely.
- Long and short trades are compounded in one account.
- Yahoo only provides about 730 days of hourly data.
- OpenJev is not TypeSafe's Jev, so these results are not a verdict on the original model.

## 6. Next steps

- Grade OpenJev over several months, within the API budget, and add confidence intervals to the Brier skill (for example by bootstrapping).
- Try recalibrating the model: learn a mapping from stated to real probabilities on one period and test it on the next (a walk-forward test).
- Give the model a richer description of the market (volume, gaps, time of day) and compare several models on identical prompts.
- Model costs in more detail (spread at the open, size-dependent costs) and size long and short positions separately.

## 7. Links

- Live dashboard: https://tradewatch-mock.streamlit.app/
- Code: https://github.com/AB-7373/tradewatch
- Original concept note: [docs/concept-overview.pdf](docs/concept-overview.pdf)

To reproduce every number above:

```bash
python compare.py 2026-08-11 2026-11-11 baseline
python compare.py 2026-09-14 2026-10-08 baseline jev    # uses the saved answers, no API calls
python cli.py analyze --start 2026-08-11 --end 2026-11-11
python cli.py analyze --start 2026-09-14 --end 2026-10-08 --predictor jev
```
