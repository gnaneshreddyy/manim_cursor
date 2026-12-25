import { useEffect, useState } from 'react'
import { createLesson, getLanguages, uploadDocument } from '../api'

const TYPES = '.pdf,.pptx,.docx,.txt,.md'

export default function Question({ onCreated }) {
  const [topic, setTopic] = useState('')
  const [file, setFile] = useState(null)
  const [reading, setReading] = useState('')
  const [pages, setPages] = useState('')
  const [languages, setLanguages] = useState([{ code: 'en', label: 'English' }])
  const [language, setLanguage] = useState(() => localStorage.getItem('language') ?? 'en')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    getLanguages().then(setLanguages, () => {}) // The library reports it when the engine is not running.
  }, [])

  async function choose(event) {
    const chosen = event.target.files[0]
    event.target.value = ''
    if (!chosen) return
    setError('')
    setReading(chosen.name)
    try {
      setFile(await uploadDocument(chosen))
      setPages('')
    } catch (problem) {
      setError(problem.message)
    }
    setReading('')
  }

  async function send(event) {
    event.preventDefault()
    setSending(true)
    setError('')
    localStorage.setItem('language', language)
    try {
      const lesson = await createLesson({ topic: topic.trim(), language, document: file?.id, pages: file ? pages : '' })
      onCreated(lesson.id)
    } catch (problem) {
      setError(problem.message)
      setSending(false)
    }
  }

  return (
    <form className="question" onSubmit={send}>
      <label htmlFor="topic">{file ? 'What should it explain? (optional)' : 'Topic or question'}</label>
      <div className="question-row">
        <input
          id="topic"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
          placeholder={file ? 'The main idea' : 'Why do perpendicular slopes multiply to −1?'}
          maxLength={300}
        />
        <button className="primary" disabled={sending || reading !== '' || (!file && topic.trim().length < 3)}>
          {sending ? 'Starting…' : 'Make lesson'}
        </button>
      </div>

      <div className="question-options">
        <label>
          Language
          <select value={language} onChange={(event) => setLanguage(event.target.value)}>
            {languages.map(({ code, label }) => (
              <option key={code} value={code} lang={code}>{label}</option>
            ))}
          </select>
        </label>
        {file ? (
          <>
            <label>
              {`Which ${file.unit}s of ${file.count}?`}
              <input value={pages} onChange={(event) => setPages(event.target.value)} placeholder="Such as 3-5, 8" maxLength={100} />
            </label>
            <p className="file">
              <span>{file.name}</span>
              <button type="button" onClick={() => setFile(null)}>Remove</button>
            </p>
          </>
        ) : (
          <label className="upload">
            <input type="file" accept={TYPES} onChange={choose} disabled={reading !== ''} />
            <span>{reading ? `Reading ${reading}…` : 'Use my notes or book'}</span>
          </label>
        )}
      </div>
      <p className="hint">
        {file
          ? 'The text you choose is sent to the AI model’s provider, which may keep it. Do not use private files.'
          : 'Best at calculus, trigonometry, coordinate geometry, rotational physics and kinematics. Files: PDF, PowerPoint, Word or text.'}
      </p>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  )
}
