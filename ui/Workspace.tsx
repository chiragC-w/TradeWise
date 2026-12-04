import { StockReplay } from "./StockReplay";
import DhanCredentials, { type Connection } from "./DhanCredentials";
import React, { useEffect, useRef, useState } from "react";
import { money } from "./types";
import { Grid, type GridRow as Row } from "./Grid";
import { WorkspacePanels } from "./WorkspacePanels";
import TradeMonitor from "./TradeMonitor";

const contractKey = (r: Row) =>
  JSON.stringify([
    r.exchangeSegment ?? r.exchange,
    r.productType,
    r.securityId,
    r.tradingSymbol,
  ]);
const chainKey = (r: Row) => JSON.stringify([r.strike, r.right]);
const rupees = (value: string | number) => money(Number(value));
type Snapshot = { as_of: string; cash: Row; holdings: Row[]; positions: Row[] };
type Status = {
  stopped: boolean;
  snapshot: Snapshot | null;
  instruments: number;
  catalog_at: string | null;
};
type Instrument = {
  symbol: string;
  name: string;
  id: string;
  venue: string;
  kind: string;
  options: boolean;
};
type History = {
  fills: number;
  matches: number;
  open_units: number;
  missing_costs: number;
  gross: number;
  net: number | null;
  groups: Record<
    string,
    Record<string, { matches: number; net: number | null }>
  >;
  flags: Record<
    string,
    { cases: number; eligible: number; examples: string[] }
  >;
};
type Study = {
  regime: string;
  as_of: string;
  first: string;
  bars: number;
  cases: number;
  mean_move_pct: number | null;
  median_move_pct: number | null;
  worst_move_pct: number | null;
  coverage: string;
};
const pages = [
  "Account",
  "Trade monitor",
  "Trade history",
  "Chart replay",
  "Dhan research",
] as const;
type Page = (typeof pages)[number];
const blank = {
  stopped: false,
  snapshot: null,
  instruments: 0,
  catalog_at: null,
};
const inr = (v: number | null) => (v === null ? "Unknown" : money(v));
const localTime = (s: string) =>
  new Date(s).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST";
const fillsHeader =
  "id,segment,product,contract,symbol,stock,time,side,units,price,charges,right,expiry,setup,planned_exit,target,day_limit,cooldown_minutes";
function download(header: string) {
  const url = URL.createObjectURL(
    new Blob([header + "\r\n"], { type: "text/csv" }),
  );
  const el = document.createElement("a");
  el.href = url;
  el.download = "tradewise-trade-history.csv";
  el.click();
  setTimeout(() => URL.revokeObjectURL(url), 500);
}
function Workspace({ studio }: { studio: React.ReactNode }) {
  const [session, setSession] = useState({ version: 0, connection: null as Connection | null });
  return <AccountWorkspace key={session.version} studio={studio} connection={session.connection}
    changed={connection => setSession(old => ({version: old.version + 1, connection}))} />;
}
function AccountWorkspace({studio, connection, changed}: {
  studio: React.ReactNode; connection: Connection | null; changed: (next: Connection) => void;
}) {
  const [page, setPage] = useState<Page>("Account"),
    [status, setStatus] = useState<Status>(blank),
    [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [hist, setHist] = useState<History | null>(null),
    [group, setGroup] = useState("stock");
  const [query, setQuery] = useState(""),
    [items, setItems] = useState<Instrument[]>([]),
    [selected, pick] = useState<Instrument | null>(null);
  const [chart, setChart] = useState(""),
    [start, setStart] = useState(""),
    [end, setEnd] = useState("");
  const [ban, setBan] = useState<File | null>(null),
    [actions, setActions] = useState<File | null>(null),
    [asOf, setAsOf] = useState("");
  const [restriction, setRestriction] = useState<{
    ban: string;
    actions: string;
    events: Row[];
  } | null>(null);
  const [paid, setPaid] = useState(false),
    [study, setStudy] = useState<Study | null>(null),
    [chain, setChain] = useState<{
      received: string;
      health: string[];
      expiry: string;
      spot: number;
      rows: Row[];
    } | null>(null);
  const [archive, setArchive] = useState<{ title: string } | null>(null);
  const [evidence, setEvidence] = useState<{
    as_of: string;
    regime: string;
    cases: number;
    sessions: number;
    win_rate: number | null;
    longest_loss_streak: number;
    interval: number[] | null;
    iv_percentile: number | null;
    theta_pct_per_day: number | null;
    metrics: Row[];
    evidence: string;
  } | null>(null);
  useEffect(() => {
    const handle = (e: Event) => {
      setArchive((e as CustomEvent).detail);
      setEvidence(null);
      setPage("Dhan research");
    };
    window.addEventListener("paid-chart-selection", handle);
    return () => window.removeEventListener("paid-chart-selection", handle);
  }, []);
  const generation = useRef(0);
  const request = window.desk.request;
  useEffect(
    () =>
      window.desk.onCrop((c) => {
        if (status.stopped) setError("Resume the workspace before selecting a chart.");
        else if (c.error || c.url) setPage("Chart replay");
      }),
    [status.stopped],
  );
  function message(e: unknown) {
    return String(e instanceof Error ? e.message : e).replace(
      /^.*?Error: /,
      "",
    );
  }
  async function action(task: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  async function refresh() {
    setStatus(await request<Status>("status"));
    setReady(true);
  }
  useEffect(() => {
    void action(refresh);
  }, []);
  useEffect(() => {
    if (page === "Trade history")
      void action(async () => setHist(await request<History>("history")));
  }, [page]);
  useEffect(() => {
    if (!status.instruments) return;
    let live = true;
    const timer = setTimeout(
      () =>
        request<{ items: Instrument[] }>("symbols", { query })
          .then((x) => {
            if (live) setItems(x.items);
          })
          .catch((e) => {
            if (live) setError(message(e));
          }),
      150,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, status.catalog_at]);
  function changePage(p: Page) {
    if (p !== "Chart replay") window.dispatchEvent(new Event("hide-replay"));
    setPage(p);
    setError("");
  }
  function clearResearch() {
    setStudy(null);
    setChain(null);
    generation.current++;
  }
  function choose(row: Instrument) {
    pick(row);
    setChart("");
    setRestriction(null);
    clearResearch();
  }
  const datesOk = Boolean(start && end && start <= end);
  const disabled = busy || status.stopped || !ready;
  async function latch() {
    const stop = !status.stopped;
    if (stop) {
      generation.current++;
      setPaid(false);
      setStudy(null);
      setChain(null);
      setEvidence(null);
    }
    try {
      const r = await request<{ stopped: boolean }>(stop ? "stop" : "resume");
      setStatus((s) => ({ ...s, ...r }));
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }
  const dates = (
    <div className="fieldrow">
      {(["From", "Through"] as const).map((label, i) => (
        <label key={label}>
          {label}
          <input
            type="date"
            aria-label={label}
            value={i === 0 ? start : end}
            onChange={(e) => {
              (i === 0 ? setStart : setEnd)(e.target.value);
              clearResearch();
            }}
          />
        </label>
      ))}
      <span className="help">
        Required IST dates, up to 91 calendar dates. Example 2026-02-01 through
        2026-02-28.
        <details>
          <summary>Learn more</summary>Use dates from the chart or statement. A
          wider range includes more sessions. Future days and reversed dates are
          invalid. Both dates start empty.
        </details>
      </span>
    </div>
  );
  const picker = (
    <section className="card wsCard">
      <h2>Find an instrument</h2>
      <p>Search the NSE and BSE instruments in Dhan’s public master.</p>
      <button
        disabled={disabled}
        onClick={() =>
          action(async () => {
            await request("catalog");
            pick(null);
            clearResearch();
            await refresh();
          })
        }
      >
        Refresh instrument list
      </button>
      {status.catalog_at && (
        <small>
          Received {localTime(status.catalog_at)} ·{" "}
          {status.instruments.toLocaleString()} instruments
        </small>
      )}
      <label>
        Symbol or company
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Example: NIFTY"
          disabled={!status.instruments}
        />
      </label>
      <details>
        <summary>Learn more</summary>Optional text or security ID from the chart
        legend. Leaving it blank shows the first 60 matches. Match both exchange
        and symbol before using a chart.
      </details>
      <div className="tickerlist">
        {items.map((r) => (
          <button
            key={r.venue + r.id}
            aria-pressed={selected?.id === r.id && selected.venue === r.venue}
            onClick={() => choose(r)}
          >
            <b>{r.symbol}</b> {r.venue} ·{" "}
            {r.options ? "Options listed" : "Analysis only"}
          </button>
        ))}
      </div>
      {selected && (
        <>
          <p className="notice">
            {selected.symbol} · {selected.venue} · {selected.kind}. NO TRADE
            pending liquidity, exchange ban, corporate-action and risk checks.
          </p>
          <details>
            <summary>Check exchange reports</summary>
            <p>
              Check the current NSE ban report and upcoming equity corporate
              actions. Supply a dated exchange CSV when a feed is unavailable.
              The report shows the effective session. Incomplete coverage keeps
              advice at NO TRADE.
            </p>
            <label>
              Current NSE F&amp;O ban report
              <input
                type="file"
                accept=".csv"
                disabled={selected.venue !== "NSE"}
                onChange={(e) => {
                  setBan(e.target.files?.[0] ?? null);
                  setRestriction(null);
                }}
              />
            </label>
            <small>
              Optional NSE daily CSV, for example fo_secban_02112026.csv.
              Preserve its published filename and session date.
            </small>
            <label>
              Corporate actions CSV
              <input
                type="file"
                accept=".csv"
                onChange={(e) => {
                  setActions(e.target.files?.[0] ?? null);
                  setRestriction(null);
                }}
              />
            </label>
            <label>
              Corporate report retrieval date
              <input
                type="date"
                value={asOf}
                onChange={(e) => {
                  setAsOf(e.target.value);
                  setRestriction(null);
                }}
              />
            </label>
            <small>
              Use today’s exchange export covering the next 30 days, with symbol
              or scrip code and ex-date. Example date 2026-11-02. The ex-date
              differs from the record date.
            </small>
            <button
              disabled={
                disabled ||
                (selected.venue !== "NSE" && !actions) ||
                Boolean(actions && !asOf)
              }
              onClick={() =>
                action(async () => {
                  if (Math.max(ban?.size || 0, actions?.size || 0) > 3000000)
                    throw Error("Choose reports under 3 MB.");
                  setRestriction(
                    await request("restrictions", {
                      key: selected.venue + ":" + selected.id,
                      chart: selected.symbol,
                      ban: selected.venue === "NSE" ? await ban?.text() : null,
                      ban_name: ban?.name,
                      actions: await actions?.text(),
                      actions_as_of: asOf,
                      fetch: true,
                    }),
                  );
                })
              }
            >
              Check selected symbol
            </button>
            {restriction && (
              <>
                <p>
                  Ban status · {restriction.ban}
                  <br />
                  Corporate actions · {restriction.actions}
                </p>
                {restriction.events.length > 0 && (
                  <Grid rows={restriction.events} />
                )}
              </>
            )}
          </details>
        </>
      )}
    </section>
  );
  return (
    <>
      <nav className="workspaceNav" aria-label="Workspace">
        <strong className="deskBrand">
          <span className="mark" aria-hidden="true">
            ∿
          </span>
          TradeWise
        </strong>
        {pages.map((p) => (
          <button
            key={p}
            aria-current={page === p ? "page" : undefined}
            onClick={() => changePage(p)}
          >
            {p}
          </button>
        ))}
        <button className="stop" disabled={!ready} onClick={latch}>
          {status.stopped ? "Resume workspace" : "STOP"}
        </button>
      </nav>
      {error && (
        <p role="alert" className="wsAlert">
          {error}
        </p>
      )}
      {status.stopped && (
        <p role="status" className="wsAlert">
          Workspace stopped. Broker reads and replay are paused.
        </p>
      )}
      {ready && !status.stopped && (
        <div hidden={page !== "Chart replay"}><StockReplay studio={studio} visible={page === "Chart replay"} /></div>
      )}
      {ready && !status.stopped && (
        <TradeMonitor
          visible={page === "Trade monitor"}
          onShow={() => changePage("Trade monitor")}
        />
      )}
      {page !== "Chart replay" && page !== "Trade monitor" && (
        <main className="workmain">
          <div className="eyebrow">PAPER WORKSPACE</div>
          {page === "Account" && (
            <>
              <h1>Account overview</h1>
              <DhanCredentials initial={connection} disabled={disabled} stopped={status.stopped} changed={changed} />
              <WorkspacePanels id="account">
                <section className="card wsCard">
                  <h2>Dhan account</h2>
                  <p>
                    {status.snapshot
                      ? "Saved snapshot · " + localTime(status.snapshot.as_of)
                      : "Connect to see your funds, positions and holdings."}
                  </p>
                  <button
                    className="primary"
                    disabled={disabled}
                    onClick={() =>
                      action(async () => {
                        await request("account");
                        await refresh();
                      })
                    }
                  >
                    Refresh account
                  </button>
                  {status.snapshot && (
                    <>
                      <h3>Funds and margin · INR</h3>
                      <Grid rows={[status.snapshot.cash]} />
                      <h3>Open positions</h3>
                      <Grid
                        label="Open positions"
                        identify={contractKey}
                        rows={status.snapshot.positions.filter(
                          (r) => Number(r.netQty) !== 0,
                        )}
                      />
                      <h3>Holdings</h3>
                      <Grid
                        label="Holdings"
                        identify={contractKey}
                        rows={status.snapshot.holdings}
                      />
                    </>
                  )}
                </section>
                {picker}
              </WorkspacePanels>
            </>
          )}
          {page === "Trade history" && (
            <>
              <h1>Trade history</h1>
              <WorkspacePanels id="history">
                <section className="card wsCard">
                  <h2>Import executions</h2>
                  <p>
                    Start with a flat opening inventory for each contract and
                    product. Include both sides of every closed trade.
                  </p>
                  <button onClick={() => download(fillsHeader)}>
                    Download CSV headings
                  </button>
                  <label>
                    Statement CSV
                    <input
                      type="file"
                      accept=".csv,text/csv"
                      disabled={disabled}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (f)
                          void action(async () => {
                            if (f.size > 7000000)
                              throw Error("Choose a CSV under 7 MB.");
                            setHist(
                              await request<History>("history-csv", {
                                csv: await f.text(),
                              }),
                            );
                          });
                      }}
                    />
                  </label>
                  <details>
                    <summary>Learn more about statement columns</summary>Import
                    local fills or the Dhan history column format. Use one
                    execution per row, actual units, INR per unit and total
                    charges per execution. Example time
                    2026-02-02T10:00:00+05:30. Blank charges leave net P&amp;L
                    unknown. Stock, right, expiry, setup and pre-entry plan
                    fields enrich the breakdowns. Keep execution identifiers
                    consistent across imports. No file is preselected.
                  </details>
                  <h3>Read from Dhan</h3>
                  {dates}
                  <button
                    disabled={disabled || !datesOk}
                    onClick={() =>
                      action(async () =>
                        setHist(
                          await request<History>("history-fetch", {
                            start,
                            end,
                          }),
                        ),
                      )
                    }
                  >
                    Fetch trade history
                  </button>
                </section>
                <section className="card wsCard">
                  <h2>Realised P&amp;L</h2>
                  {hist ? (
                    <>
                      <strong className="bigNumber">{inr(hist.net)}</strong>
                      <p>
                        {hist.fills} fills · {hist.matches} FIFO matches ·{" "}
                        {hist.open_units} unmatched units · {hist.missing_costs}{" "}
                        matches missing costs
                      </p>
                      <label>
                        Group matches by
                        <select
                          value={group}
                          onChange={(e) => setGroup(e.target.value)}
                        >
                          {Object.keys(hist.groups).map((k) => (
                            <option key={k}>{k}</option>
                          ))}
                        </select>
                      </label>
                      <Grid
                        formats={{ "Net INR": rupees }}
                        rows={Object.entries(hist.groups[group] ?? {}).map(
                          ([k, v]) => ({
                            [group]: k,
                            matches: v.matches,
                            "Net INR": v.net,
                          }),
                        )}
                      />
                    </>
                  ) : (
                    <p>Loading history…</p>
                  )}
                </section>
              </WorkspacePanels>
              {hist && (
                <section className="card wsCard">
                  <h2>Behaviour evidence</h2>
                  <p>
                    Counts describe observed executions. A quick re-entry cannot
                    establish intent. Risk ceilings stay fixed.
                  </p>
                  <Grid
                    rows={Object.entries(hist.flags).map(([pattern, f]) => ({
                      pattern,
                      observed: f.cases,
                      eligible: f.eligible,
                      interpretation:
                        f.eligible < 20
                          ? "INSUFFICIENT EVIDENCE"
                          : "Descriptive count only",
                      evidence:
                        f.examples.join(" · ") || "Insufficient evidence",
                    }))}
                  />
                </section>
              )}
            </>
          )}
          {page === "Dhan research" && (
            <>
              <h1>Dhan chart research</h1>
              <WorkspacePanels id="research">
                <section className="card wsCard">
                  <h2>Data subscription</h2>
                  <p>
                    The free workspace runs independently. Dhan research
                    requires an active Dhan data plan and a current token.
                  </p>
                  <button
                    disabled={disabled}
                    onClick={() =>
                      action(async () => {
                        setPaid(false);
                        clearResearch();
                        setPaid(
                          (await request<{ paid: boolean }>("paid-check")).paid,
                        );
                      })
                    }
                  >
                    Check Dhan access
                  </button>
                  <p className="notice">
                    {paid
                      ? "Access verified. Each data request rechecks your entitlement."
                      : "Paid research locked."}
                  </p>
                </section>
                {picker}
              </WorkspacePanels>
              <section className="card wsCard">
                <h2>Matched option outcomes</h2>
                <p>
                  {archive?.title ||
                    "Open a recorded option archive in Chart replay and select the clock you want to study."}
                </p>
                <button
                  disabled={disabled || !paid || !archive}
                  onClick={() =>
                    action(async () => {
                      const g = generation.current;
                      const result = await request<
                        NonNullable<typeof evidence>
                      >("paid-matches", archive);
                      if (g === generation.current) setEvidence(result);
                    })
                  }
                >
                  Match earlier paper setups
                </button>
                {evidence && (
                  <>
                    <p>
                      HISTORICAL · {evidence.cases} resolved matches over{" "}
                      {evidence.sessions} sessions · {evidence.regime}
                    </p>
                    <Grid rows={evidence.metrics} />
                    <p>
                      Percentages use starting paper capital. Win rate{" "}
                      {evidence.win_rate?.toFixed(1) ?? "unknown"}% · longest
                      losing streak {evidence.longest_loss_streak}.
                      Session-bootstrap 95% expectancy interval{" "}
                      {evidence.interval?.map(money).join(" to ") ??
                        "unavailable with fewer than 20 sessions"}
                      .
                    </p>
                    <p>
                      Prior IV percentile{" "}
                      {evidence.iv_percentile?.toFixed(1) ?? "unknown"} · theta
                      as % of premium per day{" "}
                      {evidence.theta_pct_per_day?.toFixed(2) ?? "unknown"}.
                    </p>
                    {evidence.iv_percentile !== null &&
                      evidence.iv_percentile >= 80 && (
                        <p>
                          High relative IV. The current reading is at or above
                          the 80th percentile of earlier usable quotes in this
                          range.
                        </p>
                      )}
                    {evidence.theta_pct_per_day !== null &&
                      evidence.theta_pct_per_day <= -5 && (
                        <p>
                          Steep modelled time decay. One calendar day costs at
                          least 5% of the premium with other inputs held
                          constant.
                        </p>
                      )}
                    <p>{evidence.evidence}</p>
                  </>
                )}
              </section>
              <section className="card wsCard">
                <h2>Research this chart</h2>
                <label>
                  Symbol on selected chart
                  <input
                    value={chart}
                    onChange={(e) => {
                      setChart(e.target.value);
                      clearResearch();
                    }}
                    placeholder={
                      selected?.symbol || "Select an instrument above"
                    }
                  />
                </label>
                <small>
                  Required exact symbol from the chart legend on the selected
                  exchange. Example NIFTY. A mismatch blocks research. No
                  default.
                </small>
                {dates}
                <button
                  className="primary"
                  disabled={
                    disabled ||
                    !paid ||
                    !datesOk ||
                    !selected ||
                    chart.trim().toUpperCase() !== selected.symbol.toUpperCase()
                  }
                  onClick={() =>
                    action(async () => {
                      clearResearch();
                      const g = generation.current;
                      const v = await request<Study>("paid-chart", {
                        key: selected!.venue + ":" + selected!.id,
                        chart,
                        start,
                        end,
                      });
                      if (g === generation.current) setStudy(v);
                    })
                  }
                >
                  Find historical matches
                </button>
                <button
                  disabled={
                    disabled ||
                    !paid ||
                    !selected?.options ||
                    chart.trim().toUpperCase() !== selected.symbol.toUpperCase()
                  }
                  onClick={() =>
                    action(async () => {
                      const g = generation.current;
                      const v = await request<{
                        expiry: string;
                        received: string;
                        health: string[];
                        spot: number;
                        rows: Row[];
                      }>("paid-chain", {
                        key: selected!.venue + ":" + selected!.id,
                        chart,
                      });
                      if (g === generation.current) setChain(v);
                    })
                  }
                >
                  Read option chain
                </button>
                {study && (
                  <>
                    <h3>Historical underlying returns</h3>
                    <p>
                      {study.regime} · {study.first} through {study.as_of} ·{" "}
                      {study.bars} completed candles
                    </p>
                    <Grid
                      rows={[
                        {
                          "Matched cases": study.cases,
                          "Average next session %": study.mean_move_pct,
                          "Median %": study.median_move_pct,
                          "Worst %": study.worst_move_pct,
                        },
                      ]}
                    />
                    <p>INSUFFICIENT EVIDENCE · {study.coverage}</p>
                  </>
                )}
                {chain && (
                  <>
                    <h3>Option chain · {chain.expiry}</h3>
                    <p>
                      Underlying {inr(chain.spot)} · Dhan snapshot received{" "}
                      {localTime(chain.received)}.
                    </p>
                    <p>{chain.health.join(" ")} NO TRADE.</p>
                    <Grid
                      label="Option chain"
                      identify={chainKey}
                      rows={chain.rows}
                    />
                  </>
                )}
              </section>
            </>
          )}
          {busy && <p role="status">Working…</p>}
        </main>
      )}
    </>
  );
}
export default Workspace;
