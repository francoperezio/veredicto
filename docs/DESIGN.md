---
colors:
  bg: "#0e0e10"        # page
  side: "#161618"      # sidebar
  panel: "#1b1b1e"     # cards
  raised: "#242428"    # buttons, user bubble, selected row
  ink: "#ececf0"       # text
  muted: "#8b8b93"     # secondary text (5.1:1 on panel)
  line: "#2a2a2e"      # dividers and borders
  accent: "#4d8dff"    # links, focus, "waiting for you" dot
  ok: "#3fb37f"
  bad: "#ef5b5b"
  warn: "#e5a83b"
  study: ["#f2367a", "#2f7bf5", "#f26b2a", "#8b5cf6", "#22c55e", "#a0623a", "#14b8a6", "#ef4444"]   # one per study, from its id
type:
  family: "Inter, system-ui"
  mono: "ui-monospace, SF Mono, Menlo"
  base: 15px
spacing: [4, 8, 12, 16, 24, 32, 48, 64]   # --s1 … --s8
sizes:
  field: 44px
  row: 56px
  rule: 1.5px
---

# Design

## Direction

A dark chat app, after Grok Bot. **Each strategy is a chat**: the sidebar lists only the strategies (coloured face, title, last message, a blue dot when a frozen one waits for its verdict), the "+" opens an empty chat with the text box focused, and the chat takes the rule's short title once it is confirmed. Everything that is not a strategy lives in **Settings** (the gear row at the foot of the sidebar), in tabs: Analogies, Data, Access key, Archived.

Data screens take their shapes from the Starr kit (`~/repos/proyectos-lokos/finde-27-11/starr/COMPONENTES.md`): breadcrumbs, big figures in a row with vertical rules, section headers with a meta note on the right, underline and pill tabs, tall table rows, key-value lists. Colours stay the ones above; Starr lends sizes and forms, never colour.

## Colour

Only the tokens above, as CSS variables in `web/src/style.css`. Green and red mean result up or down and test passed or failed, nothing else. The study colour appears in its face, its chip and its send button. Charts on screen use the same tokens; the PNG downloads stay light.

## Type

One family. Hierarchy comes from size and weight: page title 2.4rem/700, verdict 2.4rem in the verdict colour, big figures 2.1rem/600 with tabular numbers, section titles 1.05rem/700, table headers .72rem uppercase with .12em tracking, secondary text in `muted`.

## Spacing

Every gap, margin and padding is a step of the scale (`--s1` to `--s8`). Within a block 8 to 16 px, between blocks 24 to 32 px, between sections 48 px.

## Components (`web/src/ui.tsx`)

| Component | Use |
|---|---|
| `Topbar` | breadcrumbs and a note, top of a page |
| `Stat`, `StatRow` | a figure with its label; a row of them with vertical rules |
| `SectionHeader` | section title with a meta note on the right and a rule below |
| `Tabs` | `underline` for the report's views (they can all be closed), `glass` for one of N (settings, horizon, run duration, AND / OR) |
| `Button` | tinted glass: `primary` on the accent, `default` on `--raised`; `sm` 32, `md` 40, `lg` 48 px |
| `Input`, `NumInput`, `Select`, `DateField` | form controls on glass; the form draws the label and the error |
| `Disclosure` | a title and what it hides |
| `KV` | label left, value right, one row each |
| `Avatar` (`Avatar.tsx`) | the study's face |

## Liquid Glass

Controls come from Liquid Glass UI v3.2 (https://liquidglass.onemorethink.dev/docs), copied into `web/src/components/liquid-glass/`. Those files are never edited: colour and size go through props and classes, and only `ui.tsx` knows the colours. The app's background stays flat, so glass is `tinted`. A row of controls is 40 or 48 px tall (48 when it holds a select, a search or a popover button), and glass buttons sit 8 px or more apart. Freeze is a dialog, Runs and the venue list are popovers, a failed action is a toast; page and field errors stay in the page. Still plain: tables, the `i` tips, both textareas, the sidebar, text-level buttons (`.ghost`, `.link`), the charts and their handles, and the landing.

Tailwind v4 is loaded without its reset; `style.css` sits in the `legacy` CSS layer, below the utilities (`index.css`).

## Layout

Sidebar 290 px; thread column 760 px; Settings 960 px. Report order: verdict and tests first, then rule and provenance, then the sections. Controls are 44 px high (36 px for the small ones: Duplicate, Archive, pills). Under 760 px the sidebar is a 56 px bar with a "Chats" toggle, stat rows become two columns, key-value rows stack, data tables scroll sideways inside their box.
