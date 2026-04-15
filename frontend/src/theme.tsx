import { createSystem, defaultConfig } from "@chakra-ui/react"

export const system = createSystem(defaultConfig, {
  globalCss: {
    html: {
      fontSize: "16px",
    },
    body: {
      fontSize: "0.875rem",
      margin: 0,
      padding: 0,
      bg: "gray.25",
    },
  },
  theme: {
    tokens: {
      colors: {
        ui: {
          primary: { value: "#2563EB" },
          secondary: { value: "#0EA5E9" },
          accent: { value: "#1E293B" },
          background: { value: "#F8FAFC" },
          surface: { value: "#FFFFFF" },
          border: { value: "#E2E8F0" },
          text: {
            primary: { value: "#0F172A" },
            secondary: { value: "#64748B" },
            muted: { value: "#94A3B8" },
          },
          success: { value: "#10B981" },
          warning: { value: "#F59E0B" },
          error: { value: "#EF4444" },
        },
      },
      fonts: {
        heading: {
          value:
            "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif",
        },
        body: {
          value:
            "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif",
        },
      },
      shadows: {
        card: {
          value: "0 1px 3px 0 rgba(0, 0, 0, 0.1), 0 1px 2px 0 rgba(0, 0, 0, 0.06)",
        },
        cardHover: {
          value: "0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06)",
        },
        authCard: {
          value: "0 24px 48px -12px rgba(15, 23, 42, 0.45)",
        },
        focusRing: {
          value: "0 0 0 3px rgba(37, 99, 235, 0.18)",
        },
      },
      radii: {
        card: { value: "16px" },
        button: { value: "12px" },
        input: { value: "12px" },
      },
    },
  },
})
