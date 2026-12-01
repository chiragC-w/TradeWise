# TradeWise backtest result

**INCONCLUSIVE · Synthetic paper replay.** The unchanged strategy lost ₹2.06 after costs. The cash and simple momentum baselines both finished flat.

## What was tested

The only saved research range matched the bundled generated index-call archive by hash. It covered 80 three-minute candles on 5 January 2026, 10:00–13:57 IST, and had no saved screen binding. The run used the desktop service’s import and backtest endpoints, the saved ₹10,000 starting capital, ₹700 per-trade ceiling and ₹1,500 remaining daily loss allowance. Contract terms, quotes, depth and tariffs in this archive are synthetic.

The hypothesis was that aligned three- and six-bar momentum and a fitted two-bar projection could cover the cost of buying the call. The rule used a 24-bar warm-up, refitted every eight bars on matured labels, and required a feasible subsequent quote before entry. One fixed rule was rerun across seven walk-forward folds. There was no parameter search. A candidate would need positive after-cost performance under doubled costs and independent evidence.

## Cost sensitivity

| Cost assumption | Strategy fills (round trips) | Strategy net | One-bar momentum net | Cash net |
|---|---:|---:|---:|---:|
| 1× | 1 | −₹2.06 | ₹0.00 | ₹0.00 |
| 2× | 0 | ₹0.00 | ₹0.00 | ₹0.00 |
| 3× | 0 | ₹0.00 | ₹0.00 | ₹0.00 |

The research rule generated 11 hypothetical call signals at base costs. One met the entry conditions. The signal arrived at 12:09, the simulated entry filled at 12:12 at ₹4.36 per unit, and the exit filled at 12:15 at ₹4.40. Ten units gained ₹0.40 after spread and assumed slippage. The synthetic tariff charged ₹2.46, giving −₹2.06 net. The completed-trade drawdown was ₹2.06, or 0.0206% of starting capital. There were no open or pending trades at the end of any run. The momentum baseline completed zero trades at every cost level.

For the single resolved trade, wins were 0/1, mean loss, sample expectancy, median and worst outcome were each −₹2.06, and the longest losing streak was one. Average win is undefined. One trade in one session cannot establish a win probability, a credible uncertainty interval, DSR or PBO.

## Forecast and execution checks

- On 53 scored six-minute forecasts, the strategy's root-mean-square error was 0.2622 index points versus 0.4763 for carrying forward the current price. Mean absolute error was 0.2135 points. The unchanged-price forecast benchmark is distinct from the momentum trading baseline.
- Removing all future bars at 11:27, 12:27 and 13:27 produced identical earlier decisions at every cutoff. Changing subsequent prices and marking those later bars unavailable for trading also left every earlier decision unchanged. The suite exercised two-sided label-overlap purging and the additional embargo.
- The one round trip used successive bars, traded on the executable side of each synthetic quote and fit within the quoted depth and option volume. Historical option ticks, real queue position, exchange depth, and actual broker executions were unavailable for independent reconciliation.
- The rerun reproduced the prior receipt’s trades, net result, cost-stress results and forecast RMSE. The frozen rule has no independently reserved real-market holdout. There is no demonstrated NSE/BSE trading edge.

## Verification record

| Check | Result |
|---|---|
| Python tests | 83 passed, one FastAPI test-client deprecation warning |
| Ruff and TypeScript/Vite production build | Passed |
| Electron smoke test | Passed, including STOP/resume, blocked IPC, paid-feature lock, native chart binding and replay |
| Authenticated local backtest | Encrypted receipt 2, reproducing receipt 1 |

Rule `trend-projection/1`. Archive SHA-256 `3388b0cc5950973e7ee7f36a0649734a7212db23eb9955bff4076fa02c3df316`. Engine SHA-256 `429f4692caaa9804dbde3a547ec3c5d7281479a1ddd28e5a3d3601d02ff7f112`.
