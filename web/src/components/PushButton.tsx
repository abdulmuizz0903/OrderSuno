import type { ButtonHTMLAttributes } from 'react'

// A steel push button. The hard ink shadow disappears when pressed,
// so it looks physically pushed in, the same hard shadow the slips use.
export function PushButton({ className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={[
        'min-h-12 px-5 border-2 border-ink bg-white/35 font-semibold text-ink',
        'shadow-[2px_2px_0_var(--color-ink)]',
        'active:translate-x-[2px] active:translate-y-[2px] active:shadow-none',
        'disabled:border-steel-deep disabled:text-steel-dark disabled:shadow-none disabled:translate-0',
        className,
      ].join(' ')}
    />
  )
}
