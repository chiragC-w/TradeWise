export interface Header {
  basis: string;
  volume_source: string;
  id: string;
  source: string;
  synthetic: boolean;
  minutes: number;
  expiry: string;
  times: string[];
  contract: {
    id: string;
    symbol: string;
    venue: string;
    right: string;
    strike: number;
    lot_size: number;
    model: string;
    source: string;
  };
  budget: {
    capital: number | string;
    per_trade: number | string;
    daily_remaining: number | string;
  };
  limits: {
    max_trades: number;
    loss_streak: number;
    cooldown_bars: number;
    max_spread: number;
  };
  max_age_seconds: number;
  tariff_source: string;
  slippage: string | number;
}
export interface Candle {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  missing?: boolean;
}
export interface Decision {
  analysis_unavailable?: boolean;
  signal: string;
  status: string;
  reason: string;
  planned_loss?: number;
  forecast: null | {
    underlying: number;
    bars: number;
    training_samples: number;
  };
  scenarios?: {
    name: string;
    underlying: number;
    iv: number;
    days: number;
    net: number;
  }[];
  iv?: number;
  entry?: number;
  valid_until?: string;
}
export interface Replay {
  quote_health: string;
  bars: Candle[];
  decision: Decision;
  net: number;
  trades: number;
  rule: string;
}
export interface Report {
  unchanged_rmse: number | null;
  mae: number | null;
  net: number;
  drawdown: number;
  rmse: number | null;
  forecasts_scored: number;
  bars: number;
  unresolved: string | null;
  stress: {
    cost: number;
    rule: number;
    baseline: number;
    cash: number;
    rule_open: string | null;
    baseline_open: string | null;
  }[];
  trades: {
    signal_at: string;
    entry_at: string;
    exit_at: string;
    entry: number;
    exit: number;
    units: number;
    net: number;
  }[];
  folds: { start: string; training: number; trades: number; net: number }[];
  receipt: number;
  evidence: string;
  rule: string;
  digest: string;
  range: string[];
  synthetic: boolean;
  source: string;
  config: unknown;
}
export interface Crop {
  header?: string;
  url?: string;
  width?: number;
  height?: number;
  error?: string;
}
declare global {
  interface Window {
    desk: {
      request: <T>(route: string, data?: unknown) => Promise<T>;
      saveReport: (report: Report) => Promise<boolean>;
      select: () => Promise<void>;
      onCrop: (fn: (c: Crop) => void) => () => void;
    };
  }
}
export const clock = (s: string) =>
  new Date(s).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
export const day = (s: string) =>
  new Date(s).toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
export const num = (n: number) =>
  n.toLocaleString("en-IN", {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2,
  });
export const money = (n: number) => "₹" + num(n);
