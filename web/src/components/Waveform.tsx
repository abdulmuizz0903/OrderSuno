// Five thin bars. They move only while someone is speaking, and lie flat otherwise.
// Step 4 swaps the fake motion for the real mic level.

const delays = ['0s', '0.25s', '0.5s', '0.15s', '0.4s'] // out of step, so it looks like speech

export function Waveform({ active }: { active: boolean }) {
  return (
    <span aria-hidden="true" className="flex h-5 items-center gap-[3px]">
      {delays.map((delay) => (
        <span
          key={delay}
          style={{ animationDelay: delay }}
          className={[
            'h-full w-[3px] rounded-full bg-ink',
            active ? 'animate-wave motion-reduce:animate-none' : 'scale-y-[0.2]',
          ].join(' ')}
        />
      ))}
    </span>
  )
}
