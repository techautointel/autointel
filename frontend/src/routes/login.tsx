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
import {
  Box,
  Button,
  chakra,
  Container,
  Field,
  Heading,
  Image,
  Input,
  Link,
  Stack,
  Text,
  VisuallyHidden,
} from "@chakra-ui/react"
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

const InlineLinkButton = chakra("button", {
  base: {
    bg: "transparent",
    border: "none",
    p: 0,
    cursor: "pointer",
    color: "ui.primary",
    fontWeight: "medium",
    _hover: { textDecoration: "underline" },
    _focusVisible: {
      outline: "2px solid",
      outlineColor: "ui.primary",
      outlineOffset: "2px",
    },
  },
})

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
  const [showRegisterNotice, setShowRegisterNotice] = useState(false)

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
    <Box
      as="main"
      minH="100vh"
      display="flex"
      alignItems="center"
      justifyContent="center"
      px={4}
      py={10}
      bg="linear-gradient(135deg, var(--chakra-colors-ui-text-primary) 0%, var(--chakra-colors-ui-accent) 55%, var(--chakra-colors-ui-primary) 100%)"
      backgroundAttachment="fixed"
    >
      <Container maxW="md" px={0}>
        <Box
          w="full"
          bg="ui.surface"
          borderRadius="card"
          boxShadow="authCard"
          px={{ base: 6, md: 10 }}
          pt={{ base: 4, md: 4 }}
          pb={{ base: 6, md: 10 }}
        >
          <VisuallyHidden>
            <Heading as="h1">Sign in</Heading>
          </VisuallyHidden>
          <Image
            src="/autointel.png"
            alt="AutoIntel"
            maxW="220px"
            h="auto"
            mx="auto"
            mt={-6}
            mb={-6}
          />
          <Stack gap={6} align="stretch">
            <form onSubmit={handleSubmit} noValidate>
              <Stack gap={4}>
                <Field.Root>
                  <Field.Label htmlFor="email" color="ui.text.secondary">
                    Email
                  </Field.Label>
                  <Input
                    id="email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    autoComplete="email"
                    required
                    bg="ui.background"
                    borderColor="ui.border"
                    borderWidth="1px"
                    borderRadius="input"
                    color="ui.text.primary"
                    _hover={{ borderColor: "ui.text.muted" }}
                    _focusVisible={{
                      borderColor: "ui.primary",
                      boxShadow: "focusRing",
                    }}
                  />
                </Field.Root>
                <Field.Root>
                  <Box display="flex" justifyContent="space-between" alignItems="baseline" w="full">
                    <Field.Label htmlFor="password" color="ui.text.secondary" m={0}>
                      Password
                    </Field.Label>
                    <InlineLinkButton
                      type="button"
                      onClick={() => undefined}
                      fontSize="xs"
                    >
                      Forgot password?
                    </InlineLinkButton>
                  </Box>
                  <Input
                    id="password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    required
                    bg="ui.background"
                    borderColor="ui.border"
                    borderWidth="1px"
                    borderRadius="input"
                    color="ui.text.primary"
                    _hover={{ borderColor: "ui.text.muted" }}
                    _focusVisible={{
                      borderColor: "ui.primary",
                      boxShadow: "focusRing",
                    }}
                  />
                </Field.Root>
                {error !== null ? (
                  <Box>
                    <Text role="alert" color="ui.error" fontSize="sm">
                      {error}
                    </Text>
                  </Box>
                ) : null}
                <Button
                  type="submit"
                  bg="ui.primary"
                  color="white"
                  borderRadius="button"
                  disabled={isSubmitting}
                  aria-busy={isSubmitting}
                  loading={isSubmitting}
                  _hover={{ bg: "ui.primary", filter: "brightness(1.08)" }}
                  _active={{ filter: "brightness(0.95)" }}
                >
                  Sign in
                </Button>
              </Stack>
            </form>
            <Text textAlign="center" fontSize="sm" color="ui.text.secondary">
              Don&apos;t have an account?{" "}
              <InlineLinkButton
                type="button"
                onClick={() => setShowRegisterNotice(true)}
              >
                Register
              </InlineLinkButton>
            </Text>
            {showRegisterNotice ? (
              <Box
                role="status"
                bg="ui.background"
                borderColor="ui.primary"
                borderWidth="1px"
                borderRadius="input"
                p={3}
              >
                <Text fontSize="sm" color="ui.text.primary">
                  To request access, please contact{" "}
                  <Link
                    href="mailto:tech@autointel.lt"
                    color="ui.primary"
                    fontWeight="medium"
                    textDecoration="underline"
                  >
                    tech@autointel.lt
                  </Link>
                </Text>
              </Box>
            ) : null}
          </Stack>
        </Box>
      </Container>
    </Box>
  )
}

export default LoginPage
