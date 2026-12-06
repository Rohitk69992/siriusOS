# SiriusOS — Midnight Design System

## 1. Visual Philosophy

SiriusOS adopts the **Midnight** visual identity: minimal, refined, compact, technical, information-rich, and distraction-free. Excessive gradients, neon glow, glassmorphism, and decorative marketing elements are intentionally excluded.

## 2. Semantic Color Tokens (`src/styles/tokens.css`)

### Midnight Dark (`:root.dark`)
| Token | Hex Value | Purpose |
|---|---|---|
| `--bg-app` | `#101113` | Root application canvas |
| `--bg-surface` | `#18191C` | Primary panels, cards, sidebars |
| `--bg-elevated` | `#202226` | Modals, popovers, elevated controls |
| `--bg-hover` | `#24262B` | Interactive hover surfaces |
| `--border-primary` | `#2B2D31` | Subtle structural borders |
| `--text-primary` | `#EDEEF0` | High-contrast body & headings |
| `--text-secondary` | `#A1A1AA` | Metadata & secondary labels |
| `--text-muted` | `#71717A` | Tertiary annotations & timestamps |
| `--accent-primary` | `#818CF8` | Primary indigo accent |
| `--accent-hover` | `#A5B4FC` | Accent hover state |
| `--text-on-accent` | `#0F1014` | WCAG AA accessible text on `#818CF8` solid buttons |
| `--status-success` | `#34D399` | Completed / healthy status |
| `--status-warning` | `#FBBF24` | Attention / medium warning |
| `--status-error` | `#F87171` | Destructive / error state |
| `--status-info` | `#60A5FA` | Informational / unread badge |

### Coordinated Light Theme (`:root.light`)
Uses neutral off-white canvas (`#F6F7F9`), crisp white document surfaces (`#FFFFFF`), gray borders (`#E1E3EA`), dark typography (`#111318`), and high-contrast indigo accents (`#4F46E5` with `#FFFFFF` button text).

## 3. Typography & Spacing

- **Primary UI Font:** Locally bundled `@fontsource/inter`.
- **Technical / Code / Numeric Font:** Locally bundled `@fontsource/jetbrains-mono`.
- **Spacing Scale:** `4px` base increment with configurable density (`compact`, `default`, `comfortable`) and text scale (`sm`, `md`, `lg`).
- **Motion:** `120–160ms` transitions disabled automatically under `prefers-reduced-motion` or explicit `[data-reduced-motion="true"]`.
