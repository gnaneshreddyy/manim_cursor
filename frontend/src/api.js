async function call(path, body) {
  const file = body instanceof Blob
  const options = body && {
    method: 'POST',
    headers: { 'Content-Type': file ? 'application/octet-stream' : 'application/json' },
    body: file ? body : JSON.stringify(body),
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
export const getLanguages = () => call('/languages')
export const createLesson = (request) => call('/lessons', request)
export const uploadDocument = (file) => call(`/documents?name=${encodeURIComponent(file.name)}`, file)
export const explain = (id, request) => call(`/lessons/${id}/explain`, request)
export const retry = (id, clip) => call(`/lessons/${id}/retry`, { clip })
export const videoUrl = (id, clip) => `/media/${id}/${clip}.mp4`
export const captionsUrl = (id, clip) => `/media/${id}/${clip}.vtt`

export function clock(seconds) {
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

/** [3, 4, 5, 8] becomes "pages 3–5, 8". */
export function pageList(unit, numbers) {
  const runs = []
  for (const n of numbers) {
    if (runs.at(-1)?.[1] === n - 1) runs.at(-1)[1] = n
    else runs.push([n, n])
  }
  const text = runs.map(([a, b]) => (a === b ? a : `${a}–${b}`)).join(', ')
  return `${unit}${numbers.length > 1 ? 's' : ''} ${text}`
}

export const isBusy = (thing) => thing.status === 'waiting' || thing.status === 'making'
