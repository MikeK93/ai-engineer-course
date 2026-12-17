import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'

import { apiJson } from '@/api/client'
import { ErrorState } from '@/components/desk/ErrorState'
import { PageTitle } from '@/components/desk/PageTitle'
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
import { humanizeError } from '@/features/auth/access'
import type { CreateUserResponse, ProductRole } from '@/features/admin/types'

const ROLES: ProductRole[] = ['Investor', 'Broker', 'Admin']

const schema = z.object({
  username: z.string().min(1, 'Username is required'),
  password: z.string().min(1, 'Password is required'),
  role: z.enum(['Investor', 'Broker', 'Admin']),
})

type FormValues = z.infer<typeof schema>

export function CreateUserPage({
  onCreated,
  embedded = false,
}: {
  onCreated?: () => void
  embedded?: boolean
} = {}) {
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { username: '', password: '', role: 'Investor' },
  })

  const mutation = useMutation({
    mutationFn: (body: FormValues) =>
      apiJson<CreateUserResponse>('/users', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      onCreated?.()
    },
    onError: (error: Error) => {
      toast.error(humanizeError(error))
    },
  })

  return (
    <div className={embedded ? 'w-full' : 'mx-auto w-full max-w-[640px]'}>
      {embedded ? null : (
        <div className="page-head">
          <PageTitle>New user</PageTitle>
          <p className="page-lede">
            Create an account for an investor, broker, or admin. There is no
            self-signup.
          </p>
        </div>
      )}
      <section className="panel">
      <Form {...form}>
        <form
          className="flex flex-col gap-[18px]"
          onSubmit={form.handleSubmit((values) => mutation.mutate(values))}
        >
          <FormField
            control={form.control}
            name="username"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Username</FormLabel>
                <FormControl>
                  <Input autoComplete="username" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <FormField
            control={form.control}
            name="password"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Password</FormLabel>
                <FormControl>
                  <Input type="password" autoComplete="new-password" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <FormField
            control={form.control}
            name="role"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Role</FormLabel>
                <FormControl>
                  <select
                    className="field"
                    {...field}
                  >
                    {ROLES.map((role) => (
                      <option key={role} value={role}>
                        {role}
                      </option>
                    ))}
                  </select>
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <div className="flex flex-wrap gap-2.5 pt-1">
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? 'Creating…' : 'Create user'}
            </Button>
          </div>
        </form>
      </Form>
      </section>
      {mutation.isError ? <ErrorState message={humanizeError(mutation.error)} /> : null}
      {mutation.isSuccess ? (
        <div
          className="panel mt-5 text-sm"
          data-testid="create-user-result"
        >
          <p>
            <span className="text-muted-foreground">Username: </span>
            <span data-testid="created-username">{mutation.data.username}</span>
          </p>
          <p>
            <span className="text-muted-foreground">Role: </span>
            <span data-testid="created-role">{mutation.data.role}</span>
          </p>
        </div>
      ) : null}
    </div>
  )
}
