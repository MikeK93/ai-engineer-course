import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { z } from 'zod'

import { ApiError } from '@/api/client'
import heroPhoto from '@/assets/start-hero.jpg'
import { setSession } from '@/app/authSlice'
import { useAppDispatch } from '@/app/hooks'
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
import { homeForRole, humanizeError } from '@/features/auth/access'

import { postLogin } from './loginApi'

const signInSchema = z.object({
  username: z.string().min(1, 'Username is required'),
  password: z.string().min(1, 'Password is required'),
})

type SignInValues = z.infer<typeof signInSchema>

function signInMessage(error: unknown): string {
  // Login never runs a tool. A 502 here is the dev proxy when the API is down.
  if (error instanceof ApiError && error.status === 502) {
    return 'Sign-in could not reach the service.'
  }
  return humanizeError(error)
}

export function SignInPage() {
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const form = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    defaultValues: { username: '', password: '' },
  })

  const login = useMutation({
    mutationFn: ({ username, password }: SignInValues) =>
      postLogin(username, password),
    onSuccess: (data) => {
      dispatch(setSession(data))
      navigate(homeForRole(data.role), { replace: true })
    },
  })

  function onSubmit(values: SignInValues) {
    login.mutate(values)
  }

  const submitError = login.error ? signInMessage(login.error) : null

  return (
    <div className="-mx-6 -mt-8 -mb-14 flex min-h-[calc(100svh-60px)] flex-col items-center justify-center px-6 py-10">
      <div
        className="ambient-photo"
        style={{ backgroundImage: `url(${heroPhoto})` }}
        aria-hidden
      />
      <div className="ambient-wash" aria-hidden />
      <div className="relative z-10 mx-auto flex w-full max-w-[420px] flex-col gap-5">
        <div className="page-head mb-6">
          <h1 className="page-title">Sign in</h1>
          <p className="page-lede">
            Use the username and password an admin set for you.
          </p>
        </div>
        <section className="panel">
        <Form {...form}>
          <form
            className="flex flex-col gap-4"
            onSubmit={form.handleSubmit(onSubmit)}
            noValidate
          >
            <FormField
              control={form.control}
              name="username"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Username</FormLabel>
                  <FormControl>
                    <Input
                      autoComplete="username"
                      autoCapitalize="none"
                      autoCorrect="off"
                      spellCheck={false}
                      placeholder="e.g. j.alvarez"
                      {...field}
                    />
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
                    <Input type="password" autoComplete="current-password" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            {submitError ? (
              <p className="flex items-center gap-2 text-sm text-foreground" role="alert">
                <StatusChip tone="error">Error</StatusChip>
                {submitError}
              </p>
            ) : null}
            <Button type="submit" className="w-full" disabled={login.isPending}>
              {login.isPending ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        </Form>
        </section>
        <p className="text-[13px] leading-normal text-muted-foreground">
          There is no self-signup. Accounts are created by an admin. After sign-in
          you land on Search (investor), Your listings (broker) or Guardrails
          (admin).
        </p>
        <Link to="/search" className="text-sm font-semibold">
          Browse the catalog as a guest
        </Link>
      </div>
    </div>
  )
}
