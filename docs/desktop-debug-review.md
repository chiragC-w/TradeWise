# Desktop debug review

## What ran

The original build passed 92 Python tests and the native Electron smoke test. Five new regression cases exposed defects. The updated suite passed 97 tests with one FastAPI test-client deprecation warning. Ruff and the TypeScript/Vite build passed.

The standard desktop test exercised the account, history CSV, research lock, selected-chart replay, native crop, symbol mismatch and STOP. A second native test started the actual Electron launcher, preload, React UI, FastAPI service and encrypted vault in a temporary workspace. Only the Dhan transport and credentials were replaced with synthetic fixtures. Run it on Windows with `npm.cmd run test:monitor-desktop` after `npm.cmd run build`.

The synthetic long position held ten units at ₹100. Through the live monitor form, the test saved a ₹95 stop and ₹110 target, entered ₹112 and then ₹93, checked the cross-tab stop alert, and pressed STOP. No private broker account or paid feed was queried. Successful synthetic execution establishes software behavior. Live delivery and strategy profitability still need evidence.

## Defects fixed

| Reproduction | Corrected behavior |
|---|---|
| An open position crossed its target and then its stop. The initial target suppressed the stop and later exit deadline. | The journal retains the first alert. The active alert escalates through expiry review, target, stop and time exit in increasing priority. Manual observations remain available after a trigger. The taskbar can signal an escalation on the same position. |
| An expiry review fired before a qualifying stop observation. | The monitor continues to evaluate price thresholds and the deadline on expiry day. |
| A simulated position request took 31 seconds and returned successfully. The monitor treated it as fresh. | The position read and optional quote lookup share the 30-second freshness budget. An expired or backward-moving sample is rejected before persistence. |
| A response contained an open row and a flat row for the same position, or negative cumulative execution totals. | The monitor rejects the ambiguous snapshot. The last committed plan and position state survive. |
| UI and backend checks disagreed about intraday dates, missing cost basis and observations predating a plan. A form error could also present a paused banner while polling continued. | The form checks the session and plan timestamp, explains missing broker fields, and distinguishes a rejected input from an interrupted poll. Off-tab quote failures are surfaced. |

## Remaining improvements, in priority order

Items below are gaps found in the checkout or coverage still needed. They are independent of the fixed regression cases.

| Priority | Area | Improvement and acceptance check |
|---|---|---|
| First | Live broker reconciliation | Compare a real open, partial exit and closure with a consented read-only session and redacted contract note. Reconcile contract ID, units, cost basis, fees and exchange timestamps. Repeat for a short and a carried position. |
| First | Polling gaps | Record the last successful observation and the interval of any outage, sleep or disconnect. Exercise timeout, 429, expiry and resume. Use bounded backoff for transient failures and keep the gap visible after recovery. Verify STOP cancels retries. |
| First | Quote quality | Display last trade, bid, ask, available units and source times separately where provided. Test an illiquid option whose last trade crossed the target while the executable bid stayed below it. Report when the book has no reliable timestamp. |
| First | Intraday and expiry cutoffs | Validate deadlines against a dated venue session calendar and broker cutoff. Test a holiday, shortened session, same-day expiry and physical settlement. The current same-date check cannot establish the permitted trading hours. |
| First | Position continuity and multiple app instances | Corroborate disappearances, overnight positions and same-contract close/reopen sequences with executions. Prevent competing desktop processes from overwriting the same account state. Exercise simultaneous refresh, STOP and restart. |
| First | Portfolio-wide decisions | Add grouped spread monitoring and current account-level loss, cash and concentration context alongside each leg. Test both legs of a debit spread so an individual-leg alert explains the consequence of removing its hedge. |
| Next | Alert delivery and acknowledgement | Give each escalation a durable ID, review/acknowledgement state and an accessible notification option. Verify minimized-window delivery, duplicate suppression and re-opening after a missed alert. |
| Next | Account history | Reconcile partial fills, fees, carried opening inventory, multi-leg groups and broker corrections. Show imported date coverage and unmatched rows. Keep intent-based behavior labels conditional on a recorded plan. |
| Next | Exchange and event data | Automate dated ban, corporate-action and results coverage for supported venues, especially BSE. Show source, effective time and failures. Test that tomorrow’s ban list cannot clear today’s trade. |
| Next | Chart capture | Support multiple named regions, re-selection, scale changes, occlusion and calibrated OCR confidence. Measure accuracy using labelled screenshots across monitors. Current screen capture binds a selected crop to an archive. |
| Next | Research evidence | Collect lawfully available point-in-time option quotes with depth and costs for multiple sessions and regimes. Freeze the rule before evaluating an independent holdout. Compare cash and momentum baselines and report uncertainty and unresolved fills. The existing synthetic run cannot establish an edge. |
| Next | Forward paper fills | Model bid/ask, delay, partial fills, fees and gaps, then compare simulated prices with later observed executions. Keep sampled plan alerts, hypothetical fills and broker-confirmed exits visibly distinct. |
| Later | Audit and recovery | Provide a searchable private event history and opt-in redacted export. Test recovery and retention with locked or damaged DPAPI data and large histories. The monitor retains 200 lifecycle events and shows the latest 20. |
| Later | Usability and accessibility | Put urgent or unmonitored positions first, summarize missing plans and stale feeds, and show alert ages. Test keyboard-only use, screen-reader announcements, high DPI and large position lists. |
| Later | Release verification | Run clean Windows setup, dependency checks, both native suites and long-session soak tests in CI. Fail on uncaught renderer errors. Track memory, vault write time and poll latency under load. Update the deprecated HTTP test-client integration separately. |

For real-account use, prioritize broker reconciliation, missed-observation reporting and executable quote quality. These determine whether a displayed alert can be trusted in time to act on it.
