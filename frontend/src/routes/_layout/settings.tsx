import {
  Box,
  Button,
  Container,
  Field,
  Heading,
  Input,
  Spinner,
  Stack,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState, type FormEvent } from "react"

import { AuthInvalidPasswordError, AuthUnauthorizedError, changePassword } from "@/lib/auth"
import { settingsQueryOptions } from "@/lib/settings"

const MIN_PASSWORD_LENGTH = 8

export const Route = createFileRoute("/_layout/settings")({
  component: SettingsPage,
})

export function SettingsPage() {
  const query = useQuery(settingsQueryOptions())

  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          Settings
        </Heading>
        {query.isLoading ? <Spinner aria-label="Loading settings" /> : <ChangePasswordCard />}
      </VStack>
    </Container>
  )
}

function ChangePasswordCard() {
  const [newPassword, setNewPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [clientError, setClientError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)

  const mutation = useMutation({
    mutationFn: (password: string) => changePassword(password),
    onSuccess: () => {
      setSuccess(true)
      setNewPassword("")
      setConfirmPassword("")
    },
  })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setClientError(null)
    setSuccess(false)
    if (newPassword.length < MIN_PASSWORD_LENGTH) {
      setClientError(`Password must be at least ${MIN_PASSWORD_LENGTH} characters.`)
      return
    }
    if (newPassword !== confirmPassword) {
      setClientError("Passwords do not match.")
      return
    }
    mutation.mutate(newPassword)
  }

  const serverError = mutation.error
  const errorMessage =
    clientError ??
    (serverError instanceof AuthInvalidPasswordError
      ? (serverError.reason ?? "Password rejected by the server.")
      : serverError instanceof AuthUnauthorizedError
        ? "Your session has expired. Please sign in again."
        : serverError
          ? "Something went wrong. Please try again."
          : null)

  return (
    <Box
      bg="ui.surface"
      borderColor="ui.border"
      borderWidth="1px"
      borderRadius="card"
      boxShadow="card"
      p={6}
      maxW="md"
    >
      <Stack gap={4}>
        <Heading as="h2" size="md" color="ui.text.primary">
          Change password
        </Heading>
        <Text color="ui.text.secondary" fontSize="sm">
          Choose a new password for your account.
        </Text>
        <form onSubmit={handleSubmit} noValidate>
          <Stack gap={4}>
            <Field.Root>
              <Field.Label htmlFor="new-password" color="ui.text.secondary">
                New password
              </Field.Label>
              <Input
                id="new-password"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                minLength={MIN_PASSWORD_LENGTH}
                required
                bg="ui.background"
                borderColor="ui.border"
                borderWidth="1px"
                borderRadius="input"
                color="ui.text.primary"
                _hover={{ borderColor: "ui.text.muted" }}
                _focusVisible={{ borderColor: "ui.primary", boxShadow: "focusRing" }}
              />
            </Field.Root>
            <Field.Root>
              <Field.Label htmlFor="confirm-password" color="ui.text.secondary">
                Confirm new password
              </Field.Label>
              <Input
                id="confirm-password"
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                autoComplete="new-password"
                minLength={MIN_PASSWORD_LENGTH}
                required
                bg="ui.background"
                borderColor="ui.border"
                borderWidth="1px"
                borderRadius="input"
                color="ui.text.primary"
                _hover={{ borderColor: "ui.text.muted" }}
                _focusVisible={{ borderColor: "ui.primary", boxShadow: "focusRing" }}
              />
            </Field.Root>
            {errorMessage !== null ? (
              <Text role="alert" color="ui.error" fontSize="sm">
                {errorMessage}
              </Text>
            ) : null}
            {success ? (
              <Text role="status" color="ui.success" fontSize="sm">
                Password updated.
              </Text>
            ) : null}
            <Button
              type="submit"
              bg="ui.primary"
              color="white"
              borderRadius="button"
              alignSelf="flex-start"
              disabled={mutation.isPending}
              aria-busy={mutation.isPending}
              loading={mutation.isPending}
              _hover={{ bg: "ui.primary", filter: "brightness(1.08)" }}
              _active={{ filter: "brightness(0.95)" }}
            >
              Update password
            </Button>
          </Stack>
        </form>
      </Stack>
    </Box>
  )
}
