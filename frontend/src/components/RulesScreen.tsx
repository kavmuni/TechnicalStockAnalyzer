// RulesScreen — user-configurable rules + market cap / ticker selector
import { useEffect, useState, useCallback } from 'react'
import Alert from '@cloudscape-design/components/alert'
import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import Checkbox from '@cloudscape-design/components/checkbox'
import ColumnLayout from '@cloudscape-design/components/column-layout'
import Container from '@cloudscape-design/components/container'
import ExpandableSection from '@cloudscape-design/components/expandable-section'
import FormField from '@cloudscape-design/components/form-field'
import Header from '@cloudscape-design/components/header'
import Input from '@cloudscape-design/components/input'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import Tiles from '@cloudscape-design/components/tiles'
import Toggle from '@cloudscape-design/components/toggle'
import { RuleOverrides, WatchlistsResponse } from '../types'

interface RulesScreenProps {
  onApply: (overrides: RuleOverrides, tickers: string[]) => void
  initialOverrides?: RuleOverrides
  initialTickers?: string[]
}

type Defaults = Record<string, number>

// ── Numeric field helper ────────────────────────────────────────────────────
function RuleField({
  label, description, value, defaultValue, onChange,
}: {
  label: string; description: string; value: number; defaultValue: number
  onChange: (v: number) => void; step?: number; min?: number; max?: number
}) {
  const isDirty = value !== defaultValue
  return (
    <FormField
      label={<>{label}{isDirty && <Box variant="span" color="text-status-warning"> *</Box>}</>}
      description={description}
      constraintText={`Default: ${defaultValue}`}
    >
      <Input
        type="number"
        value={String(value)}
        onChange={({ detail }) => {
          const n = parseFloat(detail.value)
          if (!isNaN(n)) onChange(n)
        }}
      />
    </FormField>
  )
}

export function RulesScreen({ onApply, initialTickers = [] }: RulesScreenProps) {
  const [defaults, setDefaults] = useState<Defaults | null>(null)
  const [watchlists, setWatchlists] = useState<WatchlistsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Market cap selection state
  const [selectedRegion, setSelectedRegion] = useState<string>('IN')
  const [selectedCaps, setSelectedCaps] = useState<Record<string, boolean>>({
    large_cap: true, mid_cap: false, small_cap: false,
  })
  const [customTickers, setCustomTickers] = useState(initialTickers.join(', '))
  const [useWatchlist, setUseWatchlist] = useState(true)

  // Rule overrides state — keyed by field name, value is current setting
  const [rules, setRules] = useState<Record<string, number>>({})

  const setRule = useCallback((key: string, val: number) => {
    setRules(prev => ({ ...prev, [key]: val }))
  }, [])

  // Load defaults and watchlists on mount
  useEffect(() => {
    Promise.all([
      fetch('/config/defaults').then(r => r.json()),
      fetch('/watchlists').then(r => r.json()),
    ])
      .then(([defs, wl]) => {
        setDefaults(defs as Defaults)
        setRules(defs as Defaults)    // initialise editable rules from defaults
        setWatchlists(wl as WatchlistsResponse)
        setLoading(false)
      })
      .catch(err => { setError(String(err)); setLoading(false) })
  }, [])

  // Compute selected tickers from watchlist
  function getWatchlistTickers(): string[] {
    if (!watchlists) return []
    const region = watchlists.regions[selectedRegion]
    if (!region) return []
    return Object.entries(selectedCaps)
      .filter(([, checked]) => checked)
      .flatMap(([cap]) => region.caps[cap]?.tickers ?? [])
  }

  function handleApply() {
    if (!defaults) return
    // Build overrides — only fields that differ from defaults
    const overrides: RuleOverrides = {}
    for (const [key, val] of Object.entries(rules)) {
      if (defaults[key] !== undefined && val !== defaults[key]) {
        (overrides as Record<string, number>)[key] = val
      }
    }
    const tickers = useWatchlist
      ? getWatchlistTickers()
      : customTickers.split(/[\s,]+/).map(t => t.trim().toUpperCase()).filter(Boolean)
    onApply(overrides, tickers)
  }

  function handleReset() {
    if (defaults) setRules({ ...defaults })
  }

  const dirtyCount = defaults
    ? Object.entries(rules).filter(([k, v]) => defaults[k] !== undefined && v !== defaults[k]).length
    : 0

  const watchlistTickers = getWatchlistTickers()

  if (loading) return <Box padding="l"><Spinner /> Loading configuration…</Box>
  if (error) return <Alert type="error" header="Failed to load configuration">{error}</Alert>
  if (!defaults || !watchlists) return null

  const d = defaults

  return (
    <SpaceBetween direction="vertical" size="l">

      {/* ── Market Cap / Ticker Selection ─────────────────────────────── */}
      <Container header={<Header variant="h2" description="Choose which stocks to scan">Universe Selection</Header>}>
        <SpaceBetween direction="vertical" size="m">
          <Toggle checked={useWatchlist} onChange={({ detail }) => setUseWatchlist(detail.checked)}>
            {useWatchlist ? 'Using predefined watchlist' : 'Using custom ticker list'}
          </Toggle>

          {useWatchlist ? (
            <SpaceBetween direction="vertical" size="m">
              <FormField label="Market / Region">
                <Tiles
                  value={selectedRegion}
                  onChange={({ detail }) => setSelectedRegion(detail.value)}
                  items={Object.entries(watchlists.regions).map(([key, r]) => ({
                    value: key, label: r.label,
                    description: Object.values(r.caps).map(c => c.label).join(' · '),
                  }))}
                  columns={2}
                />
              </FormField>

              <FormField label="Market Cap Segments" description="Select one or more segments">
                <SpaceBetween direction="horizontal" size="l">
                  {Object.entries(watchlists.regions[selectedRegion]?.caps ?? {}).map(([cap, info]) => (
                    <Checkbox
                      key={cap}
                      checked={!!selectedCaps[cap]}
                      onChange={({ detail }) => setSelectedCaps(p => ({ ...p, [cap]: detail.checked }))}
                    >
                      {info.label} <Box variant="span" color="text-body-secondary">({info.tickers.length})</Box>
                    </Checkbox>
                  ))}
                </SpaceBetween>
              </FormField>

              {watchlistTickers.length > 0 && (
                <Alert type="info" header={`${watchlistTickers.length} tickers selected`}>
                  {watchlistTickers.slice(0, 10).join(', ')}{watchlistTickers.length > 10 ? ` … and ${watchlistTickers.length - 10} more` : ''}
                </Alert>
              )}
            </SpaceBetween>
          ) : (
            <FormField label="Custom Tickers" description="Comma or space separated. Use .NS for NSE, .BO for BSE.">
              <Input
                value={customTickers}
                onChange={({ detail }) => setCustomTickers(detail.value)}
                placeholder="e.g. RELIANCE.NS, INFY.NS, TCS.NS, AAPL"
              />
            </FormField>
          )}
        </SpaceBetween>
      </Container>

      {/* ── Rule Configuration ────────────────────────────────────────── */}
      <Container header={
        <Header
          variant="h2"
          description="Override default thresholds. Changed fields are marked with *."
          actions={
            <SpaceBetween direction="horizontal" size="s">
              <Button onClick={handleReset} disabled={dirtyCount === 0}>Reset to Defaults</Button>
              <Button
                variant="primary"
                onClick={handleApply}
                disabled={useWatchlist && watchlistTickers.length === 0}
              >
                Apply Rules &amp; Go to Scanner
              </Button>
            </SpaceBetween>
          }
        >
          Pipeline Rules {dirtyCount > 0 && <Box variant="span" color="text-status-warning">({dirtyCount} changed)</Box>}
        </Header>
      }>
        <SpaceBetween direction="vertical" size="m">

          <ExpandableSection headerText="Hard Filters (H1–H5)" defaultExpanded>
            <ColumnLayout columns={3} borders="vertical">
              <RuleField label="H2 — Min above 52w Low" description="Stock must be at least X% above its 52-week low (0.50 = 50%)"
                value={rules.h2_min_above_52w_low ?? d.h2_min_above_52w_low} defaultValue={d.h2_min_above_52w_low}
                onChange={v => setRule('h2_min_above_52w_low', v)} min={0} max={1} step={0.05} />
              <RuleField label="H3 — Max below 52w High" description="Stock must be within X% of its 52-week high (0.35 = 35%)"
                value={rules.h3_max_below_52w_high ?? d.h3_max_below_52w_high} defaultValue={d.h3_max_below_52w_high}
                onChange={v => setRule('h3_max_below_52w_high', v)} min={0} max={1} step={0.05} />
              <RuleField label="H4 — Lookback Days" description="Days to check for close below SMA50"
                value={rules.h4_lookback_days ?? d.h4_lookback_days} defaultValue={d.h4_lookback_days}
                onChange={v => setRule('h4_lookback_days', Math.round(v))} min={1} max={20} step={1} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Stage 2 Classification">
            <ColumnLayout columns={3} borders="vertical">
              <RuleField label="SMA50 Slope Min" description="Minimum upward slope of SMA50 (0.003 = 0.3%)"
                value={rules.stage2_sma50_slope_min ?? d.stage2_sma50_slope_min} defaultValue={d.stage2_sma50_slope_min}
                onChange={v => setRule('stage2_sma50_slope_min', v)} min={0} max={0.02} step={0.001} />
              <RuleField label="Min above 52w Low" description="Close must be at least X× the 52w low (1.30 = 30% above)"
                value={rules.stage2_min_above_52w_low ?? d.stage2_min_above_52w_low} defaultValue={d.stage2_min_above_52w_low}
                onChange={v => setRule('stage2_min_above_52w_low', v)} min={1} max={2} step={0.05} />
              <RuleField label="Min % of 52w High" description="Close must be at least X% of 52w high (0.75 = 75%)"
                value={rules.stage2_min_pct_of_52w_high ?? d.stage2_min_pct_of_52w_high} defaultValue={d.stage2_min_pct_of_52w_high}
                onChange={v => setRule('stage2_min_pct_of_52w_high', v)} min={0.5} max={1} step={0.05} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Composite Score Weights (must sum to 1.0)">
            <ColumnLayout columns={4} borders="vertical">
              <RuleField label="Volume Weight" description="Weight for volume subscore"
                value={rules.weight_volume ?? d.weight_volume} defaultValue={d.weight_volume}
                onChange={v => setRule('weight_volume', v)} min={0} max={1} step={0.05} />
              <RuleField label="Structure Weight" description="Weight for structure subscore"
                value={rules.weight_structure ?? d.weight_structure} defaultValue={d.weight_structure}
                onChange={v => setRule('weight_structure', v)} min={0} max={1} step={0.05} />
              <RuleField label="Pattern Weight" description="Weight for pattern subscore"
                value={rules.weight_pattern ?? d.weight_pattern} defaultValue={d.weight_pattern}
                onChange={v => setRule('weight_pattern', v)} min={0} max={1} step={0.05} />
              <RuleField label="RS Rank Weight" description="Weight for RS rank subscore"
                value={rules.weight_rs ?? d.weight_rs} defaultValue={d.weight_rs}
                onChange={v => setRule('weight_rs', v)} min={0} max={1} step={0.05} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Signal Thresholds">
            <ColumnLayout columns={2} borders="vertical">
              <RuleField label="BUY Threshold" description="Composite score to qualify as BUY signal"
                value={rules.signal_buy_threshold ?? d.signal_buy_threshold} defaultValue={d.signal_buy_threshold}
                onChange={v => setRule('signal_buy_threshold', v)} min={0} max={100} step={5} />
              <RuleField label="WATCH Threshold" description="Composite score to qualify as WATCH signal"
                value={rules.signal_watch_threshold ?? d.signal_watch_threshold} defaultValue={d.signal_watch_threshold}
                onChange={v => setRule('signal_watch_threshold', v)} min={0} max={100} step={5} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Minervini Trend Template">
            <ColumnLayout columns={2} borders="vertical">
              <RuleField label="Min Pass Count" description="Number of Minervini checks required (out of 10)"
                value={rules.minervini_min_pass_count ?? d.minervini_min_pass_count} defaultValue={d.minervini_min_pass_count}
                onChange={v => setRule('minervini_min_pass_count', Math.round(v))} min={1} max={10} step={1} />
              <RuleField label="Min Composite Score" description="Minimum composite score to trigger Minervini entry"
                value={rules.minervini_min_composite_score ?? d.minervini_min_composite_score} defaultValue={d.minervini_min_composite_score}
                onChange={v => setRule('minervini_min_composite_score', v)} min={0} max={100} step={5} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Risk Management">
            <ColumnLayout columns={2} borders="vertical">
              <RuleField label="Max Risk %" description="Maximum entry-to-stop risk allowed (0.07 = 7%)"
                value={rules.max_risk_pct ?? d.max_risk_pct} defaultValue={d.max_risk_pct}
                onChange={v => setRule('max_risk_pct', v)} min={0.01} max={0.20} step={0.01} />
              <RuleField label="Stop ATR Multiplier" description="ATR multiplier for stop loss floor calculation"
                value={rules.stop_atr_multiplier ?? d.stop_atr_multiplier} defaultValue={d.stop_atr_multiplier}
                onChange={v => setRule('stop_atr_multiplier', v)} min={0.5} max={5} step={0.5} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Market Regime">
            <ColumnLayout columns={1}>
              <RuleField label="Risk-Off Score Multiplier" description="Score multiplier applied when market is bearish (0.65 = reduce by 35%)"
                value={rules.regime_score_multiplier ?? d.regime_score_multiplier} defaultValue={d.regime_score_multiplier}
                onChange={v => setRule('regime_score_multiplier', v)} min={0.1} max={1} step={0.05} />
            </ColumnLayout>
          </ExpandableSection>

          <ExpandableSection headerText="Liquidity Gate">
            <ColumnLayout columns={2} borders="vertical">
              <RuleField label="Min Close Price" description="Minimum closing price to include ticker"
                value={rules.liquidity_min_close ?? d.liquidity_min_close} defaultValue={d.liquidity_min_close}
                onChange={v => setRule('liquidity_min_close', v)} min={1} max={100} step={1} />
              <RuleField label="Min History Days" description="Minimum trading day history required"
                value={rules.liquidity_min_history_days ?? d.liquidity_min_history_days} defaultValue={d.liquidity_min_history_days}
                onChange={v => setRule('liquidity_min_history_days', Math.round(v))} min={50} max={300} step={10} />
            </ColumnLayout>
          </ExpandableSection>

        </SpaceBetween>
      </Container>
    </SpaceBetween>
  )
}
