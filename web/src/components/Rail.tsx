import { AnimatePresence } from 'framer-motion'
import { useCallback, useEffect, useRef, useState } from 'react'
import { hangFor } from '../lib/hang'
import { useT } from '../lib/i18n'
import { useIsPhone } from '../lib/useIsPhone'
import type { RailSlip } from '../state/store'
import { Slip } from './Slip'

// One mounting bracket with a screw, at each end of the rail.
function Bracket({ side }: { side: 'left' | 'right' }) {
  return (
    <span
      aria-hidden="true"
      className={[
        'absolute -top-1 -bottom-1 z-10 flex w-6 items-center justify-center',
        'rail-face border border-steel-deep',
        side === 'left' ? 'left-0' : 'right-0',
      ].join(' ')}
    >
      <span className="screw" />
    </span>
  )
}

// ---------- Spacing ----------
const SLIP_WIDTH = 288 // w-72
const EDGE = 40 // space before the first slip and after the last
const GAP = 32 // normal space between slips
const MAX_OVERLAP = 12 // crowded: overlap only the paper's blank margin, never the prices

// How far apart slips hang: the normal gap if they fit, less if not,
// down to a small overlap. Past that, the rail scrolls.
function spacingFor(count: number, width: number) {
  if (count < 2) return GAP
  const fit = (width - 2 * EDGE - count * SLIP_WIDTH) / (count - 1)
  return Math.max(-MAX_OVERLAP, Math.min(GAP, fit))
}

// Each paper hangs a little off-centre from its clip (hang.shift). Space the
// PAPERS evenly, not the clips, so that shift can never add extra overlap.
function paperSpacing(before: RailSlip, slip: RailSlip, spacing: number) {
  return spacing - hangFor(slip.customerId).shift + hangFor(before.customerId).shift
}

const FADE = 96 // px of fade at an edge that has more slips beyond it

// The steel ticket rail with its slips. Only this part scrolls sideways;
// the rail strip always stretches under every slip.
export function Rail({ slips }: { slips: RailSlip[] }) {
  const t = useT()
  const scroller = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const [view, setView] = useState({ width: 0, moreLeft: false, moreRight: false, hidden: 0 })

  // Read the scroll position: is there more to the left or right, and how many
  // slips are (mostly) out of sight on the right?
  const measure = useCallback(() => {
    const el = scroller.current
    if (!el) return
    const visibleRight = el.scrollLeft + el.clientWidth
    const hidden = [...el.querySelectorAll('article')].filter(
      (a) => a.offsetLeft + 60 > visibleRight,
    ).length
    setView({
      width: el.clientWidth,
      moreLeft: el.scrollLeft > 4,
      moreRight: visibleRight < el.scrollWidth - 4,
      hidden,
    })
  }, [])

  // Re-measure whenever the rail area or the row of slips changes size
  // (a slip arrives or leaves, the screen rotates).
  useEffect(() => {
    const observer = new ResizeObserver(measure)
    if (scroller.current) observer.observe(scroller.current)
    if (content.current) observer.observe(content.current)
    return () => observer.disconnect()
  }, [measure])

  // Phone: one full slip and the edge of the next; swipes snap slip by slip.
  // No squeezing or overlap there: snapping does that job.
  const phone = useIsPhone()
  const edge = phone ? 16 : EDGE
  const spacing = phone ? 16 : spacingFor(slips.length, view.width || window.innerWidth)
  const scrolls = view.moreLeft || view.moreRight
  const fade = phone ? 32 : FADE

  // Fade the edges that have more slips beyond them, so you know to swipe.
  // A mask fades the content itself, so the steel behind shows through cleanly.
  const left = view.moreLeft ? `transparent 0, black ${fade * 0.7}px` : 'black 0'
  const right = view.moreRight ? `black calc(100% - ${fade}px), transparent 100%` : 'black 100%'
  const mask = `linear-gradient(to right, ${left}, ${right})`

  return (
    <section aria-label="Order rail" className="relative min-h-0 flex-1">
      <div
        ref={scroller}
        onScroll={measure}
        // A normal mouse wheel scrolls up and down. If no slip is taller than the
        // screen, turn that into sideways here; otherwise let it scroll down.
        onWheel={(e) => {
          const el = scroller.current
          const tallSlip = el && el.scrollHeight > el.clientHeight + 1
          if (el && !tallSlip && Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
            el.scrollLeft += e.deltaY
          }
        }}
        // scrollPaddingLeft: where a snapped slip comes to rest (rail padding + edge)
        style={{ maskImage: mask, WebkitMaskImage: mask, scrollPaddingLeft: 16 + edge }}
        className={[
          // Sideways for more slips; down too, when a long slip doesn't fit the screen.
          'h-full overflow-auto overscroll-contain [scrollbar-width:thin]',
          phone ? 'snap-x snap-mandatory [&_article]:snap-start' : '',
        ].join(' ')}
      >
        {/* inline-flex + min-w-full: as wide as the screen, or as wide as all the
            slips if that's wider. The rail strip below takes this full width. */}
        {/* pb-10: room under the last line, so a long slip scrolls fully into view, shadow and all */}
        <div ref={content} className="relative inline-flex min-w-full flex-col px-4 pt-3 pb-10">
          {/* The rail itself */}
          <div aria-hidden="true" className="relative z-20">
            <div className="rail-face mx-1 h-10" />
            <div className="rail-lip mx-1 h-2" />
            <Bracket side="left" />
            <Bracket side="right" />
          </div>

          {/* When it scrolls, extra room at the end lets the last slip
              come fully out of the fade and clear of the spike. */}
          <div
            className="flex items-start"
            style={{ paddingLeft: edge, paddingRight: scrolls ? (phone ? 64 : 200) : edge }}
          >
            {/* AnimatePresence keeps a leaving slip on screen until its exit
                animation finishes, instead of React deleting it instantly. */}
            <AnimatePresence>
              {slips.map((slip, i) => (
                <Slip
                  key={slip.customerId}
                  slip={slip}
                  offset={i === 0 ? 0 : paperSpacing(slips[i - 1], slip, spacing)}
                  stack={i}
                  crowded={spacing < 0}
                />
              ))}
            </AnimatePresence>
            {slips.length === 0 && (
              <p className="mt-10 max-w-[34ch] text-steel-dark">
                {t('railEmpty')}
              </p>
            )}
          </div>
        </div>
      </div>

      {view.hidden > 0 && (
        <p className="stamped pointer-events-none absolute top-5 right-3 text-title font-bold text-steel-dark md:right-8">
          {t('railMore', { n: view.hidden })}
        </p>
      )}
    </section>
  )
}
