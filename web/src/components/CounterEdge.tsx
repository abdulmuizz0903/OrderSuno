import { useCounterStore } from '../state/store'

// The front lip of the counter: what you (the operator) just said,
// and the noise warning when the server sends noise.high.
export function CounterEdge() {
  const operatorLine = useCounterStore((s) => s.operatorLine)
  const noiseHigh = useCounterStore((s) => s.noiseHigh)

  return (
    <footer className="rail-face min-h-18 border-t-4 border-steel-dark px-6 py-3">
      {noiseHigh && (
        <p role="alert" className="font-semibold text-chili">
          Bahut shor hai. Phone ko customer ke paas rakhein.
        </p>
      )}
      {/* aria-live: screen readers read each new line as it arrives */}
      <p aria-live="polite" className="text-title">
        {operatorLine && (
          <>
            <span className="text-steel-dark">You: </span>“{operatorLine}”
          </>
        )}
      </p>
    </footer>
  )
}
