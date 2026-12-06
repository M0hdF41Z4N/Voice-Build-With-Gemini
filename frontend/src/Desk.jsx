// Live desk: conversation with a ThoughtChain of tool cards per turn (or a welcome with the 10 suggestions while empty),
// confirm card, suggestion chips, typed fallback, side panel.
import { useState } from 'react'
import { Button, Card, Col, ConfigProvider, Empty, Flex, Row, Tag, Tooltip, Typography } from 'antd'
import { AudioMutedOutlined, AudioOutlined, BulbOutlined } from '@ant-design/icons'
import { Bubble, Prompts, Sender, ThoughtChain, Welcome } from '@ant-design/x'
import { ConfirmCard, CustomerFile, Sources, TIER_COLORS, TOOL_LABELS, ToolCard } from './cards.jsx'
import { queries } from './queries.js'

const { Text } = Typography
const ARABIC = /[؀-ۿ]/
const CHAT_HEIGHT = 'max(360px, calc(100vh - 250px))' // header, input and chip row stay in view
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

export default function Desk({ state, sendText, toggleMic, targets }) {
  const [draft, setDraft] = useState('')
  const [micBusy, setMicBusy] = useState(false) // waiting for mic permission: blocks a second click that would start a second capture
  const live = state.status === 'live'
  const sources = [...new Map(state.tools.flatMap((t) => t.result?.sources ?? []).map((s) => [s.id, s])).values()]
  const actions = sessionActions(state.tools)
  const started = state.turns.length > 0 || state.tools.length > 0
  const ask = ({ data }) => sendText(queries[Number(data.key)].text)

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} lg={16}>
        <Flex vertical gap={12}>
          {started ? (
            <Bubble.List role={ROLES} items={bubbles(state)} autoScroll style={{ height: CHAT_HEIGHT }} />
          ) : (
            <Flex vertical justify="center" gap={24} style={{ minHeight: CHAT_HEIGHT, padding: '16px 8px' }}>
              <Welcome variant="borderless" title="Namaste, I'm Saathi"
                description="Your voice co-pilot for home-loan files. Tap the mic and ask in any language mix, or start with a suggestion. Saathi reads the bank system and policy, and anything that sends or submits waits for your yes." />
              <div ref={targets.chips}>
                <Prompts title={<><BulbOutlined /> Try saying: the 10 demo questions, in order</>} wrap
                  styles={{ item: { flex: '1 1 260px' } }}
                  items={queries.map((q, i) => ({ key: String(i), label: q.label, description: q.text, disabled: !live }))}
                  onItemClick={ask} />
              </div>
            </Flex>
          )}
          {state.pending && <ConfirmCard tool={state.pending} onAnswer={sendText} />}
          {started && (
            <div ref={targets.chips}>
              <Prompts styles={{ item: { padding: '4px 10px' } }} onItemClick={ask}
                items={queries.map((q, i) => ({ key: String(i), label: <span title={q.text}>{q.label}</span>, disabled: !live }))} />
            </div>
          )}
          {/* mic + typing sit right under the conversation so both stay in view together */}
          <div ref={targets.sender}>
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
          </div>
        </Flex>
      </Col>
      <Col xs={24} lg={8}>
        <Flex vertical gap={12} ref={targets.panel}>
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
