import { useState } from 'react'
import { clock } from '../api'

const reasons = [
  ['too_fast', 'It went too fast'],
  ['missing_background', 'I’m missing some background'],
  ['want_example', 'Show me another example'],
  ['why', 'I don’t see why it’s true'],
]

export default function Lost({ at, beat, onSend, onClose }) {
  const [reason, setReason] = useState('too_fast')
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  async function send(event) {
    event.preventDefault()
    setSending(true)
    try {
      await onSend({ reason, question })
    } catch (problem) {
      setError(problem.message)
      setSending(false)
    }
  }

  return (
    <form className="lost" onSubmit={send} aria-label="Explain this part">
      <p className="lost-quote">
        <span className="time">{clock(at)}</span> {beat.narration}
      </p>
      <fieldset>
        <legend>What would help?</legend>
        {reasons.map(([value, label]) => (
          <label key={value}>
            <input
              type="radio"
              name="reason"
              value={value}
              checked={reason === value}
              onChange={() => setReason(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <label className="lost-words">
        In your own words (optional)
        <input value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={500} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="lost-actions">
        <button className="primary" disabled={sending}>{sending ? 'Sending…' : 'Explain this part'}</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </div>
    </form>
  )
}
