import { useEffect, useState } from 'react'
import Lesson from './components/Lesson'
import Library from './components/Library'
import Question from './components/Question'

const lessonInUrl = () => window.location.hash.match(/^#\/lesson\/([a-z0-9_]+)$/)?.[1] ?? null

export default function App() {
  const [lessonId, setLessonId] = useState(lessonInUrl)
  const [reused, setReused] = useState(null)

  useEffect(() => {
    const follow = () => {
      const id = lessonInUrl()
      setLessonId(id)
      if (!id) setReused(null) // The note is only for right after asking.
    }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  function open(lesson) {
    setReused(lesson.reused ? lesson.id : null)
    window.location.hash = `#/lesson/${lesson.id}`
  }

  if (lessonId) return <Lesson key={lessonId} id={lessonId} reused={reused === lessonId} onCreated={open} />

  return (
    <main className="home">
      <h1>What do you want to see?</h1>
      <p className="lead">
        Ask about a topic and watch it drawn. Lost at any moment? Say so, and that moment gets its own
        explanation.
      </p>
      <Question onCreated={open} />
      <Library />
    </main>
  )
}
