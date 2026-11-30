import type { ReactNode } from 'react'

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

// The steel ticket rail. Slips passed as children hang below it,
// with their top edge tucked behind the lip.
export function Rail({ children, empty }: { children: ReactNode; empty: boolean }) {
  return (
    <section aria-label="Order rail" className="mt-3 px-4">
      {/* The rail itself: drawn above the slips (z-20) so it covers their tops */}
      <div aria-hidden="true" className="relative z-20">
        <div className="rail-face h-10 mx-1" />
        <div className="rail-lip h-2 mx-1" />
        <Bracket side="left" />
        <Bracket side="right" />
      </div>

      {/* -mt-2 pulls the slips up behind the lip, so they look tucked in */}
      <div className="relative z-10 -mt-2 flex items-start gap-8 px-10">
        {empty ? (
          <p className="mt-10 max-w-[34ch] text-steel-dark">
            Counter khaali hai. Jaise hi koi order bolega, slip yahan aayegi.
          </p>
        ) : (
          children
        )}
      </div>
    </section>
  )
}
