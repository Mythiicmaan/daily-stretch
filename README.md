# Daily Stretch

A self-hosted, phone-first follow-along app for a research-backed daily routine:

- **Full-body flexibility** that covers every major muscle group, split into three ~6-minute
  sections you can do in one go or spread through the day
- **Deep-squat practice** that builds toward a comfortable heels-down resting squat
- **Beginner calisthenics** three days a week, with easier/harder progression ladders

It runs on a home PC (FastAPI on `127.0.0.1:8767`) and is reached from a phone over Tailscale
HTTPS, with phone notifications as reminders.

> General fitness information, not medical advice. Stop if you feel sharp pain.

<p>
  <img src="docs/screens/home.svg" width="250" alt="Home screen: next section, streak, this week, and today's sections">
  <img src="docs/screens/exercise.svg" width="250" alt="Exercise screen with its picture, steps and common mistakes">
  <img src="docs/screens/calendar.svg" width="250" alt="Calendar with full, rest, partial and strength days">
</p>

*Screens drawn from the fake sample user "Alex" by
[`scripts/make_readme_screens.py`](scripts/make_readme_screens.py).*

## What it does

- **Sections, not one long session.** A typical day takes about 23 minutes (about 34 on
  strength days), split into A1 Lower body, A2 Hips & back, A3 Upper body & neck,
  B Deep-squat practice, and C Strength on strength days, plus an optional desk snack.
- **One exercise per screen.** A picture of the movement, short steps, what you should feel,
  common mistakes, and a big Next button. Hold timers are optional, never required, and the
  screen stays awake during a session.
- **Resume anywhere.** Leave halfway through a section and pick it up later from the same step.
- **Streak and calendar.** A day counts when A1–A3 are all done. The first day missed in each
  Monday-to-Sunday week is a rest day that keeps the streak going without counting it.
- **Progression.** Strength and squat exercises sit on ladders. Rate a set "too easy" twice in
  a row and the app suggests the next rung; "too hard" suggests a step down.
- **Several people, private streaks.** Each person has a profile with a PIN. The only thing
  shared is a small "you both finished today" celebration.
- **Reminders** as phone notifications, with email as a fallback.

## Research approach and sources

The program was researched before any code was written. [docs/GUIDE.md](docs/GUIDE.md)
explains how long to hold a stretch and how often, static vs. dynamic stretching, what
desk sitting tightens, beginner strength progressions, and how to build toward a deep squat.

- Every claim cites one of **48 sources** (professional bodies such as ACSM, systematic
  reviews and meta-analyses, and clinical references), or is clearly labeled as a general
  recommendation.
- Each exercise lists the sources behind it, and the exercise screen shows them. A test checks
  that every citation key exists in the guide.
- The program is written for a generic desk-sitting adult, not for any one person.

## Content model

Exercises and routines are data, not code:

| File | Holds |
|---|---|
| [`content/exercises.yaml`](content/exercises.yaml) | 69 exercises: muscle groups, equipment, dose, hold time, sides, 3–6 steps, what to feel, 1–3 common mistakes, easier/harder links, picture frames, sources |
| [`content/routines.yaml`](content/routines.yaml) | Sections, their order and schedule (daily, strength days, any time), and progression ladders |
| [`content/sources.yaml`](content/sources.yaml) | Citation keys that point to the guide's reference list |

- The content is validated when the app starts and in the tests: A1–A3 together stretch every
  muscle group, and every easier/harder link, picture and citation exists.
- Section times are computed from the doses (hold times, sides, sets, and time to switch
  position), so the time estimates stay honest when the content changes.
- **Pictures** are 134 original SVG frames (CC0), drawn from pose definitions by
  [`scripts/draw_exercises.py`](scripts/draw_exercises.py) and a small figure engine. Each frame
  was rendered and checked by eye against its exercise's steps. See [CREDITS.md](CREDITS.md).

## Push-notification design

- iOS delivers Web Push only to a site **added to the Home Screen** and served over **HTTPS**.
  `tailscale serve` provides HTTPS with a real certificate on the private tailnet, so no port is
  opened to the internet.
- The server signs pushes with **VAPID** keys kept in `config.toml`. Payloads are encrypted end
  to end, so Apple's or Google's push service only relays them. Subscriptions the push service
  reports as gone are deleted.
- A loop checks each person's reminder times every minute:
  - A reminder fires at its time, or up to 2 hours late if the app was down, never later.
  - Each person, day, time and method is sent at most once, enforced by a unique database row.
  - It's skipped when the sections it mentions are already done today or not scheduled.
- **Email** over SMTP, with an app-specific password, is the fallback.
- Failures are never silent. Every outcome is logged, and a failure shows as a banner on Home
  until the next reminder or a "Send a test now" goes through.

## Security design

- **Not on the internet.** The server binds to loopback only. Phones reach it through
  `tailscale serve` on the private tailnet.
- **Profiles and PINs.** PINs are stored only as salted scrypt hashes. Wrong PINs are
  rate-limited: after 5 misses the profile locks for 5 minutes, doubling up to an hour. A device
  remembers a profile in a signed cookie, so after the first PIN, tapping your name is enough.
- **Request safety.** Cookies are `HttpOnly` and `SameSite=Lax`. POSTs from another origin are
  refused. Every response carries a strict Content-Security-Policy and other security headers.
- **Secrets stay out of the repo.** Keys, the session secret and the SMTP password live only in
  `config.toml` in the data folder (`STRETCH_DATA_DIR`), never in source.
- **Least privilege.** The app runs as a standard local account through a scheduled task. The
  install scripts change only this app's own permissions, and they check that other apps on the
  same PC still answer afterwards.
- **Repo guardrails.** Pre-commit runs gitleaks and a private-data check
  ([`scripts/check_private_data.py`](scripts/check_private_data.py)). The check reads deny
  lists kept *outside* the repo and blocks private, Tailscale and public IP addresses, tailnet
  host names, and binary files. The only binaries allowed are images listed by hash. That's why
  the README screens are SVG. CI runs the tests, lint, the pattern checks and gitleaks over the
  full history on every push.

## Running it 24/7

[`scripts/install.ps1`](scripts/install.ps1) (run once as admin) sets up:

- the service account
- a scheduled task that starts the app at boot, before anyone signs in
- `tailscale serve` on its own HTTPS port
- nightly backups that keep 30 daily and 12 monthly copies

`restore.ps1`, `check_service.ps1`, `restart.ps1` and `uninstall.ps1` cover the rest.

## Updates go live on commit

The scheduled task runs `python -m stretch`, which is a small watcher
([stretch/watch.py](stretch/watch.py)). It runs the server as a child process and checks
every few seconds which commit the code folder is on. When `main` moves to a new commit, it
lets the server finish its current requests and starts it again on the new code, so a change
shows up on the phone a few seconds after it is committed, with no admin window. Uncommitted
edits and other branches never trigger a restart.

- `/health` reports the running `commit`, so you can check that a commit is live.
- If the server stops by itself, the watcher starts it again (waiting up to a minute between
  quick failures) and writes the last lines it printed to `logs\watch.log`.
- The watcher's own code only changes at a full restart: run `scripts\restart.ps1` from an
  admin window, or reboot.
- `python -m stretch serve` runs the server alone, without the watcher.

## Develop

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\pre-commit install
.\.venv\Scripts\python scripts\make_sample_data.py      # fake users "Alex" and "Sam" in .\data\sample
.\.venv\Scripts\python scripts\run_dev.py               # serves the sample data
```

Then open <http://localhost:8768> and sign in as Alex (PIN `1234`).

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
.\.venv\Scripts\python scripts\draw_exercises.py --sheet    # redraw pictures + PNG contact sheets to check
.\.venv\Scripts\python scripts\make_readme_screens.py       # redraw the README screens
```

## What I learned

- **iOS Web Push works, with conditions.** It only works from a Home Screen web app over
  HTTPS. Tailscale's HTTPS made that possible without exposing anything publicly.
- **Derive, don't store.** The streak is computed from session logs, not saved as a number. So
  when a weekly rest day was added later, it applied to past history at once and corrected
  real streaks.
- **Drawing exercises as code beats hunting for images.** Open-licensed exercise photos rarely
  match a specific movement. A small pose engine with joint angles, highlights and arrows gave
  consistent, checkable pictures. Rendering contact sheets made checking every frame by eye
  practical.
- **Windows service setup has sharp edges.** `secedit` exports "Log on as a batch job" holders
  as names *or* SIDs, so comparisons have to resolve both. Scripts that share a machine with
  other apps must append to settings, never replace them.
- **A restart-on-commit watcher shortens the feedback loop a lot.** Describe a change, commit
  it, reopen the app on the phone, and it's live within seconds.
- **Privacy guardrails are cheap if they start on day one.** Deny lists outside the repo, a
  pre-commit check, and SVG-only screenshots meant the final audit of the full history found
  nothing to clean up.

## License

Code: [MIT](LICENSE). Exercise pictures: original illustrations, CC0 (see [CREDITS.md](CREDITS.md)).
