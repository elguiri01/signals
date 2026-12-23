# VeroContext style

Adrian, 2026-12-22: these styles are universal for the project. The homepage at verocontext.com (`site/build.py`) is the reference
implementation. Class names keep the `fv-` prefix from the first build. The app, the dashboards, emails and documents all draw from this file. Change a value here first,
then in the pages.

## Colour

| Token | Value | Use |
|---|---|---|
| ink | `#102941` | Text, dark panels, primary buttons, the footer |
| blue | `#174C8C` | Italic emphasis, links on hover, small accents, rule before a kicker |
| paper | `#FAF7F0` | Page background, cards on a dark panel |
| sky | `#C9E1F3` | Tinted section background, quiet text on dark |
| amber | `#F2AE30` | The one bright accent: the mark, active tab, chips, dots |
| muted | `#607287` | Body copy and captions (`#52677B`, `#536A82`, `#415D79` are its darker steps) |
| line | `rgba(16,41,65,.16)` | Every hairline border and divider |

Amber is never used for text on paper. On ink it may be.

## Logo

- **Mark**: three linked nodes meeting at a filled centre, drawn at 1.6 stroke on a 24 grid, amber on an ink disc
  (ink on amber when it sits on a dark panel). The SVG is in `build.py` as the first thing in the header.
- **Wordmark**: "Vero" in Manrope 800 ink, "Context" in Manrope 600 blue, set tight (-0.9px), no space between.
  On a dark panel: "Vero" in paper, "Context" in sky.
- Always written VeroContext, one word, two capitals.

## Type

| Role | Face | Notes |
|---|---|---|
| Headings, brand | Manrope 600 (brand 800) | Tight tracking: about -0.07em on h1, -0.05em on h2, -0.035em on h3 |
| Emphasis inside a heading | Georgia italic 400, in blue | One phrase per heading, never a whole heading |
| Body | DM Sans 400, strong 600 | 15 to 16px, line-height 1.75 to 1.8, in muted |
| Labels, kickers, data | DM Mono 400 to 700 | 8 to 10px, uppercase, letter-spacing about 0.08 to 0.15em |

Sizes: h1 `clamp(54px,6.3vw,82px)` line-height .99; h2 `clamp(36px,4.3vw,54px)` line-height 1.08; h3 20px;
card title 14 to 18px; small print 9 to 10px.

## Shape and space

- Container 1160px, 32px side margin (19 to 22px on a phone).
- Corners are square: `border-radius:2px` on buttons, none on cards. Circles are the only round shape.
- Borders are 1px hairlines in `line`. Shadows are soft and low: `0 10px 30px rgba(16,41,65,.08)` for a card,
  `0 18px 50px rgba(16,41,65,.16)` for a hero object.
- Sections breathe: 105 to 115px top and bottom on desktop, 76 to 78px on a phone.
- A faint paper grain sits over the page (SVG noise, multiply, 16% opacity).

## Components

- **Kicker**: DM Mono 10px uppercase, preceded by a 23px blue rule.
- **Primary button**: ink background, paper text, 49px tall, 12px/600, arrow icon; on hover it turns blue and lifts 2px.
- **Text link**: 12px/600 with a blue arrow that nudges on hover.
- **Chip**: amber background, ink DM Mono 9px.
- **Card on tint**: sky background, no border. **Card on paper**: hairline border, no fill.
- **Icons**: Lucide, 2px stroke, 11 to 17px, in blue or amber.

## Motion

Entrances rise 12px and fade in over .65s. Hover transitions are .2s. The orbit turns once in 65s.
Everything stops under `prefers-reduced-motion`.

## Writing on the page

Sentence case. Short declarative headings ending in a full stop. No em-dashes. One italic phrase per heading.
