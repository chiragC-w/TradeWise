import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { WorkspacePanels } from "./WorkspacePanels";
import { Grid } from "./Grid";
import { OfflineReplayActive } from "./StockReplay";
import Workspace from "./Workspace";
import { Header, Replay, Report, Crop, clock, day, num, money } from "./types";
import "./style.css";
const Chart = React.lazy(() =>
  import("./Chart").then((module) => ({ default: module.Chart })),
);

function saveJson(data: unknown, filename: string) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const rupees = (v: string | number) => money(Number(v));
const ist = (v: string | number) => day(String(v)) + " " + clock(String(v));
function Results({ r }: { r: Report }) {
  const [exportMessage, setExportMessage] = useState("");
  return (
    <section className="card results">
      <div className="sectionhead">
        <div>
          <div className="eyebrow">WALK-FORWARD RESULTS</div>
          <h2>What happened on this chart</h2>
        </div>
        <span role="status">{exportMessage}</span>
        <button onClick={async () => {
          try {
            setExportMessage(await window.desk.saveReport(r) ? "Report saved." : "Save cancelled.");
          } catch {
            setExportMessage("Could not save the report. Choose a writable location and try again.");
          }
        }}>
          Save report
        </button>
      </div>
      <p className="notice">
        {r.evidence}{" "}
        {r.synthetic && "All prices in this example are synthetic."}
      </p>
      {r.unresolved && (
        <p role="status" className="warn">
          {r.unresolved}. Figures below cover closed trades only.
        </p>
      )}
      <div className="metrics">
        {[
          ["Closed net P&L", money(r.net)],
          ["Closed trades", r.trades.length],
          ["Realized drawdown", money(r.drawdown)],
          ["Forecast RMSE", r.rmse === null ? "—" : num(r.rmse) + " pts"],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <h3>Cost sensitivity</h3>
      {r.rmse !== null && r.unchanged_rmse !== null && (
        <p>
          Across the same {r.forecasts_scored} forecasts, the rule’s root mean
          squared error was {num(r.rmse)} points. Predicting an unchanged price
          gave {num(r.unchanged_rmse)} points. Smaller is better.
        </p>
      )}
      <Grid
        label="Cost sensitivity"
        rows={r.stress.map((s) => ({
          "Cost level": s.cost,
          "Trend rule": s.rule,
          "One-bar baseline": s.baseline,
          "No trade": s.cash,
          _rowId: s.cost,
        }))}
        formats={{
          "Cost level": (value) => value + "×",
          "Trend rule": (v, row) =>
            rupees(v) +
            (r.stress.find((s) => s.cost === row._rowId)?.rule_open
              ? " *"
              : ""),
          "One-bar baseline": (v, row) =>
            rupees(v) +
            (r.stress.find((s) => s.cost === row._rowId)?.baseline_open
              ? " *"
              : ""),
          "No trade": rupees,
        }}
      />
      <p className="help">
        Spread, slippage and fees increase together. An asterisk marks an
        unresolved position. Forecast error covers {r.forecasts_scored} two-bar
        projections.
      </p>
      <details>
        <summary>Paper fills · {r.trades.length}</summary>
        {!r.trades.length ? (
          <p>No completed paper trades in this range.</p>
        ) : (
          <Grid
            label="Paper fills"
            rows={r.trades.map((t) => ({
              Signal: t.signal_at,
              Buy: t.entry_at,
              Sell: t.exit_at,
              Entry: t.entry,
              Exit: t.exit,
              Units: t.units,
              Net: t.net,
            }))}
            formats={{
              Signal: ist,
              Buy: ist,
              Sell: ist,
              Entry: rupees,
              Exit: rupees,
              Net: rupees,
            }}
          />
        )}
      </details>
      <details>
        <summary>Walk-forward folds · {r.folds.length}</summary>
        <Grid
          label="Walk-forward folds"
          rows={r.folds.map((f) => ({
            "Start IST": f.start,
            "Training labels": f.training,
            Trades: f.trades,
            Net: f.net,
          }))}
          formats={{ "Start IST": ist, Net: rupees }}
        />
      </details>
      <p className="help">
        Saved locally · Run {r.receipt} · {r.rule} · Archive{" "}
        {r.digest.slice(0, 12)}
      </p>
    </section>
  );
}

type ScreenMatch = {
  symbol: string;
  venue: string;
  minutes: number;
  first: number;
  last: number;
};
type Budget = Header["budget"];
const budgetFields = [
  [
    "capital",
    "Free paper capital",
    "Cash available after reserving existing positions.",
    "paper cash ledger",
    "10000",
  ],
  [
    "per_trade",
    "Maximum loss per entry",
    "Most you allow one paper position to lose.",
    "per-trade risk plan",
    "500",
  ],
  [
    "daily_remaining",
    "Remaining daily loss allowance",
    "Loss allowance still available for this session.",
    "daily risk ledger",
    "1000",
  ],
] as const;

const emptyBars: Replay["bars"] = [];
function Studio() {
  const offline = React.useContext(OfflineReplayActive);
  const offlineRef = useRef(offline);
  offlineRef.current = offline;
  const [charts, setCharts] = useState<Header[]>([]),
    [h, setH] = useState<Header | null>(null),
    [a, setA] = useState(0),
    [b, setB] = useState(0),
    [cursor, setCursor] = useState(0);
  const [replay, setReplay] = useState<Replay | null>(null),
    [report, setReport] = useState<Report | null>(null),
    [err, setErr] = useState(""),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(false),
    [retry, setRetry] = useState(0),
    [play, setPlay] = useState(false);
  const [panel, setPanel] = useState<"range" | "review" | "capture" | null>(
      null,
    ),
    [crop, setCrop] = useState<Crop | null>(null),
    [symbol, setSymbol] = useState(""),
    [minutes, setMinutes] = useState(""),
    [venue, setVenue] = useState(""),
    [binding, setBinding] = useState(false);
  const [candidate, setCandidate] = useState<Header | null>(null);
  const [screenMatch, setScreenMatch] = useState<ScreenMatch | null>(null);
  const [budget, setBudget] = useState<Budget | null>(null),
    [draft, setDraft] = useState<Budget | null>(null);
  const riskValid =
    draft &&
    Object.values(draft).every(
      (v) =>
        /^\d+(\.\d{1,2})?$/.test(String(v)) &&
        Number.isSafeInteger(Math.round(Number(v) * 100)),
    );
  const [from, setFrom] = useState(0),
    [to, setTo] = useState(0);
  const file = useRef<HTMLInputElement>(null),
    epoch = useRef(0),
    dialog = useRef<HTMLDialogElement>(null);
  const error = (e: unknown) =>
    setErr(
      String(e instanceof Error ? e.message : e).replace(
        /^Error invoking remote method '[^']+': Error: /,
        "",
      ),
    );
  function choose(
    x: Header,
    start = 0,
    end = x.times.length - 1,
    match: ScreenMatch | null = null,
  ) {
    epoch.current++;
    setScreenMatch(match);
    setBudget(x.budget);
    setH(x);
    setA(start);
    setB(end);
    setFrom(start);
    setTo(end);
    setCursor(Math.min(24, end - start));
    setPlay(false);
    setReport(null);
    setReplay(null);
    setErr("");
  }
  useEffect(() => {
    if (!offline) {
      setPlay(false);
      setPanel(null);
    }
  }, [offline]);
  function remember(x: Header) {
    setCharts((old) => [...old.filter((v) => v.id !== x.id), x]);
  }
  useEffect(() => {
    const pause = () => setPlay(false);
    window.addEventListener("hide-replay", pause);
    return () => window.removeEventListener("hide-replay", pause);
  }, []);
  useEffect(() => {
    let alive = true;
    window.desk
      .request<Header>("example")
      .then((x) => {
        if (alive) {
          remember(x);
          choose(x);
        }
      })
      .catch(error);
    const unsub = window.desk.onCrop((c) => {
      if (!offlineRef.current) return;
      console.info({ event: "capture_complete", success: Boolean(c.url), width: c.width, height: c.height });
      if (c.error || !c.url) {
        setErr(c.error || "The capture was empty. Select the chart again.");
        setPanel(null);
        return;
      }
      epoch.current++;
      setPlay(false);
      setBusy(false);
      setReport(null);
      setErr("");
      setCrop(c);
      setCandidate(null);
      setSymbol("");
      setMinutes("");
      setVenue("");
      setBinding(false);
      setPanel("capture");
    });
    return () => {
      alive = false;
      unsub();
    };
  }, []);
  useEffect(() => {
    if (panel && !dialog.current?.open) dialog.current?.showModal();
    else if (!panel && dialog.current?.open) dialog.current?.close();
  }, [panel]);
  useEffect(() => {
    if (!h) return;
    let current = true;
    setLoading(true);
    console.info({ event: "analysis_requested", cursor });
    window.desk
      .request<Replay>("replay", {
        id: h.id,
        start: a,
        end: b,
        cursor,
        screen: screenMatch,
        budget,
      })
      .then((v) => {
        if (current) {
          console.info({ event: "analysis_received", bars: v.bars.length });
          console.info({ event: "recommendation_computed", signal: v.decision?.signal });
          setReplay(v);
          setErr("");
        }
      })
      .catch((e) => {
        if (current) {
          error(e);
          setReplay(null);
          setPlay(false);
        }
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [h, a, b, cursor, screenMatch, budget, retry]);
  useEffect(() => {
    if (!play || loading || panel) return;
    if (cursor >= b - a) {
      setPlay(false);
      return;
    }
    const t = setTimeout(() => setCursor((v) => v + 1), 650);
    return () => clearTimeout(t);
  }, [play, loading, cursor, b, a, panel]);
  function move(i: number) {
    setPlay(false);
    setReport(null);
    if (i < cursor) setReplay(null);
    setCursor(i);
  }
  function open(p: "range" | "review") {
    setPlay(false);
    setFrom(a);
    setTo(b);
    setDraft(budget);
    setPanel(p);
  }
  async function readFile(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setErr("");
    setBusy(true);
    try {
      if (f.size > 8 * 1024 * 1024)
        throw Error("Choose a JSON archive under 8 MB.");
      const x = await window.desk.request<Header>(
        "import",
        JSON.parse(await f.text()),
      );
      if (panel === "capture") {
        setCandidate(x);
        setFrom(0);
        setTo(x.times.length - 1);
        setBinding(true);
      } else {
        remember(x);
        choose(x);
        setCrop(null);
        setBinding(false);
        setPanel(null);
      }
    } catch (e) {
      error(e);
    } finally {
      setBusy(false);
    }
  }
  async function run() {
    if (!h || !riskValid) return;
    const id = ++epoch.current;
    setBusy(true);
    setErr("");
    setPanel(null);
    setBudget(draft);
    try {
      const r = await window.desk.request<Report>("backtest", {
        id: h.id,
        start: a,
        end: b,
        screen: screenMatch,
        budget: draft,
      });
      if (epoch.current === id) {
        setReport(r);
        setPlay(false);
      }
    } catch (e) {
      if (epoch.current === id) error(e);
    } finally {
      if (epoch.current === id) setBusy(false);
    }
  }
  const shown =
    replay?.bars.at(-1)?.time === h?.times[a + cursor] ? replay : null;
  const d = loading ? undefined : shown?.decision;
  const matched =
    candidate &&
    binding &&
    symbol.trim().toLowerCase() ===
      candidate.contract.symbol.trim().toLowerCase() &&
    Number(minutes) === candidate.minutes &&
    venue === candidate.contract.venue;
  const title = h?.contract.symbol ?? "Opening chart";
  function rangeFields(chart = h) {
    return (
      chart && (
        <div className="range-fields">
          {[
            ["First candle", from, setFrom],
            ["Last candle", to, setTo],
          ].map(([name, value, setter]) => (
            <label key={String(name)}>
              {String(name)}
              <select
                value={Number(value)}
                onChange={(e) =>
                  (setter as (n: number) => void)(Number(e.target.value))
                }
              >
                {chart.times.map((t, i) => (
                  <option
                    value={i}
                    key={t}
                    disabled={
                      panel === "range" &&
                      !!screenMatch &&
                      (i < screenMatch.first || i > screenMatch.last)
                    }
                  >
                    {day(t)} · {clock(t)} IST
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      )
    );
  }
  return (
    <>
      <main>
        <div className="top">
          <div>
            <div className="eyebrow">PAPER RESEARCH</div>
            <h1>Chart replay</h1>
            <p>
              Step through a chart, then test the rule against its recorded
              quotes.
            </p>
          </div>
          <div className="actions">
            <button disabled={busy} onClick={() => file.current?.click()}>
              ↑ &nbsp;Import history
            </button>
            <button
              className="dark"
              disabled={busy}
              onClick={() => window.desk.select().catch(error)}
            >
              ⌖ &nbsp;Select screen chart
            </button>
          </div>
        </div>
        <input
          type="file"
          accept=".json,application/json"
          onChange={readFile}
          ref={file}
          hidden
        />
        {err && !panel && (
          <p role="alert" className="warn">
            {err} <button onClick={() => setRetry(n => n + 1)}>Retry analysis</button> <button onClick={() => window.desk.select().catch(error)}>Retry capture</button>
          </p>
        )}
        {h && (
          <>
            <div className="toolbar">
              <label>
                Selected chart{" "}
                <select
                  aria-label="Selected chart"
                  value={h.id}
                  disabled={busy}
                  onChange={(e) => {
                    setBinding(false);
                    setCrop(null);
                    choose(charts.find((x) => x.id === e.target.value)!);
                  }}
                >
                  {charts.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.contract.symbol} · {x.minutes}m · {x.contract.right}{" "}
                      {x.contract.strike} · {x.id.slice(0, 5)}
                    </option>
                  ))}
                </select>
              </label>
              <button disabled={busy} onClick={() => open("range")}>
                {clock(h.times[a])} – {clock(h.times[b])} IST &nbsp;⌄
              </button>
              <span className={"tag " + (h.synthetic ? "demo" : "")}>
                {h.synthetic ? "Synthetic example" : "Imported history"}
                {screenMatch ? " · Screen matched" : ""}
              </span>
            </div>
            {report ? (
              <>
                <button
                  onClick={() => {
                    setReport(null);
                    move(Math.min(24, b - a));
                  }}
                >
                  ← Return to replay
                </button>
                <Results r={report} />
              </>
            ) : (
              <WorkspacePanels id="replay" first={68}>
                <section className="card chartcard">
                  <div className="sectionhead">
                    <div>
                      <div className="eyebrow">
                        {h.contract.venue} · {h.minutes}-MINUTE CANDLES
                      </div>
                      <h2>{title}</h2>
                      <small>
                        {day(h.times[a])} ·{" "}
                        {h.basis === "forward"
                          ? "Maturity-matched forward"
                          : "Underlying spot"}{" "}
                        ·{" "}
                        {h.contract.model === "index_forward"
                          ? "index points"
                          : "INR"}
                      </small>
                    </div>
                    <span className="paperlabel">Replay</span>
                  </div>
                  <React.Suspense
                    fallback={
                      <div className="placeholder">Opening candle chart…</div>
                    }
                  >
                    <Chart
                      key={[h.id, a, b].join("/")}
                      bars={
                        replay && replay.bars.length <= cursor + 1
                          ? replay.bars
                          : emptyBars
                      }
                    />
                  </React.Suspense>
                  <div className="transport">
                    <div className="transporthead">
                      <strong>Replay clock</strong>
                      <span>
                        {clock(h.times[a + cursor])} IST · {cursor + 1} /{" "}
                        {b - a + 1}
                      </span>
                    </div>
                    <input
                      aria-label="Replay clock, candle number"
                      type="range"
                      min="0"
                      max={b - a}
                      value={cursor}
                      disabled={busy}
                      onChange={(e) => move(+e.target.value)}
                    />
                    <div className="controls">
                      <button
                        disabled={busy || cursor === 0}
                        onClick={() => move(cursor - 1)}
                      >
                        ← Previous
                      </button>
                      <button
                        disabled={busy || cursor === b - a}
                        onClick={() => setPlay((v) => !v)}
                      >
                        {play ? "Ⅱ Pause" : "▶ Play"}
                      </button>
                      <button
                        disabled={busy || cursor === b - a}
                        onClick={() => move(cursor + 1)}
                      >
                        Next candle →
                      </button>
                    </div>
                  </div>
                </section>
                <aside className="card decision">
                  <div className="eyebrow">HISTORICAL PAPER SIGNAL</div>
                  <div role="status"
                    className={
                      "verdict " + (d?.signal.startsWith("BUY") ? "go" : "")
                    }
                  >
                    {loading ? "Analysing chart..." : (d && !d.analysis_unavailable ? d.signal : "Analysis unavailable")}
                  </div>
                  <p className="reason">{d?.reason}</p>
                  <small>Exploratory replay only. No independently verified positive net edge. Informational, not financial advice.</small>
                  <hr />
                  <dl>
                    <dt>Selected option</dt>
                    <dd>
                      {h.contract.strike} {h.contract.right}
                    </dd>
                    <dt>Expiry</dt>
                    <dd>{day(h.expiry)}</dd>
                    <dt>Lot size</dt>
                    <dd>{h.contract.lot_size} units</dd>
                    <dt>Risk state</dt>
                    <dd>{d?.status ?? "—"}</dd>
                    {d?.planned_loss !== undefined && (
                      <>
                        <dt>Planned loss · one lot</dt>
                        <dd>{money(d.planned_loss)}</dd>
                        <dt>Maximum entry / unit</dt>
                        <dd>{d.entry === undefined ? "—" : money(d.entry)}</dd>
                      </>
                    )}
                    {d?.valid_until && (
                      <>
                        <dt>Advice expires</dt>
                        <dd>{clock(d.valid_until)} IST</dd>
                      </>
                    )}
                  </dl>
                  <div className="forecast">
                    <small>Two-bar price projection</small>
                    <strong>
                      {d?.forecast
                        ? h.contract.model === "index_forward"
                          ? num(d.forecast.underlying) + " pts"
                          : money(d.forecast.underlying)
                        : "—"}
                    </strong>
                    <span>
                      {d?.forecast
                        ? `Fitted on ${d.forecast.training_samples} matured labels.`
                        : "Appears when enough eligible history is available."}
                    </span>
                  </div>
                  <button
                    className="primary"
                    disabled={busy || b - a + 1 < 27}
                    onClick={() => open("review")}
                  >
                    {busy ? "Testing…" : "Review & run backtest"} →
                  </button>
                  {b - a + 1 < 27 && (
                    <small>Extend the range to at least 27 bars.</small>
                  )}
                  <button
                    disabled={busy || h.synthetic}
                    onClick={() => {
                      setPlay(false);
                      window.dispatchEvent(
                        new CustomEvent("paid-chart-selection", {
                          detail: {
                            id: h.id,
                            start: a,
                            end: b,
                            cursor,
                            screen: screenMatch,
                            budget,
                            title:
                              h.contract.symbol +
                              " · " +
                              h.contract.venue +
                              " · " +
                              h.times[a + cursor],
                          },
                        }),
                      );
                    }}
                  >
                    Research this replay clock with Dhan access
                  </button>
                </aside>
              </WorkspacePanels>
            )}
            {!report && d?.scenarios && (
              <section className="card more">
                <h3>Price, IV and time scenarios</h3>
                <Grid
                  label="Price, IV and time scenarios"
                  rows={d.scenarios.map((s) => ({
                    Scenario: s.name,
                    Underlying: s.underlying,
                    IV: s.iv * 100,
                    "Minutes ahead": Math.round(s.days * 1440),
                    "Net / lot": s.net,
                  }))}
                  formats={{
                    Underlying: (v) => num(Number(v)),
                    IV: (v) => num(Number(v)) + "%",
                    "Net / lot": rupees,
                  }}
                />
              </section>
            )}
            <details className="card more">
              <summary>Data source & research assumptions</summary>
              {shown && (
                <p>
                  <strong>At the replay clock</strong> · {shown.quote_health}.
                </p>
              )}
              <p>
                {h.source} · {h.contract.id}. Quotes must be available by candle
                close and at most {h.max_age_seconds} seconds old. Maximum
                spread ₹{h.limits.max_spread}. Volume and at least one lot of
                displayed depth are required.
              </p>
              <p>
                The first 24 bars warm up the model. Every eight bars it fits a
                past-only trend coefficient. It estimates the change over two
                bars, holds IV constant in the central projection, and compares
                it with spread, slippage and fees. A paper entry needs an
                affordable ask on the next bar. The following bar supplies the
                exit bid.
              </p>
              <p>
                Intraday, one-lot research. External screen crops are used
                locally to identify a chart. Recorded prices supply the numeric
                history. Shortcut: Ctrl + Shift + G.
              </p>
              <p>
                Volume comes from {h.volume_source}. For an index spot chart,
                each candle requires a separately recorded maturity-matched
                forward. The projection assumes its relative basis stays
                constant.
              </p>
              <button
                onClick={async () => {
                  try {
                    saveJson(
                      await window.desk.request("template"),
                      "synthetic-chart.json",
                    );
                  } catch (e) {
                    error(e);
                  }
                }}
              >
                Save example archive
              </button>
            </details>
          </>
        )}
        {!h && <p>Opening the local example…</p>}
      </main>
      <dialog
        ref={dialog}
        onCancel={() => {
          setPanel(null);
          setErr("");
        }}
      >
        <div className="sectionhead">
          <h2>
            {panel === "capture"
              ? "Match your screen chart"
              : panel === "range"
                ? "Choose chart range"
                : "Review paper test"}
          </h2>
          <button
            aria-label="Close dialog"
            onClick={() => {
              setPanel(null);
              setErr("");
            }}
          >
            ×
          </button>
        </div>
        {err && panel && (
          <p className="warn" role="alert">
            {err}
          </p>
        )}
        {panel === "capture" && (
          <>
            <img
              className="crop"
              src={crop?.url}
              alt="Your locally selected chart region"
            />
            <p>
              TradeWise cannot extract prices from a screenshot alone. Select a loaded
              archive or import matching recorded history in TradeWise JSON format.
              If your source is a CSV, prepare a chart archive with its candle times,
              interval and synchronized option quotes first.
            </p>
            <label>Loaded archive
              <select disabled={busy} value={candidate?.id ?? ""} onChange={e => {
                const chart = charts.find(c => c.id === e.target.value);
                setCandidate(chart ?? null);
                setBinding(Boolean(chart));
                setFrom(0);
                setTo(chart ? chart.times.length - 1 : 0);
              }}>
                <option value="">Choose recorded history</option>
                {[...charts, ...(candidate && !charts.some(c => c.id === candidate.id) ? [candidate] : [])].map(c =>
                  <option key={c.id} value={c.id}>{c.contract.venue} {c.contract.symbol} ({c.minutes} min, {day(c.times[0])}, {c.id.slice(0, 8)})</option>)}
              </select>
            </label>
            <button disabled={busy} onClick={() => file.current?.click()}>
              {binding ? "Replace history" : "Import matching history"}
            </button>
            {binding && candidate && (
              <>
                <div className="fieldgrid">
                  <label>
                    Symbol on screen
                    <input
                      value={symbol}
                      onChange={(e) => setSymbol(e.target.value)}
                      placeholder="As printed on the chart"
                    />
                  </label>
                  <label>
                    Exchange
                    <select
                      aria-label="Exchange"
                      value={venue}
                      onChange={(e) => setVenue(e.target.value)}
                    >
                      <option value="">Choose</option>
                      <option>NSE</option>
                      <option>BSE</option>
                    </select>
                  </label>
                  <label>
                    Minutes per candle
                    <input
                      type="number"
                      min="1"
                      value={minutes}
                      onChange={(e) => setMinutes(e.target.value)}
                    />
                  </label>
                </div>
                <small>
                  Match the chart header exactly. Imported history:{" "}
                  {candidate.contract.venue} · {candidate.contract.symbol} ·{" "}
                  {candidate.minutes} min. A mismatch blocks this selection.
                </small>
                {symbol && venue && minutes && !matched && (
                  <p role="status">Chart details do not match. Check the symbol, exchange and minutes per candle, or choose another archive.</p>
                )}
                {rangeFields(candidate)}
                <button
                  className="primary"
                  disabled={!matched || from > to}
                  onClick={() => {
                    remember(candidate);
                    choose(candidate, from, to, {
                      symbol,
                      venue,
                      minutes: Number(minutes),
                      first: from,
                      last: to,
                    });
                    setPanel(null);
                    setCrop(null);
                  }}
                >
                  Use matched chart
                </button>
              </>
            )}
          </>
        )}
        {panel === "range" && h && (
          <>
            <p>
              Select the first and last completed candles to include. The
              warm-up starts at the first candle.
            </p>
            {rangeFields()}
            <small>
              {from > to
                ? "The last candle must follow the first."
                : `${to - from + 1} bars selected. At least 27 are needed for backtesting.`}
            </small>
            <button
              className="primary"
              disabled={from > to}
              onClick={() => {
                choose(h, from, to, screenMatch);
                setBudget(budget);
                setPanel(null);
              }}
            >
              Apply range
            </button>
          </>
        )}
        {panel === "review" && h && draft && (
          <>
            <p>
              {h.synthetic
                ? "Synthetic example limits and prices."
                : "Imported historical inputs."}{" "}
              Confirm these values before running the selected range.
            </p>
            <dl>
              {Object.entries({
                Instrument: h.contract.venue + " · " + h.contract.id,
                "Date and range":
                  day(h.times[a]) +
                  " · " +
                  clock(h.times[a]) +
                  "–" +
                  clock(h.times[b]) +
                  " IST",
                "Maximum paper loss budget / entry": riskValid
                  ? money(
                      Math.min(
                        +draft.capital,
                        +draft.per_trade,
                        +draft.daily_remaining,
                      ),
                    )
                  : "Enter valid risk limits",
                Position: "One lot · " + h.contract.lot_size + " units",
                "Trades / day": h.limits.max_trades,
                "Loss cooldown":
                  h.limits.loss_streak +
                  " losses → " +
                  h.limits.cooldown_bars +
                  " bars",
                "Slippage / side": money(+h.slippage),
                "Fee source": h.tariff_source,
              }).map(([k, v]) => (
                <React.Fragment key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </React.Fragment>
              ))}
            </dl>
            <details open>
              <summary>Paper risk limits</summary>
              <small>
                Initial values come from the selected archive. Edits apply to
                this replay and test.
              </small>
              {budgetFields.map(([key, label, meaning, source, example]) => (
                <label className="riskfield" key={key}>
                  <span>
                    {label} (₹)<small>{meaning}</small>
                  </span>
                  <input
                    inputMode="decimal"
                    value={draft[key]}
                    aria-label={label}
                    onChange={(e) =>
                      setDraft({ ...draft, [key]: e.target.value })
                    }
                  />
                  <details>
                    <summary>Learn more</summary>
                    <small>
                      Required INR amount from your {source}. Enter zero or a
                      positive number with up to two decimal places. Example:{" "}
                      {example}. A smaller limit can block a one-lot entry.
                      Enter rupees, not a percentage.
                    </small>
                  </details>
                </label>
              ))}
              {!riskValid && (
                <small role="alert">
                  Enter a nonnegative INR amount in each field, with at most two
                  decimal places.
                </small>
              )}
            </details>
            <p className="help">
              Opening results reveals historical outcomes for this entire range.
              The replay clock stays hidden until you return.
            </p>
            <button className="primary" disabled={!riskValid} onClick={run}>
              Run selected range →
            </button>
          </>
        )}
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <Workspace studio={<Studio />} />,
);
