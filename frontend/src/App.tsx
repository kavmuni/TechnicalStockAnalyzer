// App root — CloudScape AppLayout + SideNavigation + Flashbar
// Updated: Rules screen + market cap selection

import { useState } from 'react'
import AppLayout from '@cloudscape-design/components/app-layout'
import Flashbar from '@cloudscape-design/components/flashbar'
import SideNavigation from '@cloudscape-design/components/side-navigation'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import StatusIndicator from '@cloudscape-design/components/status-indicator'
import Box from '@cloudscape-design/components/box'
import { ScanForm } from './components/ScanForm'
import { ScanMetadata } from './components/ScanMetadata'
import { ResultsTable } from './components/ResultsTable'
import { RulesScreen } from './components/RulesScreen'
import type { ErrorResponse, RuleOverrides, ScanRequest, ScanResult } from './types'

type Page = 'scanner' | 'rules'

export default function App() {
  const [page, setPage] = useState<Page>('scanner')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<ScanResult | null>(null)
  const [scannedTickers, setScannedTickers] = useState<string[]>([])
  const [activeRuleOverrides, setActiveRuleOverrides] = useState<RuleOverrides>({})
  const [preselectedTickers, setPreselectedTickers] = useState<string[]>([])
  const [flashItems, setFlashItems] = useState<
    { type: 'error' | 'success' | 'info'; header: string; content: string; id: string }[]
  >([])

  async function handleScan(request: ScanRequest) {
    setLoading(true)
    setFlashItems([])
    setScannedTickers(request.tickers ?? [])
    try {
      const resp = await fetch('/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
      })
      const json = await resp.json()
      if (!resp.ok) {
        const err = json as ErrorResponse
        setFlashItems([{
          type: 'error', id: 'scan-error',
          header: err.error_code, content: err.message,
        }])
      } else {
        setResult(json as ScanResult)
      }
    } catch (e) {
      setFlashItems([{
        type: 'error', id: 'network-error',
        header: 'NETWORK_ERROR', content: String(e),
      }])
    } finally {
      setLoading(false)
    }
  }

  function handleRulesApply(overrides: RuleOverrides, tickers: string[]) {
    setActiveRuleOverrides(overrides)
    setPreselectedTickers(tickers)
    setPage('scanner')
    setFlashItems([{
      type: 'success', id: 'rules-applied',
      header: 'Rules Applied',
      content: `${tickers.length} tickers selected. ${Object.keys(overrides).length} rule(s) overridden. Ready to scan.`,
    }])
  }

  const hasOverrides = Object.keys(activeRuleOverrides).length > 0

  return (
    <AppLayout
      navigation={
        <SideNavigation
          activeHref={page === 'scanner' ? '/' : '/rules'}
          header={{ text: 'Technical Stock Analyzer', href: '/' }}
          onFollow={e => {
            e.preventDefault()
            if (e.detail.href === '/') setPage('scanner')
            else if (e.detail.href === '/rules') setPage('rules')
          }}
          items={[
            { type: 'link', text: 'Scanner', href: '/' },
            { type: 'link', text: 'Rules & Universe', href: '/rules' },
            { type: 'divider' },
            { type: 'link', text: 'API Docs', href: 'http://localhost:8000/docs' },
          ]}
        />
      }
      notifications={
        flashItems.length > 0 ? (
          <Flashbar items={flashItems.map(item => ({
            ...item, dismissible: true,
            onDismiss: () => setFlashItems(prev => prev.filter(i => i.id !== item.id)),
          }))} />
        ) : undefined
      }
      content={
        page === 'rules' ? (
          <RulesScreen
            onApply={handleRulesApply}
            initialOverrides={activeRuleOverrides}
            initialTickers={preselectedTickers}
          />
        ) : (
          <SpaceBetween direction="vertical" size="l">
            <ScanForm
              onScan={handleScan}
              loading={loading}
              preselectedTickers={preselectedTickers}
              ruleOverrides={hasOverrides ? activeRuleOverrides : undefined}
              onConfigureRules={() => setPage('rules')}
            />
            {loading && (
              <Box textAlign="center" padding="xl">
                <Spinner size="large" />
                <Box variant="p" color="text-body-secondary">
                  <StatusIndicator type="loading">Scan in progress…</StatusIndicator>
                </Box>
              </Box>
            )}
            {!loading && result && (
              <>
                <ScanMetadata result={result} />
                <ResultsTable
                  candidates={result.results}
                  asOf={result.as_of}
                  scannedTickers={scannedTickers}
                />
              </>
            )}
          </SpaceBetween>
        )
      }
      toolsHide
    />
  )
}
