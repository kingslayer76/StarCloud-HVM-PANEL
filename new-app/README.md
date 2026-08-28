# StarCloud — VPS cloud hosting platform

Poora website: public marketing site + user panel + admin area.
**Theme StarCloud-HVM-PANEL se byte-identical hai** — see "Theme" below.

## Run

```bash
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python app.py          # http://0.0.0.0:5055
```

Pehli baar chalane par `data/panel.db` ban jaata hai aur demo data seed ho jaata hai.

| Login | Password | Role |
|---|---|---|
| `admin` | `admin123` | Admin |
| `demo` | `demo1234` | User |

## Theme — 100% same as the GitHub repo

Theme re-implement **nahi** kiya gaya. Panel ke `templates/base.html` ka `<style>` block
byte-for-byte extract hota hai:

```bash
python3 tools/sync_theme.py           # re-extract
python3 tools/sync_theme.py --check   # exit 1 agar drift ho (CI)
```

Verified: `panel <style> block` aur served CSS dono **48224 bytes, sha256 `4f54a32a6a13d9e9`**.
Rules aur do/don't checklist: [`../docs/THEME_SPEC.md`](../docs/THEME_SPEC.md).

Jo cheezein theme ke hisaab se chalti hain:
- `data-theme="dark|light"`, header ke moon icon se cycle (localStorage mein save)
- Per-user `theme_custom` overrides — accent colours, gradient, radius, font scale (Profile → Theme).
  Yeh wahi `<style id="user-theme-overrides">` mechanism hai jo source panel use karta hai.
- `settings` table site_name / footer / default theme / video background drive karti hai
  (Admin → Settings) — same `get_setting()` keys as the panel.

## Layout

| Area | Routes |
|---|---|
| **Public** | `/` `/features` `/pricing` `/network` `/status` `/docs` `/terms` `/health` |
| **Auth** | `/register` `/login` `/2fa` `/logout` `/forgot-password` `/reset-password/<token>` |
| **User** | `/dashboard` `/vps` `/vps/create` `/vps/<id>` (overview · snapshots · network · console · settings) `/ports` `/snapshots` `/billing` `/notifications` `/profile` (account · security · theme · api) |
| **Admin** | `/admin/` `/admin/users` `/admin/vps` `/admin/vps/expiring` `/admin/nodes` `/admin/settings` `/admin/system-info` `/admin/logs` `/admin/backups` `/admin/maintenance` |
| **API** | `/api/dashboard/stats` `/api/vps/<id>/metrics` `/api/notifications/unread` `/admin/api/stats` |

70 routes total.

## Features implemented

**Compute & lifecycle** — plan + OS image se deploy (~30s provisioning, live progress),
start/stop/restart, reinstall (naya root password), rename, private notes, root password rotate,
expiry badges (panel wale hi thresholds: expired / 3d / 7d / healthy).

**Data protection** — manual + scheduled snapshots, one-click restore, delete, size from used disk;
admin database backups (SQLite online backup API) with download/delete.

**Networking** — routed public IP + IP config screen, TCP/UDP port forwarding with auto-allocated
host port and labels, simulated browser console.

**Accounts & security** — register/login, TOTP 2FA (30s window, ±1 step), tokenised password reset
(1 hour, single use), per-user API key rotation, activity/audit log.

**Billing** — 4 plans, 1/3/6/12 month terms with discounts, invoices per VPS, totals.

**Operator tooling** — multi-node fleet with capacity bars, TCP health check with latency,
user CRUD + suspend + password reset, VPS suspend/unsuspend/renew/delete, expiring-VPS screen,
settings, system info from `/proc`, log filter + clear, maintenance mode gate.

**Notifications** — in-panel centre, unread badge, mark-read / mark-all / delete / clear.

## Architecture

```
app.py            app factory, context processor, template filters, error handlers,
                  maintenance gate, infra ticker, demo seeder
helpers.py        current_user, login_required, admin_required, user_owns_vps, theme_custom_of
db.py             SQLite schema + queries, settings, OS images, plans
infra.py          simulated hypervisor (lifecycle, metrics, IPs, ports), TOTP, /proc system info
views_public.py   marketing + auth
views_app.py      user area
views_admin.py    admin area
tools/sync_theme.py   extracts the panel's CSS
templates/        public_base.html (marketing shell) · base.html (app shell) · public/ · app/ · admin/ · errors/
static/theme/     starcloud-theme.css (generated) · starcloud-theme.js · app.css (structure only)
```

## Simulated vs real

Is environment mein koi LXC host / agent / SSH transport nahi hai, isliye container lifecycle aur
metrics `infra.py` generate karta hai — state machine, fields aur quotas wahi hain jo panel expose
karta hai. Baaki sab (auth, 2FA, quotas, snapshots, port forwards, billing, settings, audit log,
backups, maintenance mode) SQLite ke against **poora functional** hai.
