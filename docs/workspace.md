# Account workspace and chart research

Start TradeWise on Windows with `.\start.cmd`. It opens **Account**. The workspace runs locally. The original **Chart replay** accepts local archives and includes a labelled synthetic example. A through D require no Dhan market-data subscription. E appears under **Dhan research**. TradeWise contains no checkout or order operation.

## Using the workspace

1. **Account.** To connect an existing account, enter `DHAN_CLIENT_ID` and `DHAN_ACCESS_TOKEN` in the ignored backend-only `.env`. Use **Refresh account** to read funds, holdings and positions. The saved snapshot shows its retrieval time in IST. Read an expired token error as a prompt to replace the token in Dhan. Refresh again after reconnecting or waiting out a rate limit. Opening the app never initiates a broker read. [Dhan authentication](https://dhanhq.co/docs/v2/authentication/)
2. **Instrument search.** Refresh the public Dhan master, search by symbol, name or security ID, and check the venue. An options listing only establishes that an unexpired option was present in the received master. Dhan's file is a current universe and has no guarantee of historical membership. Use **Check exchange reports** to read the published NSE ban list and upcoming corporate actions. If a public read fails, import the corresponding official export. A ban report for a different session leaves today's status unverified. For corporate actions, provide the selected venue's current export with symbol or scrip code, ex-date and purpose covering the next 30 days. Missing or partial coverage leaves eligibility unverified. BSE ban clearance is unverified. [Instrument master](https://images.dhan.co/api-data/api-scrip-master-detailed.csv) · [NSE reports](https://www.nseindia.com/all-reports) · [BSE corporate actions](https://www.bseindia.com/corporates/corporate_act.aspx)
3. **Trade history.** Fetch a range of up to 91 calendar dates or import the local CSV headings supplied in the UI. Today uses the current trade book. Other ranges use paginated statements. The app commits a complete import together. A conflicting duplicate aborts it. Reimport a statement under the intended account if you originally used the isolated offline ledger. Use a flat opening inventory for each product and contract. FIFO matches may split a fill. Counts and behaviour observations refer to matched quantities or entry executions, so several fills can belong to one broker order. A vertical's legs remain separate in this ledger. Net figures use the supplied charges. Missing costs stay unknown. Broker contract-note reconciliation and plan provenance require your own records. [Dhan trade statements](https://docs.dhanhq.co/markdown/api/v2/statements/get-trade-history.md)
5. **Paid research.** Check access in the Dhan research tab. The backend checks Dhan's profile identity, active data status, token expiry and plan expiry again for each paid request. A missing credential, failed request, unrecognised profile or expired plan blocks the feature. Find historical matches for a selected symbol and exchange using completed daily underlying candles, or inspect the nearest listed option expiry and five strikes closest to spot. Today’s unfinished daily bar is excluded. These returns describe the underlying. An independently verified option edge requires recorded option quotes, depth, costs and an untouched holdout.
6. **Research a selected graph.** Select the screen chart in Chart replay, match its archive, set the visible range, then move the replay clock. **Research this replay clock with Dhan access** passes that precise selection to the paid research tab. **Match earlier paper setups** only uses data through that clock. Eligible cases use the same contract, strategy signal and regime with a completed earlier simulated exit. The regime uses recent ten-bar movement and volatility relative to the previous ten bars. Results show net outcomes in INR and as a percent of starting paper capital. Expectancy uncertainty uses session blocks, a fixed seed and at least 20 observed sessions. There is no currency P&L estimate from an underlying-only candle match. The empirical win rate describes the cohort. Neither study establishes an individual win probability.
7. **STOP.** STOP persists in the local vault and pauses account reads, paid research, previews and replay. An interrupted result is discarded. Resume explicitly. Each successful history import, account snapshot and STOP change has a local timestamped audit event. Private account snapshots, fills and research receipts use Windows current-user DPAPI. The app upgrades legacy plaintext research receipts on startup. A damaged or inaccessible key blocks reads. Exports and pre-existing external backups remain under the user's control.

## Monitoring your open trades

The [desktop debug review](desktop-debug-review.md) covers alert escalation, freshness checks, native test results and remaining improvements.

Open **Trade monitor** and choose **Start live monitor**. The free mode polls Dhan positions and accepts a recent last-traded premium from your screen. Choose subscribed quotes for automatic readings. Each quote batch requires an active Dhan data entitlement. **Try synthetic walkthrough** runs the same rules against five labelled observations without connecting to a broker.

For each observed long or short NSE/BSE option, enter the stop premium, target premium and latest exit time in IST. The plan locks when saved. Price alerts use the last trade in the option contract. The displayed gross P&L uses signed open units and the reported cost basis. Executable prices, slippage, costs and the combined exposure of a spread can change the outcome.

The desktop checks again ten seconds after each completed poll, including on other workspace tabs. A sampled stop, target, exit deadline or expiry review appears alongside the reason. A new latched alert can flash the taskbar when the window is unfocused. The monitor never uses order endpoints. It treats only a subsequent broker snapshot as evidence that a position reduced or closed.

Partial exits keep the plan for the remaining units. An addition, reversal, session change, cost-basis change or conflicting execution counters retires it. Plans and the last 200 lifecycle events are encrypted per account. Starting the monitor after a restart reconciles saved plans with the broker. A snapshot failure pauses polling. Missing, stale or conflicting prices suspend price advice. Time checks continue on successful position polls. Pause, STOP, closing the app, a sleeping computer and connectivity gaps interrupt monitoring. A threshold crossed and reversed between sampled observations can go undetected.

Data fields follow the [Dhan positions schema](https://docs.dhanhq.co/markdown/api/v2/portfolio/get-positions.md) and [Dhan quote schema](https://docs.dhanhq.co/markdown/api/v2/market-quote/get-quote.md).

The monitor release passed 92 Python tests, Ruff, the TypeScript production build and the Electron smoke test. The five-step walkthrough observed a reduction from ten to six units, a stop crossing at ₹94 against a ₹95 stop and a later closed position. Tests also covered short positions, stale and conflicting prices, account isolation, encrypted plan recovery, paid-access denial and STOP. Live private Dhan position and quote responses remain unverified.

## Architecture, cost and skills

Electron's trusted main window can invoke a fixed IPC route list. The FastAPI service requires a per-launch loopback session token. The renderer receives projected account fields. The HTTPS adapter constructs reads from fixed operation names and hosts, never follows redirects and sends no account headers on public master downloads. Payloads, tokens and account numbers stay out of the audit log. User credentials can be replaced in the local environment file between requests.

| Milestone | Delivered entry point | Skills applied |
|---|---|---|
| A · Free | Local STOP, bounded HTTPS and IPC, Windows encrypted storage | indian-options-advisor, ml4t-agent-tool-contracts, ml4t-kill-switch |
| B · Free | Account refresh, current-master stock selector, symbol check and restrictions report import | ml4t-fetch-data, ml4t-define-universe |
| C · Free | History CSV, broker history, FIFO reconciliation and eight breakdowns | ml4t-transaction-costs, ml4t-risk-metrics, ml4t-point-in-time |
| D · Free | Account reconciliation, Greeks, correlation, concentration and basket comparison | ml4t-exposure-analysis, ml4t-position-sizing, options-strategy |
| E · Optional Dhan data | Paid quote, chain, historical candles and selected-archive matching | skill-ml-purged-cv, ml4t-point-in-time, backtest-result-authenticity-audit |
| Project instructions | PDF-derived research rules, skill metadata validation and inventory | pdf, skill-creator |

See the [full skill and MCP inventory](skill-inventory.md) and [design, pricing and source notes](dhan-project-plan.md). Dhan lists free account APIs separately from paid market data. Your existing data entitlement controls E. The app cannot initiate billing. [Dhan subscription plans](https://blog.dhan.co/support/platforms/dhanhq-api/what-are-the-available-api-subscription-plans-and-how-can-i-subscribe-to-them/)

## Verification and readiness

| Command run on 28 November 2026 | Observed result |
|---|---|
| `.venv\Scripts\python -m pytest -q` | 83 passed in 8.40 seconds. One FastAPI test-client deprecation warning. |
| `.venv\Scripts\ruff check src tests` | All checks passed. |
| `npm.cmd run build` | TypeScript passed and Vite built 32 modules. |
| `npm.cmd run test:desktop` | STOP/resume, IPC rejection, CSV P&L, paid lock, replay, encrypted receipt, native crop, mismatch rejection and chart binding passed. |
| Project skill validator | Skill is valid. |

- A recorded synthetic transport exercises account, history, margin, quote, chain and candle reads. Forbidden operations are rejected before transport. Tests also cover private field filtering, identity mismatch, mixed Dhan expiry formats, encrypted canaries, migration, repeat imports, persisted STOP and a damaged vault.
- A real public master read on 28 November 2026 returned 24,081 NSE/BSE stock and index entries, including 435 with an unexpired option listing. The NSE NIFTY index matched security ID 13. This check used no private account.
- Synthetic FIFO fixtures test partial exits, reversals, charges, missing costs, plan-based flags and atomic duplicate conflicts. A separate native UI fixture buys 10 units at ₹20 and sells at ₹30 with ₹4 total charges. The UI displays ₹96 net.
- Selected-chart tests include two-sided interval purging, as-of replay and changes to future prices. Imported data quality determines the value of any historical outcome. The verdict is **INCONCLUSIVE**. No independent holdout, calibrated prediction or demonstrated positive after-cost edge is available.
- Live Dhan private balances, trade-history coverage, actual Dhan charges and a paid account's payloads are unverified. The app supports supplied exchange report checks. Scheduled exchange report refreshes, BSE ban coverage, automatic option-leg enrichment, historical executable depth retrieval and live paper management remain open. A Dhan candle series cannot reconstruct a historical executable book.
- Secure desktop capture is unavailable when Windows denies screen access. The smoke test exercised the failure message and discarded the selection when Windows refused capture. A subsequent run successfully captured the selected region, rejected a symbol mismatch and bound the correct chart. Recheck capture on the intended unlocked monitors and scaling before relying on it. News attribution, continuous OCR, forward observation and weekly governance belong to later work.
