# Abdelrahman's design review

This first step of section 6.2 delivers shared design tokens, components and a printable scouting report. The home, player profile and search redesigns follow in separate screen reviews after Ahmed approves their mock-ups.

## Audit

| Finding in the starting screens | Change |
| --- | --- |
| Desktop navigation wraps into several competing rows | Persistent desktop side navigation and a horizontally scrollable phone navigation |
| Secondary text and chart axes are too faint | Stronger shared text palette and chart labels |
| Small buttons and filter chips are difficult to touch | Shared controls use a 44 px minimum touch height |
| Cards, fields and tables use different spacing | Shared tokens and primitives establish one hierarchy |
| Wide integrity evidence expands the phone viewport | Grid children can shrink; tables scroll in their own region |
| Keyboard focus varies by control | Global visible focus, a skip link and keyboard-operated shared tabs |
| No selectable reading direction | Persistent RTL layout control, logical shell spacing, charts and numeric inputs kept LTR |
| Loading and empty content lack structure, and rejected reads can leave permanent skeletons | Shared skeleton, empty and error treatments; explicit retry states for the coach, profile, search, oversight and integrity screens |
| Scouting report is only a dark screen | A4 print layout, monochrome charts with distinct filled/outline markers, repeated source/date footer, table headers and explicit page-break rules |

## Design contract

The interface wears the Egypt football kit: red, black and white, with gold kept for standouts. `app/tokens.css` defines the colours, type sizes and spacing. `tailwind.config.ts` maps the utility classes onto them, so a screen changes with the tokens. `components/ui.tsx` owns buttons, inputs, tables, chips, tabs and states. SVG charts remain hand written. The only added packages are three font files served from our own site: Barlow, Barlow Condensed and Cairo (Arabic).

**What each colour means.** Do not use one for another job.

| Colour | Job |
| --- | --- |
| Red | The brand: hero bands, main buttons, where you are in the menu. Never text on black, it is too hard to read |
| Gold | A standout: a top percentile, a goal, a star on the map |
| Green, amber, rose | Good, needs attention, wrong |
| White | Text, rules and links (with a red underline) |

**Three ideas repeat, and they carry meaning** (`components/brand.tsx`).

- **Shirts.** A player is drawn as a shirt with their position on it: red for the academy tier, white for the professionals, black and gold for players abroad. Each role's home page also wears one: red for the coach and the player, white for the scout, black and gold for the federation.
- **The star.** The five pointed star painted on ancient Egyptian tomb ceilings is the logo, and marks talent on the map.
- **The ripple.** The hem of each coloured band is the zigzag that stands for water in hieroglyphs.

**Layout.** Sections are separated by a rule and space, not put in boxes. Corners are square. Big numbers are set in the display font and Arabic is never slanted, because Arabic type has no italic. On a phone the menu is a bar at the bottom.

Forecast bands, uncertain comparisons, withheld values, consent and source caveats remain visible in every theme.

## Review material and reproduction

The visual script renders real frontend routes in Firefox with small invented API responses intercepted by Playwright. Fixtures never enter the application bundle. It checks 360 and 1280 px, LTR and RTL, records browser errors and viewport overflow, checks direction persistence and keyboard access, and captures empty/error states. Chromium produces a sample PDF from the same invented report. These checks do not test database access, authentication or backend policy.

Start the built web app, then from `apps/web`:

```powershell
npm run build
npm run start
# In another terminal; use an existing Playwright installation.
# NORTHSTAR_PLAYWRIGHT can point to its absolute index.mjs if it is not on the module path.
node scripts/check-contrast.mjs
node scripts/design-review.mjs
```

Optional variables: `DESIGN_BASE_URL`, `DESIGN_OUTPUT`, `DESIGN_PHASE` (`before` or `after`). `DESIGN_CHECKS_ONLY=1` repeats the state/keyboard/print checks using existing captures; `DESIGN_PRINT_ONLY=1` regenerates only the PDF. Default output is `.next/design-review`, which is ignored by Git. Capture `before` against a separate untouched checkout, then `after` against this branch, using the same script and fixtures. The screenshots are design proposals for Ahmed to review; RTL screenshots are not evidence of a fully translated Arabic interface.

## Remaining review gates

- Ahmed must approve the proposed layouts. The team plan's per-screen approval and merge steps have not happened.
- Run the existing real-stack Firefox suite in `tests/e2e` before merge; synthetic visual checks cannot replace it. Execution results are recorded in `verification.md`.
- The RTL layout preserves Arabic names and chart axes. Existing English domain copy is not translated by the layout control.
- The app has no separate identity-edit route. The visual review includes the existing profile measurement editor, not a newly invented editing workflow.
- A report's original source is printed only when the current response supplies it. Otherwise the footer explicitly says the source was not supplied.
- Contrast checks cover shared text/surface tokens. A full control-by-control accessibility audit is still a review task.
