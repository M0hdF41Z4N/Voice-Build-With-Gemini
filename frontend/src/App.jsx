// Shell: collapsible sidebar (sessions + the officer's customers), header with status, metrics and reset, the
// Live desk or Session log, and the first-visit tour. No access code: judges open the link directly.
import { useEffect, useRef, useState } from 'react'
import { Alert, App as AntApp, Badge, Button, Flex, Layout, Statistic, Tag, Tooltip, Typography, theme } from 'antd'
import {
  CommentOutlined, MenuFoldOutlined, MenuUnfoldOutlined, QuestionCircleOutlined, ReloadOutlined, TableOutlined, UserOutlined,
} from '@ant-design/icons'
import { Conversations } from '@ant-design/x'
import Desk from './Desk.jsx'
import SessionLog from './SessionLog.jsx'
import GuideTour, { tourSeen } from './Tour.jsx'
import { useSaathi } from './useSaathi.js'

const { Text, Title } = Typography
const CUSTOMERS = 'My customers'
const METRIC = { title: { fontSize: 11, marginBottom: 0 }, content: { fontSize: 15, lineHeight: 1.3 } }
const narrow = () => window.matchMedia('(max-width: 991.98px)').matches // antd's lg breakpoint

function Live() {
  const { message, modal } = AntApp.useApp()
  const { token } = theme.useToken()
  const { state, sendText, toggleMic, reset, reconnect } = useSaathi()
  const [resetting, setResetting] = useState(false)
  const [view, setView] = useState('desk')
  const [mobile, setMobile] = useState(narrow)
  const [collapsed, setCollapsed] = useState(narrow)
  const [tourOpen, setTourOpen] = useState(() => !tourSeen())
  const targets = {
    sidebar: useRef(null), menu: useRef(null), chips: useRef(null), sender: useRef(null),
    panel: useRef(null), metrics: useRef(null), reset: useRef(null),
  }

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
  // no login on the prototype: every visitor shares one demo dataset, so warn before wiping it
  const confirmReset = () => modal.confirm({
    title: 'Reset the demo for everyone?',
    content: 'This demo has no logins, so all visitors share the same data. Resetting deletes the notes, pending applications, reminders and messages Saathi has made, for everyone using the link right now. Anyone in the middle of a run will see their work disappear.',
    okText: 'Reset for everyone',
    okButtonProps: { danger: true },
    cancelText: 'Cancel',
    onOk: doReset,
  })
  const onMic = () => toggleMic().catch(() => {})

  const live = state.status === 'live'
  const language = state.turnEnds.at(-1)?.language
  const { firstWordsMs, costUsd, turnCount } = state.metrics
  const items = [
    { key: 'desk', label: 'Live desk', icon: <CommentOutlined />, group: 'Session' },
    { key: 'log', label: 'Session log', icon: <TableOutlined />, group: 'Session' },
    ...state.customers.map((c) => ({
      key: `customer:${c.name}`, group: CUSTOMERS, icon: <UserOutlined />, disabled: !live,
      label: (
        <Flex vertical>
          <Text ellipsis>{c.name}</Text>
          <Text type="secondary" ellipsis style={{ fontSize: 12 }}>{c.file_id} · {c.stage}</Text>
        </Flex>
      ),
    })),
  ]
  const pick = (key) => {
    const customer = state.customers.find((c) => key === `customer:${c.name}`)
    // same phrasing as demo query 1, so the model opens the file with get_customer_file
    if (customer) sendText(`${customer.name} ka home loan file kahan tak pahuncha?`)
    setView(customer ? 'desk' : key)
    if (mobile) setCollapsed(true)
  }
  const newSession = () => {
    reconnect()
    setView('desk')
    if (mobile) setCollapsed(true)
  }
  const startTour = () => {
    setView('desk') // the tour points at the desk's chips, mic and side panel
    setTourOpen(true)
  }
  // the tour's sidebar step points at the menu button while the sidebar is closed
  const tourTargets = { ...targets, sidebar: collapsed ? targets.menu : targets.sidebar }

  return (
    <Layout hasSider style={{ minHeight: '100vh', background: token.colorBgContainer }}>
      <Layout.Sider ref={targets.sidebar} width={272} collapsedWidth={0} collapsed={collapsed} trigger={null}
        breakpoint="lg" onBreakpoint={(below) => { setMobile(below); setCollapsed(below) }}
        style={{
          background: token.colorBgLayout, height: '100vh', top: 0, left: 0, zIndex: 20, overflow: 'hidden',
          position: mobile ? 'fixed' : 'sticky', borderRight: collapsed ? 0 : `1px solid ${token.colorBorderSecondary}`,
        }}>
        <Flex vertical style={{ height: '100%' }}>
          <Flex justify="space-between" align="center" style={{ padding: '12px 12px 4px 20px' }}>
            <Title level={4} style={{ margin: 0, color: token.colorPrimary }}>Saathi</Title>
            <Tooltip title="Close sidebar">
              <Button type="text" icon={<MenuFoldOutlined />} aria-label="Close sidebar" onClick={() => setCollapsed(true)} />
            </Tooltip>
          </Flex>
          <Conversations style={{ flex: 1, overflowY: 'auto', width: 272 }}
            styles={{ item: { height: 'auto', paddingBlock: 6 } }}
            creation={{ label: 'New session', onClick: newSession }}
            activeKey={view} onActiveChange={pick} items={items}
            groupable={{ collapsible: (group) => group === CUSTOMERS }} />
          <Text type="secondary" style={{ padding: '8px 20px 16px', fontSize: 12 }}>
            Customers are synthetic: invented for this prototype.
          </Text>
        </Flex>
      </Layout.Sider>
      {mobile && !collapsed && (
        <div aria-hidden onClick={() => setCollapsed(true)} style={{ position: 'fixed', inset: 0, zIndex: 19, background: token.colorBgMask }} />
      )}
      <Layout style={{ background: token.colorBgContainer, minWidth: 0 }}>
        <Layout.Header style={{
          background: token.colorBgContainer, height: 'auto', lineHeight: 'normal', padding: '8px 16px',
          borderBottom: `1px solid ${token.colorBorderSecondary}`, position: 'sticky', top: 0, zIndex: 10,
        }}>
          <Flex justify="space-between" align="center" wrap gap={8}>
            <Flex align="center" gap={8} wrap>
              {collapsed && (
                <Tooltip title="Open sidebar">
                  <Button ref={targets.menu} type="text" icon={<MenuUnfoldOutlined />} aria-label="Open sidebar" onClick={() => setCollapsed(false)} />
                </Tooltip>
              )}
              {collapsed && <Title level={4} style={{ margin: 0, color: token.colorPrimary }}>Saathi</Title>}
              <Badge status={live ? 'processing' : 'default'} text={live ? 'LIVE' : state.status} />
              <Tag>{language ? `Language: ${language}` : 'Language: auto'}</Tag>
              {state.micOn && <Tag color="green">Mic on · noise suppression</Tag>}
            </Flex>
            <Flex align="center" gap={16} wrap>
              <Tag color="orange" style={{ marginInlineEnd: 0 }}>Synthetic demo data</Tag>
              <Tooltip title="Take the tour">
                <Button type="text" shape="circle" icon={<QuestionCircleOutlined />} aria-label="Take the tour" onClick={startTour} />
              </Tooltip>
              <Flex ref={targets.metrics} gap={16}>
                <Statistic styles={METRIC} title="First words" value={firstWordsMs ?? '–'} suffix={firstWordsMs != null ? 'ms' : ''} />
                <Statistic styles={METRIC} title="Cost, last turn" value={costUsd != null ? `$${costUsd.toFixed(4)}` : '–'} />
                <Statistic styles={METRIC} title="Turns" value={turnCount} />
              </Flex>
              <Button ref={targets.reset} icon={<ReloadOutlined />} loading={resetting} onClick={confirmReset}>Reset demo</Button>
            </Flex>
          </Flex>
        </Layout.Header>
        <Layout.Content style={{ padding: 16 }}>
          <div style={{ maxWidth: 1280, margin: '0 auto' }}>
            {state.status === 'closed' && (
              <Alert type="warning" showIcon style={{ marginBottom: 12 }}
                title={state.closeCode === 4429 ? 'Too many sessions, try again shortly' : 'Session ended'}
                action={<Button size="small" onClick={reconnect}>Reconnect</Button>} />
            )}
            {view === 'desk'
              ? <Desk state={state} sendText={sendText} toggleMic={onMic} targets={targets} />
              : <SessionLog state={state} />}
          </div>
        </Layout.Content>
      </Layout>
      <GuideTour open={tourOpen} onClose={() => setTourOpen(false)} targets={tourTargets} />
    </Layout>
  )
}

export default function App() {
  return <Live />
}
