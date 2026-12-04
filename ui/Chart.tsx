import { useLayoutEffect, useRef, useState } from "react";
import {
  CandlestickSeries,
  HistogramSeries,
  ColorType,
  CrosshairMode,
  TickMarkType,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
  type Time,
} from "lightweight-charts";
import { Candle, clock, day, num } from "./types";

const up = "#127255",
  down = "#af493a";
const stamp = (bar: Candle) => (Date.parse(bar.time) / 1000) as UTCTimestamp;
const dateAt = (value: unknown) => new Date(Number(value) * 1000).toISOString();
const pricePoint = (bar: Candle) =>
  bar.missing
    ? { time: stamp(bar) }
    : {
        time: stamp(bar),
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
      };
const volumePoint = (bar: Candle) =>
  bar.missing
    ? { time: stamp(bar) }
    : {
        time: stamp(bar),
        value: bar.volume,
        color: bar.close >= bar.open ? "#a6cfc0" : "#e4beb7",
      };

export function Chart({ bars, projection }: { bars: Candle[]; projection?: number | null }) {
  const host = useRef<HTMLDivElement>(null);
  const graph = useRef<{
    chart: IChartApi;
    price: ISeriesApi<"Candlestick">;
    volume: ISeriesApi<"Histogram">;
  } | null>(null);
  const previous = useRef<Candle[]>([]);
  const [hover, setHover] = useState<number | null>(null);
  const selected = (hover == null ? null : bars[hover]) ?? bars.at(-1);
  useLayoutEffect(() => {
    const el = host.current!;
    const chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#445966",
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "#f0f3f5" },
        horzLines: { color: "#e1e7eb" },
      },
      crosshair: { mode: CrosshairMode.Normal },
      localization: {
        locale: "en-IN",
        timeFormatter: (t: Time) =>
          day(dateAt(t)) + " " + clock(dateAt(t)) + " IST",
      },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: "#cfd7dd",
        tickMarkFormatter: (t: Time, type: TickMarkType) =>
          type >= TickMarkType.Time ? clock(dateAt(t)) : day(dateAt(t)),
      },
      rightPriceScale: { borderColor: "#cfd7dd" },
    });
    const price = chart.addSeries(CandlestickSeries, {
      upColor: up,
      downColor: down,
      wickUpColor: up,
      wickDownColor: down,
      borderVisible: false,
    });
    price
      .priceScale()
      .applyOptions({ scaleMargins: { top: 0.08, bottom: 0.24 } });
    const volume = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
      lastValueVisible: false,
      priceLineVisible: false,
    });
    volume
      .priceScale()
      .applyOptions({ scaleMargins: { top: 0.83, bottom: 0 } });
    graph.current = { chart, price, volume };
    chart.subscribeCrosshairMove((e) =>
      setHover(
        e.time !== undefined && e.logical !== undefined
          ? Number(e.logical)
          : null,
      ),
    );
    return () => {
      graph.current = null;
      previous.current = [];
      chart.remove();
    };
  }, []);
  useLayoutEffect(() => {
    const g = graph.current!;
    const old = previous.current;
    // A mounted chart is bound to one immutable archive and selected range.
    if (
      old.length &&
      bars.length === old.length + 1 &&
      old[0].time === bars[0].time &&
      old.at(-1)!.time === bars.at(-2)!.time
    ) {
      g.price.update(pricePoint(bars.at(-1)!));
      g.volume.update(volumePoint(bars.at(-1)!));
    } else {
      g.price.setData(bars.map(pricePoint));
      g.volume.setData(bars.map(volumePoint));
      if (bars.length && !old.length) g.chart.timeScale().fitContent();
      setHover(null);
    }
    previous.current = bars;
  }, [bars]);
  useLayoutEffect(() => {
    const series = graph.current?.price;
    if (!series || projection == null) return;
    const line = series.createPriceLine({price: projection, color: "#7953a4", lineStyle: 2, title: "Next session"});
    return () => series.removePriceLine(line);
  }, [projection]);
  function zoom(factor: number) {
    const scale = graph.current?.chart.timeScale();
    const range = scale?.getVisibleLogicalRange();
    if (range && scale)
      scale.setVisibleLogicalRange({
        from: range.to - Math.max(3, (range.to - range.from) * factor),
        to: range.to,
      });
  }
  return (
    <>
      <div className="ohlc" aria-live="off">
        {selected && !selected.missing ? (
          <>
            <b>{clock(selected.time)} IST</b>
            {(["open", "high", "low", "close"] as const).map((k) => (
              <span key={k}>
                {k[0].toUpperCase()} <b>{num(selected[k])}</b>
              </span>
            ))}
            <span>
              Vol <b>{selected.volume.toLocaleString("en-IN")}</b>
            </span>
          </>
        ) : (
          "Observation unavailable at this time"
        )}
      </div>
      <div
        className="candleChart"
        ref={host}
        role="img"
        aria-label={
          "Completed candle prices and volume through " +
          (bars.length
            ? day(bars.at(-1)!.time) + " " + clock(bars.at(-1)!.time) + " IST"
            : "the replay clock")
        }
      />
      <div className="chartTools">
        <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
          TradingView Lightweight Charts™
        </a>
        <small>Copyright © 2025 TradingView, Inc.</small>
        <div>
          <button aria-label="Zoom out" onClick={() => zoom(1.5)}>
            −
          </button>
          <button aria-label="Zoom in" onClick={() => zoom(2 / 3)}>
            +
          </button>
          <button onClick={() => graph.current?.chart.timeScale().fitContent()}>
            Fit candles
          </button>
        </div>
      </div>
    </>
  );
}
