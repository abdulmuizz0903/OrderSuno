import { useEffect, useState } from 'react'
import { getMenu, saveMenu, type MenuItem } from '../api/counterApi'
import type { Unit } from '../types/contract'
import { PushButton } from './PushButton'

const UNITS: { value: Unit; label: string }[] = [
  { value: 'cup', label: 'cup' },
  { value: 'piece', label: 'piece' },
  { value: 'plate', label: 'plate' },
  { value: 'packet', label: 'packet' },
  { value: 'kg', label: 'kg' },
  { value: 'gram', label: 'gram' },
]

// One editable row. Aliases are typed as "chai, chay, tea" and split on save.
interface Row {
  key: number
  item: MenuItem
  aliases: string
}

let nextKey = 1
const toRow = (item: MenuItem): Row => ({ key: nextKey++, item, aliases: item.aliases.join(', ') })

const slug = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-') // ids stay ASCII; a Hindi-only name becomes "item", "item-2"…
    .replace(/^-|-$/g, '') || 'item'

const field = 'min-h-12 w-full border-2 border-ink/50 bg-white px-3 focus:border-ink'

// Setup → Menu: what the shop sells, at what price, and the words customers
// use for it. Saved on the server; the next spoken order already uses it.
export function MenuEditor() {
  const [rows, setRows] = useState<Row[] | null>(null)
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    getMenu()
      .then((menu) => setRows(menu.items.map(toRow)))
      .catch((err: Error) => setStatus({ ok: false, text: `Menu nahi mila: ${err.message}` }))
  }, [])

  if (!rows) return <p className="text-steel-dark">{status?.text ?? 'Menu la raha hoon…'}</p>

  const change = (key: number, patch: Partial<MenuItem>, aliases?: string) =>
    setRows(rows.map((r) => (r.key === key ? { ...r, item: { ...r.item, ...patch }, aliases: aliases ?? r.aliases } : r)))

  const add = () =>
    setRows([
      ...rows,
      toRow({ id: '', name: '', price: 0, unit: 'piece', aliases: [], modifiers: [], modifier_prices: {} }),
    ])

  async function save() {
    if (!rows) return
    const bad = rows.find((r) => !r.item.name.trim() || !(r.item.price > 0))
    if (bad) {
      setStatus({ ok: false, text: 'Har item ka naam aur daam (0 se zyada) bharein.' })
      return
    }
    // New items get an id from their name, kept unique.
    const used = new Set(rows.filter((r) => r.item.id).map((r) => r.item.id))
    const items = rows.map(({ item, aliases }) => {
      let id = item.id
      if (!id) {
        const base = slug(item.name)
        id = base
        for (let n = 2; used.has(id); n++) id = `${base}-${n}`
        used.add(id)
      }
      return {
        ...item,
        id,
        name: item.name.trim(),
        aliases: aliases.split(',').map((a) => a.trim()).filter(Boolean),
      }
    })
    setSaving(true)
    try {
      const saved = await saveMenu(items)
      setRows(saved.items.map(toRow))
      setStatus({ ok: true, text: `Menu save ho gaya: ${saved.items.length} items.` })
    } catch (err) {
      setStatus({ ok: false, text: (err as Error).message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Painted menu-board header, like the one over the counter */}
      <div className="flex items-baseline justify-between gap-4 bg-ink px-4 py-3 text-slip">
        <span className="stamped text-heading font-bold font-stretch-condensed">Menu</span>
        <span className="hidden text-label md:inline">Naam · Daam · Unit · Customer kaise bolte hain</span>
      </div>

      <ul className="flex flex-col gap-3">
        {rows.map((row) => (
          <li
            key={row.key}
            className="grid grid-cols-2 gap-2 border-b-2 border-dashed border-ink/30 pb-3 md:grid-cols-[1.2fr_6rem_7rem_1.6fr_auto] md:items-center"
          >
            <input
              aria-label="Naam"
              placeholder="Naam, jaise Chai"
              value={row.item.name}
              onChange={(e) => change(row.key, { name: e.target.value })}
              className={`${field} col-span-2 font-semibold md:col-span-1`}
            />
            <label className="flex items-center gap-1">
              <span aria-hidden="true">₹</span>
              <input
                aria-label="Daam"
                type="number"
                inputMode="decimal"
                min="0"
                step="0.5"
                value={row.item.price || ''}
                onChange={(e) => change(row.key, { price: Number(e.target.value) })}
                className={`${field} tabular-nums`}
              />
            </label>
            <select
              aria-label="Unit"
              value={row.item.unit}
              onChange={(e) => change(row.key, { unit: e.target.value as Unit })}
              className={field}
            >
              {UNITS.map((u) => (
                <option key={u.value} value={u.value}>
                  per {u.label}
                </option>
              ))}
            </select>
            <input
              aria-label="Customer kaise bolte hain"
              placeholder="chai, chay, tea"
              value={row.aliases}
              onChange={(e) => change(row.key, {}, e.target.value)}
              className={`${field} col-span-2 md:col-span-1`}
            />
            <button
              type="button"
              onClick={() => setRows(rows.filter((r) => r.key !== row.key))}
              aria-label={`${row.item.name || 'Item'} hatao`}
              className="col-span-2 min-h-12 px-3 font-semibold text-chili md:col-span-1"
            >
              Hatao
            </button>
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap gap-3">
        <PushButton onClick={add}>+ Naya item</PushButton>
        <button
          type="button"
          onClick={() => void save()}
          disabled={saving}
          className="min-h-12 flex-1 bg-ink px-6 font-bold text-slip disabled:opacity-60"
        >
          {saving ? 'Save ho raha hai…' : 'Menu save karo'}
        </button>
      </div>

      {status && (
        <p role="alert" className={`font-semibold ${status.ok ? 'text-parrot' : 'text-chili'}`}>
          {status.text}
        </p>
      )}
    </div>
  )
}
