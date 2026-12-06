// First-visit guided tour. localStorage 'saathi.tour' records 'done' or 'skipped' so it opens only once.
import { Button, Tour } from 'antd'

const KEY = 'saathi.tour'

// storage can be blocked (strict cookie settings): then treat the tour as seen rather than crash the app
export function tourSeen() {
  try { return localStorage.getItem(KEY) !== null } catch { return true }
}

function remember(value) {
  try { localStorage.setItem(KEY, value) } catch { /* blocked storage: the tour may show again next visit */ }
}

export default function GuideTour({ open, onClose, targets }) {
  const at = (name) => () => targets[name]?.current
  const steps = [
    {
      title: 'Welcome to Saathi',
      description: 'A voice co-pilot for a home-loan officer at an Indian bank. It answers in the language you speak, reads the bank system, and never approves anything on its own. This tour takes under a minute.',
      target: null,
    },
    {
      title: 'Sessions and customers',
      description: 'Start a new session, switch to the session log, and open "My customers" to see this officer\'s loan files with their current stage. Click a customer to ask Saathi about their file.',
      target: at('sidebar'),
    },
    {
      title: 'Try saying',
      description: 'The 10 demo questions. They build on each other (later ones say "uska", meaning the last customer named), so run them in order. Click one to send it.',
      target: at('chips'),
    },
    {
      title: 'Talk or type',
      description: 'Tap the mic and speak in Hindi, English, Hinglish, Tamil or a mix. Saathi answers aloud, and you can talk over it to interrupt. Or type and press Enter.',
      target: at('sender'),
    },
    {
      title: 'What Saathi did',
      description: 'The customer file, every action with its tier, and the policy sources it quoted. Blue = done automatically, gold = waits for your "haan", red = never allowed.',
      target: at('panel'),
    },
    {
      title: 'Speed and cost',
      description: 'How long until Saathi\'s first spoken word, and what the last turn cost in Gemini usage.',
      target: at('metrics'),
    },
    {
      title: 'Reset demo',
      description: 'Puts the seeded customers back. Everyone shares this data, so it resets for all visitors.',
      target: at('reset'),
    },
    {
      title: 'One request before you start',
      description: (
        <>
          <p>A stranger could hold all 5 session slots, so judges would get &quot;Too many sessions&quot;.</p>
          <p style={{ marginBottom: 0 }}>Each open tab holds one slot, so please close this tab when you are done. If you see that message, wait a few minutes and press Reconnect.</p>
        </>
      ),
      target: null,
    },
  ]
  // Finish also calls onClose, with the last step as current
  const close = (current) => {
    remember(current === steps.length - 1 ? 'done' : 'skipped')
    onClose()
  }
  return (
    <Tour open={open} steps={steps} onClose={close}
      actionsRender={(buttons, { current, total }) => (current < total - 1
        ? <><Button size="small" type="text" onClick={() => close(current)}>Skip tour</Button>{buttons}</>
        : buttons)} />
  )
}
