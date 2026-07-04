// API types matching the FastAPI backend schemas

export interface PatternResult {
  name: string | null
  confirmed: boolean
  confidence: number
  pivot: number | null
  base_high: number | null
  base_low: number | null
  base_height: number | null
  bars_in_base: number | null
}

export interface FilterResult {
  h1_pass: boolean
  h2_pass: boolean
  h3_pass: boolean
  h4_pass: boolean
  h5_pass: boolean
  failing_rule: string | null
  signal: string
}

export interface Stage2Result {
  is_stage2: boolean
  cond_a: boolean
  cond_b: boolean
  cond_c: boolean
  cond_d: boolean
  cond_e: boolean
}

export interface SubScores {
  volume_subscore: number
  structure_subscore: number
  pattern_subscore: number
  rs_subscore: number
  composite_score: number
}

export interface StrategyResult {
  name: string
  triggered: boolean
  pass_count: number | null
  details: Record<string, unknown>
}

export interface Candidate {
  symbol: string
  sector: string
  signal: 'BUY' | 'WATCH' | 'AVOID'
  final_score: number
  composite_score: number
  stage: number
  pattern: PatternResult
  strategies_passing: string[]
  minervini_pass_count: number
  rs_rank: number
  rmv15: number
  rvol_today: number
  atr_14: number
  extension_severity: number
  chasing: boolean
  entry_zone: [number, number]
  stop: number
  risk_pct: number
  target_1: number
  target_2: number
  position_size_hint_pct_account: number
  thesis: string
  filter_result: FilterResult
  stage2_result: Stage2Result
  strategy_results: StrategyResult[]
  subscores: SubScores
}

export interface ScanResult {
  scan_id: string
  as_of: string
  horizon_days: number
  config_hash: string
  market_regime: 'risk_on' | 'risk_off'
  spy_close: number
  spy_ema21: number
  universe_size_after_liquidity: number
  candidates_passing_all_gates: number
  candidates_returned: number
  api_calls_used: number
  results: Candidate[]
}

export interface WatchlistCap {
  label: string
  tickers: string[]
}

export interface WatchlistRegion {
  label: string
  caps: Record<string, WatchlistCap>
}

export interface WatchlistsResponse {
  regions: Record<string, WatchlistRegion>
}

export interface RuleOverrides {
  // Hard filters
  h2_min_above_52w_low?: number
  h3_max_below_52w_high?: number
  h4_lookback_days?: number
  // Stage 2
  stage2_sma50_slope_min?: number
  stage2_min_above_52w_low?: number
  stage2_min_pct_of_52w_high?: number
  // Composite weights
  weight_volume?: number
  weight_structure?: number
  weight_pattern?: number
  weight_rs?: number
  // Signal thresholds
  signal_buy_threshold?: number
  signal_watch_threshold?: number
  // Minervini
  minervini_min_pass_count?: number
  minervini_min_composite_score?: number
  // Risk
  max_risk_pct?: number
  stop_atr_multiplier?: number
  // Regime
  regime_score_multiplier?: number
  // Liquidity
  liquidity_min_close?: number
  liquidity_min_history_days?: number
}

export interface ScanRequest {
  tickers?: string[]
  rule_overrides?: RuleOverrides
  as_of?: string
  top_n?: number
  min_score?: number
  max_per_sector?: number
  exclude?: string[]
  request_id?: string
  mode?: 'live' | 'backtest'
  dry_run?: boolean
}

export interface ErrorResponse {
  error_code: string
  message: string
  request_id: string
  partial_results_available: boolean
  details: Record<string, unknown>
}

export interface TickerDebugResult {
  symbol: string
  as_of: string
  filter_result: FilterResult
  stage2_result: Stage2Result
  subscores: SubScores
  strategy_results: StrategyResult[]
  extension_result: {
    severity: number
    chasing: boolean
    score_penalty: number
    signal_demotion: boolean
  }
  pattern: PatternResult
  final_score: number
  signal: string
  market_regime: string
  entry_zone?: [number, number]
  stop?: number
  risk_pct?: number
  target_1?: number
  target_2?: number
  risk_rejection?: string
}
