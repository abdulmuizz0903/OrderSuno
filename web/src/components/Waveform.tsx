import { useCounterStore } from '../state/store'

// Five thin bars that follow the real mic level. Each bar reacts a little
// differently, so it looks like a voice, not one block moving up and down.
const reach = [0.55, 0.85, 1, 0.75, 0.5]

export function Waveform({ active }: { active: boolean }) {
  // Read the level here, not in TopBar, so only these bars re-render 25×/s.
  const level = useCounterStore((s) => s.micLevel)

  return (
    <span aria-hidden="true" className="flex h-5 items-center gap-[3px]">
      {reach.map((r, i) => (
        <span
          key={i}
          style={{ transform: `scaleY(${active ? Math.max(0.2, level * r) : 0.2})` }}
          className="h-full w-[3px] rounded-full bg-ink transition-transform duration-75 motion-reduce:transition-none"
        />
      ))}
    </span>
  )
}
