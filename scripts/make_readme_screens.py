"""Draw the README's app screens as SVG, from the FAKE sample data ("Alex").

    python scripts/make_readme_screens.py

The repo's privacy guardrails block image files, so these are SVG: plain text that the
private-data check can read word by word. Every name and number comes from the sample data
and the real content files, and the exercise picture is the app's own CC0 drawing.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
import textwrap
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from stretch import progress, progression  # noqa: E402
from stretch.config import Paths, load_config  # noqa: E402
from stretch.content import load_content  # noqa: E402
from stretch.db import make_engine, make_sessionmaker  # noqa: E402
from stretch.models import Profile, SessionLog  # noqa: E402
from stretch.prefs import load_prefs  # noqa: E402
from stretch.streaks import get_streak, month_grid  # noqa: E402
from stretch.web import next_section_id, step_view, week_strip  # noqa: E402

TODAY = date(2027, 1, 29)  # a fixed Friday (a strength day), so the screens are reproducible
OUT = ROOT / "docs" / "screens"
W = 375
PAD = 16
# The app's light theme (static/css/app.css)
BG, TILE, TILE2, LINE = "#f7f8f2", "#ffffff", "#eef0e6", "#e1e4d6"
TEXT, MUTED = "#141414", "#5c6157"
LIME, LINK, AMBER, AMBER_INK = "#8bd100", "#3e6b00", "#ffb020", "#2b1d00"
FONT = "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"


def wrap(s: str, size: float, width: float) -> list[str]:
    return textwrap.wrap(s, max(8, int(width / (0.5 * size))))


class Screen:
    def __init__(self, label: str):
        self.title = label
        self.parts: list[str] = []

    def rect(self, x, y, w, h, *, r=0, fill=TILE, stroke=None, sw=1, dash=None, opacity=None):
        extra = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        extra += f' stroke-dasharray="{dash}"' if dash else ""
        extra += f' opacity="{opacity}"' if opacity is not None else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
            f'fill="{fill}"{extra}/>'
        )

    def circle(self, cx, cy, r, *, fill=TILE, stroke=None, sw=1, dash=None):
        extra = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        extra += f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}"{extra}/>')

    def text(self, x, y, s, size=15, *, weight=400, fill=TEXT, anchor="start", opacity=None):
        op = f' opacity="{opacity}"' if opacity is not None else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{op}>{escape(str(s))}</text>'
        )

    def para(self, x, y, s, size=15, width=W - 2 * PAD, *, lead=1.4, **kw) -> float:
        """Wrapped text; returns the y below it."""
        for line in wrap(s, size, width):
            self.text(x, y + size, line, size, **kw)
            y += size * lead
        return y

    def label(self, x, y, s, fill=MUTED):
        self.text(x, y, s.upper(), 11, weight=800, fill=fill)

    def picture(self, path: Path, x, y, w, h):
        svg = path.read_text(encoding="utf-8")
        view = re.search(r'viewBox="([^"]+)"', svg).group(1)
        body = svg[svg.index(">", svg.index("<svg")) + 1 : svg.rindex("</svg>")]
        self.parts.append(
            f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="{view}">{body}</svg>'
        )

    def render(self, height: float) -> str:
        h = round(height)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" '
            f'height="{h}" font-family="{FONT}" role="img" aria-label="{escape(self.title)}">\n'
            f"<title>{escape(self.title)}</title>\n"
            f'<rect width="{W}" height="{h}" fill="{BG}"/>\n' + "\n".join(self.parts) + "\n</svg>\n"
        )


DOT = {"full": (LIME, None), "partial": (AMBER, None), "rest": (TILE, LINK), "none": (TILE2, None)}


def home(data) -> str:
    s = Screen("Home screen: next section, streak, this week, and today's sections")
    day, streak = data["day"], data["streak"]
    s.label(PAD, 34, f"{day.strftime('%A %b')} {day.day}")
    s.text(PAD, 70, "Hi, Alex", 32, weight=900)
    s.circle(W - PAD - 22, 54, 22, fill=TEXT)
    s.text(W - PAD - 22, 61, "A", 18, weight=900, fill=BG, anchor="middle")

    y = 94
    nxt = data["next"]
    s.rect(PAD, y, W - 2 * PAD, 86, r=22, fill=LIME)
    s.label(PAD + 18, y + 26, "Resume" if data["next_state"] == "in_progress" else "Start", TEXT)
    s.text(PAD + 18, y + 62, f"{nxt.id} · {nxt.name}", 23, weight=900)
    s.text(W - PAD - 20, y + 60, "→", 26, weight=900, anchor="end")

    y += 98
    tw = (W - 2 * PAD - 10) / 2
    s.rect(PAD, y, tw, 124, r=22, stroke=LINE)
    s.label(PAD + 16, y + 26, "Streak")
    s.text(PAD + 16, y + 80, streak.current, 50, weight=900, fill=LINK)
    s.text(PAD + 16, y + 100, f"best {streak.best}", 13, weight=600, fill=MUTED)
    rest = "Rest day free this week" if streak.rest_left else "Rest day used this week"
    s.text(PAD + 16, y + 116, rest, 11, weight=600, fill=MUTED)

    x0 = PAD + tw + 10
    s.rect(x0, y, tw, 124, r=22, stroke=LINE)
    s.label(x0 + 16, y + 26, "This week")
    step = (tw - 32) / 7
    for i, d in enumerate(data["week"]):
        cx, cy = x0 + 16 + step * (i + 0.5), y + 74
        if d["state"] == "future":
            s.circle(cx, cy, step / 2 - 1.5, fill="none", stroke=LINE, dash="2 2")
        else:
            fill, ring = DOT[d["state"]]
            s.circle(cx, cy, step / 2 - 1.5, fill=fill, stroke=ring, sw=2)
        if d["today"]:
            s.circle(cx, cy, step / 2 + 1, fill="none", stroke=TEXT, sw=2)
        ink = AMBER_INK if d["state"] == "partial" else TEXT if d["state"] != "none" else MUTED
        s.text(cx, cy + 3.5, d["label"], 9, weight=800, fill=ink, anchor="middle")
    s.text(x0 + 16, y + 110, "Calendar →", 13, weight=600, fill=MUTED)

    y += 136
    for i, c in enumerate(data["cards"]):
        col, row = i % 2, i // 2
        x, cy = PAD + col * (tw + 10), y + row * 120
        st, sec = c["status"], c["section"]
        s.rect(x, cy, tw, 108, r=22, stroke=LINE)
        s.rect(x + 14, cy + 14, 34, 24, r=8, fill=LIME if st.state == "done" else TILE2)
        s.text(x + 31, cy + 31, sec.id, 13, weight=900, anchor="middle")
        if st.state == "done":
            s.circle(x + tw - 28, cy + 26, 12, fill=LIME)
            s.text(x + tw - 28, cy + 31, "✓", 14, weight=900, anchor="middle")
        elif st.state == "in_progress":
            s.rect(x + tw - 56, cy + 14, 42, 24, r=12, fill=AMBER)
            label = f"{st.done_steps}/{st.total_steps}"
            s.text(x + tw - 35, cy + 31, label, 12, weight=800, fill=AMBER_INK, anchor="middle")
        ly = cy + 46
        for line in wrap(sec.name, 18, tw - 28)[:2]:  # bold runs wider
            s.text(x + 14, ly + 12, line, 16, weight=800)
            ly += 19
        again = " · again?" if st.state == "done" else ""
        s.text(x + 14, cy + 97, f"~{c['minutes']} min{again}", 12, weight=600, fill=MUTED)
        if st.state == "in_progress":
            s.rect(x + 14, cy + 78, tw - 28, 5, r=2.5, fill=TILE2)
            frac = st.done_steps / st.total_steps
            s.rect(x + 14, cy + 78, (tw - 28) * frac, 5, r=2.5, fill=LIME)
    rows = (len(data["cards"]) + 1) // 2
    y += rows * 120 + 4
    y = s.para(
        PAD,
        y,
        "Your streak counts a day when A1, A2 and A3 are all done, in one go or spread through "
        "the day. The first day you miss each week is a rest day.",
        13,
        fill=MUTED,
    )
    return s.render(y + PAD)


def player(view, section) -> str:
    ex = view["ex"]
    s = Screen(f"Exercise screen: {ex.name}, with its picture, steps and common mistakes")
    s.text(PAD + 4, 34, "✕", 20, weight=800, fill=MUTED)
    s.text(W / 2, 28, f"{section.id} · {section.name}", 13, weight=800, fill=MUTED, anchor="middle")
    bar = W - 2 * 56
    s.rect(56, 38, bar, 6, r=3, fill=TILE2)
    s.rect(56, 38, bar * view["index"] / view["total"], 6, r=3, fill=LIME)
    count = f"{view['index'] + 1}/{view['total']}"
    s.text(W - PAD, 34, count, 14, weight=800, fill=MUTED, anchor="end")

    pw = W - 2 * PAD
    ph = pw * 240 / 320
    s.picture(ROOT / "static" / ex.image[0], PAD, 58, pw, ph)
    y = 58 + ph + 14
    if view["tags"]:
        x = PAD
        for t in view["tags"]:
            tw = 0.56 * 12 * len(t) + 18
            s.rect(x, y, tw, 24, r=12, fill=TILE2)
            s.text(x + tw / 2, y + 16, t, 12, weight=800, fill=MUTED, anchor="middle")
            x += tw + 6
        y += 34
    for line in wrap(ex.name, 29, W - 2 * PAD):  # bold runs wider
        s.text(PAD, y + 26, line, 26, weight=900)
        y += 32
    s.text(PAD, y + 18, view["dose"], 15, weight=600, fill=MUTED)
    y += 32
    if ex.hold_seconds:
        s.rect(PAD, y, 236, 40, r=20, fill=TILE, stroke=LINE)
        s.text(PAD + 18, y + 25, f"Start {ex.hold_seconds} s timer", 14, weight=800)
        s.text(PAD + 152, y + 25, "(optional)", 12, fill=MUTED)
        y += 52
    for i, step in enumerate(view["steps"], 1):
        s.text(PAD + 4, y + 15, f"{i}.", 15, weight=800)
        y = s.para(PAD + 24, y, step, 15, W - 2 * PAD - 24) + 4
    feel = "Feel it: " + " ".join(view["cues"])
    y = s.para(PAD, y + 4, feel, 15) + 8
    lines = [wrap(m, 15, W - 2 * PAD - 48) for m in view["mistakes"]]
    box = 44 + sum(len(m) * 21 + 4 for m in lines)
    s.rect(PAD, y, W - 2 * PAD, box, r=14, fill=TILE2, stroke=LINE)
    s.text(PAD + 14, y + 26, "Common mistakes", 16, weight=800)
    my = y + 40
    for m in lines:
        s.circle(PAD + 26, my + 10, 2.5, fill=TEXT)
        for line in m:
            s.text(PAD + 36, my + 15, line, 15)
            my += 21
        my += 4
    y += box + 18
    bw = (W - 2 * PAD - 16) / 3
    for i, b in enumerate(["‹ Back", "Easier" if view["easier"] else "Harder", "Skip"]):
        x = PAD + i * (bw + 8)
        s.rect(x, y, bw, 44, r=22, fill=TILE, stroke=LINE)
        s.text(x + bw / 2, y + 28, b, 15, weight=800, anchor="middle")
    y += 54
    s.rect(PAD, y, W - 2 * PAD, 58, r=29, fill=LIME)
    s.text(W / 2, y + 36, f"{view['next_label']} ›", 20, weight=900, anchor="middle")
    return s.render(y + 58 + PAD)


CELL = {
    "full": (LIME, LIME, 1),
    "partial": (AMBER, AMBER, 1),
    "rest": (TILE, LINK, 2),
    "none": (TILE, LINE, 1),
}


def calendar(data) -> str:
    s = Screen("Calendar: full days, rest days, partial days and strength days for the month")
    streak, grid, day = data["streak"], data["grid"], data["day"]
    s.label(PAD, 34, f"Streak {streak.current} · best {streak.best}")
    s.text(PAD, 70, "Calendar", 32, weight=900)
    y = 92
    s.rect(PAD, y, 40, 36, r=12, stroke=LINE)
    s.text(PAD + 20, y + 24, "‹", 18, weight=900, anchor="middle")
    s.text(W / 2, y + 25, day.strftime("%B %Y"), 18, weight=900, anchor="middle")
    s.rect(W - PAD - 40, y, 40, 36, r=12, stroke=LINE, opacity=0.4)
    s.text(W - PAD - 20, y + 24, "›", 18, weight=900, anchor="middle", opacity=0.4)
    y += 56
    gap = 4
    cw = (W - 2 * PAD - 6 * gap) / 7
    for i, d in enumerate("MTWTFSS"):
        s.text(PAD + i * (cw + gap) + cw / 2, y, d, 12, weight=800, fill=MUTED, anchor="middle")
    y += 10
    for week in grid:
        for i, c in enumerate(week):
            x = PAD + i * (cw + gap)
            op = None if c.in_month else 0.35
            if c.status == "future":
                s.rect(x, y, cw, 50, r=14, fill="none", stroke=LINE, dash="3 3", opacity=op)
                ink = MUTED
            else:
                fill, edge, sw = CELL[c.status]
                s.rect(x, y, cw, 50, r=14, fill=fill, stroke=edge, sw=sw, opacity=op)
                ink = AMBER_INK if c.status == "partial" else TEXT
            if c.is_today:
                s.rect(x - 3, y - 3, cw + 6, 56, r=16, fill="none", stroke=TEXT, sw=2)
            num = c.day.day
            s.text(x + cw / 2, y + 31, num, 15, weight=850, fill=ink, anchor="middle", opacity=op)
            if c.strength_day:
                mark = "S✓" if c.strength_done else "S"
                s.text(x + cw - 5, y + 12, mark, 9, weight=900, fill=ink, anchor="end", opacity=op)
        y += 50 + gap
    y += 16
    for sw_fill, sw_edge, text in [
        (LIME, None, f"Full day (all of A): {data['full']}"),
        (TILE, LINK, f"Rest day (streak kept): {data['rest']}"),
        (AMBER, None, f"Partial day: {data['partial']}"),
    ]:
        s.rect(PAD, y, 14, 14, r=4, fill=sw_fill, stroke=sw_edge, sw=2)
        s.text(PAD + 22, y + 12, text, 14, fill=MUTED)
        y += 24
    s.text(PAD, y + 12, "S strength day · S✓ strength done", 14, fill=MUTED)
    return s.render(y + 24 + PAD)


def gather(data_dir: Path) -> dict:
    content = load_content()
    cfg = load_config(Paths(data_dir))
    engine = make_engine(cfg.paths.db)
    try:
        with make_sessionmaker(engine)() as db:
            pid = db.scalar(select(Profile.id).where(Profile.name == "Alex"))
            prefs = load_prefs(db, content, pid)
            levels = progression.current_levels(db, content, pid)
            statuses = progress.status_for_day(db, content, pid, TODAY)
            cards = [
                {
                    "section": sec,
                    "status": statuses[sec.id],
                    "minutes": progress.section_minutes(content, sec, levels),
                }
                for sec in progress.sections_for_day(content, prefs, TODAY)
            ]
            streak = get_streak(db, content, pid, TODAY)
            nid = next_section_id(content, prefs, statuses, TODAY)
            log = db.scalar(
                select(SessionLog).where(
                    SessionLog.profile_id == pid,
                    SessionLog.day == TODAY,
                    SessionLog.completed_at.is_(None),
                )
            )
            grid = month_grid(db, content, prefs, pid, TODAY.year, TODAY.month, TODAY)
            days_in = [c for w in grid for c in w if c.in_month and c.status != "future"]
            return {
                "day": TODAY,
                "streak": streak,
                "week": week_strip(db, content, pid, TODAY, streak.rest_days),
                "cards": cards,
                "next": content.sections[nid],
                "next_state": statuses[nid].state,
                "view": step_view(content, log, prefs.units),
                "section": content.sections[log.section_id],
                "grid": grid,
                **{k: sum(c.status == k for c in days_in) for k in ("full", "rest", "partial")},
            }
    finally:
        engine.dispose()


def build() -> list[Path]:
    spec = importlib.util.spec_from_file_location("msd", ROOT / "scripts" / "make_sample_data.py")
    msd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(msd)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        msd.build(Path(tmp), TODAY)
        data = gather(Path(tmp))
    OUT.mkdir(parents=True, exist_ok=True)
    screens = {
        "home": home(data),
        "exercise": player(data["view"], data["section"]),
        "calendar": calendar(data),
    }
    written = []
    for name, svg in screens.items():
        path = OUT / f"{name}.svg"
        path.write_bytes(svg.encode("utf-8"))
        written.append(path)
        print(f"wrote docs/screens/{name}.svg")
    return written


if __name__ == "__main__":
    build()
