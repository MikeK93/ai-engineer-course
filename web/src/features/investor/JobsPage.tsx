import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { z } from 'zod'

import { EmptyState } from '@/components/desk/EmptyState'
import { TableSkeleton } from '@/components/desk/pageSkeletons'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
import { StatusChip } from '@/components/desk/StatusChip'
import { Button } from '@/components/ui/button'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@/components/ui/form'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { humanizeError } from '@/features/auth/access'
import {
  useJobs,
  useStartListingBatch,
  useStartShortlistCompare,
} from '@/features/investor/queries'

const batchSchema = z.object({
  questions: z.string().min(1, 'Enter at least one question'),
})

const compareSchema = z.object({
  name: z.string().min(1, 'Name is required'),
  rent: z.string().optional(),
  area: z.string().optional(),
})

type BatchValues = z.infer<typeof batchSchema>
type CompareValues = z.infer<typeof compareSchema>

const INVESTOR_KINDS = new Set(['listing-batch', 'shortlist-compare'])

export function JobsPage() {
  const jobs = useJobs()
  const batch = useStartListingBatch()
  const compare = useStartShortlistCompare()

  const batchForm = useForm<BatchValues>({
    resolver: zodResolver(batchSchema),
    defaultValues: { questions: '' },
  })
  const compareForm = useForm<CompareValues>({
    resolver: zodResolver(compareSchema),
    defaultValues: { name: '', rent: '', area: '' },
  })

  const visibleJobs =
    jobs.data?.jobs.filter((job) => INVESTOR_KINDS.has(job.kind)) ?? []

  return (
    <div className="flex flex-col gap-6">
      <PageTitle>Jobs</PageTitle>
      <section className="panel">
        <h2 className="text-sm font-semibold">Listing batch</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          One question per line.
        </p>
        <Form {...batchForm}>
          <form
            className="mt-4 flex flex-col gap-4"
            onSubmit={batchForm.handleSubmit((values) => {
              const questions = values.questions
                .split('\n')
                .map((line) => line.trim())
                .filter(Boolean)
              batch.mutate(
                { questions },
                { onSuccess: () => batchForm.reset({ questions: '' }) },
              )
            })}
          >
            <FormField
              control={batchForm.control}
              name="questions"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Questions</FormLabel>
                  <FormControl>
                    <textarea
                      className="field min-h-24"
                      placeholder={'price of A\nNOI for B'}
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <Button type="submit" disabled={batch.isPending}>
              Start batch
            </Button>
          </form>
        </Form>
        {batch.isError ? (
          <p className="mt-2 text-sm">{humanizeError(batch.error)}</p>
        ) : null}
      </section>

      <section className="panel">
        <h2 className="text-sm font-semibold">Shortlist compare</h2>
        <Form {...compareForm}>
          <form
            className="mt-4 flex flex-col gap-4 sm:grid sm:grid-cols-3 sm:items-end"
            onSubmit={compareForm.handleSubmit((values) => {
              compare.mutate(
                {
                  properties: [
                    {
                      name: values.name,
                      rent: parseOptionalNumber(values.rent),
                      area: parseOptionalNumber(values.area),
                    },
                  ],
                },
                { onSuccess: () => compareForm.reset() },
              )
            })}
          >
            <FormField
              control={compareForm.control}
              name="name"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Property</FormLabel>
                  <FormControl>
                    <Input placeholder="Alpha" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={compareForm.control}
              name="rent"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Rent</FormLabel>
                  <FormControl>
                    <Input type="number" step="any" {...field} />
                  </FormControl>
                </FormItem>
              )}
            />
            <FormField
              control={compareForm.control}
              name="area"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Area</FormLabel>
                  <FormControl>
                    <Input type="number" step="any" {...field} />
                  </FormControl>
                </FormItem>
              )}
            />
            <Button type="submit" className="sm:col-span-3" disabled={compare.isPending}>
              Start compare
            </Button>
          </form>
        </Form>
        {compare.isError ? (
          <p className="mt-2 text-sm">{humanizeError(compare.error)}</p>
        ) : null}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-semibold">Your jobs</h2>
        {jobs.isPending ? <TableSkeleton columns={2} /> : null}
        {jobs.isError ? <ErrorState message={humanizeError(jobs.error)} /> : null}
        {jobs.data && visibleJobs.length === 0 ? (
          <EmptyState message="No jobs yet." />
        ) : null}
        {visibleJobs.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Job</TableHead>
                  <TableHead>Kind</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {visibleJobs.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell>
                      <Link
                        className="font-mono text-xs text-foreground hover:underline"
                        to={`/jobs/${encodeURIComponent(job.id)}`}
                      >
                        {job.id}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <StatusChip tone="slate">{job.kind}</StatusChip>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
        ) : null}
      </section>
    </div>
  )
}

function parseOptionalNumber(raw: string | undefined): number | null {
  if (!raw?.trim()) return null
  const value = Number(raw)
  return Number.isFinite(value) ? value : null
}
