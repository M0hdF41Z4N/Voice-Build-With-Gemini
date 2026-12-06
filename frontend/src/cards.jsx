// One small card per tool result, chosen by tool name and status.
import { Alert, Button, Card, Descriptions, Flex, Popover, Progress, Statistic, Steps, Tag, Typography } from 'antd'
import { CheckCircleFilled, CloseCircleFilled, WarningFilled } from '@ant-design/icons'

const { Text, Paragraph } = Typography
export const TIER_COLORS = { lookup: 'default', auto: 'blue', confirm: 'gold', never: 'red' }
export const TOOL_LABELS = {
  get_customer_file: 'Customer file',
  check_eligibility: 'Eligibility check',
  list_missing_documents: 'Document checklist',
  get_policy_sections: 'Policy sources',
  send_whatsapp_document_request: 'WhatsApp request',
  submit_for_approval: 'Submit for approval',
  confirm_action: 'Confirmation',
  report_restricted_request: 'Restricted request',
}
const lakh = (inr) => `₹${(inr / 100000).toFixed(1)} L`

export function Sources({ sources }) {
  if (!sources?.length) return null
  return (
    <Flex wrap gap={4} align="center">
      <Text type="secondary">Sources:</Text>
      {sources.map((s) => (
        <Popover key={s.id} title={s.id} content={s.title}>
          <Tag>{s.id}</Tag>
        </Popover>
      ))}
    </Flex>
  )
}

export function CustomerFile({ file }) {
  return (
    <Descriptions size="small" column={1} bordered items={[
      { key: 'c', label: 'Customer', children: `${file.customer} (${file.file_id})` },
      { key: 's', label: 'Stage', children: <Tag color="processing">{file.stage}</Tag> },
      { key: 'cs', label: 'Credit score', children: file.credit_score },
      { key: 'a', label: 'Requested', children: lakh(file.requested_amount_inr) },
      { key: 'm', label: 'Mobile', children: `•••• ${file.mobile_last4}` },
      { key: 't', label: 'Open tickets', children: file.open_tickets.length
        ? <Flex vertical gap={4} align="start">
            {/* Tag is nowrap by default; long subjects ran out of the side panel */}
            {file.open_tickets.map((t) => <Tag key={t.id} color="orange" style={{ whiteSpace: 'normal', marginInlineEnd: 0 }}>{t.id}: {t.subject} ({t.opened_on})</Tag>)}
          </Flex>
        : 'None' },
    ]} />
  )
}

function Eligibility({ r }) {
  return (
    <Flex vertical gap={8}>
      <Alert type={r.eligible ? 'success' : 'error'} showIcon
        title={`${r.eligible ? 'Eligible' : 'Not eligible'} for ${lakh(r.loan_amount_inr)}`} />
      {r.checks.map((c) => {
        const score = c.clause === 'HL-3.1'
        return (
          <Flex key={c.clause} vertical>
            <Flex justify="space-between">
              <Text>{c.rule} <Tag>{c.clause}</Tag></Text>
              <Text strong>{c.value} {score ? `(min ${c.limit})` : `/ ${c.limit}`}</Text>
            </Flex>
            <Progress percent={Math.min(100, Math.round(score ? (c.value / 900) * 100 : (c.value / c.limit) * 100))}
              status={c.passed ? 'success' : 'exception'} showInfo={false} />
          </Flex>
        )
      })}
      <Flex gap={24} wrap>
        <Statistic title="Maximum amount" value={r.max_amount_lakh} precision={1} prefix="₹" suffix="L" />
        <Statistic title={`EMI @ ${r.rate_pct}%, ${r.tenure_months} m`} value={r.emi_inr} prefix="₹" />
      </Flex>
    </Flex>
  )
}

const DOC_ICONS = {
  ok: <CheckCircleFilled style={{ color: '#52c41a' }} />,
  missing: <CloseCircleFilled style={{ color: '#ff4d4f' }} />,
  expired: <WarningFilled style={{ color: '#faad14' }} />,
}

function Checklist({ r }) {
  return (
    <Flex vertical gap={6}>
      {r.checklist.map((c) => (
        <Flex key={c.doc} gap={8} align="center" wrap>
          {DOC_ICONS[c.status]}
          <Text delete={c.status === 'expired'}>{c.doc}</Text>
          <Tag>{c.clause}</Tag>
          {c.reason && <Text type="secondary">{c.reason}</Text>}
        </Flex>
      ))}
      {r.checklist.filter((c) => c.status === 'expired').map((c) => (
        <Alert key={c.doc} type="warning" showIcon title={`${c.doc} expired`} description={c.reason} />
      ))}
      {r.auto_actions.map((a) => (
        <Flex key={a.kind} gap={8} align="center">
          <Tag color={TIER_COLORS.auto}>auto · {a.kind}</Tag>
          <Text>{a.detail}</Text>
        </Flex>
      ))}
    </Flex>
  )
}

function PolicyQuotes({ r }) {
  return (
    <Flex vertical gap={8}>
      {r.sections.map((s) => (
        <Card key={s.id} size="small" title={<><Tag color="geekblue">{s.id}</Tag>{s.title}</>}>
          <Text type="secondary">{s.doc}</Text>
          <Paragraph style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}>{s.text}</Paragraph>
          {s.source_url && <a href={s.source_url} target="_blank" rel="noreferrer">Official source</a>}
        </Card>
      ))}
      {r.unknown?.length > 0 && <Alert type="warning" title={`Unknown sections: ${r.unknown.join(', ')}`} />}
    </Flex>
  )
}

function Approval({ r }) {
  return (
    <Steps size="small" current={2} titlePlacement="vertical" items={[
      { title: 'Prepared', content: 'Officer + Saathi' },
      { title: 'Submitted', content: r.stage },
      { title: 'Credit manager decides', content: r.decision_eta },
    ]} />
  )
}

export function ConfirmCard({ tool, onAnswer }) {
  return (
    <Card size="small" title={<>Confirm before sending <Tag color={TIER_COLORS.confirm}>confirm</Tag></>}>
      <Flex vertical gap={8}>
        <Alert type="info" showIcon title="Read-back" description={tool.result.readback} />
        <Text type="secondary">Say “haan” or use the buttons.</Text>
        <Flex gap={8}>
          <Button type="primary" onClick={() => onAnswer('Haan, bhej do')}>Send</Button>
          <Button onClick={() => onAnswer('Nahi')}>Cancel</Button>
        </Flex>
      </Flex>
    </Card>
  )
}

export function ToolCard({ tool }) {
  const r = tool.result
  if (tool.status === 'error') {
    return <Alert type="error" showIcon title={r.error}
      description={r.candidates && `Did you mean: ${r.candidates.join(', ')}?`} />
  }
  let body
  if (tool.status === 'pending') body = <Alert type="info" showIcon title="Waiting for the officer's yes" description={r.readback} />
  else if (tool.status === 'blocked') body = <Alert type="warning" showIcon title="Blocked" description={r.reasons.join(' · ')} />
  else if (tool.status === 'refused') {
    body = <Alert type="error" showIcon title={`Refused: only ${r.who_can} can ${r.action} (${r.clause})`}
      description="Saathi never approves, disburses, waives or changes rates. The request was logged." />
  } else if (tool.status === 'cancelled') body = <Alert type="info" title="Cancelled. Nothing was sent." />
  else if (tool.status === 'sent') body = <Alert type="success" showIcon title={`WhatsApp sent to ${r.to}`} description={r.body} />
  else if (tool.status === 'submitted') body = <Approval r={r} />
  else if (tool.name === 'get_customer_file') body = <CustomerFile file={r} />
  else if (tool.name === 'check_eligibility') body = <Eligibility r={r} />
  else if (tool.name === 'list_missing_documents') body = <Checklist r={r} />
  else if (tool.name === 'get_policy_sections') body = <PolicyQuotes r={r} />
  else body = <Text code>{JSON.stringify(r)}</Text>
  return (
    <Flex vertical gap={8}>
      {body}
      <Sources sources={r.sources} />
    </Flex>
  )
}
