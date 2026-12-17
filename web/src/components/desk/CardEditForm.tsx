import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export type CardFieldKey = 'price' | 'noi' | 'cap_rate' | 'size' | 'as_of'

export type CardFieldValues = Record<CardFieldKey, string>

const FIELDS: { key: CardFieldKey; label: string; numeric: boolean }[] = [
  { key: 'price', label: 'Price', numeric: true },
  { key: 'noi', label: 'NOI', numeric: true },
  { key: 'cap_rate', label: 'Cap rate', numeric: true },
  { key: 'size', label: 'Size', numeric: true },
  { key: 'as_of', label: 'As of', numeric: false },
]

export function CardEditForm({
  values,
  frozen,
  pending,
  notice,
  onChange,
  onSubmit,
}: {
  values: CardFieldValues
  frozen: boolean
  pending: boolean
  notice?: string | null
  onChange: (key: CardFieldKey, value: string) => void
  onSubmit: () => void
}) {
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (!frozen) onSubmit()
      }}
    >
      {FIELDS.map((field) => (
        <div key={field.key} className="grid gap-2">
          <Label htmlFor={field.key}>{field.label}</Label>
          <Input
            id={field.key}
            type={field.numeric ? 'number' : 'text'}
            step={field.numeric ? 'any' : undefined}
            disabled={frozen || pending}
            value={values[field.key]}
            onChange={(event) => onChange(field.key, event.target.value)}
          />
        </div>
      ))}
      <div className="sm:col-span-2">
        <Button type="submit" disabled={frozen || pending}>
          Save card
        </Button>
        {notice ? (
          <p className="mt-2 text-sm text-foreground">{notice}</p>
        ) : null}
      </div>
    </form>
  )
}
