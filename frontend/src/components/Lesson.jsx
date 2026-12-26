import { useCallback, useEffect, useRef, useState } from 'react'
import { captionsUrl, createLesson, explain, getLesson, isBusy, pageList, retry, videoUrl } from '../api'
import Beats from './Beats'
import Lost from './Lost'

const POLL_EVERY = 2000

export default function Lesson({ id, reused, onCreated }) {
  const [lesson, setLesson] = useState(null)
  const [error, setError] = useState('')
  const [chosen, setChosen] = useState(null)
  const [now, setNow] = useState(0)
  const [lostAt, setLostAt] = useState(null)
  const video = useRef(null)
  const startAt = useRef(0)

  const refresh = useCallback(
    () =>
      getLesson(id).then(
        (next) => {
          setLesson(next)
          setError('')
        },
        (problem) => setError(problem.message),
      ),
    [id],
  )

  const busy = !lesson || lesson.status === 'making' || lesson.clips.some(isBusy)
  useEffect(() => {
    refresh()
    if (!busy) return
    const timer = setInterval(refresh, POLL_EVERY)
    return () => clearInterval(timer)
  }, [refresh, busy])

  if (!lesson) {
    return (
      <main className="lesson">
        <Back />
        {error && <p className="error" role="alert">{error}</p>}
      </main>
    )
  }

  const scenes = lesson.clips.filter((clip) => clip.kind === 'scene')
  const clip = lesson.clips.find((c) => c.id === chosen) ?? scenes.find((c) => c.has_video) ?? null
  const details = lesson.clips.filter((c) => clip && c.about?.clip === clip.id)
  const beatAt = (time) => clip.timeline.find((beat) => time < beat.end) ?? clip.timeline.at(-1)

  function watch(clipId, from = 0) {
    setLostAt(null)
    if (clip?.id === clipId) return seek(from)
    startAt.current = from
    setNow(from)
    setChosen(clipId)
  }

  function seek(time) {
    video.current.currentTime = time
    video.current.play()
  }

  function begin() {
    if (startAt.current) video.current.currentTime = startAt.current
    if (chosen) video.current.play().catch(() => {}) // A browser may insist on a click first.
    startAt.current = 0
  }

  function next() {
    if (clip.about) return watch(clip.about.clip, clip.about.resume_at)
    const following = scenes[scenes.indexOf(clip) + 1]
    if (following?.has_video) watch(following.id)
  }

  function lost() {
    video.current.pause()
    setLostAt(video.current.currentTime)
  }

  async function sendLost(request) {
    const result = await explain(id, { clip: clip.id, at: lostAt, ...request })
    setLesson(result.lesson)
    setLostAt(null)
    // Someone asked this before, so it can be watched at once.
    if (result.lesson.clips.find((c) => c.id === result.clip).has_video) watch(result.clip)
  }

  const again = (clipId) => retry(id, clipId).then(setLesson, (problem) => setError(problem.message))

  function makeNew() {
    const { asked, topic, language, document } = lesson
    const from = document && { document: document.id, pages: document.pages.join(', ') }
    createLesson({ topic: asked ?? topic, language, fresh: true, ...from }).then(onCreated, (problem) => setError(problem.message))
  }

  return (
    <main className="lesson">
      <Back />
      {reused && (
        <p className="reused" role="status">
          This was asked before, so here is the saved lesson. <button onClick={makeNew}>Make a new one</button>
        </p>
      )}
      <header>
        <h1 lang={lesson.language}>{lesson.title}</h1>
        {lesson.document && <p className="hint">From {lesson.document.name}</p>}
        {lesson.prerequisites.length > 0 && (
          <p className="hint">Builds on: {lesson.prerequisites.join(', ')}</p>
        )}
        {clip && <p className="hint"><a href={`/media/${id}.mp4`} download>Download as one video</a></p>}
      </header>
      {error && <p className="error" role="alert">{error}</p>}

      {scenes.length > 1 && (
        <nav aria-label="Scenes">
          <ol className="scenes">
            {scenes.map((scene) => (
              <li key={scene.id}>
                <SceneButton scene={scene} current={scene.id === (clip?.about?.clip ?? clip?.id)} onWatch={watch} onRetry={again} />
              </li>
            ))}
          </ol>
        </nav>
      )}

      {clip ? (
        <div className="stage">
          <div className="screen">
            {clip.about && (
              <p className="closer">
                Looking closer at one moment.{' '}
                <button onClick={next}>Back to the lesson</button>
              </p>
            )}
            <video
              key={clip.id}
              ref={video}
              src={videoUrl(id, clip.id)}
              controls
              playsInline
              onLoadedMetadata={begin}
              onTimeUpdate={(event) => setNow(event.target.currentTime)}
              onEnded={next}
            >
              <track kind="captions" srcLang={lesson.language} label="Captions" src={captionsUrl(id, clip.id)} />
            </video>
            {lostAt === null ? (
              <button className="lost-button" onClick={lost}>I’m lost here</button>
            ) : (
              <Lost at={lostAt} beat={beatAt(lostAt)} onSend={sendLost} onClose={() => setLostAt(null)} />
            )}
          </div>
          <section aria-label="Narration">
            <h2 lang={lesson.language}>{clip.title}</h2>
            {clip.pages?.length > 0 && <p className="hint pages">From {pageList(lesson.document.unit, clip.pages)}</p>}
            <Beats clip={clip} details={details} now={now} onSeek={seek} onWatch={watch} onRetry={again} />
          </section>
        </div>
      ) : (
        <Waiting lesson={lesson} onRetry={() => again(null)} />
      )}
    </main>
  )
}

const Back = () => <a className="back" href="#/">All lessons</a>

function SceneButton({ scene, current, onWatch, onRetry }) {
  if (scene.has_video) {
    return (
      <button aria-current={current || undefined} onClick={() => onWatch(scene.id)}>{scene.title}</button>
    )
  }
  const failed = scene.status === 'failed'
  const stopped = ranOut(scene) ? 'Waiting for free AI requests' : 'Could not be made'
  return (
    <span className="scene-note">
      {scene.title}
      <small>{failed ? stopped : scene.note || 'waiting'}</small>
      {failed && <button onClick={() => onRetry(scene.id)}>Try again</button>}
    </span>
  )
}

const ranOut = (clip) => clip.note?.startsWith('The free AI models')

function Waiting({ lesson, onRetry }) {
  if (lesson.status === 'failed') {
    return (
      <div className="waiting">
        <p>This lesson stopped: {lesson.note}</p>
        <button className="primary" onClick={onRetry}>Try again</button>
      </div>
    )
  }
  const scene = lesson.clips.find((clip) => clip.status === 'making')
  const anyLeft = lesson.status === 'making' || lesson.clips.some(isBusy)
  return (
    <div className="waiting" role="status">
      {anyLeft ? (
        <>
          <p>{scene ? `${scene.title}: ${scene.note}` : lesson.note || 'Waiting to start'}</p>
          <p className="hint">You can watch the first scene as soon as it is ready. You can leave this page and come back.</p>
        </>
      ) : (
        <p>{lesson.clips.find(ranOut)?.note ?? 'None of the scenes could be made. Use “Try again” above, or ask in a different way.'}</p>
      )}
    </div>
  )
}
