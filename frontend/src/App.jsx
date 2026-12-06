// Tabs: "Live desk" | "Session log", with the reset button and the metrics footer. No access code: judges open the link directly.
import { useEffect, useState } from 'react'
import { Alert, App as AntApp, Button, Flex, Layout, Statistic, Tabs, Tag, Typography } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import Desk from './Desk.jsx'
import SessionLog from './SessionLog.jsx'
import { useSaathi } from './useSaathi.js'

function Live() {
  const { message } = AntApp.useApp()
  const { state, sendText, toggleMic, reset, reconnect } = useSaathi()
  const [resetting, setResetting] = useState(false)

  useEffect(() => {
    if (state.error) message.error(state.error.message)
  }, [state.error, message])

  const doReset = async () => {
    setResetting(true)
    try {
      await reset()
      message.success('Demo data reset')
    } catch (err) {
      message.error(err.message)
    } finally {
      setResetting(false)
    }
  }
  const onMic = () => toggleMic().catch(() => {})

  const { firstWordsMs, costUsd, turnCount } = state.metrics
  return (
    <>
      <Layout.Content style={{ padding: 16, maxWidth: 1280, width: '100%', margin: '0 auto' }}>
        <Flex justify="space-between" align="center" wrap gap={8} style={{ marginBottom: 8 }}>
          <Typography.Title level={3} style={{ margin: 0 }}>Saathi</Typography.Title>
          <Button icon={<ReloadOutlined />} loading={resetting} onClick={doReset}>Reset demo</Button>
        </Flex>
        {state.status === 'closed' && (
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            title={state.closeCode === 4429 ? 'Too many sessions, try again shortly' : 'Session ended'}
            action={<Button size="small" onClick={reconnect}>Reconnect</Button>} />
        )}
        <Tabs items={[
          { key: 'desk', label: 'Live desk', children: <Desk state={state} sendText={sendText} toggleMic={onMic} /> },
          { key: 'log', label: 'Session log', children: <SessionLog state={state} /> },
        ]} />
      </Layout.Content>
      <Layout.Footer style={{ padding: '8px 16px', position: 'sticky', bottom: 0 }}>
        <Flex justify="space-between" align="center" wrap gap={8} style={{ maxWidth: 1280, margin: '0 auto' }}>
          <Flex gap={24}>
            <Statistic styles={{ content: { fontSize: 18 } }} title="First words" value={firstWordsMs ?? '–'} suffix={firstWordsMs != null ? 'ms' : ''} />
            <Statistic styles={{ content: { fontSize: 18 } }} title="Cost, last turn" value={costUsd != null ? `$${costUsd.toFixed(4)}` : '–'} />
            <Statistic styles={{ content: { fontSize: 18 } }} title="Turns" value={turnCount} />
          </Flex>
          <Tag color="orange">Synthetic demo data</Tag>
        </Flex>
      </Layout.Footer>
    </>
  )
}

export default function App() {
  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Live />
    </Layout>
  )
}
