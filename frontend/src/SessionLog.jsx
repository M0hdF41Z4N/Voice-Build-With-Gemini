// Session log: one row per turn, built from client state (no API).
import { Table, Tag } from 'antd'
import { TIER_COLORS, TOOL_LABELS } from './cards.jsx'

function rows(state) {
  const byEx = new Map()
  const row = (ex) => byEx.get(ex) ?? byEx.set(ex, { key: ex, n: ex + 1, officer: [], saathi: [], tools: [], tiers: [] }).get(ex)
  for (const t of state.turns) row(t.ex)[t.role].push(t.interrupted ? `${t.text} [interrupted]` : t.text)
  for (const t of state.tools) {
    const r = row(t.ex)
    r.tools.push(`${TOOL_LABELS[t.name] ?? t.name} (${t.status})`)
    if (!r.tiers.includes(t.tier)) r.tiers.push(t.tier)
  }
  for (const e of state.turnEnds) Object.assign(row(e.ex), { firstWordsMs: e.firstWordsMs, costUsd: e.costUsd })
  return [...byEx.values()].sort((a, b) => a.n - b.n)
}

const columns = [
  { title: '#', dataIndex: 'n', width: 48 },
  { title: 'Officer said', dataIndex: 'officer', render: (v) => v.join(' ') },
  { title: 'Saathi said', dataIndex: 'saathi', render: (v) => v.join(' ') },
  {
    title: 'Tools', dataIndex: 'tools', render: (v) => v.join(', '),
    filters: Object.entries(TOOL_LABELS).map(([, label]) => ({ text: label, value: label })),
    onFilter: (value, r) => r.tools.some((t) => t.startsWith(value)),
  },
  {
    title: 'Tier', dataIndex: 'tiers',
    render: (v) => v.map((t) => <Tag key={t} color={TIER_COLORS[t]}>{t}</Tag>),
    filters: Object.keys(TIER_COLORS).map((t) => ({ text: t, value: t })),
    onFilter: (value, r) => r.tiers.includes(value),
  },
  { title: 'First words (ms)', dataIndex: 'firstWordsMs', width: 110, render: (v) => v ?? '–' },
  { title: 'Cost (USD)', dataIndex: 'costUsd', width: 100, render: (v) => (v == null ? '–' : `$${v.toFixed(4)}`) },
]

export default function SessionLog({ state }) {
  return <Table size="small" columns={columns} dataSource={rows(state)} pagination={false} scroll={{ x: 800 }} />
}
