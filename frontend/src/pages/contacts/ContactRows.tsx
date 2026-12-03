// The contact form's labelled repeatable rows: emails and phones (a label with suggestions, then the value) and
// postal addresses (a label, then the address parts).
import { Input } from '../../components/ui'
import type { Address } from './api'
import { RepeatRows } from './FormFields'
import { blankAddress, type Row } from './personFormState'

type Labelled = { label: string; value: string }

/** The label field: free text with the usual labels offered. */
function RowLabel({ list, value, onChange, name }: { list: string; value: string; onChange: (v: string) => void; name: string }) {
  return (
    <Input
      data-row-label
      list={list}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder="Label"
      maxLength={40}
      aria-label={`${name} label`}
    />
  )
}

/** Label suggestions, shared by every row of one kind. */
function Labels({ id, labels }: { id: string; labels: readonly string[] }) {
  return (
    <datalist id={id}>
      {labels.map((l) => (
        <option key={l} value={l} />
      ))}
    </datalist>
  )
}

const KINDS = {
  email: { title: 'Email', labels: ['home', 'work', 'other'], first: 'home', type: 'email', placeholder: 'name@example.com', max: 254 },
  phone: {
    title: 'Phone',
    labels: ['mobile', 'home', 'work', 'main', 'fax', 'other'],
    first: 'mobile',
    type: 'tel',
    placeholder: '+1 555 0100',
    max: 50,
  },
} as const

/** Emails or phones: the first row gets the kind's usual label, later ones "work". */
export function LabelledRows({
  kind,
  items,
  onChange,
}: {
  kind: keyof typeof KINDS
  items: Row<Labelled>[]
  onChange: (rows: Row<Labelled>[]) => void
}) {
  const k = KINDS[kind]
  const list = `c-dl-${kind}`
  return (
    <>
      <Labels id={list} labels={k.labels} />
      <RepeatRows
        title={k.title}
        addLabel={`Add ${kind}`}
        items={items}
        onChange={onChange}
        blank={() => ({ label: items.length ? 'work' : k.first, value: '' })}
        render={(r, up) => (
          <>
            <RowLabel list={list} value={r.label} onChange={(label) => up({ label })} name={k.title} />
            <Input
              type={k.type}
              value={r.value}
              onChange={(e) => up({ value: e.target.value })}
              placeholder={k.placeholder}
              maxLength={k.max}
              aria-label={k.title}
            />
          </>
        )}
      />
    </>
  )
}

const ADDRESS_PARTS: { key: Exclude<keyof Address, 'label'>; placeholder: string; label: string; max: number; wide?: boolean }[] = [
  { key: 'street', placeholder: 'Street', label: 'Street', max: 300, wide: true },
  { key: 'city', placeholder: 'City', label: 'City', max: 200 },
  { key: 'region', placeholder: 'State / region', label: 'State or region', max: 200 },
  { key: 'postcode', placeholder: 'Postal code', label: 'Postal code', max: 32 },
  { key: 'country', placeholder: 'Country', label: 'Country', max: 200 },
]

export function AddressRows({ items, onChange }: { items: Row<Address>[]; onChange: (rows: Row<Address>[]) => void }) {
  return (
    <>
      <Labels id="c-dl-address" labels={['home', 'work', 'other']} />
      <RepeatRows
        title="Address"
        addLabel="Add address"
        items={items}
        onChange={onChange}
        blank={() => ({ ...blankAddress(), label: items.length ? 'work' : 'home' })}
        render={(r, up) => (
          <>
            <RowLabel list="c-dl-address" value={r.label} onChange={(label) => up({ label })} name="Address" />
            <div className="grid grid-cols-2 gap-1.5 max-md:grid-cols-1">
              {ADDRESS_PARTS.map((p) => (
                <Input
                  key={p.key}
                  className={p.wide ? 'col-span-2 max-md:col-span-1' : undefined}
                  value={r[p.key]}
                  onChange={(e) => up({ [p.key]: e.target.value })}
                  placeholder={p.placeholder}
                  maxLength={p.max}
                  aria-label={p.label}
                />
              ))}
            </div>
          </>
        )}
      />
    </>
  )
}
