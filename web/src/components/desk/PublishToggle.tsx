import { Button } from '@/components/ui/button'

export function PublishToggle({
  published,
  pending,
  onPublish,
  onUnpublish,
}: {
  published: boolean
  pending: boolean
  onPublish: () => void
  onUnpublish: () => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {published ? (
        <Button
          type="button"
          variant="outline"
          disabled={pending}
          onClick={onUnpublish}
        >
          Unpublish
        </Button>
      ) : (
        <Button type="button" disabled={pending} onClick={onPublish}>
          Publish
        </Button>
      )}
    </div>
  )
}
