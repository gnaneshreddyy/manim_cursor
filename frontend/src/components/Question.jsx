import { useState } from 'react'
import { createLesson } from '../api'

export default function Question({ onCreated }) {
  const [topic, setTopic] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  async function send(event) {
    event.preventDefault()
    setSending(true)
    setError('')
    try {
      onCreated((await createLesson(topic.trim())).id)
    } catch (problem) {
      setError(problem.message)
      setSending(false)
    }
  }

  return (
    <form className="question" onSubmit={send}>
      <label htmlFor="topic">Topic or question</label>
      <div className="question-row">
        <input
          id="topic"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
          placeholder="Why do perpendicular slopes multiply to −1?"
          minLength={3}
          maxLength={300}
          required
        />
        <button className="primary" disabled={sending || topic.trim().length < 3}>
          {sending ? 'Starting…' : 'Make lesson'}
        </button>
      </div>
      <p className="hint">Best at calculus, trigonometry, coordinate geometry, rotational physics and kinematics.</p>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  )
}
