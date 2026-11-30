import type { OrderLine } from '../types/contract'

// ₹90, ₹42.50, ₹1,250 (Indian digit grouping). Paise only when there are some.
export function formatRupees(amount: number): string {
  const hasPaise = !Number.isInteger(amount)
  return (
    '₹' +
    amount.toLocaleString('en-IN', {
      minimumFractionDigits: hasPaise ? 2 : 0,
      maximumFractionDigits: 2,
    })
  )
}

// "3", "0.5 kg", "250 gram". Units only for weights; "3 cup Chai" reads wrong.
export function formatQuantity(line: OrderLine): string {
  const weighed = line.unit === 'kg' || line.unit === 'gram'
  return weighed ? `${line.quantity} ${line.unit}` : String(line.quantity)
}

// "kadak (1 cheeni kam)": modifiers for the whole line, then per-unit ones.
export function formatDetails(line: OrderLine): string {
  const perUnit = line.per_unit_modifiers.map((p) => `(${p.count} ${p.modifiers.join(', ')})`)
  return [line.modifiers.join(', '), ...perUnit].filter(Boolean).join(' ')
}
