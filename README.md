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
