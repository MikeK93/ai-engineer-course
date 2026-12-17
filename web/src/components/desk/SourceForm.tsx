import { useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { SourceSubmitBody } from '@/features/broker/types'

export function SourceForm({
  pending,
  error,
  onSubmit,
  onDone,
}: {
  pending: boolean
  error: string | null
  onSubmit: (body: SourceSubmitBody) => void | Promise<void>
  onDone: () => void
}) {
  const [files, setFiles] = useState<File[]>([])
  const [url, setUrl] = useState('')
  const [localError, setLocalError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const busy = useRef(false)

  const shownError = localError ?? error
  const locked = pending || submitting

  function onFiles(list: FileList | null, input: HTMLInputElement) {
    const chosen = list ? Array.from(list) : []
    if (chosen.length === 0) {
      setFiles([])
      return
    }
    if (chosen.some((file) => !isPdf(file))) {
      input.value = ''
      setFiles([])
      setLocalError('Use a PDF file.')
      return
    }
    setFiles(chosen)
    setLocalError(null)
  }

  async function sendFiles(chosen: File[]) {
    busy.current = true
    setSubmitting(true)
    try {
      const bodies = await Promise.all(chosen.map(pdfBase64))
      if (bodies.some((body) => !body)) {
        setLocalError('Choose a PDF, or paste one link.')
        return
      }
      for (let index = 0; index < chosen.length; index += 1) {
        await onSubmit({ filename: chosen[index].name, body: bodies[index] })
      }
      onDone()
    } catch {
      // The page mutation already reports this error.
    } finally {
      busy.current = false
      setSubmitting(false)
    }
  }

  async function sendLink(link: string) {
    busy.current = true
    setSubmitting(true)
    try {
      await onSubmit({ url: link })
      onDone()
    } catch {
      // The page mutation already reports this error.
    } finally {
      busy.current = false
      setSubmitting(false)
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (busy.current) return
        setLocalError(null)
        const link = url.trim()
        if (files.length > 0 && link) {
          setLocalError('Send either a file or a link.')
          return
        }
        if (files.length > 0) {
          void sendFiles(files)
          return
        }
        if (!link) {
          setLocalError('Choose a PDF, or paste one link.')
          return
        }
        void sendLink(link)
      }}
    >
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="source-file">File</Label>
        <Input
          id="source-file"
          type="file"
          accept=".pdf,application/pdf"
          multiple
          onChange={(event) => {
            onFiles(event.target.files, event.target)
          }}
        />
        {files.length > 1 ? (
          <span className="text-xs text-muted-foreground">
            {files.map((file) => file.name).join(', ')}
          </span>
        ) : null}
      </div>
      <div className="flex items-center gap-3 text-[13px] text-muted-foreground">
        <span className="h-px flex-1 bg-border" />
        or
        <span className="h-px flex-1 bg-border" />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="source-link">One link</Label>
        <Input
          id="source-link"
          type="url"
          value={url}
          placeholder="https://"
          onChange={(event) => setUrl(event.target.value)}
        />
        <span className="text-xs text-muted-foreground">The link is fetched once.</span>
      </div>
      {shownError ? (
        <p className="text-sm text-foreground" role="alert">
          {shownError}
        </p>
      ) : null}
      <Button type="submit" disabled={locked} className="self-start">
        Submit source
      </Button>
    </form>
  )
}

function isPdf(file: File): boolean {
  if (!file.name.toLowerCase().endsWith('.pdf')) return false
  return file.type === '' || file.type === 'application/pdf'
}

async function pdfBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let binary = ''
  const size = 0x8000
  for (let index = 0; index < bytes.length; index += size) {
    binary += String.fromCharCode(...bytes.subarray(index, index + size))
  }
  return btoa(binary)
}
