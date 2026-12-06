// Access gate → Tabs: "Live desk" | "Session log", with the reset button and the metrics footer.
import { useEffect, useState } from 'react'
import { Alert, App as AntApp, Button, Card, Flex, Input, Layout, Statistic, Tabs, Tag, Typography } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import Desk from './Desk.jsx'
import SessionLog from './SessionLog.jsx'
import { useSaathi } from './useSaathi.js'

const CODE_KEY = 'saathi-access-code'

function Gate({ error, onEnter }) {
  const [code, setCode] = useState('')
  return (
    <Flex justify="center" align="center" style={{ minHeight: '70vh' }}>
      <Card title="Saathi · voice co-pilot for home-loan officers" style={{ width: 380, maxWidth: '100%' }}>
        <Flex vertical gap={12}>
          {error && <Alert type="error" showIcon title={error} />}
          <Input.Password placeholder="Access code" value={code} onChange={(e) => setCode(e.target.value)}
            onPressEnter={() => code && onEnter(code)} aria-label="Access code" autoFocus />
          <Button type="primary" disabled={!code} onClick={() => onEnter(code)}>Enter</Button>
        </Flex>
      </Card>
    </Flex>
  )
}

function Live({ code, onWrongCode }) {
  const { message } = AntApp.useApp()
  const { state, sendText, toggleMic, reset, reconnect } = useSaathi(code)
  const [resetting, setResetting] = useState(false)

  useEffect(() => {
    if (state.closeCode === 4401) onWrongCode()
  }, [state.closeCode, onWrongCode])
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
        {state.status === 'closed' && state.closeCode !== 4401 && (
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
  const [code, setCode] = useState(() => sessionStorage.getItem(CODE_KEY) ?? '')
  const [error, setError] = useState(null)
  const enter = (value) => {
    sessionStorage.setItem(CODE_KEY, value)
    setError(null)
    setCode(value)
  }
  const wrongCode = () => {
    sessionStorage.removeItem(CODE_KEY)
    setError('Wrong access code')
    setCode('')
  }
  return (
    <Layout style={{ minHeight: '100vh' }}>
      {code ? <Live code={code} onWrongCode={wrongCode} /> : (
        <>
          <Gate error={error} onEnter={enter} />
          <Layout.Footer style={{ textAlign: 'center' }}><Tag color="orange">Synthetic demo data</Tag></Layout.Footer>
        </>
      )}
    </Layout>
  )
}
