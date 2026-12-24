async function call(path, body) {
  const options = body && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
  let response
  try {
    response = await fetch(`/api${path}`, options)
  } catch {
    throw new Error('The engine is not answering. Start it with: python -m lessonkit serve')
  }
  if (response.status >= 502) {
    throw new Error('The engine is not running. Start it with: python -m lessonkit serve')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'That did not work. Please try again.')
  }
  return data
}

export const getLibrary = () => call('/lessons')
export const getLesson = (id) => call(`/lessons/${id}`)
export const createLesson = (topic) => call('/lessons', { topic })
export const explain = (id, request) => call(`/lessons/${id}/explain`, request)
export const retry = (id, clip) => call(`/lessons/${id}/retry`, { clip })
export const videoUrl = (id, clip) => `/media/${id}/${clip}.mp4`
export const captionsUrl = (id, clip) => `/media/${id}/${clip}.vtt`

export function clock(seconds) {
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

export const isBusy = (thing) => thing.status === 'waiting' || thing.status === 'making'
