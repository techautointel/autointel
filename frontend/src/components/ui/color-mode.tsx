"use client"

import { ThemeProvider } from "next-themes"
import type { PropsWithChildren } from "react"

interface ColorModeProviderProps extends PropsWithChildren {
  defaultTheme?: string
}

export function ColorModeProvider({ children, defaultTheme = "light" }: ColorModeProviderProps) {
  return (
    <ThemeProvider attribute="class" defaultTheme={defaultTheme} disableTransitionOnChange>
      {children}
    </ThemeProvider>
  )
}
