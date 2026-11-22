# CLAUDE.md: daily-stretch

A self-hosted, phone-first follow-along app for a research-backed daily routine: full-body stretching that covers every muscle group, a deep-squat practice, and a beginner calisthenics program. It runs 24/7 on a Windows 10 desktop and is reached from an iPhone over Tailscale, with Web Push reminders.

## Read first
- The full spec lives **outside this repo** at `%STRETCH_DATA_DIR%\PLAN.md` (default `C:\StretchData\PLAN.md`). Read it before starting work.
- **That file and everything in `C:\StretchData\` is private.** Never copy the owner's name, personal baseline (activity levels, abilities), schedule, email, network names, or keys into this repo, including code, comments, tests, fixtures, docs, commit messages, and screenshots. The program in this repo is written for a generic desk-sitting adult.
- Tests and screenshots use only a fake user ("Alex").
- Sister projects live at `C:\Projects\household-budget` and `C:\Projects\home-network-watcher`. Reuse their patterns (install scripts, auth, backups, privacy hook, README style) by **copying and adapting**. Never modify them.

## Stack
Python 3.12 · FastAPI + Uvicorn (bound to `127.0.0.1:8767` only) · Jinja2 + HTMX · SQLite via SQLAlchemy 2.x + Alembic · PyYAML · pywebpush · web app manifest + service worker · pytest · Ruff · GitHub Actions

## Rules
- **Research before code.** Content claims in `docs/GUIDE.md` must be cited to reputable sources (professional bodies, peer-reviewed reviews, clinical references) or clearly labeled as general recommendations. Include a "not medical advice; stop on sharp pain" disclaimer.
- Exercise and routine content lives in `content/*.yaml`, not in code or the database.
- **Pictures must correctly show the movement.** Use only public-domain, CC0, or CC-BY images (verify each license), or SVG illustrations you draw. Visually check every image against its exercise. Record every source and license in `CREDITS.md`. Never pull images from arbitrary websites.
- Phone-first: one exercise per screen, a big Next button, an optional (never required) hold timer, and the screen kept awake during sessions.
- All paths come from `STRETCH_DATA_DIR`. Secrets (VAPID keys, SMTP app password) live in `config.toml`, never in source.
- Keep `pytest` and `ruff` green. Test the streak, sections, resume, and progression logic before building the UI.
- Don't break the sister apps: ports 8765/8766 and Tailscale HTTPS ports 443/8443 are taken. This app uses 8767 and Tailscale HTTPS port 10000.
- Scripts touch only this app: stop processes matching `-m stretch` only; never `tailscale serve reset`; append to (never replace) the batch-logon right; grant and remove only this app's account in folder permissions (the Python folder is shared); never change power settings; check that the sister apps' `/health` endpoints still answer after install. See the coexistence section of the private plan.

## Privacy guardrails (don't weaken these)
- `.gitignore` blocks databases, `config.toml`, logs, `.env`, and keys.
- Pre-commit runs `gitleaks` and a privacy check that reads all three deny lists from outside the repo (stretch, netwatch, budget) and blocks private, Tailscale, and public IPs, `*.ts.net` names, spreadsheets, and binaries. The only allowed binaries are the licensed exercise images under `static/exercises/`, via an explicit allow-list.
- The repo stays **private** until the owner reviews it and makes it public.

## Working style
- Follow the phases in the private plan in order. Use a task list and commit after each meaningful step.
- When a step needs the owner (admin/UAC prompts, adding the app to the Home Screen and allowing notifications, the Gmail app password, the service account password, reviewing the repo), **stop and say exactly what's needed.** Don't work around it.
- Finish each session with: what was built, anything uncertain (especially doubtful images), and the repo URL.
