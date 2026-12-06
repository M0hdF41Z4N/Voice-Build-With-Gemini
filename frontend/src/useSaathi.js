// Websocket + audio + event reducer: the only code that touches the socket.
import { useCallback, useEffect, useReducer, useRef } from 'react'
import { play, startMic, stopAll, stopMic } from './audio.js'

const initial = {
  status: 'idle', // idle | connecting | live | closed
  closeCode: null,
  micOn: false,
  exchange: 0, // bumps on every turn_end, so the session log can group turns, tools and metrics
  turns: [], // {id, role, text, final, interrupted, ex}
  tools: [], // tool events in arrival order, each with id (shared counter with turns) and ex
  pending: null,
  customer: null,
  customers: [], // the officer's loan files for the sidebar: {name, file_id, stage, requested_amount_inr}
  metrics: { firstWordsMs: null, costUsd: null, turnCount: 0 },
  turnEnds: [], // {ex, firstWordsMs, costUsd, language}
  error: null, // {id, message}: latest server or mic error, shown once by the UI
}

let nextId = 1

function reducer(state, a) {
  switch (a.type) {
    case 'connecting':
      return { ...initial, status: 'connecting', customers: state.customers }
    case 'open':
      return { ...state, status: 'live' }
    case 'closed':
      return { ...state, status: 'closed', closeCode: a.code, micOn: false, pending: null }
    case 'mic':
      return { ...state, micOn: a.on }
    case 'clear':
      return { ...initial, status: state.status, customers: state.customers }
    case 'customers':
      return { ...state, customers: a.list }
    case 'transcript': {
      const turns = [...state.turns]
      const last = turns.findLastIndex((t) => t.role === a.role)
      // text is the whole bubble so far: a partial updates its bubble in place, a final closes it
      if (last !== -1 && !turns[last].final && last === turns.length - 1) {
        turns[last] = { ...turns[last], text: a.text, final: a.final }
      } else {
        turns.push({ id: nextId++, role: a.role, text: a.text, final: a.final, interrupted: false, ex: state.exchange })
      }
      return { ...state, turns }
    }
    case 'interrupted': {
      const turns = [...state.turns]
      const last = turns.findLastIndex((t) => t.role === 'saathi')
      if (last !== -1) turns[last] = { ...turns[last], interrupted: true, final: true }
      return { ...state, turns }
    }
    case 'tool': {
      const tool = { ...a, id: nextId++, ex: state.exchange }
      let { pending, customer } = state
      if (a.status === 'pending') pending = tool
      else if (['sent', 'submitted', 'cancelled'].includes(a.status)) pending = null
      if (a.name === 'get_customer_file' && a.status === 'done') customer = a.result
      return { ...state, tools: [...state.tools, tool], pending, customer }
    }
    case 'error':
      return { ...state, error: { id: nextId++, message: a.message } }
    case 'turn_end':
      return {
        ...state,
        exchange: state.exchange + 1,
        metrics: { firstWordsMs: a.first_words_ms, costUsd: a.cost_usd, turnCount: state.metrics.turnCount + 1 },
        turnEnds: [...state.turnEnds, { ex: state.exchange, firstWordsMs: a.first_words_ms, costUsd: a.cost_usd, language: a.language }],
      }
    default:
      return state
  }
}

export function useSaathi() {
  const [state, dispatch] = useReducer(reducer, initial)
  const ws = useRef(null)

  const loadCustomers = useCallback(async () => {
    const res = await fetch('/api/customers').catch(() => null)
    if (res?.ok) dispatch({ type: 'customers', list: await res.json() })
    else dispatch({ type: 'error', message: 'Customer list unavailable: the bank system did not answer' })
  }, [])

  // also "New session": close the old socket first so it frees its server slot (MAX_SESSIONS)
  const connect = useCallback(() => {
    const old = ws.current
    ws.current = null
    old?.close()
    stopMic()
    stopAll()
    dispatch({ type: 'connecting' })
    loadCustomers()
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const sock = new WebSocket(`${proto}://${location.host}/ws`)
    sock.binaryType = 'arraybuffer'
    sock.onopen = () => dispatch({ type: 'open' })
    sock.onclose = (e) => {
      if (ws.current !== sock) return // an old socket, e.g. from StrictMode's double mount
      ws.current = null
      stopMic()
      dispatch({ type: 'closed', code: e.code })
    }
    sock.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) return play(e.data)
      const event = JSON.parse(e.data)
      if (event.type === 'interrupted') stopAll()
      if (event.type === 'tool' && event.status === 'submitted') loadCustomers() // the file's stage changed
      dispatch(event)
    }
    ws.current = sock
  }, [loadCustomers])

  useEffect(() => {
    connect()
    return () => {
      const sock = ws.current
      ws.current = null
      sock?.close()
      stopMic()
      stopAll()
    }
  }, [connect])

  const sendText = useCallback((text) => {
    if (ws.current?.readyState === WebSocket.OPEN && text.trim()) {
      ws.current.send(JSON.stringify({ type: 'text', text: text.trim() }))
    }
  }, [])

  const toggleMic = useCallback(async () => {
    if (state.micOn) {
      stopMic()
      return dispatch({ type: 'mic', on: false })
    }
    try {
      if (await startMic((chunk) => ws.current?.readyState === WebSocket.OPEN && ws.current.send(chunk))) {
        dispatch({ type: 'mic', on: true })
      }
    } catch (err) {
      dispatch({ type: 'error', message: `Microphone unavailable: ${err.message}` })
      throw err
    }
  }, [state.micOn])

  const reset = useCallback(async () => {
    const res = await fetch('/api/reset', { method: 'POST' })
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Reset failed (${res.status})`)
    stopAll()
    dispatch({ type: 'clear' })
    loadCustomers()
  }, [loadCustomers])

  return { state, sendText, toggleMic, reset, reconnect: connect }
}
