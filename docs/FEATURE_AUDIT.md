# Feature audit

Electron, React, TypeScript and a loopback FastAPI service. Windows launch: start.cmd. Existing checked-out dependencies were used. No dependency was added.

| Feature | Status | Findings and changes | Verification and limits |
|---|---|---|---|
| Account, cash, holdings and positions | Partially verified | Shared account records retained | Account view, keyboard resizing and narrow layout in desktop smoke. Account read allowlist and redaction tested with fixture transport. No live account. |
| Stop and resume | Verified locally | Stops protected reads and desktop workflows | Both desktop suites and workspace tests |
| Symbol catalog and exchange restrictions | Partially verified | No logic change | Backend tests of dated restrictions and symbol matching. Current remote sources unverified. |
| Trade monitor and exit alerts | Verified with synthetic broker | No logic change | Native monitor smoke exercised local plan, price/time checks, target, stop and cross-tab notification. No live position used. |
| Trade history, CSV, sorting and paging | Verified locally | No logic change | Desktop CSV import and pagination; backend deduplication, partial fills, charges and account isolation tests. Remote trade history unverified. |
| Snip and archive binding | Verified locally | Surface small and failed selections from Account. Round selection coordinates, reject empty capture and expose retry. | Native drag, rejected tiny selection, archive match/mismatch, PNG encoding fixture. Mixed-DPI monitors unverified. |
| Chart replay, clock, candle interval and depth units | Verified locally | Preserve historical model signal; distinguish unavailable estimates. Reject malformed screen range types. | Service and research tests for selected interval, time, point-in-time data, whole units, bullish, bearish and neutral charts. |
| Risk limits and backtest | Verified locally | Retained risk, liquidity and settlement gates | Edited limits, ran report, checked encrypted SQLite receipt; model, cost and property tests. |
| Report export | Partially verified | No change | Report contents exercised; native Save As not exercised. |
| Paid Dhan charts, chain and historical matches | Partially verified | Live access unavailable in audit | Entitlement lock, failure cases and fixture-backed analysis in backend suite; desktop paid-lock smoke. |
| Offline option calculator | Verified locally | No change | Synthetic CLI, model and QuantLib tests. |
| Former risk worksheet | Removed | Removed separate UI, backend comparison, dedicated private margin route, tests and IPC | Build, route search and remaining navigation smoke. |

## Baseline and final checks

Baseline pytest: 97 passed. Final pytest: 99 passed after removing two feature-specific tests and adding four. Both runs reported the Starlette TestClient deprecation. Ruff and production build passed before and after edits. Vite reported the existing ignored use-client directive in react-resizable-panels. Full desktop and monitor smoke ran on Windows. Native multi-display/DPI, live Dhan entitlements, real trading outcomes and manual screen-reader use remain unverified. The archive and native capture flow operates without Dhan credentials.
