// Shapes returned by the FastAPI backend (backend/app/api/routes). Kept in one place so a renamed
// field is one edit and one type error, not a blank cell somewhere on a page.

type Num = number | null;

export interface Metric {
  symbol: string;
  day: string;
  kind: "stock" | "sme" | "etf";
  name: string;
  industry: string;
  underlying: string;
  asset_class: string;
  close: number;
  change_1d: Num;
  ret_1w: Num;
  ret_1m: Num;
  ret_3m: Num;
  ret_6m: Num;
  ret_1y: Num;
  sma20: Num;
  sma50: Num;
  sma200: Num;
  rsi: Num;
  atr_pct: Num;
  vol_1y: Num;
  max_dd: Num;
  beta: Num;
  from_high: Num;
  from_high_20d: Num;
  rs: Num;
  volume_ratio: Num;
  deliv_pct: Num;
  deliv_ratio: Num;
  turnover_cr: Num;
  pe: Num;
  pe_rel: Num;
  mcap_cr: Num;
  surveillance: string;
  fno: boolean;
  intraday: Num;
  swing: Num;
  short_term: Num;
  long_term: Num;
}

export type ScreenName = "intraday" | "swing" | "short_term" | "long_term";

export interface Screen {
  name: ScreenName;
  label: string;
  holding: string;
  gates: string[];
  factors: string[];
}

export interface StockPage {
  rows: Metric[];
  total: number;
  page: number;
  pages: number;
  size: number;
  industries: string[];
}

/** One of the 750 largest stocks, each in one sector. */
export type HeatStock = Pick<Metric, "symbol" | "name" | "industry" | "close" | "change_1d" | "ret_1w" | "ret_1m" | "ret_3m" | "ret_1y" | "mcap_cr">;

/** `premium`: the price over the fund's own NAV, in percent, both of `nav_day`. */
export type Etf = Metric & { most_traded: boolean; premium: Num; nav_day: string | null };

export interface IndexRow {
  name: string;
  close: number;
  change_pct: Num;
  pe: Num;
  pb: Num;
  ret_1w: Num;
  ret_1m: Num;
  ret_3m: Num;
  ret_1y: Num;
  history: { day: string; close: number }[];
}

export type Mover = Pick<Metric, "symbol" | "name" | "close" | "change_1d"> & { volume_ratio?: Num; turnover_cr?: number };

export type Lean = "bullish" | "bearish" | "mixed";
export type Phase = "leading" | "weakening" | "improving" | "lagging";

/** How often a rise followed days that read the same, beside any day. */
export interface PastRecord {
  cases: number;
  up_pct: number;
  any_pct: number;
  sessions: number;
}

export interface ExpectedRange {
  sessions: number;
  points: number;
  low: number;
  high: number;
  held_pct: Num;
  cases: number;
}

export interface Sector extends IndexRow {
  phase: Phase | null;
  lean: Lean;
  reading: string;
  /** Here a rise is against the Nifty. */
  record: PastRecord | null;
  stocks: number;
  /** Stocks old enough to have a 50-day average, and those above it. */
  measured: number;
  above_50d: number;
  up: number;
  down: number;
  busy: number;
}

export type SectorMember = Metric & { trend: "uptrend" | "pullback" | "recovering" | "downtrend" | null; sector_beta: Num; vs_sector: Num };

/** `listed`: whether NSE says which stocks are in it. */
export type SectorDetail = Sector & { day: string; listed: boolean; expected_range: ExpectedRange[]; members: SectorMember[] };

export interface Deal {
  day: string;
  kind: "bulk" | "block";
  idx: number;
  symbol: string;
  client: string;
  side: "buy" | "sell";
  qty: number;
  price: number;
}

export interface Participant {
  day: string;
  who: string;
  fut_index_long: number;
  fut_index_short: number;
  fut_stock_long: number;
  fut_stock_short: number;
  call_index_long: number;
  call_index_short: number;
  put_index_long: number;
  put_index_short: number;
}

export interface Insight {
  key: "breadth" | "trend" | "sectors" | "cash" | "futures" | "options" | "strength" | "volume";
  title: string;
  lean: Lean;
  reading: string;
  /** What Nifty did after days that read the same, beside any day. Null: not tested, or too few. */
  record: PastRecord | null;
}

export interface MarketData {
  day: string;
  insights: Insight[];
  expected_range: ExpectedRange[];
  indices: IndexRow[];
  sectors: IndexRow[];
  breadth: { advances: number; declines: number; above_200d_pct: Num; at_high: number; stocks: number };
  gainers: Mover[];
  losers: Mover[];
  /** The most volume against its own 20-day average, by which way the price went. */
  active_up: Mover[];
  active_down: Mover[];
  pre_open: { day: string; up: number; down: number; gainers: Mover[]; losers: Mover[] } | null;
  cash_flows: { day: string; who: string; buy_cr: number; sell_cr: number; net_cr: number }[];
  participants: Participant[];
  /** Longs as a percentage of open index futures, oldest day first. */
  participant_history: ({ day: string } & Partial<Record<"FII" | "DII" | "Pro" | "Client", Num>>)[];
  deals: Deal[];
}

export type Market = MarketData | { day: null };

export interface TapeItem {
  name: string;
  close: number;
  change_pct: Num;
}

export interface FnoDay {
  symbol: string;
  day: string;
  spot: number;
  lot: number;
  fut_close: Num;
  fut_change_pct: Num;
  fut_oi: number;
  fut_oi_change_pct: Num;
  call_oi: number;
  put_oi: number;
  pcr: Num;
  expiry: string | null;
  max_pain: Num;
  atm_iv: Num;
}

export type FnoRow = FnoDay & { iv_percentile: Num; buildup: string };

export interface DailyBar {
  day: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface SecurityDetail {
  symbol: string;
  insights: Insight[];
  expected_range: ExpectedRange[];
  sectors: Pick<Sector, "name" | "phase" | "lean" | "reading" | "ret_1m">[];
  /** Strategy indices that hold it. */
  strategies: string[];
  short_sale: { day: string; qty: number } | null;
  pre_open: { day: string; price: number; change_pct: number } | null;
  metric: Metric | null;
  bars: DailyBar[];
  actions: { symbol: string; ex_date: string; subject: string }[];
  meetings: { symbol: string; day: string; purpose: string }[];
  deals: Deal[];
  fno: FnoDay | null;
}

export interface OptionSide {
  close: number;
  oi: number;
  oi_change: number;
  volume: number;
}

export interface OptionChain {
  symbol: string;
  day: string;
  spot: number;
  lot: number;
  expiry: string;
  expiries: string[];
  pcr: Num;
  max_pain: Num;
  atm_iv: Num;
  futures: { expiry: string; close: number; oi: number; oi_change: number }[];
  strikes: { strike: number; call?: OptionSide; put?: OptionSide }[];
}

export interface Mix {
  volatility: number;
  return: number;
  max_dd: number;
}

export interface Diversification {
  from: string;
  to: string;
  sessions: number;
  holdings: {
    symbol: string;
    name: string;
    kind: string;
    group: string;
    volatility: number;
    return: number;
    equal_weight: number;
    risk_weight: number;
  }[];
  correlation: number[][];
  too_similar: { a: string; b: string; correlation: number }[];
  equal: Mix;
  risk_weighted: Mix;
  average_volatility: number;
}

export type BucketName = "etf" | "long_term" | "short_term" | "swing" | "intraday" | "options";
export type HoldingKind = "share" | "future" | "call" | "put";

export interface Bucket {
  name: BucketName;
  label: string;
  review: string;
  derivatives: boolean;
  target: number;
  actual: number;
  deposited: number;
  budget: number;
  value: number;
  room: number;
  pnl: number;
  positions: number;
  trade_risk: Num;
}

export interface Position {
  id: number;
  bucket: BucketName;
  kind: HoldingKind;
  symbol: string;
  expiry: string | null;
  strike: Num;
  side: "buy" | "sell";
  qty: number;
  price: number;
  day: string;
  stop: Num;
  target: Num;
  exit_price: Num;
  exit_day: string | null;
  charges: number;
  used: number;
  value: number;
  last: Num;
  pnl: Num;
  pnl_pct: Num;
  risk: Num;
}

export type OpenPosition = Position & { industry: string; change_1d: Num };

export interface Portfolio {
  day: string | null;
  deposited: number;
  deposits: { id: number; day: string; amount: number; split: Partial<Record<BucketName, number>> }[];
  total: number;
  cash: number;
  cash_target: number;
  invested: number;
  realised: number;
  unrealised: number;
  unpriced: number;
  buckets: Bucket[];
  positions: OpenPosition[];
  closed: Position[];
  todo: { when: "today" | "week" | "month"; tone: "loss" | "warn" | "info"; text: string }[];
}

/** What FYERS says about the account. Everything but `connected` can be from an earlier login. */
export interface Broker {
  /** Everything below is invented, to look at the pages with. */
  demo: boolean;
  configured: boolean;
  connected: boolean;
  until: number | null;
  at: number | null;
  error: string;
  funds: { total: number; used: number; available: number } | null;
  positions: BrokerPosition[];
  holdings: { symbol: string; name: string; exchange: string; qty: number; cost: number; last: number; invested: number; value: number; pnl: number }[];
  history: string | null;
}

export interface BrokerPosition {
  symbol: string;
  name: string;
  stock: string | null;
  kind: HoldingKind;
  exchange: string;
  product: string;
  side: "long" | "short" | "closed";
  qty: number;
  bought: number;
  sold: number;
  entry: Num;
  last: number;
  realised: number;
  unrealised: number;
  pnl: number;
}

export interface BrokerOrder {
  id: string;
  at: number;
  symbol: string;
  name: string;
  exchange: string;
  side: "buy" | "sell";
  qty: number;
  filled: number;
  status: string;
  type: string;
  product: string;
  limit_price: Num;
  stop_price: Num;
  price: Num;
  tag: string;
  message: string;
}

export interface BrokerOrderPage {
  rows: BrokerOrder[];
  total: number;
  page: number;
  pages: number;
  size: number;
}

/** One finished trade, after its charges. */
export interface Trade {
  id: string;
  source: "fyers" | "hand";
  strategy: string;
  strategy_label: string;
  symbol: string;
  name: string;
  market: string;
  side: "long" | "short";
  qty: number;
  entry: number;
  exit: number;
  opened: string;
  day: string;
  /** When it closed, in seconds; `hour` and `held` are null where only the day is known. */
  at: number;
  hour: Num;
  held: Num;
  pnl: number;
  ret: Num;
  charges: number;
  expired: boolean;
}

export interface Trades {
  trades: Trade[];
  unmatched: number;
  unsettled: number;
  charged_to: string | null;
  today: string;
}

export interface AppNotification {
  id: number;
  ts: number;
  type: string;
  level: "info" | "warning" | "error";
  message: string;
  data: Record<string, unknown> | null;
  read_at: number | null;
}

export interface NotificationPage {
  rows: AppNotification[];
  total: number;
  unread: number;
  page: number;
  pages: number;
  size: number;
}

export interface JobStatus {
  id: string;
  label: string;
  schedule: string;
  running: boolean;
  last_run: number | null;
  last_ms: number | null;
  last_error: string;
  last_result: string;
  next_run: number | null;
}

export interface DatasetStatus {
  name: string;
  label: string;
  history: boolean;
  days: number;
  rows: number;
  first: string | null;
  last: string | null;
  status: "" | "ok" | "waiting" | "closed" | "error";
  at: number | null;
  error: string;
}

export interface SystemStatus {
  started_at: number;
  uptime_seconds: number;
  dashboards: number;
  worker: { up: boolean; error: string };
  jobs: JobStatus[];
  datasets: DatasetStatus[];
  notifications: string[];
}

export type LiveEvent = Omit<AppNotification, "read_at">;

export interface SettingsResponse {
  values: Record<string, unknown>;
  limits: Record<string, { minimum?: number; maximum?: number }>;
}
