# Feature audit

Electron, React, TypeScript and a loopback FastAPI service. Windows launch: start.cmd. Existing checked-out dependencies were used. No dependency was added.

| Feature | Status | Findings and changes | Verification and limits |
|---|---|---|---|
| Dhan credential settings | Verified with fixture transport and Electron | Account saves or clears the two local settings atomically, masks the Client ID, tests a profile read on demand, and resets account views after changes. | Temporary .env tests cover replacement, unrelated settings, failed writes, expiry, authentication, redaction and STOP. Electron exercises the real form, show/hide, save, and clear. Live credentials unverified. |
| Account, cash, holdings and positions | Partially verified | Shared account records retained | Account view, keyboard resizing and narrow layout in desktop smoke. Account read allowlist and redaction tested with fixture transport. No live account. |
| Stop and resume | Verified locally | Stops protected reads and desktop workflows | Both desktop suites and workspace tests |
| Symbol catalog and exchange restrictions | Partially verified | No logic change | Backend tests of dated restrictions and symbol matching. Current remote sources unverified. |
| Trade monitor and exit alerts | Verified with synthetic broker | No logic change | Native monitor smoke exercised local plan, price/time checks, target, stop and cross-tab notification. No live position used. |
| Trade history, CSV, sorting and paging | Verified locally | No logic change | Desktop CSV import and pagination; backend deduplication, partial fills, charges and account isolation tests. Remote trade history unverified. |
| Snip and archive binding | Verified locally | Surface small and failed selections from Account. Round selection coordinates, reject empty capture and expose retry. | Native drag, rejected tiny selection, archive match/mismatch, PNG encoding fixture. Mocked 1x, 1.5x and 2x layouts verified exact physical edges, including negative origins and rejected overflow. Native Windows capture passed on the test desktop. Physical mixed-DPI hardware remains unverified. The matching dialog explains screenshot limitations and lets the user select loaded history or import a JSON archive. |
| Chart replay, clock, candle interval and depth units | Verified locally | Preserve historical model signal; distinguish unavailable estimates. Reject malformed screen range types. | Service and research tests for selected interval, time, point-in-time data, whole units, bullish, bearish and neutral charts. |
| Risk limits and backtest | Verified locally | Retained risk, liquidity and settlement gates | Edited limits, ran report, checked encrypted SQLite receipt; model, cost and property tests. |
| Report export | Verified with dialog stub | Report export opens Electron Save As and surfaces success, cancellation and write failure. | Desktop smoke cancelled once, then saved to a temporary path and parsed the report. Receipt, engine fingerprint, edited budget and trades verified. Interactive OS picker appearance unverified. |
| Paid Dhan charts, chain and historical matches | Partially verified | Live access unavailable in audit | Entitlement lock, failure cases and fixture-backed analysis in backend suite; desktop paid-lock smoke. |
| Offline option calculator | Verified locally | No change | Synthetic CLI, model and QuantLib tests. |
| Former risk worksheet | Removed | Removed separate UI, backend comparison, dedicated private margin route, tests and IPC | Build, route search and remaining navigation smoke. |

## Baseline and final checks

Baseline pytest: 97 passed. Final pytest: 99 passed after removing two feature-specific tests and adding four. The baseline reported a Starlette TestClient deprecation. Tests now use the installed HTTPX ASGI transport directly. The latest pytest run reported no warnings. Ruff and production build passed before and after edits. Vite reported the existing ignored use-client directive in react-resizable-panels. Full desktop and monitor smoke ran on Windows. Native multi-display/DPI, live Dhan entitlements, real trading outcomes and manual screen-reader use remain unverified. The archive and native capture flow operates without Dhan credentials.

## Follow-up verification

| Command | Latest result |
|---|---|
| `npm.cmd run build` | Passed TypeScript and Vite, 45 modules. Existing ignored module directive warning remains. |
| `.\.venv\Scripts\ruff check src tests calculate.py` | All checks passed. |
| `.\.venv\Scripts\python -m pytest -q` | 99 passed in 9.48s, no warnings. |
| `npm.cmd run test:desktop` | Passed mocked mixed-scale coordinates, native capture, mismatch guidance, archive selection and retry, plus report Save As cancellation and JSON readback. |
| `npm.cmd run test:monitor-desktop` | Passed plan save, target, stop, first alert retention, cross-tab alert and STOP after adding the new capture helper to the staged launcher. |

No dependencies added. Chart replay accepts TradeWise JSON archives. Source CSVs require preparation with synchronized option quotes and archive metadata. No screenshot-based price extraction is performed.

## Dhan settings and desktop lifecycle verification

| Command | Result |
|---|---|
| `npm.cmd run build` | Passed TypeScript and Vite. 46 modules. The existing ignored directive warning remains. |
| `.\.venv\Scripts\ruff check src tests calculate.py` | All checks passed. |
| `.\.venv\Scripts\python -m pytest -q` | 103 passed in 10.85 seconds, no warnings. Includes temporary settings file, profile transport and desktop pipe closure tests. |
| `npm.cmd run test:desktop` | Passed. Native capture succeeded in an earlier run in this change. Windows denied capture in the final runs, which verified the visible error path. |
| `npm.cmd run test:monitor-desktop` | Passed the isolated credential form and monitor workflows. Verified the Python backend PID no longer existed after Electron closed. |

Account reads configuration locally on open. Save & Test writes the settings before checking Dhan, so new credentials remain saved if connectivity fails. The status endpoint returns a configured flag, masked ID and connection status. A separate explicit action tests the saved credentials. Clear empties the settings locally, including when the workspace is stopped. Saved reports and historical account records remain in their existing storage. The requested .env storage is plain text. No dependency was added.

First-time installation on a clean Windows machine, a live Dhan token and interaction with the service-restart dialog remain unverified.

## Launcher and desktop polish

An isolated Windows launcher check used a recording npm.cmd. With dist/index.html missing, the launcher requested a build before start. A failed build took the setup error path and did not request start. With the index present, it skipped the explicit guard. The existing npm start script also builds before launching Electron.

Account displays the 24-hour token renewal caption beside the token field. The shared desktop styles now use ink navigation, paper surfaces, hairline rules, tabular figures and visible keyboard focus. The replay screenshot was visually inspected after the build.

| Command | Result |
|---|---|
| `npm.cmd run build` | Passed, 46 modules. Existing Vite ignored-directive warning remains. |
| `.\.venv\Scripts\ruff check src tests calculate.py` | All checks passed. |
| `.\.venv\Scripts\python -m pytest -q` | 103 passed in 11.78s. |
| `npm.cmd run test:desktop` | Passed desktop checks, including keyboard resizing, narrow layout and visible screen capture error. Windows denied native capture in this run. |
| `npm.cmd run test:monitor-desktop` | Passed the credential and monitor workflows using the fixture broker. |
