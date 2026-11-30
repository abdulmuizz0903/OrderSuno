import { motion } from 'framer-motion'
import { useState } from 'react'

// A fixed little wobble per word position, so it looks hand-written.
// Fixed (not random) so a word never twitches when the sentence grows.
const wobble = (i: number) => ({
  rotate: (((i * 37) % 7) - 3) * 0.5, // -1.5° … 1.5°
  y: ((i * 53) % 3) - 1, // -1px … 1px
})

const words = (text: string) => text.split(/\s+/).filter(Boolean)

// How many leading words two versions of the sentence share.
function sharedWords(before: string[], after: string[]) {
  let n = 0
  while (n < before.length && n < after.length && before[n] === after[n]) n++
  return n
}

// The customer's words writing themselves onto the slip, word by word.
// Only NEW words animate; words already written stay still.
export function Scribble({ text }: { text: string }) {
  const list = words(text)

  // Remember the previous text, to know where the new words start.
  // (React's pattern for "compare with the last render": update state while rendering.)
  const [previous, setPrevious] = useState(text)
  const [firstNew, setFirstNew] = useState(0)
  if (text !== previous) {
    setFirstNew(sharedWords(words(previous), list))
    setPrevious(text)
  }

  return (
    <p className="font-hand text-title leading-snug text-carbon">
      {list.map((word, i) => (
        <motion.span
          // Same position + same word = same key, so React keeps it and it doesn't re-animate
          key={`${i}-${word}`}
          // The pen: start fully clipped from the right, then wipe open left to right
          initial={{ clipPath: 'inset(0 100% 0 0)' }}
          animate={{ clipPath: 'inset(0 0% 0 0)' }}
          transition={{
            duration: 0.18,
            ease: 'easeOut',
            delay: i >= firstNew ? (i - firstNew) * 0.12 : 0, // new words one after another
          }}
          style={{ display: 'inline-block', marginRight: '0.3em', ...wobble(i) }}
        >
          {word}
        </motion.span>
      ))}
    </p>
  )
}
