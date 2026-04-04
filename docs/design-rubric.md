# Design rubric — Girena Duomenys

The `design-reviewer` agent applies this rubric to frontend screenshots. Each item is scored 1–5; anything ≤3 becomes a "Fix" item in the design review report.

The rubric is opinionated by design. It pulls from three sources:
- **Refactoring UI** (Wathan & Schoger) — general UI hierarchy, color, spacing, typography
- **Tufte / Cleveland** — chart-specific (data-ink, perceptual hierarchy, chartjunk)
- **Nielsen's 10 usability heuristics** — interaction states (loading, error, empty)

If you disagree with a rubric item, edit this file. The agent reads it on every run.

---

## Scoring scale

- **5** — Exemplary. Could ship to a design-led product.
- **4** — Solid. Minor polish only.
- **3** — Functional but visibly rough. Fix recommended.
- **2** — Distracting or confusing. Fix required.
- **1** — Broken / unusable.

---

## §1 Visual hierarchy (Refactoring UI ch. 2)

1. The single most important thing on the screen is visually dominant (size, weight, or contrast — preferably all three).
2. Secondary information is demoted via lighter color or smaller size, not just a smaller font of the same weight.
3. Labels are smaller and lighter than the values they label.
4. Headings have clearly different weights/sizes, not just one slightly bigger than the next.
5. Avoid using bold or color to highlight more than ~3 things on a single screen — it stops being a highlight.

## §2 Whitespace and density (Refactoring UI ch. 3)

1. Cards/panels have inner padding ≥16px on desktop. Charts inside cards have padding so the SVG does not kiss the border.
2. Related items are grouped with tighter spacing; unrelated items are separated with looser spacing (proximity > borders).
3. Avoid using borders to separate sections when whitespace would do — borders add noise.
4. Don't fill all available space. Empty space is a feature, not waste.

## §3 Typography scale

1. The app uses ≤4 font sizes on a given screen. A clear scale (e.g., 12 / 14 / 18 / 24 / 32 px).
2. Body text is at least 14px. UI metadata (timestamps, helper text) at least 12px.
3. Line-height is comfortable: 1.4–1.6 for body, 1.1–1.25 for headlines.
4. Numerical data uses tabular figures (`font-variant-numeric: tabular-nums`) so digits align across rows.
5. Font weight is varied for hierarchy, not just italics.

## §4 Color usage (Refactoring UI ch. 6)

1. The palette has one accent color, plus a gray scale (5–10 shades), plus a small set of semantic colors (success, warning, danger).
2. Don't use saturated colors for non-interactive elements. Saturated = call-to-action or focus only.
3. Charts use **at most one accent + grays** unless the categories are mutually exclusive and meaningful (e.g., 4 fuel types). Even then, prefer one accent for the focal category and grays for the rest.
4. Background, border, and text colors are all from the same gray scale — not random hex values.
5. Color is never the *only* signal. Pair color with shape, label, or position (deuteranopia-safe).

## §5 Alignment and grid

1. Elements align to a grid (4px or 8px). Nothing is "almost" aligned.
2. Text baselines align across columns. Numbers in tables right-align; text left-aligns.
3. Card heights in a grid match (or are explicitly staggered for a reason).
4. Icons sit on the typographic baseline of adjacent text, not floating.

## §6 Charts — data-ink and perception (Tufte, Cleveland)

1. **Data-ink ratio**: the majority of pixels in the chart represent data, not chrome. Heavy gridlines, drop shadows, 3D effects, gradients — all chartjunk; remove.
2. **Gridlines**: light gray (`#E5E7EB` or lighter), and only on the data-bearing axis. Never both axes if one is enough.
3. **Axis labels**: don't repeat what the chart title already says. "Vehicles by year (2010–2025)" already implies the X-axis is year.
4. **Encoding choice** (Cleveland's hierarchy, best to worst): position on common scale → position on non-aligned scales → length → angle → area → color hue. Prefer bars to pie charts. Prefer aligned-axis lines to radar charts.
5. **Legend placement**: directly label series on the chart when possible. A legend is a tax — the eye must jump back and forth.
6. **No color spaghetti**: more than 5 lines on one chart is unreadable. Split, facet, or filter.
7. **Truncated axes**: bar charts must start at zero (or the truncation must be visually obvious). Line charts may truncate when comparing change over time.
8. **Tooltips**: present on hover for any chart with >5 data points. Show the full value, not just the rounded one.

## §7 Interaction states (Nielsen)

1. **Loading**: skeleton or spinner appears within 100ms of action. Never blank.
2. **Empty**: a chart or table with no data shows an explicit empty state ("No vehicles match this filter") — not just an empty SVG.
3. **Error**: failed requests show a human-readable message and a retry path. Never a raw stack trace.
4. **Hover/focus**: interactive elements (buttons, links, chart points) have visible hover and focus states. Focus states are keyboard-accessible (visible outline).
5. **Disabled**: disabled controls look disabled (lower opacity, no hover) and explain why on hover/title.

## §8 Mobile / responsive — **OUT OF SCOPE FOR THIS PROJECT**

This is a desktop-only analytics dashboard. Mobile responsiveness is **not a project goal**. The design-reviewer skips mobile viewport passes by default and does not score this section. Score `N/A` and skip. Do not file fixes for mobile-only issues (sidebar drawer, label overlap below 480px, pie label clipping, etc.).

If a route ever needs mobile support in the future, opt in explicitly via `/design-review <slug> viewports=desktop,mobile`.

## §9 Accessibility (axe-core gates separately, but rubric covers what it misses)

1. Color contrast ≥4.5:1 for body text, ≥3:1 for large text and UI components.
2. All interactive elements are reachable by keyboard, in a sensible tab order.
3. Form inputs have visible labels (not just placeholder text).
4. Charts have a text alternative (table view, aria-label, or summary sentence).
5. Motion (transitions, auto-playing animations) respects `prefers-reduced-motion`.

## §10 Chakra UI v3 + theme tokens (project-specific, hard rule)

The frontend is **Chakra UI v3** with a custom theme at `frontend/src/theme.tsx`. Treat the theme as the source of truth — fixes that introduce raw values are anti-fixes.

1. **Components**: prefer Chakra primitives over raw HTML. `<Card.Root>` not `<div className="card">`; `<Button>` not `<button>`; `<Heading>`/`<Text>` not `<h1>`/`<p>` for content; `<Stack>`/`<HStack>`/`<VStack>`/`<SimpleGrid>` for layout.
2. **Colors**: only use semantic tokens defined in the theme:
   - `ui.primary` (#2563EB), `ui.secondary`, `ui.accent`
   - `ui.background`, `ui.surface`, `ui.border`
   - `ui.text.primary`, `ui.text.secondary`, `ui.text.muted`
   - `ui.success`, `ui.warning`, `ui.error`
   - **No hardcoded hex literals** in `.tsx` files. If you find one (e.g., `#3182ce`, `gray.500`), fix it to the matching token.
3. **Charts**: Recharts color props (`fill`, `stroke`) must reference theme tokens. Read them via `system.token.var("colors.ui.primary")` or the equivalent v3 API — never hardcode hex.
4. **Spacing**: use Chakra's spacing scale (`p={4}`, `gap={2}`) — not raw `padding: "16px"`. Cards get `p={4}` minimum so chart SVGs don't kiss the border.
5. **Radii / shadows**: `borderRadius="card"` and `boxShadow="card"` (already defined in theme). Don't reach for ad-hoc `borderRadius="8px"`.
6. **Typography**: `<Heading size="lg">`, `<Text textStyle="sm" color="ui.text.muted">`. Don't bypass with inline `fontSize`/`color` props that hit hex.
7. **Dark mode awareness**: theme tokens flip on `data-theme="dark"`. Hex literals don't. This is the strongest single reason every fix should be tokenized.

A fix that says "change `#3182ce` to `#2563EB`" fails this rubric — the correct fix names the token: "replace `fill={BAR_COLOR}` (currently `#3182ce`) with the resolved `ui.primary` token; remove the `BAR_COLOR` constant."

### §10 — Specific anti-patterns we've already paid for (do not repeat)

These are concrete mistakes from past iterations on this codebase. The design-reviewer should flag them on sight; the implementer should never introduce them in new code.

- **`ui.text.muted` is not a body-text token.** Its current value (#94A3B8) hits 2.45:1 on `ui.background` — fails WCAG AA. Use it only for non-text decorative elements (icon watermarks, dividers) where ≥3:1 is sufficient. For any rendered text (labels, metadata, secondary copy), use `ui.text.secondary` minimum, or `ui.text.primary` if the text sits on a colored gradient stop.
- **Body text on colored gradient backgrounds requires `ui.text.primary`.** `ui.text.secondary` (slate-500 / #64748B = 4.55:1 on white) fails AA on the saturated edge of `blue.100`/`orange.100`/`cyan.100` washes (3.90–4.48:1). When a card has a gradient background, promote labels to `ui.text.primary` (slate-900, 14:1+ everywhere).
- **`opacity={N}` on a `<Box>` wrapper around a react-icon does not apply reliably.** Chakra v3's prop wiring drops it. Use inline `style={{ opacity: 0.55 }}` directly, or skip the watermark effect entirely.
- **Chart fills come from `system.token.var("colors.ui.primary")`** (or another semantic token). Gridlines: `<CartesianGrid horizontal vertical={false} stroke={system.token.var("colors.ui.border")} />`. Never `stroke="#E5E7EB"` or any hex.
- **Chakra default palette tokens (`gray.500`, `blue.50`, etc.) are anti-pattern for foreground content.** They're acceptable in `linear-gradient(...)` background wash strings (where they're decorative) but never as `color="..."` for text or icons. The `ui.*` namespace is the only valid foreground-token namespace.

## §11 Proven UI patterns (positive guidance — apply by default)

These are patterns that have been verified to score well on this codebase. The design-reviewer should reward routes that follow them. The implementer (and the future designer agent) should reach for them first.

1. **KPI tile pattern** (3-column row at the top of an analytics route):
   - `<SimpleGrid columns={{ base: 1, md: 3 }} gap={4}>`
   - Each card has a horizontal gradient background: `linear-gradient(to right, var(--chakra-colors-<accent>-100) 0%, var(--chakra-colors-<accent>-50) 35%, var(--chakra-colors-ui-surface) 75%)`. The `<accent>` is `blue` / `orange` / `cyan` — extends the dashboard palette around the primary blue.
   - Layout inside: `<HStack justify="space-between">` with `<VStack>` of label + value on the left, and a 56px `react-icons/fi` icon on the right in the tile's accent color (`ui.primary` / `ui.warning` / `ui.secondary`).
   - Label: `fontSize="sm" color="ui.text.primary" fontWeight="medium"` (NOT `ui.text.secondary` — fails AA on the gradient).
   - Value: `fontSize="4xl" fontWeight="bold" color="ui.text.primary" style={{ fontVariantNumeric: "tabular-nums" }}`.
   - Equal-size values across tiles. Differentiation is carried by the colored gradient + icon, not by number-size hierarchy.

2. **Chart grid pattern** (data-dense routes with 5+ charts):
   - Hero chart (the most data-dense / highest-priority insight) goes full-width as Row 1.
   - Remaining charts go in `<SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>` below. Achieve ~2× width ratio between hero and half-cards.

3. **Numeric formatting**: every count >999 uses `Intl.NumberFormat("en-US")` for thousands separators. Apply `style={{ fontVariantNumeric: "tabular-nums" }}` to any displayed number so digits column-align across rows. Y-axis tick formatter for charts: `v >= 1_000_000 ? \`${(v/1_000_000).toFixed(1)}M\` : v >= 1_000 ? \`${Math.round(v/1_000)}k\` : \`${v}\``.

4. **Single-accent charts**: every Recharts `<Bar>` / `<Cell>` fill uses `ui.primary`. Categorical color is reserved for cases where categories are mutually exclusive AND meaningful. The OwnerType-style two-slice pattern uses `ui.primary` (focal) + `ui.text.muted` (non-focal gray).

5. **Charts non-clickable**: every chart `<Card.Root>` has `cursor="default"`. Tooltip hover-highlight is fine (it's an info affordance) but cursor: pointer on bars is misleading.

6. **Chart card chrome**: `bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card"`. Card title: `<Card.Title as="h2" fontSize="md" color="ui.text.primary">`. Card body: `p={4}`. ResponsiveContainer height: 300.

7. **Chart accessibility**: every chart `<Card.Root>` has `role="region"` and a descriptive `aria-label`.

8. **Light single-axis gridlines**: `<CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />`. No dashed strokeDasharray on both axes.

9. **Page chrome**: `<Container as="main">` for the page body. Page title `<Heading as="h1" size="2xl">`. Sidebar `<Box as="nav" aria-label="Primary">`. Topbar `<Flex as="header">`. These satisfy axe-core landmark rules and give a contiguous h1→h2 heading order.

10. **Filter junk data client-side** when the upstream payload has known noise (e.g., counties with codes starting `"- "`). Don't render-and-hope; explicit `.filter(...)` before `.map(...)`.

## §12 Hygiene (deterministic, fail = blocking)

1. Zero console errors on initial render.
2. Zero `text/html` responses for `fetch`-ed JSON endpoints (would indicate a Vite-proxy bug).
3. No layout shift after initial paint (CLS approximation: nothing jumps after ~500ms).
4. No 4xx/5xx responses on the happy path.

---

## How to read scores

The agent will produce one row per applicable section. Sections that don't apply to a given route (e.g., §6 Charts on a settings page) are marked `N/A` and skipped.

A "fix" must:
- Name the rubric item it addresses (`§4 #3`)
- Name the file or selector
- Describe the specific change ("change `text-blue-500` to `text-gray-400` on lines that aren't the focal series")

Vague fixes ("improve hierarchy", "make it cleaner") are useless to the implementer. The agent is instructed to reject its own vague suggestions.
