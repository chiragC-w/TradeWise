import React, { useEffect, useRef, useState } from "react";
import { Grid, type GridRow } from "./Grid";
import { money } from "./types";

type Mark = { price: number; time: string; source: string };
type Plan = { stop: number; target: number; exit_at: string; created: string };
type Position = {
  id: string;
  symbol: string;
  segment: string;
  product: string;
  qty: number;
  entry: number | null;
  expiry: string;
  session: string;
  counts: (number | null)[];
  quality_note: string | null;
  plan: Plan | null;
  mark: Mark | null;
  advice: string;
  trigger: { reason: string; time: string; observation: Mark | null } | null;
  active_alert?: Position["trigger"];
};
type View = {
  as_of: string;
  positions: Position[];
  warning: string | null;
  max_age: number;
  events: {
    position_id: string;
    time: string;
    symbol: string;
    reason: string;
    qty: number;
  }[];
};
const time = (s: string) =>
  new Date(s).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour12: false,
  }) + " IST";
const tips: Record<string, string> = {
  "Set exit plan":
    "Enter your stop, target and latest exit time to begin price checks.",
  "Check price": "Confirm a recent option premium before deciding what to do.",
  Monitor: "The observed premium is inside your plan. Continue monitoring.",
  "Stop reached":
    "Your loss threshold was crossed. Check the current executable quote and review exiting under your plan.",
  "Target reached":
    "Your profit target was reached. Review taking profit at the current executable quote.",
  "Time exit due":
    "Your deadline has passed. Review the open quantity and your planned exit.",
  "Review expiry":
    "Check settlement obligations and your broker’s cutoff before continuing to hold.",
};
const request = window.desk.request;
const eventKey = (r: GridRow) => String(r._rowId);
const eventFormats = {
  "Time (IST)": (value: string | number) => time(String(value)),
};
const ObservationGrid = React.memo(function ObservationGrid({
  events,
}: {
  events: View["events"];
}) {
  const rows = React.useMemo(
    () =>
      events.map((e) => ({
        _rowId: JSON.stringify([e.position_id, e.time, e.reason, e.qty]),
        "Time (IST)": e.time,
        Position: e.symbol,
        Observation: e.reason,
        "Open units": e.qty,
      })),
    [events],
  );
  return (
    <Grid
      label="Recent observations"
      rows={rows}
      formats={eventFormats}
      identify={eventKey}
    />
  );
});
function PositionCard({
  row,
  now,
  fresh,
  demo,
  paid,
  busy,
  submit,
}: {
  row: Position;
  now: number;
  fresh: boolean;
  demo: boolean;
  paid: boolean;
  busy: boolean;
  submit: (route: string, data: Record<string, unknown>) => Promise<boolean>;
}) {
  const [stop, setStop] = useState(""),
    [target, setTarget] = useState(""),
    [deadline, setDeadline] = useState("");
  const [price, setPrice] = useState(""),
    [observed, setObserved] = useState("");
  const timeArg = (s: string) => s + "+05:30";
  const validStop =
    Number(stop) > 0 &&
    row.entry !== null &&
    (row.qty > 0 ? Number(stop) < row.entry : Number(stop) > row.entry);
  const validTarget =
    Number(target) > 0 &&
    row.entry !== null &&
    (row.qty > 0 ? Number(target) > row.entry : Number(target) < row.entry);
  const validTime =
    deadline &&
    Date.parse(timeArg(deadline)) > now &&
    deadline.slice(0, 10) <= row.expiry &&
    (row.product !== "INTRADAY" || deadline.slice(0, 10) === row.session);
  const readingAge = (now - Date.parse(timeArg(observed))) / 1000;
  const validReading =
    Number(price) > 0 &&
    readingAge >= 0 &&
    readingAge <= 30 &&
    (!row.plan ||
      Date.parse(timeArg(observed)) >= Date.parse(row.plan.created));
  const basisReady = Boolean(row.entry) && row.counts.every((n) => n !== null);
  const usableMark =
    row.mark &&
    fresh &&
    now >= Date.parse(row.mark.time) &&
    now - Date.parse(row.mark.time) <= 30000;
  const advice = !fresh
    ? "Refresh positions"
    : row.advice === "Monitor" && !usableMark
      ? "Check price"
      : row.advice;
  return (
    <article className="card wsCard monitorCard">
      <div className="sectionhead">
        <div>
          <h3>{row.symbol}</h3>
          <small>
            {row.segment} · {row.product} · expiry {row.expiry}
          </small>
        </div>
        <strong>
          {row.qty > 0 ? "Long" : "Short"} · {Math.abs(row.qty)} units
        </strong>
      </div>
      <div className={row.trigger ? "wsAlert" : "notice"}>
        <strong>{advice}</strong>
        <p>
          {tips[advice] ??
            "The position snapshot is stale or paused. Refresh before using the plan."}
        </p>
      </div>
      <p>
        Broker cost per unit {row.entry ? money(row.entry) : "unknown"}
        {row.mark && (
          <>
            {" "}
            · Last observed {money(row.mark.price)} at {time(row.mark.time)} (
            {row.mark.source}
            {usableMark ? "" : ", stale"})
          </>
        )}
      </p>
      {usableMark && row.entry && row.mark && (
        <p>
          Gross open P&amp;L at last trade{" "}
          <b>{money((row.mark.price - row.entry) * row.qty)}</b> · before costs
          and spread.
        </p>
      )}
      {row.quality_note && <p role="alert">{row.quality_note}</p>}
      {row.trigger && (
        <p>
          First alert · {row.trigger.reason} · {time(row.trigger.time)}
          {row.trigger.observation &&
            " at " + money(row.trigger.observation.price)}
          .{" "}
          {row.active_alert &&
            row.active_alert.reason !== row.trigger.reason && (
              <>
                Escalated to {row.active_alert.reason} at{" "}
                {time(row.active_alert.time)}
                {row.active_alert.observation &&
                  " at " + money(row.active_alert.observation.price)}
                .
              </>
            )}
        </p>
      )}
      {row.plan ? (
        <p>
          Stop <b>{money(row.plan.stop)}</b> · Target{" "}
          <b>{money(row.plan.target)}</b> · Exit by{" "}
          <b>{time(row.plan.exit_at)}</b>
        </p>
      ) : (
        <details open>
          <summary>Set an exit plan</summary>
          {!basisReady && (
            <p role="status">
              Waiting for Dhan to supply a positive cost basis and both
              execution totals.
            </p>
          )}
          <div className="wsFields">
            {(
              [
                ["Stop premium", stop, setStop, validStop],
                ["Target premium", target, setTarget, validTarget],
              ] as const
            ).map(([label, v, setter, ok]) => (
              <label key={label}>
                {label}
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={v}
                  onChange={(e) => setter(e.target.value)}
                />
                <small>
                  Required INR per option unit from your risk plan. Example{" "}
                  {label.startsWith("Stop")
                    ? row.qty > 0
                      ? "95"
                      : "105"
                    : row.qty > 0
                      ? "110"
                      : "90"}{" "}
                  for a ₹100 entry.
                </small>
                {v && !ok && (
                  <small role="alert">
                    Use a{" "}
                    {label.startsWith("Stop") === row.qty > 0
                      ? "lower"
                      : "higher"}{" "}
                    premium than the broker cost.
                  </small>
                )}
              </label>
            ))}
            <label>
              Latest exit time (IST)
              <input
                type="datetime-local"
                step="1"
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
              />
              <small>
                Required future date and time from your exit plan, through
                expiry. Example 2026-12-01 15:00 IST.
              </small>
              {deadline && !validTime && (
                <small role="alert">
                  {row.product === "INTRADAY"
                    ? "Choose a future time in this position’s current IST session, on or before expiry."
                    : "Choose a future time on or before contract expiry."}
                </small>
              )}
            </label>
          </div>
          <details>
            <summary>Learn more</summary>All three values start empty. Use the
            option premium, not the underlying index. Moving a stop farther away
            allows a larger loss. A closer target or earlier deadline alerts
            sooner. A gap can carry the executable price beyond a stop. Saving
            freezes this plan for the observed position.
          </details>
          <button
            disabled={
              busy ||
              !fresh ||
              !basisReady ||
              !validStop ||
              !validTarget ||
              !validTime
            }
            onClick={() =>
              submit("monitor-plan", {
                id: row.id,
                stop,
                target,
                exit_at: timeArg(deadline),
              })
            }
          >
            Save exit plan
          </button>
        </details>
      )}
      {!demo && !paid && row.plan && (
        <details>
          <summary>Enter a premium from my screen</summary>
          <div className="wsFields">
            <label>
              Last traded premium
              <input
                type="number"
                step="any"
                min="0"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
              />
              <small>INR per unit for this exact option. Example 99.50.</small>
            </label>
            <label>
              Exchange trade time (IST)
              <input
                type="datetime-local"
                step="1"
                value={observed}
                onChange={(e) => setObserved(e.target.value)}
              />
              <small>
                Use the timestamp beside the price. Example 2026-12-01 10:30:05
                IST.
              </small>
            </label>
          </div>
          <details>
            <summary>Learn more</summary>Both inputs are required for a manual
            observation. Enter a positive last-traded premium and its exchange
            time within the past 30 seconds. The system compares it with your
            stop and target. Typing the current clock time for an old tick would
            misstate freshness. Values start empty.
          </details>
          {observed && !validReading && (
            <small role="alert">
              Supply a positive price and a trade from the past 30 seconds.
            </small>
          )}
          <button
            disabled={busy || !fresh || !validReading}
            onClick={async () => {
              if (
                await submit("monitor-mark", {
                  id: row.id,
                  price,
                  observed_at: timeArg(observed),
                })
              ) {
                setPrice("");
                setObserved("");
              }
            }}
          >
            Check this reading
          </button>
        </details>
      )}
    </article>
  );
}

export default function TradeMonitor({
  visible,
  onShow,
}: {
  visible: boolean;
  onShow: () => void;
}) {
  const [mode, setMode] = useState<"idle" | "live" | "demo">("idle"),
    [view, setView] = useState<View | null>(null);
  const [paid, setPaid] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [now, setNow] = useState(Date.now);
  const [step, setStep] = useState(0),
    generation = useRef(0),
    pending = useRef(false);
  useEffect(
    () => () => {
      generation.current++;
    },
    [],
  );
  useEffect(() => {
    if (!visible && mode !== "live") return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [visible, mode]);
  async function run(
    route: string,
    args: Record<string, unknown>,
    fatal: boolean,
  ) {
    if (pending.current) return false;
    const gen = generation.current;
    pending.current = true;
    setBusy(true);
    try {
      const result = await request<View>(route, args);
      if (gen !== generation.current) return false;
      setView(result);
      setError("");
      setNow(Date.now());
      return true;
    } catch (e) {
      if (gen === generation.current) {
        setError(
          String(e instanceof Error ? e.message : e).replace(/^.*?Error: /, ""),
        );
        if (fatal) {
          setMode("idle");
          setView(null);
        }
      }
      return false;
    } finally {
      if (gen === generation.current) {
        pending.current = false;
        setBusy(false);
      }
    }
  }
  useEffect(() => {
    if (mode !== "live") return;
    let alive = true,
      timer: ReturnType<typeof setTimeout>;
    async function tick() {
      if (!alive) return;
      await run("monitor-sync", { paid }, true);
      if (alive) timer = setTimeout(tick, 10000);
    }
    void tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [mode, paid]);
  function pause() {
    generation.current++;
    pending.current = false;
    setBusy(false);
    setMode("idle");
    setError("");
    setView(null);
  }
  async function showDemo(n: number) {
    setMode("demo");
    if (await run("monitor-demo", { step: n }, true)) setStep(n);
  }
  const demo = mode === "demo",
    stamp = demo && view ? Date.parse(view.as_of) : now;
  const fresh = Boolean(
    view &&
    (demo ||
      (mode === "live" &&
        now >= Date.parse(view.as_of) &&
        now - Date.parse(view.as_of) <= view.max_age * 1000)),
  );
  const alerts = view?.positions.filter((p) => p.trigger) ?? [];
  if (!visible)
    return mode === "live" || error ? (
      <div
        className={alerts.length || error ? "wsAlert" : "monitorBar"}
        role="status"
      >
        {error
          ? (mode === "live"
              ? "Trade monitor input needs review · "
              : "Trade monitor paused · ") + error
          : !fresh
            ? "Trade monitor awaiting fresh positions"
            : alerts.length
              ? alerts.map((p) => p.symbol + " · " + p.advice).join(" / ")
              : view?.warning
                ? "Trade monitor · " + view.warning
                : "Trade monitor active · " +
                  (view?.positions.length ?? 0) +
                  " open option positions"}{" "}
        <button onClick={onShow}>View monitor</button>
      </div>
    ) : null;
  return (
    <main className="workmain">
      <div className="eyebrow">
        {demo ? "SYNTHETIC WALKTHROUGH" : "READ-ONLY ACCOUNT"}
      </div>
      <h1>Trade monitor</h1>
      <p>
        Follow open NSE and BSE option positions and get alerts when a saved
        exit rule fires. Review related spread legs together.
      </p>
      <section className="card wsCard">
        <h2>
          {demo
            ? "Practice with an example"
            : mode === "live"
              ? "Monitoring your positions"
              : "Start monitoring"}
        </h2>
        {mode === "idle" && (
          <>
            <label>
              Price source
              <select
                value={paid ? "paid" : "manual"}
                onChange={(e) => setPaid(e.target.value === "paid")}
              >
                <option value="manual">
                  Free · Dhan positions and manual premiums
                </option>
                <option value="paid">
                  Dhan positions and subscribed market quotes
                </option>
              </select>
            </label>
            <details>
              <summary>Learn more</summary>Free is the default and reads
              positions from your connected Dhan account. Enter a recent
              last-traded premium from your screen for price alerts. Subscribed
              quotes refresh automatically after entitlement verification. Last
              trade and executable bid or ask can differ.
            </details>
            <button
              className="primary"
              disabled={busy}
              onClick={() => {
                setError("");
                setMode("live");
              }}
            >
              Start live monitor
            </button>
            <button disabled={busy} onClick={() => showDemo(0)}>
              Try synthetic walkthrough
            </button>
          </>
        )}
        {mode === "live" && (
          <>
            <p>
              Refresh runs every 10 seconds after the previous read, including
              on other workspace tabs. Close the desktop or use STOP to end
              monitoring. Price readings expire after 30 seconds.
            </p>
            <button onClick={pause}>Pause monitoring</button>
          </>
        )}
        {demo && (
          <>
            <p>
              Step {step + 1} of 5. Follow a synthetic position through a price
              change, a partial exit, a stop alert and broker closure.
            </p>
            <button
              disabled={busy || step === 0}
              onClick={() => showDemo(step - 1)}
            >
              Previous observation
            </button>
            <button
              disabled={busy || step === 4}
              onClick={() => showDemo(step + 1)}
            >
              Next observation
            </button>
            <button onClick={pause}>Leave walkthrough</button>
          </>
        )}
        {busy && <small role="status">Checking positions…</small>}
        {view && (
          <small>
            Position snapshot {time(view.as_of)} ·{" "}
            {demo
              ? "Synthetic"
              : paid
                ? "Dhan positions and quotes"
                : "Dhan positions"}
          </small>
        )}
        {error && (
          <p role="alert" className="wsAlert">
            {error}
          </p>
        )}
        {view?.warning && (
          <p role="alert" className="wsAlert">
            {view.warning} Price monitoring requires a fresh reading.
          </p>
        )}
      </section>
      {view && !view.positions.length && (
        <p className="notice">
          No open NSE/BSE option positions in this snapshot.
        </p>
      )}
      {view?.positions.map((row) => (
        <PositionCard
          key={row.id}
          row={row}
          now={stamp}
          fresh={fresh}
          demo={demo}
          paid={paid}
          busy={busy}
          submit={(r, a) => run(r, a, false)}
        />
      ))}
      {view && view.events.length > 0 && (
        <section className="card wsCard">
          <h2>Recent observations</h2>
          <ObservationGrid events={view.events} />
        </section>
      )}
    </main>
  );
}
