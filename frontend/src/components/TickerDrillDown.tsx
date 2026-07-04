// TickerDrillDown — per-ticker intermediate signals panel
// Task 14.5 — Requirements: 23.5

import { useEffect, useState } from 'react'
import Box from '@cloudscape-design/components/box'
import Container from '@cloudscape-design/components/container'
import ExpandableSection from '@cloudscape-design/components/expandable-section'
import Header from '@cloudscape-design/components/header'
import KeyValuePairs from '@cloudscape-design/components/key-value-pairs'
import ProgressBar from '@cloudscape-design/components/progress-bar'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import StatusIndicator from '@cloudscape-design/components/status-indicator'
import { TickerDebugResult } from '../types'

interface TickerDrillDownProps {
  symbol: string
  asOf: string
}

export function TickerDrillDown({ symbol, asOf }: TickerDrillDownProps) {
  const [data, setData] = useState<TickerDebugResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    const url = `/ticker/${symbol}${asOf ? `?as_of=${asOf}` : ''}`
    fetch(url)
      .then(r => r.json())
      .then(json => {
        if (json.error_code) {
          setError(`${json.error_code}: ${json.message}`)
        } else {
          setData(json as TickerDebugResult)
        }
      })
      .catch(err => setError(String(err)))
      .finally(() => setLoading(false))
  }, [symbol, asOf])

  if (loading) return <Box padding="s"><Spinner /> Loading {symbol} signals…</Box>
  if (error) return <StatusIndicator type="error">{error}</StatusIndicator>
  if (!data) return null

  const { filter_result: fr, stage2_result: s2, subscores: ss, strategy_results, extension_result } = data

  function pass(v: boolean) {
    return <StatusIndicator type={v ? 'success' : 'error'}>{v ? 'Pass' : 'Fail'}</StatusIndicator>
  }

  return (
    <Container header={<Header variant="h3">{symbol} — Intermediate Signals</Header>}>
      <SpaceBetween direction="vertical" size="m">

        {/* Hard Filters */}
        <ExpandableSection headerText="Hard Filters" defaultExpanded>
          <KeyValuePairs
            columns={5}
            items={[
              { label: 'H1 Close > SMA200', value: pass(fr.h1_pass) },
              { label: 'H2 Above 52w Low', value: pass(fr.h2_pass) },
              { label: 'H3 Near 52w High', value: pass(fr.h3_pass) },
              { label: 'H4 Above SMA50 (5d)', value: pass(fr.h4_pass) },
              { label: 'H5 No Earnings', value: pass(fr.h5_pass) },
            ]}
          />
          {fr.failing_rule && (
            <StatusIndicator type="warning">
              First failing rule: {fr.failing_rule}
            </StatusIndicator>
          )}
        </ExpandableSection>

        {/* Stage 2 Classification */}
        <ExpandableSection headerText="Stage 2 Classification" defaultExpanded>
          <KeyValuePairs
            columns={5}
            items={[
              { label: '(a) close > SMA50 > SMA200', value: pass(s2.cond_a) },
              { label: '(b) SMA50 slope > +0.3%', value: pass(s2.cond_b) },
              { label: '(c) SMA200 slope ≥ 0%', value: pass(s2.cond_c) },
              { label: '(d) close ≥ 1.30 × 52w low', value: pass(s2.cond_d) },
              { label: '(e) close ≥ 0.75 × 52w high', value: pass(s2.cond_e) },
            ]}
          />
        </ExpandableSection>

        {/* Score Components */}
        <ExpandableSection headerText="Score Components" defaultExpanded>
          <SpaceBetween direction="vertical" size="xs">
            <ProgressBar
              label="Volume Subscore (0–40)"
              value={(ss.volume_subscore / 40) * 100}
              additionalInfo={`${ss.volume_subscore.toFixed(1)} / 40`}
            />
            <ProgressBar
              label="Structure Subscore (0–30)"
              value={(ss.structure_subscore / 30) * 100}
              additionalInfo={`${ss.structure_subscore.toFixed(1)} / 30`}
            />
            <ProgressBar
              label="Pattern Subscore (0–20)"
              value={(ss.pattern_subscore / 20) * 100}
              additionalInfo={`${ss.pattern_subscore.toFixed(1)} / 20`}
            />
            <ProgressBar
              label="RS Subscore (0–10)"
              value={(ss.rs_subscore / 10) * 100}
              additionalInfo={`${ss.rs_subscore.toFixed(1)} / 10`}
            />
            <ProgressBar
              label="Composite Score (0–100)"
              value={ss.composite_score}
              additionalInfo={`${ss.composite_score.toFixed(1)} / 100`}
              status={ss.composite_score >= 70 ? 'success' : ss.composite_score >= 50 ? 'in-progress' : 'error'}
            />
          </SpaceBetween>
        </ExpandableSection>

        {/* Strategy Confluence */}
        <ExpandableSection headerText="Strategy Confluence">
          <SpaceBetween direction="vertical" size="xs">
            {strategy_results.map(sr => (
              <Box key={sr.name}>
                <StatusIndicator type={sr.triggered ? 'success' : 'stopped'}>
                  {sr.name.charAt(0).toUpperCase() + sr.name.slice(1)}
                  {sr.pass_count !== null ? ` (${sr.pass_count}/10)` : ''}
                  {sr.triggered ? ' — Triggered' : ' — Not triggered'}
                </StatusIndicator>
              </Box>
            ))}
          </SpaceBetween>
        </ExpandableSection>

        {/* Extension Flags */}
        <ExpandableSection headerText="Extension Flags">
          <KeyValuePairs
            columns={2}
            items={[
              { label: 'Severity', value: String(extension_result.severity) },
              { label: 'Chasing', value: extension_result.chasing ? '⚠ Yes' : 'No' },
              { label: 'Score Penalty', value: extension_result.score_penalty > 0 ? `−${extension_result.score_penalty}` : 'None' },
              { label: 'Signal Demotion', value: extension_result.signal_demotion ? 'Demoted to WATCH' : 'None' },
            ]}
          />
        </ExpandableSection>

      </SpaceBetween>
    </Container>
  )
}
