import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export type CardFieldKey =
  | 'name'
  | 'deal_type'
  | 'property_type'
  | 'type_other'
  | 'total_price'
  | 'size_sqft'
  | 'condition'
  | 'region'
  | 'postal_code'
  | 'amenities'
  | 'seller'
  | 'price'
  | 'noi'
  | 'cap_rate'
  | 'size'
  | 'as_of'

export type CardFieldValues = Record<CardFieldKey, string>

const FIELDS: { key: CardFieldKey; label: string; numeric: boolean }[] = [
  { key: 'name', label: 'Name', numeric: false },
  { key: 'deal_type', label: 'Deal type', numeric: false },
  { key: 'property_type', label: 'Property type', numeric: false },
  { key: 'type_other', label: 'Type detail', numeric: false },
  { key: 'total_price', label: 'Total price', numeric: true },
  { key: 'size_sqft', label: 'Lot size', numeric: true },
  { key: 'condition', label: 'Condition', numeric: false },
  { key: 'region', label: 'Region', numeric: false },
  { key: 'postal_code', label: 'Postal code', numeric: false },
  { key: 'amenities', label: 'Amenities', numeric: false },
  { key: 'seller', label: 'Seller', numeric: false },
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
          <Label htmlFor={`card-${field.key}`}>{field.label}</Label>
          <Input
            id={`card-${field.key}`}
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