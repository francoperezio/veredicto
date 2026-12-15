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
  study: ["#4d8dff", "#3fb37f", "#ef5b5b", "#e5a83b"]   # one per study, from its id: accent, ok, bad, warn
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

A dark chat app, after Grok Bot. **Each strategy is a chat**: the sidebar lists only the strategies (a bull mascot in the study's colour, title, last message, a blue dot when a frozen one waits for its verdict), the "+" opens an empty chat with the text box focused, and the chat takes the rule's short title once it is confirmed. Everything that is not a strategy lives in **Settings** (the gear row at the foot of the sidebar), in tabs: Analogies, Data, Access key, Archived.

Data screens take their shapes from the Starr kit (`~/repos/proyectos-lokos/finde-27-11/starr/COMPONENTES.md`): breadcrumbs, big figures in a row with vertical rules, section headers with a meta note on the right, underline and pill tabs, tall table rows, key-value lists. Colours stay the ones above; Starr lends sizes and forms, never colour.

## Colour

Only the tokens above, as CSS variables in `web/src/style.css`. Green and red mean result up or down and test passed or failed, nothing else. The study colour appears in its mascot, its chip and its send button. Charts on screen use the same tokens; the PNG downloads stay light.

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
| `Tabs` | `underline` for views, `pill` for a small choice (horizon) |
| `SearchField` | search with a magnifier, field height |
| `KV` | label left, value right, one row each |
| `Avatar` (`Avatar.tsx`) | the study's mascot: a bull whose kind (horns, markings, forelock, frown, nose ring) comes from the id; flat, it sways and blinks |

## Layout

Sidebar 290 px; thread column 760 px; Settings 960 px. Report order: verdict and tests first, then rule and provenance, then the sections. Controls are 44 px high (36 px for the small ones: Duplicate, Archive, pills). Under 760 px the sidebar is a 56 px bar with a "Chats" toggle, stat rows become two columns, key-value rows stack, data tables scroll sideways inside their box.
