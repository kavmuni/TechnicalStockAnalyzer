import AppLayout from '@cloudscape-design/components/app-layout'
import SideNavigation from '@cloudscape-design/components/side-navigation'
import ContentLayout from '@cloudscape-design/components/content-layout'
import Header from '@cloudscape-design/components/header'
import Box from '@cloudscape-design/components/box'

const navItems: SideNavigation.Item[] = [
  { type: 'link', text: 'Scanner', href: '/' },
  { type: 'divider' },
  { type: 'link', text: 'About', href: '/about' },
]

function App() {
  return (
    <AppLayout
      navigation={
        <SideNavigation
          activeHref="/"
          header={{ text: 'Technical Stock Analyzer', href: '/' }}
          items={navItems}
        />
      }
      content={
        <ContentLayout
          header={
            <Header variant="h1" description="Scan US equities using multi-stage technical analysis">
              Technical Stock Analyzer
            </Header>
          }
        >
          <Box variant="p" color="text-body-secondary">
            Select your scan parameters and click <strong>Run Scan</strong> to get a ranked list
            of the most bullish candidates for the next 30 trading days.
          </Box>
        </ContentLayout>
      }
      toolsHide
    />
  )
}

export default App
