// Live desk: conversation with a ThoughtChain of tool cards per turn, confirm card, chips, typed fallback, side panel.
import { useState } from 'react'
import { Badge, Button, Card, Col, ConfigProvider, Empty, Flex, Row, Tag, Tooltip, Typography } from 'antd'
import { AudioMutedOutlined, AudioOutlined } from '@ant-design/icons'
import { Bubble, Prompts, Sender, ThoughtChain } from '@ant-design/x'
import { ConfirmCard, CustomerFile, Sources, TIER_COLORS, TOOL_LABELS, ToolCard } from './cards.jsx'
import { queries } from './queries.js'

const { Text } = Typography
const ARABIC = /[؀-ۿ]/
const ROLES = {
  officer: { placement: 'end', variant: 'filled' },
  saathi: { placement: 'start', variant: 'outlined' },
  tool: { placement: 'start', variant: 'borderless' },
}

function chainItem(t) {
  return {
    key: String(t.id),
    title: TOOL_LABELS[t.name] ?? t.name,
    description: <><Tag color={TIER_COLORS[t.tier]}>{t.tier}</Tag>{t.status}</>,
    status: t.status === 'error' ? 'error' : 'success',
    content: <ToolCard tool={t} />,
    collapsible: true,
  }
}

// Turns and tool chains in arrival order; one ThoughtChain bubble per turn's tool calls.
function bubbles(state) {
  const chains = {}
  for (const t of state.tools) (chains[t.ex] ??= { id: t.id, tools: [] }).tools.push(t)
  const rows = [
    ...state.turns.map((t) => ({
      id: t.id,
      item: {
        key: `t${t.id}`,
        role: t.role,
        content: ARABIC.test(t.text)
          ? <ConfigProvider direction="rtl"><div dir="rtl">{t.text}</div></ConfigProvider>
          : t.text,
        footer: t.interrupted ? <Tag>interrupted</Tag> : undefined,
      },
    })),
    ...Object.values(chains).map((c) => ({
      id: c.id,
      item: {
        key: `c${c.id}`,
        role: 'tool',
        // keyed on length: remount so tools that arrive later in the turn start expanded too
        content: <ThoughtChain key={c.tools.length} items={c.tools.map(chainItem)} defaultExpandedKeys={c.tools.map((t) => String(t.id))} />,
        styles: { content: { width: '100%' } },
      },
    })),
  ].sort((a, b) => a.id - b.id).map((r) => r.item)
  const last = state.turns.at(-1)
  if (state.status === 'live' && last?.role === 'officer' && last.final) {
    rows.push({ key: 'thinking', role: 'saathi', content: '', loading: true })
  }
  return rows
}

function sessionActions(tools) {
  const actions = []
  for (const t of tools) {
    if (t.name === 'list_missing_documents' && t.status === 'done') {
      t.result.auto_actions.forEach((a) => actions.push({ key: `${t.id}${a.kind}`, tier: 'auto', text: a.detail }))
    } else if (['sent', 'submitted', 'refused', 'cancelled'].includes(t.status)) {
      actions.push({ key: t.id, tier: t.tier, text: `${TOOL_LABELS[t.name] ?? t.name}: ${t.status}` })
    }
  }
  return actions
}

export default function Desk({ state, sendText, toggleMic }) {
  const [draft, setDraft] = useState('')
  const [micBusy, setMicBusy] = useState(false) // waiting for mic permission: blocks a second click that would start a second capture
  const live = state.status === 'live'
  const sources = [...new Map(state.tools.flatMap((t) => t.result?.sources ?? []).map((s) => [s.id, s])).values()]
  const actions = sessionActions(state.tools)
  const language = state.turnEnds.at(-1)?.language

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} lg={16}>
        <Flex vertical gap={12}>
          <Flex gap={8} align="center" wrap>
            <Badge status={live ? 'processing' : 'default'} text={live ? 'LIVE' : state.status} />
            <Tag>{language ? `Language: ${language}` : 'Language: auto'}</Tag>
            {state.micOn && <Tag color="green">Mic on · noise suppression</Tag>}
          </Flex>
          <Card size="small" styles={{ body: { padding: 8 } }}>
            <Bubble.List role={ROLES} items={bubbles(state)} autoScroll style={{ height: 'max(320px, calc(100vh - 560px))' }} />
            {!state.turns.length && <Empty description="Tap the mic and ask, or try a chip below." />}
          </Card>
          {/* mic + typing sit right under the conversation so both stay in view together */}
          <Sender value={draft} onChange={setDraft} disabled={!live}
            placeholder={state.micOn ? 'Listening… tap the mic to stop, or type here' : 'Tap the mic to talk, or type here (Enter to send)'}
            onSubmit={(text) => { sendText(text); setDraft('') }}
            prefix={
              <Tooltip title={state.micOn ? 'Stop microphone' : 'Start microphone'}>
                <Button shape="circle" size="large" type={state.micOn ? 'primary' : 'default'} danger={state.micOn}
                  icon={state.micOn ? <AudioMutedOutlined /> : <AudioOutlined />} disabled={!live} loading={micBusy}
                  aria-label={state.micOn ? 'Stop microphone' : 'Start microphone'} aria-pressed={state.micOn}
                  onClick={async () => { setMicBusy(true); await toggleMic(); setMicBusy(false) }} />
              </Tooltip>
            } />
          {state.pending && <ConfirmCard tool={state.pending} onAnswer={sendText} />}
          <Prompts title="Try saying" wrap styles={{ item: { padding: '4px 10px', maxWidth: '100%', whiteSpace: 'normal' } }}
            items={queries.map((q, i) => ({ key: String(i), label: `${i + 1}. ${q.text}`, disabled: !live }))}
            onItemClick={({ data }) => sendText(queries[Number(data.key)].text)} />
        </Flex>
      </Col>
      <Col xs={24} lg={8}>
        <Flex vertical gap={12}>
          <Card size="small" title="Customer file">
            {state.customer ? <CustomerFile file={state.customer} /> : <Empty description="Ask about a customer" />}
          </Card>
          <Card size="small" title="Actions this session">
            {actions.length ? (
              <Flex vertical gap={6}>
                {actions.map((a) => (
                  <Flex key={a.key} gap={8} align="center"><Tag color={TIER_COLORS[a.tier]}>{a.tier}</Tag><Text>{a.text}</Text></Flex>
                ))}
              </Flex>
            ) : <Text type="secondary">None yet</Text>}
          </Card>
          <Card size="small" title="Sources cited">
            {sources.length ? <Sources sources={sources} /> : <Text type="secondary">None yet</Text>}
          </Card>
        </Flex>
      </Col>
    </Row>
  )
}
