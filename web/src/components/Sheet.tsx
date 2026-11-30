import { AnimatePresence, motion } from 'framer-motion'
import { useEffect, type ReactNode } from 'react'

// A sheet of paper that slides up over the counter (the bill, the hisaab).
// The counter behind dims; tapping it, or Escape, closes the sheet.
export function Sheet({
  open,
  onClose,
  label,
  children,
}: {
  open: boolean
  onClose: () => void
  label: string
  children: ReactNode
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            key="shade"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 z-50 bg-ink/45"
          />
          <motion.section
            key="sheet"
            role="dialog"
            aria-modal="true"
            aria-label={label}
            // Slides up from below the screen, settles with a small spring
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', stiffness: 380, damping: 34 }}
            // max-h + overflow: on a short phone the paper scrolls instead of being cut off
            className="fixed inset-x-0 bottom-0 z-50 mx-auto max-h-[94dvh] w-full max-w-3xl overflow-y-auto px-3 pt-4 pb-3 md:px-4 md:pb-4"
          >
            {children}
          </motion.section>
        </>
      )}
    </AnimatePresence>
  )
}
