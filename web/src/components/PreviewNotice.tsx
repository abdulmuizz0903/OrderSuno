import { useState } from 'react'
import { useT } from '../lib/i18n'
import { useAuthStore } from '../state/auth'

const HIDDEN = 'ordersuno.previewNoteHidden'

function hiddenThisVisit() {
  try {
    return sessionStorage.getItem(HIDDEN) === '1'
  } catch {
    return false
  }
}

// Only on the online preview: one slim strip saying what's limited here and
// where to get the full app. Hidden for the rest of the visit if asked; it
// comes back on the next visit, so nobody mistakes the preview for the product.
export function PreviewNotice() {
  const preview = useAuthStore((s) => s.preview)
  const t = useT()
  const [hidden, setHidden] = useState(hiddenThisVisit)
  if (!preview || hidden) return null

  function hide() {
    try {
      sessionStorage.setItem(HIDDEN, '1')
    } catch {
      // storage blocked: hidden until reload
    }
    setHidden(true)
  }

  return (
    <aside
      aria-label="Preview"
      // Phone: the note full width, the two buttons under it. Tablet: one row.
      className="flex flex-col gap-1 bg-carbon px-4 py-2 text-white md:flex-row md:items-center md:gap-4 md:px-6"
    >
      <p className="min-w-0 flex-1 text-label leading-snug md:text-body">{t('previewNote')}</p>
      <span className="-ml-3 flex shrink-0 items-center gap-1 md:ml-0">
        <a
          href={preview.repo_url}
          target="_blank"
          rel="noreferrer"
          className="btn min-h-10 border-white/70 px-3 text-white hover:bg-white/10"
        >
          {t('previewLink')}
        </a>
        <button type="button" onClick={hide} className="btn min-h-10 px-3 text-white/80 hover:text-white">
          {t('previewHide')}
        </button>
      </span>
    </aside>
  )
}
