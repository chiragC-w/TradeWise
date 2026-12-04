import React, { useEffect, useRef, useState } from "react";
import { Chart } from "./Chart";
import { type Candle, day, money } from "./types";

export const OfflineReplayActive = React.createContext(true);

type Stock = { id: string; symbol: string; venue: string; name: string };
type Bar = Candle & { projection?: number; cases?: number };
const key = (s: Stock) => s.venue + ":" + s.id;
const request = window.desk.request;

export function StockReplay({
  studio,
  visible,
}: {
  studio: React.ReactNode;
  visible: boolean;
}) {
  const [stock, setStock] = useState<Stock | null>(null);
  const [query, search] = useState("");
  const [items, setItems] = useState<Stock[]>([]);
  const [version, refresh] = useState(0);
  const [notice, setNotice] = useState("");
  const [attempt, retry] = useState(0);
  const [bars, setBars] = useState<Bar[]>([]);
  const [error, setError] = useState("");
  const [cursor, move] = useState(0);
  const [playing, play] = useState(false);
  const intent = useRef(0);
  const catalog = useRef<Promise<unknown> | null>(null);
  function ensureCatalog(force = false) {
    if (!catalog.current || force)
      catalog.current = (async () => {
        const status = await request<{ catalog_at: string | null }>("status");
        if (
          force ||
          !status.catalog_at ||
          Date.now() - Date.parse(status.catalog_at) > 86400000
        )
          await request("catalog");
      })().catch((e) => {
        catalog.current = null;
        throw e;
      });
    return catalog.current;
  }
  function choose(s: Stock | null) {
    intent.current++;
    setStock(s);
    setBars([]);
    move(0);
    play(false);
    setError("");
    setNotice("");
    retry((n) => n + 1);
  }
  useEffect(() => {
    if (!visible) {
      play(false);
      return;
    }
    let active = true;
    const timer = setTimeout(async () => {
      try {
        await ensureCatalog();
        const result = await request<{ items: Stock[] }>("symbols", { query });
        if (active) setItems(result.items);
      } catch (e) {
        if (active) setNotice(String(e));
      }
    }, 200);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [visible, query, version]);
  useEffect(() => {
    const unsubscribe = window.desk.onCrop(async (c) => {
      const token = ++intent.current;
      play(false);
      if (!c.url || !c.header) {
        setNotice(
          c.error || "No readable stock header. Search by company or symbol.",
        );
        return;
      }
      try {
        await ensureCatalog();
        const { match } = await request<{ match: Stock | null }>(
          "identify-stock",
          { header: c.header },
        );
        if (token !== intent.current) return;
        if (match) {
          choose(match);
          search(match.symbol);
          setNotice("Selected from screen header.");
        } else
          setNotice(
            "No unique stock match. Search by symbol and choose the exchange.",
          );
      } catch (e) {
        if (token === intent.current) setNotice(String(e));
      }
    });
    return () => {
      intent.current++;
      unsubscribe();
    };
  }, []);
  useEffect(() => {
    if (!stock) return;
    let active = true;
    request<{ bars: Bar[] }>("stock-replay", {
      key: key(stock),
      chart: stock.symbol,
    })
      .then(({ bars }) => {
        if (active) {
          setBars(bars);
          move(Math.min(15, bars.length - 1));
        }
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
    };
  }, [stock, attempt]);
  useEffect(() => {
    if (!playing) return;
    if (cursor >= bars.length - 1) {
      play(false);
      return;
    }
    const id = setTimeout(() => move(cursor + 1), 700);
    return () => clearTimeout(id);
  }, [cursor, playing, bars]);
  const current = bars[cursor];
  const choices =
    stock && !items.some((s) => key(s) === key(stock))
      ? [stock, ...items]
      : items;
  return (
    <div className="stockLayout">
      <aside className="card stockSide">
        <h2>Replay stock</h2>
        <label>
          Search stocks
          <input
            type="search"
            value={query}
            placeholder="Symbol or company"
            onChange={(e) => {
              intent.current++;
              search(e.target.value);
            }}
          />
        </label>
        <label>
          Instrument
          <select
            value={stock ? key(stock) : ""}
            onChange={(e) =>
              choose(choices.find((s) => key(s) === e.target.value) ?? null)
            }
          >
            <option value="">Offline chart archives</option>
            {choices.map((s) => (
              <option key={key(s)} value={key(s)}>
                {s.symbol} · {s.venue}
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={async () => {
            try {
              await ensureCatalog(true);
              setNotice("");
              refresh((v) => v + 1);
            } catch (e) {
              setNotice(String(e));
            }
          }}
        >
          Refresh stock list
        </button>
        <small>
          Dhan daily history requires data access. Include the symbol and
          exchange in a screen snip.
        </small>
        {notice && <p role="status">{notice}</p>}
      </aside>
      <div className="stockCenter">
        {stock && (
          <main>
            <div className="top">
              <div>
                <h1>{stock.symbol}</h1>
                <p>{stock.venue} · Dhan daily replay</p>
              </div>
              <button
                onClick={() =>
                  window.desk.select().catch((e) => setNotice(String(e)))
                }
              >
                Select screen chart
              </button>
            </div>
            {error ? (
              <p role="alert">
                {error}{" "}
                <button onClick={() => choose(stock)}>Retry history</button>
              </p>
            ) : !current ? (
              <p role="status">Loading daily candles…</p>
            ) : (
              <section className="card wsCard">
                <h2>{day(current.time)}</h2>
                <Chart
                  bars={bars.slice(0, cursor + 1)}
                  projection={current.projection}
                />
                <label>
                  Replay session
                  <input
                    type="range"
                    min={0}
                    max={bars.length - 1}
                    value={cursor}
                    onChange={(e) => {
                      play(false);
                      move(Number(e.target.value));
                    }}
                  />
                </label>
                <button
                  disabled={bars.length < 2}
                  onClick={() => {
                    if (cursor === bars.length - 1) move(0);
                    play(!playing);
                  }}
                >
                  {playing ? "Pause" : "Play replay"}
                </button>
                <p>
                  {current.projection != null
                    ? "Next-session projection " +
                      money(current.projection) +
                      " · median return from " +
                      current.cases +
                      " earlier matching sessions."
                    : "Projection unavailable until earlier matching sessions are available."}
                </p>
              </section>
            )}
          </main>
        )}
        <div hidden={!!stock}>
          <OfflineReplayActive.Provider value={!stock}>
            {studio}
          </OfflineReplayActive.Provider>
        </div>
      </div>
    </div>
  );
}
