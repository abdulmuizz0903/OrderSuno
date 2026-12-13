import type { ButtonHTMLAttributes } from 'react'

// A steel push button for the counter itself (top bar, past accounts).
// The look lives in index.css (btn btn-steel), shared with every other button.
export function PushButton({ className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...props} className={`btn btn-steel ${className}`} />
}
