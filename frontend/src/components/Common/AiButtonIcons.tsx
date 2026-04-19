// Branded SVG glyphs for the sidebar's AI Analytic hero button.
//
// Lives in its own file (rather than inline in `Sidebar.tsx`) so the
// branded asset internals stay isolated from the surrounding nav-row
// styling. Co-located with `Sidebar.tsx` because both glyphs are
// decorative chrome on the AI button only — no other consumers.
//
// Both components are pure presentational SVG with no state and no
// theme access. They both use `currentColor` so the parent's
// `color` prop flows through (the AI button sets `color="white"`,
// which paints the glyph + lettermark white on the purple→pink
// gradient — the previous blue→pink gradient lettermark blended
// into the gradient background and was hard to read).

interface IconProps {
  size?: number
}

export function SparkleGlyph({ size = 20 }: IconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      fill="none"
      viewBox="0 0 20 21"
    >
      <path
        fill="currentColor"
        fillRule="evenodd"
        d="m7 6.603-.917 2.479-.443.443-2.479.917 2.479.917.443.443L7 14.281l.917-2.479.443-.443 2.479-.917-2.479-.917-.443-.443zM4.796 8.238l1.5-4.056h1.407l1.501 4.056 4.056 1.5v1.407l-4.056 1.501-1.5 4.056H6.296l-1.501-4.056-4.056-1.5V9.737zM15.5 3.603l-.242.654-.443.443-.654.242.654.242.443.443.242.654.242-.654.443-.443.654-.242-.654-.242-.443-.443zm-1.529-.19.826-2.231h1.406l.826 2.23 2.231.826v1.407l-2.231.826-.826 2.231h-1.406l-.826-2.231-2.231-.826V4.238zM14 15.603l-.107.289-.443.443-.289.107.289.107.443.443.107.289.107-.29.443-.442.289-.107-.289-.107-.443-.443zm-1.394-.555.69-1.866h1.407l.691 1.866 1.866.69v1.407l-1.866.69-.69 1.867h-1.407l-.691-1.866-1.866-.69v-1.408z"
        clipRule="evenodd"
      />
    </svg>
  )
}

export function AiLettermark({ size = 22 }: IconProps) {
  // Lettermark aspect ratio is 22:16; preserve when scaling.
  const height = Math.round((size * 16) / 22)
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={height}
      fill="none"
      viewBox="0 0 22 16"
    >
      <path
        fill="currentColor"
        fillRule="evenodd"
        d="M3.118 1.952 1.666 3.404v9.667l1.452 1.453H18.82l.43-.431 1.022-1.022V3.404L18.82 1.952zm16.2-1.204H2.62L.463 2.905V13.57l2.157 2.157h16.698l.784-.784 1.373-1.373V2.905z"
        clipRule="evenodd"
      />
      <path
        fill="currentColor"
        d="m8.492 4.977-2.4 6.522h1.255l.608-1.74h2.912l.606 1.74h1.25l-2.39-6.522zM8.3 8.768l1.043-2.985h.14l1.039 2.985z"
      />
      <path fill="currentColor" d="M14.918 4.977h-1.225V11.5h1.225z" />
    </svg>
  )
}
