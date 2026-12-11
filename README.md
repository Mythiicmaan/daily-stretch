# Daily Stretch

A self-hosted, phone-first follow-along app for a research-backed daily routine:

- **Full-body flexibility** that covers every major muscle group, split into three ~5-minute sections
- **Deep-squat practice** that builds toward a comfortable heels-down resting squat
- **Beginner calisthenics** three days a week, with easier/harder progression ladders

It runs on a home PC (FastAPI on `127.0.0.1:8767`) and is reached from a phone over Tailscale HTTPS.

> General fitness information, not medical advice. Stop if you feel sharp pain.

**Status:** in development. The full README (screenshots, design notes, "What I learned") comes at the publish step.

- Research and sources: [docs/GUIDE.md](docs/GUIDE.md)
- Exercise and routine content: [content/](content/)
- Image sources and licenses: [CREDITS.md](CREDITS.md)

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
.\.venv\Scripts\python scripts\make_sample_data.py      # fake user "Alex" in .\data\sample
.\.venv\Scripts\python scripts\run_dev.py               # serves the sample data
```

Then open <http://localhost:8767>.

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
```
