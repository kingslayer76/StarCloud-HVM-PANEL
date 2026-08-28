# Theme Spec — StarCloud HVM Panel (source of truth)

> **Rule:** Har naya page / feature isi spec ke tokens + components use karega.
> Naya color, naya radius, naya font, naya shadow **invent nahi karna**.
> Everything below is copied from `templates/base.html` (commit `854d6a5`).
> Agar yahan kuch likha nahi hai, to wo theme ka hissa nahi hai — pehle poocho.

---

## 1. Fonts & CDN dependencies (base.html `<head>`)

| Asset | URL / value |
|---|---|
| Icons | Font Awesome 6.4.0 Free — `cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css` |
| UI font | Google Fonts **Inter** wght 300;400;500;600;700 |
| Mono font | `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace` (koi webfont load nahi hota — system fallback) |
| Charts | Chart.js 4.4.0 — `cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js` |

Root font-size: **`15px`** desktop, **`14px`** at `max-width: 768px`.
Body: `font-size: 0.95rem; line-height: 1.45;` `-webkit-font-smoothing: antialiased`.

---

## 2. Color tokens (CSS variables)

Theme switch = `data-theme="dark" | "light"` on `<html>`. **Default = dark.**

### Dark (`:root[data-theme="dark"]`) — DEFAULT

```
--bg-primary:   #0a0c10      --text-primary:   #e1e9f0
--bg-secondary: #111316      --text-secondary: #a0a8b5
--bg-tertiary:  #1a1c20      --text-muted:     #6c757d
--bg-elevated:  #222428      --text-inverse:   #0a0c10
--bg-inset:     #0c0e12

--border-color: #2a2e34      --border-light:   #33373e

--accent-primary: #3b82f6    --accent-primary-hover: #2563eb
--accent-success: #10b981    --accent-success-hover: #059669
--accent-warning: #f59e0b    --accent-warning-hover: #d97706
--accent-danger:  #ef4444    --accent-danger-hover:  #dc2626
--accent-info:    #3b82f6

--card-bg: #111316           --card-border: #2a2e34
--card-shadow: 0 4px 6px -1px rgba(0,0,0,.3), 0 2px 4px -1px rgba(0,0,0,.2)

--input-bg: #1a1c20   --input-border: #2a2e34
--input-focus: #3b82f6   --input-placeholder: #6c757d

--hover-bg: #2a2e34    --active-bg: #33373e
```

### Light (`:root[data-theme="light"]`)

```
--bg-primary:   #f5f7fa      --text-primary:   #1a1f2c
--bg-secondary: #ffffff      --text-secondary: #4a5160
--bg-tertiary:  #eef1f6      --text-muted:     #6c757d
--bg-elevated:  #ffffff      --text-inverse:   #ffffff
--bg-inset:     #e9edf3

--border-color: #d8dde5      --border-light:   #e6e9ef

--card-bg: #ffffff           --card-border: #d8dde5
--card-shadow: 0 4px 6px -1px rgba(0,0,0,.08), 0 2px 4px -1px rgba(0,0,0,.04)

--input-bg: #ffffff   --input-border: #d8dde5
--input-focus: #3b82f6   --input-placeholder: #98a0ad

--hover-bg: #eef1f6    --active-bg: #e3e7ee
```

Accents (`#3b82f6 / #10b981 / #f59e0b / #ef4444`) **dono themes mein same hain** — change mat karna.

### Shape / spacing / font tokens (same in both themes)

```
--sidebar-width: 240px
--header-height: 60px
--border-radius:    12px
--border-radius-sm:  8px
--border-radius-lg: 16px
--font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif
--font-scale: 1
```

### Brand gradient (both themes)

```
--gradient-primary: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
--gradient-start: #667eea;
--gradient-end:   #764ba2;
```

### Translucent surface overlays (glassmorphism — video background ke saath)

| Token | Dark | Light |
|---|---|---|
| `--sidebar-bg` | `rgba(17,19,22,.78)` | `rgba(255,255,255,.82)` |
| `--sidebar-border` | `rgba(80,82,87,.5)` | `rgba(216,221,229,.8)` |
| `--header-bg` | `rgba(17,19,22,.75)` | `rgba(255,255,255,.85)` |
| `--header-border` | `rgba(78,81,85,.6)` | `rgba(216,221,229,.8)` |
| `--footer-bg` | `rgba(17,19,22,.75)` | `rgba(255,255,255,.80)` |
| `--footer-border` | `rgba(83,86,90,.6)` | `rgba(216,221,229,.8)` |
| `--surface-overlay` | `linear-gradient(to bottom, rgba(10,12,16,.40), rgba(10,12,16,.25))` | `linear-gradient(to bottom, rgba(245,247,250,.45), rgba(245,247,250,.25))` |

Backdrop blur: sidebar `blur(12px)`, header `blur(10px)`, footer `blur(8px)`.

### Per-user theme override (already built, use it — don't duplicate)

`current_user.theme_custom` (preferences JSON) can override:
`accent_primary` (also sets `--input-focus` + `--accent-info`), `accent_success`,
`accent_warning`, `accent_danger`, `gradient_start`/`gradient_end`, `bg_primary`,
`card_bg` (also sets `--bg-secondary`), `border_radius` (sm = `max(r-4, 2)`, lg = `r+4`),
`font_scale` (`%` → `--font-scale = pct/100`, applied as `html { font-size: calc(16px * var(--font-scale,1)) }`).

Theme mode `auto` = follows OS via `prefers-color-scheme`, resolved **before paint** by the
inline script in `base.html` (no FOUC). Respect `data-theme-mode="auto"`.

---

## 3. Typography scale (exact)

| Element | Size | Weight | Line-height | Margin-bottom |
|---|---|---|---|---|
| h1 / .h1 | 1.5rem | 700 | 1.25 | 0.6rem |
| h2 / .h2 | 1.25rem | 700 | 1.3 | 0.55rem |
| h3 / .h3 | 1.1rem | 600 | 1.3 | 0.5rem |
| h4 / .h4 | 1rem | 600 | 1.35 | 0.45rem |
| h5 / .h5 | 0.92rem | 600 | 1.35 | 0.4rem |
| h6 / .h6 | 0.85rem | 600 | 1.35 | 0.35rem + `letter-spacing:.02em; text-transform:uppercase` |
| p | 0.92rem | — | 1.5 | 0 |
| small / .text-sm | 0.78rem | | | |
| .text-xs | 0.7rem | | | |
| .text-base | 0.92rem | | | |
| .text-lg | 1.05rem | | | |
| .text-muted-fg | `color: var(--text-muted)` | | | |

`a { color: var(--accent-primary); }`

---

## 4. Layout skeleton (fixed — naya page bhi yahi structure follow kare)

```
<html data-theme="dark">
<body>
  <video class="bg-video">            ← only if setting video_background_enabled == '1'
  <div class="app-wrapper">           ← display:flex; flex:1; min-height:100vh
    <aside class="sidebar" id="sidebar">          ← fixed, width 240px, z-index 1000
      .sidebar-header  (height 60px)  → .logo (img 30x30 r8 + name, font 1.15rem/600)
      .sidebar-nav     (padding 1.05rem .7rem)
        .nav-section > .nav-section-title (0.7rem, 600, uppercase, ls .06em)
        .nav-item  (padding .6rem .8rem, min-height 42px, 0.92rem, gap .7rem)
                   :hover → --hover-bg ; .active → bg --accent-primary, color #fff
    </aside>
    <div class="main-content">        ← flex:1; margin-left:240px; flex-column
      <header class="header">         ← sticky top 0, height 60px, z-index 100, padding 0 1.1rem
        .header-left  → .menu-toggle (mobile) + .header-title (1.05rem/600) [+ .admin-mode-tag]
        .header-right → .notifications-dropdown + .user-menu
      </header>
      <main class="content">          ← flex:1; padding 1.1rem 1.25rem; overflow-x hidden
        {% block content %}
      </main>
      <footer class="footer">         ← padding .6rem 1.1rem, 0.74rem, centered, --text-muted
    </div>
  </div>
```

Mobile (`max-width: 768px`): `html` → 14px; `.sidebar` slides off-canvas
(`transform: translateX(-240px)`, `.mobile-open` restores it); `.main-content { margin-left: 0 }`;
`.menu-toggle { display: block }`; `.grid-2/.grid-3/.grid-4` → 1 column;
`.bg-video { display: none }`.
`max-width: 420px`: `.content` padding `.55rem`, `.card` padding `.75rem` radius `10px`,
`.user-info { display:none !important }`, `.btn .btn-text-hide-xs { display:none }`.

---

## 5. Component classes available (reuse — never restyle)

**Container / grid**
`.card` (bg `--card-bg`, border `--card-border`, radius 12px, padding 1.1rem, margin-bottom 1.1rem) ·
`.card-header` (flex, space-between, mb .85rem, wrap) · `.card-title` (1rem/600, gap .45rem; `i` = accent-primary) ·
`.grid` (gap 1.1rem) · `.grid-2` (1→2 col @640px) · `.grid-3` (1→3 @768px) · `.grid-4` (2→4 @768px)

**Stats**
`.stat-card` (flex, gap .8rem, padding .95rem 1rem) ·
`.stat-icon` 40x40, radius 10px, font 1.2rem, modifiers `.primary/.success/.warning/.danger`
(20% alpha bg + accent text — `rgba(59,130,246,.2)` / `rgba(16,185,129,.2)` / `rgba(245,158,11,.2)` / `rgba(239,68,68,.2)`) ·
`.stat-content` · `.stat-label` (0.68rem uppercase ls .05em muted) · `.stat-value` (1.25rem/700) ·
`.stat-change` (0.7rem, `.positive` → success, `.negative` → danger)

**Buttons** — `.btn` (inline-flex, gap .4rem, padding .45rem .85rem, 0.82rem/500, radius sm, min-height 36px, `transition: all .2s ease`)
`.btn-sm` (.25rem .65rem, 0.72rem, min-h 30px) · `.btn-lg` (.6rem 1.25rem, 0.95rem, min-h 44px) · `.btn-primary` `.btn-success` `.btn-warning` `.btn-danger` (hover = `*-hover` token) ·
`.btn-outline` · `.btn-icon` · `.btn-block` · `.btn-text-hide-xs` (label hidden ≤420px)

**Forms** — `.form-group` (mb .9rem) · `.form-label` (block, mb .35rem, .8rem/500) ·
`.form-control` (padding .5rem .75rem, .85rem, min-h 36px; focus → border `--input-focus` + `box-shadow: 0 0 0 2px rgba(59,130,246,.2)`) ·
`select.form-control` (custom SVG chevron, padding-right 2.25rem) · `textarea.form-control` (min-h 84px)

**Tables** — `.table-responsive` (overflow-x auto) · `.table th` (.7rem/600 uppercase ls .05em, muted, bottom border) ·
`.table td` (.65rem .85rem, .85rem, `--text-secondary`) · `tr:hover td` → `--hover-bg`

**Alerts** — `.alert` (padding .7rem .95rem, radius sm, mb .9rem, flex, .85rem) +
`.alert-success/.alert-warning/.alert-danger/.alert-info` (10% alpha bg, 1px accent border, accent text)

**Badges** — `.badge` (inline-flex, padding .25rem .5rem, .7rem/500, `border-radius: 9999px`) +
`.badge-success/.badge-warning/.badge-danger/.badge-info` (20% alpha bg + accent text) · `.badge-secondary` (`rgba(107,114,128,.2)`) ·
`.badge-expired` (danger + `pulse-danger 2s ease-in-out infinite`) · `.badge-expiring-soon` (warning pulse)

**Progress** — `.progress` · `.progress-bar` + `.success/.warning/.danger`

**Status** — `.status-indicator` · `.status-dot` + `.running/.stopped/.suspended/.error`

**Nav / misc** — `.tabs` + `.tab` (`.tab.active`) · `.breadcrumb` `.breadcrumb-item` `.breadcrumb-separator` ·
`.spinner` `.spinner-sm` (`@keyframes spin`) · `.empty-state` (i / h3 / p) ·
`[data-tooltip]` (CSS-only, above element, 0.75rem, nowrap)

**Modal** — `.modal` (`rgba(0,0,0,.75)`, z-index 2000, `.show` → flex) ·
`.modal-content` (bg `--bg-elevated`, radius lg, max-width **460px**, max-height 90vh, scroll) ·
`.modal-header` (.9rem 1.1rem, h3 1.05rem/600) · `.modal-close` (36x36) · `.modal-body` (1.1rem) ·
`.modal-footer` (.9rem 1.1rem, flex-end, gap .55rem, wrap)

**Toast/flash** — flash messages render as `.alert .alert-*` blocks.

---

## 6. Branding / settings (backend-driven, hardcode mat karo)

| Jinja | Setting key | Default |
|---|---|---|
| `panel_name` | `site_name` | **`StrenoxCloud PANEL`** — `get_setting('site_name', 'StrenoxCloud PANEL')` (hvm.py:1915, 7565, 7678, …) |
| `PANEL_VERSION` | env `PANEL_VERSION` | **`8.0-PRO`** — `os.getenv('PANEL_VERSION', '8.0-PRO')` (hvm.py:133), footer mein render hota hai |
| `get_setting('favicon', …)` | `favicon` | `/static/img/favicon.ico` |
| `get_setting('header_icon', …)` | `header_icon` | `/static/img/logo.png` |
| `get_setting('footer_text', …)` | `footer_text` | `Powered by HVM Panel` |
| `get_setting('video_background_enabled','1')` | toggle | `1` |
| `get_setting('video_background_url','')` | mp4 url | `https://motionbgs.com/media/6069/minecraft-aquarium.1920x1080.mp4` (fallback inside the `src`) |
| `now().year` | footer year | — |

Footer line (base.html:1871): `{{ footer_text }} &copy; {{ now().year }} | Version {{ PANEL_VERSION }}`

Static assets present: `static/img/logo.png`, `static/img/favicon.png`, `static/img/default_avatar.png`,
`static/js/live-stats.js`.

---

## 7. Do / Don't checklist for any new feature

- [ ] Page `{% extends "base.html" %}` + `{% block title %}` + `{% block content %}` (+ `{% block extra_css %}` only if unavoidable).
- [ ] Only existing component classes; no new color literals — use `var(--…)`.
- [ ] Touch targets ≥ 36px (`.btn` / `.form-control` / `.modal-close` already do this).
- [ ] Works at 420px / 768px breakpoints; grids collapse via `.grid-*`.
- [ ] Dark theme looks right by default; light theme + `auto` + `theme_custom` overrides tested.
- [ ] Icons = Font Awesome 6 free solid/regular only.
- [ ] Charts = Chart.js 4.4.0 with accent tokens, no default Chart.js palette.
- [ ] No new CDN/font/library without asking.

---

## 8. Known gaps in the source panel (verified, not assumptions)

Ye classes templates mein **use** hoti hain lekin `base.html` ke `<style>` block mein
**defined nahi hain** — inpe koi styling apply nahi hoti. Naye project mein inhe
bina style ke copy mat karo; jo chahiye wo existing class se replace karo.

| Class | Kahan use hoti hai | Status |
|---|---|---|
| `.text-muted` | `templates/errors/404.html` | **undefined** — `.text-muted-fg` use karo |
| `.card-body` | `templates/errors/404.html` | **undefined** — padding `.card` khud deta hai |
| `.alert-dismissible` | `templates/base.html` (flash block) | **undefined** — harmless (no rule) |
| `.btn-close` | flash + toast markup | **undefined** as a rule; inline styles handle it |

Jinja gotcha: dict ke andar `items` / `keys` / `values` / `get` naam ki key mat rakho —
`section.items` template mein dict ki built-in method resolve karta hai, key nahi.
(`new-app` mein isliye nav key ka naam `links` hai.)

---

## 9. Reuse in the new project (`new-app/`)

`new-app/` isi theme par chalta hai. Theme wahan hand-written **nahi** hai:

```bash
cd new-app
python3 tools/sync_theme.py           # templates/base.html <style> -> static/theme/starcloud-theme.css
python3 tools/sync_theme.py --check   # exit 1 agar drift ho (CI ke liye)
```

Panel ka CSS badlo → `sync_theme.py` chalao → naya project automatically same theme par aa jayega.
Shell markup `new-app/templates/base.html` mein hai (sidebar 240px / header 60px / content / footer,
wahi fonts + CDN, wahi pre-paint auto-theme script).

