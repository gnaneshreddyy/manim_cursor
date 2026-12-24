import { useEffect, useState } from 'react'
import { getLibrary } from '../api'

const subjects = {
  calculus: 'Calculus',
  trigonometry: 'Trigonometry',
  coordinate_geometry: 'Coordinate geometry',
  rotational_physics: 'Rotational physics',
  kinematics: 'Kinematics',
}

const states = { making: 'Being planned', failed: 'Stopped' }

export default function Library() {
  const [lessons, setLessons] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getLibrary().then(setLessons, (problem) => setError(problem.message))
  }, [])

  if (error) return <p className="error" role="alert">{error}</p>
  if (!lessons) return null
  if (!lessons.length) {
    return <p className="hint">No lessons yet. To add the five samples, run: python -m lessonkit render</p>
  }

  return (
    <section aria-labelledby="library-title">
      <h2 id="library-title">Lessons</h2>
      <ul className="library">
        {lessons.map((lesson) => (
          <li key={lesson.id}>
            <a href={`#/lesson/${lesson.id}`}>
              <span className="library-title">{lesson.title}</span>
              <span className="library-note">
                {states[lesson.status] ?? subjects[lesson.subject]}
                {lesson.sample && ' · sample'}
                {lesson.document && ` · from ${lesson.document.name}`}
              </span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}
