import { useEffect, useState } from 'react'
import Lesson from './components/Lesson'
import Library from './components/Library'
import Question from './components/Question'

const lessonInUrl = () => window.location.hash.match(/^#\/lesson\/([a-z0-9_]+)$/)?.[1] ?? null

export default function App() {
  const [lessonId, setLessonId] = useState(lessonInUrl)

  useEffect(() => {
    const follow = () => setLessonId(lessonInUrl())
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  if (lessonId) return <Lesson key={lessonId} id={lessonId} />

  return (
    <main className="home">
      <h1>What do you want to see?</h1>
      <p className="lead">
        Ask about a topic and watch it drawn. Lost at any moment? Say so, and that moment gets its own
        explanation.
      </p>
      <Question onCreated={(id) => (window.location.hash = `#/lesson/${id}`)} />
      <Library />
    </main>
  )
}
