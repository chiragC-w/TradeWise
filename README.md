<p align="center">
  <img src="ui/public/tradewise-icon.png" alt="TradeWise icon" width="120" />
</p>

# TradeWise

**Local-first, advisory-only desktop studio for Indian options & equity research.**

Built with Electron, React, TypeScript, FastAPI, and QuantLib, TradeWise keeps your account data, research runs, and credentials on your own machine—communicating only over loopback with a per-launch token.

> **Disclaimer — Educational & Advisory Only:** TradeWise does **not** place orders, execute trades, or provide financial advice. All broker integrations are strictly read-only, and all backtests, Greeks, and scenario outputs are mathematical calculations under their stated inputs—not guarantees of future market performance.

---

## Features

- **In-App Dhan Credentials Manager:** Enter your `DHAN_CLIENT_ID` and `DHAN_ACCESS_TOKEN` directly in the **Account** tab (writes atomically to `.env`, masks your Client ID, never logs or exports tokens, and includes a reminder for Dhan's 24-hour token expiry).
- **Read-Only Account & Trade History:** Inspect cash, holdings, positions, and CSV/broker trade history with deduplication, partial-fill handling, and local filtering/sorting.
- **Chart Replay & Snip Binding:** Step through completed candles in exchange time (`Next candle`, `Play`, `Fit candles`), or press `Ctrl+Shift+G` to snip an external chart and bind it to a loaded TradeWise JSON archive.
- **Leakage-Aware Research & Backtesting:** Uses purged and embargoed time-block cross-validation (`24` warm-up bars, `8`-bar test folds), `1×`/`2×`/`3×` cost stress testing, paper risk limits, and encrypted local receipts in `%USERPROFILE%\.tradewise\research.sqlite`.
- **Trade Monitor & Exit Alerts:** Track local trade plans with target/stop alerts and cross-tab notifications.
- **Offline Option Calculator (`calculate.py`):** Standalone CLI for implied volatility, per-unit Greeks, expected move, whole-lot loss budgets, charge breakdowns, and scenario P&L—no broker credentials required.

---

## Quick Start (Windows)

### Prerequisites
- **Python 3.12**
- **Node.js 22.14** or newer

### Launch
Double-click `start.cmd`, or run it from PowerShell/Command Prompt in this folder:

```powershell
.\start.cmd
```

On first launch, `start.cmd` automatically creates `.venv`, installs Python and Node dependencies, builds the frontend if `dist\index.html` is missing, and opens the desktop app. Closing the window cleanly stops the local FastAPI service.

### Connecting Dhan (Optional)
1. Open the **Account** tab.
2. Enter your **Dhan Client ID** and **Dhan Access Token** in the **Dhan Credentials** card and click **Save & Test**.
3. Because Dhan access tokens expire every **24 hours**, simply paste a fresh token here at the start of each trading day.

*(You can also explore **Chart replay**, **Import history**, and the **Offline option calculator** without any broker credentials.)*

---

## Using the Workspace

- **Resizable panels:** Drag any divider between workspace panels, or focus it and use the arrow keys. Narrow windows stack panels automatically.
- **Chart replay (`Ctrl+Shift+G`):** Point at any candle to read OHLC and volume in exchange time. Use **Import history** to load a TradeWise JSON archive (see `examples/synthetic-chart.json`), or press **Ctrl+Shift+G** to snip an external chart and confirm its symbol, exchange, interval, and visible range against a loaded archive. *(Screenshot-only price extraction from pixels is not performed.)*
- **Review & run backtest:** Review or edit paper risk limits, run the selected range, and click **Save report** to export JSON. Set `TRADEWISE_DATA_DIR` in `.env` to customize where encrypted SQLite receipts are stored.

### Preparing Historical Chart Archives

`examples/synthetic-chart.json` is a complete import example. A real archive requires authorized historical candles and synchronized option quotes.

| Archive field | Expected historical observation |
|---|---|
| `snapshot` | Contract, lot size, expiry, settlement, tariff, rate, dividend, and risk settings. Use `terms_available_at` to mark when static terms were first known. |
| `chart_basis`, `volume_source`, `minutes` | Spot or forward underlying basis, traded volume series, and positive candle interval in minutes. Index spot charts require a synchronized same-expiry `forward` on each bar. |
| Each completed candle | Offset-aware close `time`, first `available_at`, OHLC, volume, verified `session_end`, venue, and contract ID. |
| Option observations | Actual `quote_at`, `bid`, `ask`, displayed bid/ask sizes in underlying units, `option_volume`, and explicit trading/event-clear flags. |
| Paper limits | Free capital, per-entry max loss, daily allowance, max trades/session, consecutive losses, cooldown bars, max spread (INR/unit), max quote age (seconds), and adverse slippage (INR/unit). |

---

## Offline Option Calculator

Run the labelled synthetic example with Python 3.12 (no credentials or network required):

```powershell
python calculate.py examples/synthetic-index.json
```

Copy `examples/synthetic-index.json`, replace its synthetic values and provenance with a verified snapshot, and pass the new file path. Valid inputs return `CALCULATION ONLY`; unusable inputs return `NO TRADE` or a validation error.

<details>
<summary>Input & model conventions</summary>

| Input | Convention |
|---|---|
| Contract | Venue, unique contract ID, symbol, right, strike, lot size, exercise, and settlement from the dated contract master (with source and inclusive validity dates). |
| Clock & prices | Offset-aware ISO timestamps for decision, exit, and expiry; `quote_at <= available_at <= decision_time`. |
| Index model | Verified same-maturity forward and maturity; set additional dividend term to `0`. |
| Stock model | Spot, continuously compounded annual INR discount rate, and annual continuous dividend yield (`dividend_model_verified` only when appropriate). |
| Quote & costs | Bid/ask and slippage in INR/unit; dated venue tariff (flat brokerage, fractional premium taxes, exercise STT, GST, rupee rounding). |
| Risk | Free capital, per-trade loss limit, remaining daily risk in INR, and verified broker cutoff for physical delivery. |
| Scenarios | Hypothetical forward/spot, annual IV fraction, elapsed calendar days, and exit half-spread in INR/unit. |

Model uses **ACT/365F**. Index delta/gamma are with respect to forward; stock delta/gamma are with respect to spot; vega and rho are per percentage point; calendar theta is INR/day.

</details>

---

## Development & Verification

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-test.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\ruff check src tests calculate.py
npm.cmd run build
npm.cmd run test:desktop
npm.cmd run test:monitor-desktop
```

### Project Docs
- [Project Requirements & Delivery Plan](docs/dhan-project-plan.md)
- [Account & Research Guide](docs/workspace.md)
- [Feature Audit](docs/FEATURE_AUDIT.md)

---

## License

Licensed under the [MIT License](LICENSE).
