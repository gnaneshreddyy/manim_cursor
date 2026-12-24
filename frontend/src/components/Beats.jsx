import { clock, isBusy } from '../api'

/** The narration as a list you can click, with extra explanations under the beat they belong to. */
export default function Beats({ clip, details, now, onSeek, onWatch, onRetry }) {
  return (
    <ol className="beats">
      {clip.timeline.map((beat) => {
        const playing = now >= beat.start && now < beat.end
        return (
          <li key={beat.beat} className={playing ? 'playing' : undefined}>
            <button className="beat" onClick={() => onSeek(beat.start)} aria-current={playing || undefined}>
              <span className="time">{clock(beat.start)}</span>
              <span>{beat.narration}</span>
            </button>
            {details
              .filter((detail) => detail.about.beat === beat.beat)
              .map((detail) => (
                <Detail key={detail.id} detail={detail} onWatch={onWatch} onRetry={onRetry} />
              ))}
          </li>
        )
      })}
    </ol>
  )
}

function Detail({ detail, onWatch, onRetry }) {
  if (detail.status === 'ready') {
    return (
      <button className="detail ready" onClick={() => onWatch(detail.id)}>
        <span>Looking closer: {detail.title}</span>
        <span className="time">{clock(detail.duration)}</span>
      </button>
    )
  }
  if (isBusy(detail)) {
    return (
      <p className="detail" role="status">
        Making your explanation: {detail.note || 'waiting to start'}
      </p>
    )
  }
  return (
    <p className="detail">
      This explanation could not be made. <button onClick={() => onRetry(detail.id)}>Try again</button>
    </p>
  )
}
