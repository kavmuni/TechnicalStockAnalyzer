// ScanForm — input fields and Run Scan button
import { useState, useEffect } from 'react'
import Alert from '@cloudscape-design/components/alert'
import Badge from '@cloudscape-design/components/badge'
import Button from '@cloudscape-design/components/button'
import Form from '@cloudscape-design/components/form'
import FormField from '@cloudscape-design/components/form-field'
import Input from '@cloudscape-design/components/input'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Textarea from '@cloudscape-design/components/textarea'
import Container from '@cloudscape-design/components/container'
import Header from '@cloudscape-design/components/header'
import { RuleOverrides, ScanRequest } from '../types'

interface ScanFormProps {
  onScan: (request: ScanRequest) => void
  loading: boolean
  preselectedTickers?: string[]
  ruleOverrides?: RuleOverrides
  onConfigureRules?: () => void
}

export function ScanForm({ onScan, loading, preselectedTickers = [], ruleOverrides, onConfigureRules }: ScanFormProps) {
  const [tickers, setTickers] = useState('')
  const [asOf, setAsOf] = useState('')
  const [topN, setTopN] = useState('20')
  const [minScore, setMinScore] = useState('65')
  const [maxPerSector, setMaxPerSector] = useState('3')
  const [exclude, setExclude] = useState('')

  // Sync preselected tickers from Rules screen
  useEffect(() => {
    if (preselectedTickers.length > 0) {
      setTickers(preselectedTickers.join(', '))
    }
  }, [preselectedTickers])

  function parseTickers(raw: string): string[] {
    return raw.split(/[\s,]+/).map(t => t.trim().toUpperCase()).filter(Boolean)
  }

  function handleSubmit() {
    const request: ScanRequest = {
      tickers: parseTickers(tickers),
      top_n: parseInt(topN, 10) || 20,
      min_score: parseFloat(minScore) || 65,
      max_per_sector: parseInt(maxPerSector, 10) || 3,
      exclude: parseTickers(exclude),
    }
    if (asOf) request.as_of = asOf
    if (ruleOverrides && Object.keys(ruleOverrides).length > 0) {
      request.rule_overrides = ruleOverrides
    }
    onScan(request)
  }

  const tickerCount = parseTickers(tickers).length
  const overrideCount = ruleOverrides ? Object.keys(ruleOverrides).length : 0

  return (
    <Container header={
      <Header
        variant="h2"
        actions={
          onConfigureRules && (
            <Button iconName="settings" onClick={onConfigureRules}>
              Rules &amp; Universe
              {overrideCount > 0 && <> <Badge color="blue">{overrideCount} overrides</Badge></>}
            </Button>
          )
        }
      >
        Scan Parameters
      </Header>
    }>
      <Form
        actions={
          <Button
            variant="primary"
            onClick={handleSubmit}
            loading={loading}
            disabled={loading || tickerCount === 0}
          >
            {tickerCount > 0
              ? `Run Scan (${tickerCount} ticker${tickerCount !== 1 ? 's' : ''})`
              : 'Run Scan'}
          </Button>
        }
      >
        <SpaceBetween direction="vertical" size="l">
          {overrideCount > 0 && (
            <Alert
              type="info"
              header={`${overrideCount} rule override${overrideCount !== 1 ? 's' : ''} active`}
              action={<Button onClick={onConfigureRules}>View / Edit Rules</Button>}
            >
              Custom thresholds are applied for this scan. Click to review or reset them.
            </Alert>
          )}

          <FormField
            label="Tickers"
            description="Comma or space separated. Use .NS for NSE (e.g. RELIANCE.NS), .BO for BSE, or plain symbols for US (AAPL). Use Rules & Universe to load a watchlist."
            errorText={tickerCount === 0 && tickers.trim() !== '' ? 'No valid tickers found' : undefined}
          >
            <Textarea
              value={tickers}
              onChange={({ detail }) => setTickers(detail.value)}
              placeholder="e.g. RELIANCE.NS, INFY.NS, TCS.NS, AAPL, MSFT"
              rows={3}
              disabled={loading}
            />
          </FormField>

          <FormField
            label="As Of Date"
            description="Leave blank to use the latest closed trading day (YYYY-MM-DD)"
          >
            <Input
              value={asOf}
              onChange={({ detail }) => setAsOf(detail.value)}
              placeholder="e.g. 2024-06-27"
              disabled={loading}
            />
          </FormField>

          <SpaceBetween direction="horizontal" size="l">
            <FormField label="Top N" description="Maximum candidates to return">
              <Input
                value={topN}
                onChange={({ detail }) => setTopN(detail.value)}
                type="number"
                disabled={loading}
              />
            </FormField>
            <FormField label="Min Score" description="Minimum final score (0–100)">
              <Input
                value={minScore}
                onChange={({ detail }) => setMinScore(detail.value)}
                type="number"
                disabled={loading}
              />
            </FormField>
            <FormField label="Max Per Sector" description="Sector concentration cap">
              <Input
                value={maxPerSector}
                onChange={({ detail }) => setMaxPerSector(detail.value)}
                type="number"
                disabled={loading}
              />
            </FormField>
          </SpaceBetween>

          <FormField
            label="Exclude Tickers"
            description="Comma or space separated symbols to exclude"
          >
            <Textarea
              value={exclude}
              onChange={({ detail }) => setExclude(detail.value)}
              placeholder="e.g. TSLA, NVDA"
              rows={2}
              disabled={loading}
            />
          </FormField>
        </SpaceBetween>
      </Form>
    </Container>
  )
}
