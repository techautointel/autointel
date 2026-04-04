// LoginPage route — REQ-2/3/4/7 of AUTH-1.
//
// Plain useState + Chakra Field primitives per the spec's zero-new-dep
// constraint (no react-hook-form). The submit handler invokes `login()` from
// `lib/auth`, maps typed errors to inline copy via role="alert", and on success
// invalidates the canonical currentUser query key before navigating to the
// `redirect` search param (or `/` when absent).
//
// REQ-7 mirror guard (T08): if the user is already authenticated, bounce them
// to `/` before the form ever renders. We do this with a `beforeLoad` that
// probes `currentUserQueryOptions()` — if it resolves we redirect; if it fails
// with `AuthUnauthorizedError` we let the user see the form; any other error
// is rethrown so the router surfaces it.
import { Box, Button, Container, Field, Heading, Input, Stack, Text } from "@chakra-ui/react"
import { useQueryClient } from "@tanstack/react-query"
import { createFileRoute, redirect, useNavigate, useSearch } from "@tanstack/react-router"
import { useState, type FormEvent } from "react"

import {
  AuthBadCredentialsError,
  AuthRateLimitedError,
  AuthUnauthorizedError,
  currentUserQueryKey,
  currentUserQueryOptions,
  login,
} from "@/lib/auth"

interface LoginSearch {
  redirect?: string
}

export const Route = createFileRoute("/login")({
  validateSearch: (search: Record<string, unknown>): LoginSearch => {
    const redirect = typeof search.redirect === "string" ? search.redirect : undefined
    return redirect !== undefined ? { redirect } : {}
  },
  beforeLoad: async ({ context }) => {
    try {
      await context.queryClient.ensureQueryData(currentUserQueryOptions())
    } catch (error) {
      if (error instanceof AuthUnauthorizedError) return
      throw error
    }
    // Reaching here means /users/me resolved successfully → user is signed in
    // and should not see the login form. REQ-7 acceptance: pathname becomes /.
    throw redirect({ to: "/" })
  },
  component: LoginPage,
})

function rateLimitCopy(retryAfterSeconds: number | null): string {
  if (retryAfterSeconds === null) return "Too many attempts — try again shortly."
  return `Too many attempts — try again in ${retryAfterSeconds} seconds.`
}

function LoginPage() {
  const navigate = useNavigate()
  const search = useSearch({ from: Route.id }) as LoginSearch
  const queryClient = useQueryClient()

  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setIsSubmitting(true)
    setError(null)
    try {
      await login({ email, password })
      // Cache invalidation lets the layout guard refetch /users/me on the next
      // navigation tick instead of relying on stale cached state.
      await queryClient.invalidateQueries({ queryKey: currentUserQueryKey })
      const target = search.redirect ?? "/"
      navigate({ to: target })
    } catch (err) {
      if (err instanceof AuthBadCredentialsError) {
        setError("Invalid email or password.")
      } else if (err instanceof AuthRateLimitedError) {
        setError(rateLimitCopy(err.retryAfterSeconds))
      } else {
        // Network or unexpected — surface generic copy; spec doesn't enumerate
        // this path so we render something useful rather than swallowing.
        setError("Something went wrong. Please try again.")
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <Container maxW="sm" py={16}>
      <Stack gap={6}>
        <Heading size="lg">Sign in</Heading>
        <form onSubmit={handleSubmit} noValidate>
          <Stack gap={4}>
            <Field.Root>
              <Field.Label htmlFor="email">Email</Field.Label>
              <Input
                id="email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                required
              />
            </Field.Root>
            <Field.Root>
              <Field.Label htmlFor="password">Password</Field.Label>
              <Input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </Field.Root>
            {error !== null ? (
              <Box>
                <Text role="alert" color="red.500">
                  {error}
                </Text>
              </Box>
            ) : null}
            <Button
              type="submit"
              colorPalette="blue"
              disabled={isSubmitting}
              aria-busy={isSubmitting}
              loading={isSubmitting}
            >
              Sign in
            </Button>
          </Stack>
        </form>
      </Stack>
    </Container>
  )
}

export default LoginPage
