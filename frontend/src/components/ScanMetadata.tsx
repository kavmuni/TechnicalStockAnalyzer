// ScanMetadata — displays top-level scan summary
// Task 14.3 — Requirements: 23.6

import Badge from '@cloudscape-design/components/badge'
import Container from '@cloudscape-design/components/container'
import Header from '@cloudscape-design/components/header'
import KeyValuePairs from '@cloudscape-design/components/key-value-pairs'
import { ScanResult } from '../types'

interface ScanMetadataProps {
  result: ScanResult
}

export function ScanMetadata({ result }: ScanMetadataProps) {
  const regimeBadge =
    result.market_regime === 'risk_on' ? (
      <Badge color="green">Risk On</Badge>
    ) : (
      <Badge color="red">Risk Off</Badge>
    )

  return (
    <Container header={<Header variant="h2">Scan Summary</Header>}>
      <KeyValuePairs
        columns={3}
        items={[
          { label: 'As Of', value: result.as_of },
          { label: 'Market Regime', value: regimeBadge },
          { label: 'Universe Size', value: result.universe_size_after_liquidity.toLocaleString() },
          { label: 'Passed All Gates', value: result.candidates_passing_all_gates.toLocaleString() },
          { label: 'Candidates Returned', value: result.candidates_returned.toLocaleString() },
          { label: 'API Calls Used', value: result.api_calls_used.toLocaleString() },
          { label: 'SPY Close', value: `$${result.spy_close.toFixed(2)}` },
          { label: 'SPY EMA21', value: `$${result.spy_ema21.toFixed(2)}` },
          { label: 'Scan ID', value: result.scan_id.slice(0, 8) + '…' },
        ]}
      />
    </Container>
  )
}
