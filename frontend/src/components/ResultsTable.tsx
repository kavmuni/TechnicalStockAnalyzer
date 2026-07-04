// ResultsTable — ranked candidates table + all-tickers debug view
// Task 14.4 — Requirements: 23.4

import { useEffect, useState } from 'react'
import Badge from '@cloudscape-design/components/badge'
import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import Container from '@cloudscape-design/components/container'
import Header from '@cloudscape-design/components/header'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import StatusIndicator from '@cloudscape-design/components/status-indicator'
import Table from '@cloudscape-design/components/table'
import Tabs from '@cloudscape-design/components/tabs'
import { Candidate, TickerDebugResult } from '../types'
import { TickerDrillDown } from './TickerDrillDown'

interface ResultsTableProps {
  candidates: Candidate[]
  asOf: string
  scannedTickers?: string[]
}

function SignalBadge({ signal }: { signal: string }) {
  if (signal === 'BUY') return <Badge color="green">BUY</Badge>
  if (signal === 'WATCH') return <Badge color="blue">WATCH</Badge>
  return <Badge color="red">AVOID</Badge>
}

function fmt2(n: number) { return n.toFixed(2) }
function fmtPct(n: number) { return (n * 100).toFixed(1) + '%' }

// ── Candidates tab ──────────────────────────────────────────────────────────

function CandidatesTab({ candidates, asOf }: { candidates: Candidate[]; asOf: string }) {
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null)

  function toggleDrillDown(symbol: string) {
    setExpandedSymbol(prev => (prev === symbol ? null : symbol))
  }

  return (
    <SpaceBetween direction="vertical" size="m">
      <Table
        columnDefinitions={[
          {
            id: 'symbol', header: 'Symbol',
            cell: item => (
              <Button variant="inline-link" onClick={() => toggleDrillDown(item.symbol)}>
                {item.symbol}
              </Button>
            ),
            sortingField: 'symbol',
          },
          { id: 'signal', header: 'Signal', cell: item => <SignalBadge signal={item.signal} /> },
          { id: 'final_score', header: 'Score', cell: item => fmt2(item.final_score), sortingField: 'final_score' },
          {
            id: 'pattern', header: 'Pattern',
            cell: item => item.pattern.name
              ? `${item.pattern.name} (${(item.pattern.confidence * 100).toFixed(0)}%)`
              : '—',
          },
          { id: 'entry_zone', header: 'Entry Zone', cell: item => `$${fmt2(item.entry_zone[0])} – $${fmt2(item.entry_zone[1])}` },
          { id: 'stop', header: 'Stop', cell: item => `$${fmt2(item.stop)}` },
          { id: 'risk_pct', header: 'Risk %', cell: item => fmtPct(item.risk_pct) },
          { id: 'target_1', header: 'T1', cell: item => `$${fmt2(item.target_1)}` },
          { id: 'target_2', header: 'T2', cell: item => `$${fmt2(item.target_2)}` },
          { id: 'thesis', header: 'Thesis', cell: item => item.thesis },
        ]}
        items={candidates}
        trackBy="symbol"
        variant="embedded"
        empty={
          <Box textAlign="center" color="inherit" padding="l">
            <SpaceBetween direction="vertical" size="s">
              <b>No candidates passed all pipeline gates</b>
              <Box variant="p" color="text-body-secondary">
                All scanned tickers were filtered out. Check the <b>All Tickers</b> tab
                to see why each ticker was rejected.
              </Box>
            </SpaceBetween>
          </Box>
        }
      />
      {expandedSymbol && <TickerDrillDown symbol={expandedSymbol} asOf={asOf} />}
    </SpaceBetween>
  )
}

// ── All-tickers debug row ────────────────────────────────────────────────────

interface TickerRow {
  symbol: string
  status: 'loading' | 'ok' | 'error'
  data?: TickerDebugResult
  error?: string
}

function pass(v: boolean) {
  return <StatusIndicator type={v ? 'success' : 'error'}>{v ? '✓' : '✗'}</StatusIndicator>
}

function AllTickersTab({ tickers, asOf }: { tickers: string[]; asOf: string }) {
  const [rows, setRows] = useState<TickerRow[]>(
    tickers.map(s => ({ symbol: s, status: 'loading' as const }))
  )
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null)

  useEffect(() => {
    tickers.forEach(symbol => {
      const url = `/ticker/${symbol}${asOf ? `?as_of=${asOf}` : ''}`
      fetch(url)
        .then(r => r.json())
        .then(json => {
          setRows(prev => prev.map(r =>
            r.symbol === symbol
              ? json.error_code
                ? { symbol, status: 'error', error: `${json.error_code}: ${json.message}` }
                : { symbol, status: 'ok', data: json as TickerDebugResult }
              : r
          ))
        })
        .catch(err => {
          setRows(prev => prev.map(r =>
            r.symbol === symbol ? { symbol, status: 'error', error: String(err) } : r
          ))
        })
    })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <SpaceBetween direction="vertical" size="m">
      <Table
        columnDefinitions={[
          {
            id: 'symbol', header: 'Ticker',
            cell: item => item.status === 'loading'
              ? <><Spinner size="normal" /> {item.symbol}</>
              : <Button variant="inline-link" onClick={() => setExpandedSymbol(p => p === item.symbol ? null : item.symbol)}>
                  {item.symbol}
                </Button>,
          },
          {
            id: 'signal', header: 'Signal',
            cell: item => item.data ? <SignalBadge signal={item.data.signal} /> : item.error ? <Badge color="red">ERR</Badge> : '…',
          },
          {
            id: 'score', header: 'Score',
            cell: item => item.data ? item.data.final_score.toFixed(1) : '—',
          },
          {
            id: 'h1', header: 'H1 >SMA200',
            cell: item => item.data ? pass(item.data.filter_result.h1_pass) : '—',
          },
          {
            id: 'h2', header: 'H2 52wLow',
            cell: item => item.data ? pass(item.data.filter_result.h2_pass) : '—',
          },
          {
            id: 'h3', header: 'H3 52wHigh',
            cell: item => item.data ? pass(item.data.filter_result.h3_pass) : '—',
          },
          {
            id: 'h4', header: 'H4 SMA50',
            cell: item => item.data ? pass(item.data.filter_result.h4_pass) : '—',
          },
          {
            id: 'h5', header: 'H5 Earnings',
            cell: item => item.data ? pass(item.data.filter_result.h5_pass) : '—',
          },
          {
            id: 'stage2', header: 'Stage 2',
            cell: item => item.data ? pass(item.data.stage2_result.is_stage2) : '—',
          },
          {
            id: 'composite', header: 'Composite',
            cell: item => item.data ? item.data.subscores.composite_score.toFixed(1) : '—',
          },
          {
            id: 'fail', header: 'First Fail',
            cell: item => item.data?.filter_result.failing_rule
              ? <Badge color="red">{item.data.filter_result.failing_rule}</Badge>
              : item.data ? <Badge color="green">—</Badge> : '—',
          },
          {
            id: 'regime', header: 'Regime',
            cell: item => item.data
              ? <Badge color={item.data.market_regime === 'risk_on' ? 'green' : 'red'}>
                  {item.data.market_regime}
                </Badge>
              : '—',
          },
        ]}
        items={rows}
        trackBy="symbol"
        variant="embedded"
        empty={<Box textAlign="center">No tickers to display</Box>}
      />
      {expandedSymbol && <TickerDrillDown symbol={expandedSymbol} asOf={asOf} />}
    </SpaceBetween>
  )
}

// ── Main export ──────────────────────────────────────────────────────────────

export function ResultsTable({ candidates, asOf, scannedTickers = [] }: ResultsTableProps) {
  const allTickers = scannedTickers.length > 0
    ? scannedTickers
    : candidates.map(c => c.symbol)

  return (
    <Container header={
      <Header
        variant="h2"
        counter={candidates.length > 0 ? `(${candidates.length} passed)` : `(0 passed / ${allTickers.length} scanned)`}
      >
        Results
      </Header>
    }>
      <Tabs
        tabs={[
          {
            label: `Candidates (${candidates.length})`,
            id: 'candidates',
            content: <CandidatesTab candidates={candidates} asOf={asOf} />,
          },
          {
            label: `All Tickers (${allTickers.length})`,
            id: 'all',
            content: allTickers.length > 0
              ? <AllTickersTab tickers={allTickers} asOf={asOf} />
              : <Box padding="l" textAlign="center" color="text-body-secondary">Run a scan first</Box>,
          },
        ]}
        // Auto-switch to "All Tickers" tab when there are no candidates
        activeTabId={candidates.length === 0 && allTickers.length > 0 ? 'all' : 'candidates'}
      />
    </Container>
  )
}
