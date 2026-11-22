"""Pages and actions."""

from __future__ import annotations

import calendar as _cal
import re
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path

import markdown
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import __version__, progress, progression
from .auth import hash_pin, valid_new_pin, verify_pin
from .config import ROOT, STATIC_DIR
from .content import WEEKDAYS, Content, render_lengths
from .icons import icon_png
from .plan import Step
from .prefs import (
    NOTIFY_METHODS,
    UNITS,
    load_prefs,
    set_pref,
    validate_reminders,
    validate_strength_days,
)
from .streaks import get_streak, month_grid

router = APIRouter()
DAY_NAMES = {
    "mon": "Mon",
    "tue": "Tue",
    "wed": "Wed",
    "thu": "Thu",
    "fri": "Fri",
    "sat": "Sat",
    "sun": "Sun",
}
RATING_LABELS = {"too_easy": "Too easy", "good": "Good", "too_hard": "Too hard"}


# ---------------------------------------------------------------- dependencies


def get_db(request: Request):
    s = request.app.state.sessionmaker()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def ctx(request: Request) -> dict:
    st = request.app.state
    return {"request": request, "content": st.content, "clock": st.clock, "version": __version__}


def render(request: Request, template: str, status_code: int = 200, **kw) -> HTMLResponse:
    data = ctx(request) | kw
    return request.app.state.templates.TemplateResponse(
        request, template, data, status_code=status_code
    )


def wants_partial(request: Request) -> bool:
    return bool(request.headers.get("hx-request"))


# ---------------------------------------------------------------- view helpers


def step_view(content: Content, log, units: str) -> dict | None:
    steps = [Step.from_dict(s) for s in log.steps]
    if not 0 <= log.position < len(steps):
        return None
    step = steps[log.position]
    ex = content.exercises[step.exercise_id]
    nxt = steps[log.position + 1] if log.position + 1 < len(steps) else None
    if nxt is None:
        next_label = "Finish"
    elif nxt.exercise_id == step.exercise_id and nxt.side == 2:
        next_label = "Switch sides"
    elif nxt.exercise_id == step.exercise_id and nxt.set_no > step.set_no:
        next_label = "Next hold"
    else:
        next_label = "Next"
    tags = []
    if step.optional:
        tags.append("Optional")
    if step.rounds > 1:
        tags.append(f"Round {step.round_no} of {step.rounds}")
    if step.sets > 1:
        tags.append(f"Hold {step.set_no} of {step.sets}")
    if step.side == 1:
        tags.append("First side")
    elif step.side == 2:
        tags.append("Second side")
    up = content.exercises.get(ex.harder) if ex.harder else None
    down = content.exercises.get(ex.easier) if ex.easier else None
    return {
        "step": step,
        "ex": ex,
        "index": log.position,
        "total": len(steps),
        "next_label": next_label,
        "tags": tags,
        "dose": render_lengths(ex.dose, units),
        "steps": [render_lengths(s, units) for s in ex.steps],
        "cues": [render_lengths(s, units) for s in ex.cues],
        "mistakes": [render_lengths(s, units) for s in ex.mistakes],
        "note": render_lengths(ex.note, units) if ex.note else None,
        "harder": up,
        "easier": down,
        "sources": [(k, content.sources[k]) for k in ex.sources],
    }


def exercise_view(content: Content, ex, units: str) -> dict:
    return {
        "ex": ex,
        "dose": render_lengths(ex.dose, units),
        "steps": [render_lengths(s, units) for s in ex.steps],
        "cues": [render_lengths(s, units) for s in ex.cues],
        "mistakes": [render_lengths(s, units) for s in ex.mistakes],
        "note": render_lengths(ex.note, units) if ex.note else None,
        "sources": [(k, content.sources[k]) for k in ex.sources],
        "groups": [content.muscle_groups[g] for g in ex.muscle_groups],
        "equipment": [content.equipment[e] for e in ex.equipment if e != "none"],
    }


def next_section_id(content, prefs, statuses, day) -> str | None:
    for sec in progress.sections_for_day(content, prefs, day):
        if statuses[sec.id].state != "done":
            return sec.id
    return None


def backup_status(cfg) -> dict:
    folder = Path(cfg.backup_dir) if cfg.backup_dir else None
    if not folder:
        return {"configured": False}
    try:
        files = [p for p in folder.iterdir() if p.is_file()] if folder.is_dir() else []
    except OSError:
        files = []
    if not files:
        return {"configured": True, "folder": str(folder), "last": None}
    newest = max(files, key=lambda p: p.stat().st_mtime)
    when = datetime.fromtimestamp(newest.stat().st_mtime, tz=UTC).astimezone()
    return {"configured": True, "folder": str(folder), "last": when, "count": len(files)}


# ---------------------------------------------------------------- Today


@router.get("/", response_class=HTMLResponse)
def today(request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    content, clock = st.content, st.clock
    day = clock.today()
    prefs = load_prefs(db, content)
    levels = progression.current_levels(db, content)
    statuses = progress.status_for_day(db, content, day)
    sections = progress.sections_for_day(content, prefs, day)
    cards = [
        {
            "section": s,
            "status": statuses[s.id],
            "minutes": progress.section_minutes(content, s, levels),
        }
        for s in sections
    ]
    strength = content.sections.get("C")
    snack = content.sections.get("D")
    suggestions = progression.all_suggestions(db, content)
    return render(
        request,
        "today.html",
        day=day,
        cards=cards,
        streak=get_streak(db, content, day),
        next_id=next_section_id(content, prefs, statuses, day),
        a_done=all(statuses[s].state == "done" for s in content.streak_sections),
        strength_today=prefs.is_strength_day(day),
        strength=strength,
        strength_status=statuses.get("C"),
        snack=snack,
        snack_minutes=progress.section_minutes(content, snack, levels) if snack else 0,
        suggestions=suggestions,
        nav="today",
    )


@router.post("/suggestion/{slot_id}/{action}")
def suggestion_action(slot_id: str, action: str, request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    if slot_id not in st.content.slots:
        raise HTTPException(404)
    sug = progression.suggestion_for(db, st.content, slot_id)
    if sug and action == "accept":
        progression.accept(db, st.clock, st.content, sug)
    elif action == "dismiss":
        progression.dismiss(db, st.clock, st.content, slot_id)
    return RedirectResponse("/", status_code=303)


# ---------------------------------------------------------------- player


@router.get("/play/{section_id}")
def play(section_id: str, request: Request, again: int = 0, db: Session = Depends(get_db)):
    st = request.app.state
    try:
        progress.section_for(st.content, section_id)
    except KeyError as exc:
        raise HTTPException(404) from exc
    levels = progression.current_levels(db, st.content)
    log = progress.start_or_resume(db, st.clock, st.content, section_id, levels, again=bool(again))
    db.flush()
    return RedirectResponse(f"/session/{log.id}", status_code=303)


def _load_log(db: Session, log_id: int):
    from .models import SessionLog

    log = db.get(SessionLog, log_id)
    if log is None:
        raise HTTPException(404)
    return log


def _player_context(request: Request, db: Session, log) -> dict:
    st = request.app.state
    content = st.content
    prefs = load_prefs(db, content)
    section = progress.section_for(content, log.section_id)
    view = step_view(content, log, prefs.units)
    data = {"log": log, "section": section, "view": view, "single": section.group == "single"}
    if view is None:  # finished
        day = st.clock.today()
        statuses = progress.status_for_day(db, content, day)
        data.update(
            streak=get_streak(db, content, day),
            next_id=next_section_id(content, prefs, statuses, day),
            a_done=all(statuses[s].state == "done" for s in content.streak_sections),
            done_count=log.exercises_done,
        )
    return data


@router.get("/session/{log_id}", response_class=HTMLResponse)
def session_page(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(db, log_id)
    return render(request, "player.html", nav="play", **_player_context(request, db, log))


def _after_action(request: Request, db: Session, log) -> Response:
    db.flush()
    if wants_partial(request):
        return render(request, "_player.html", **_player_context(request, db, log))
    return RedirectResponse(f"/session/{log.id}", status_code=303)


@router.post("/session/{log_id}/next")
def session_next(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(db, log_id)
    progress.mark_and_advance(log, request.app.state.clock, "done")
    return _after_action(request, db, log)


@router.post("/session/{log_id}/skip")
def session_skip(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(db, log_id)
    progress.mark_and_advance(log, request.app.state.clock, "skipped")
    return _after_action(request, db, log)


@router.post("/session/{log_id}/back")
def session_back(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(db, log_id)
    progress.go_back(log, request.app.state.clock)
    return _after_action(request, db, log)


@router.post("/session/{log_id}/swap")
def session_swap(
    log_id: int, request: Request, direction: str = Form(...), db: Session = Depends(get_db)
):
    if direction not in ("easier", "harder"):
        raise HTTPException(400)
    st = request.app.state
    log = _load_log(db, log_id)
    progress.swap_current(log, st.clock, st.content, direction)
    return _after_action(request, db, log)


@router.post("/session/{log_id}/rate")
def session_rate(
    log_id: int, request: Request, rating: str = Form(...), db: Session = Depends(get_db)
):
    if rating not in progression.RATINGS:
        raise HTTPException(400)
    st = request.app.state
    log = _load_log(db, log_id)
    step = progress.current_step(log)
    if step is not None and step.rate and log.completed_at is None:
        progression.record_feedback(db, st.clock, log.day, step.exercise_id, step.slot_id, rating)
        progress.mark_and_advance(log, st.clock, "done")
    return _after_action(request, db, log)


# ---------------------------------------------------------------- library


@router.get("/library", response_class=HTMLResponse)
def library(
    request: Request,
    group: str = "",
    equipment: str = "",
    kind: str = "",
    db: Session = Depends(get_db),
):
    content: Content = request.app.state.content
    items = list(content.exercises.values())
    if group:
        items = [e for e in items if group in e.muscle_groups]
    if equipment:
        items = [e for e in items if equipment in e.equipment]
    if kind:
        items = [e for e in items if e.kind == kind]
    filtered = bool(group or equipment or kind)
    by_group = []
    if not filtered:
        for gid, label in content.muscle_groups.items():
            exs = content.exercises_for_group(gid)
            by_group.append((gid, label, exs))
    prefs = load_prefs(db, content)
    return render(
        request,
        "library.html",
        nav="library",
        items=items,
        by_group=by_group,
        filtered=filtered,
        group=group,
        equipment=equipment,
        kind=kind,
        kinds=["stretch", "mobility", "squat-practice", "strength"],
        units=prefs.units,
        render_lengths=render_lengths,
    )


@router.get("/exercise/{ex_id}", response_class=HTMLResponse)
def exercise_page(ex_id: str, request: Request, db: Session = Depends(get_db)):
    content: Content = request.app.state.content
    ex = content.exercises.get(ex_id)
    if ex is None:
        raise HTTPException(404)
    prefs = load_prefs(db, content)
    slot = content.slot_for(ex_id)
    levels = progression.current_levels(db, content)
    ladder = [content.exercises[e] for e in slot.ladder] if slot else []
    return render(
        request,
        "exercise.html",
        nav="library",
        slot=slot,
        ladder=ladder,
        is_level=bool(slot and levels.get(slot.id) == ex_id),
        **exercise_view(content, ex, prefs.units),
    )


@router.post("/exercise/{ex_id}/level")
def exercise_set_level(ex_id: str, request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    slot = st.content.slot_for(ex_id)
    if slot is None:
        raise HTTPException(400)
    progression.set_level(db, st.clock, st.content, slot.id, ex_id)
    return RedirectResponse(f"/exercise/{ex_id}", status_code=303)


# ---------------------------------------------------------------- calendar


@router.get("/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, month: str = "", db: Session = Depends(get_db)):
    st = request.app.state
    today_ = st.clock.today()
    m = re.fullmatch(r"(\d{4})-(\d{2})", month or "")
    year, mon = (int(m.group(1)), int(m.group(2))) if m else (today_.year, today_.month)
    if not 1 <= mon <= 12 or not 2000 <= year <= 2100:
        year, mon = today_.year, today_.month
    prev_y, prev_m = (year - 1, 12) if mon == 1 else (year, mon - 1)
    next_y, next_m = (year + 1, 1) if mon == 12 else (year, mon + 1)
    prefs = load_prefs(db, st.content)
    grid = month_grid(db, st.content, prefs, year, mon, today_)
    days_in = [c for w in grid for c in w if c.in_month and c.status != "future"]
    return render(
        request,
        "calendar.html",
        nav="calendar",
        grid=grid,
        title=f"{_cal.month_name[mon]} {year}",
        prev=f"{prev_y}-{prev_m:02d}",
        next=f"{next_y}-{next_m:02d}" if date(next_y, next_m, 1) <= today_ else None,
        streak=get_streak(db, st.content, today_),
        full_days=sum(1 for c in days_in if c.status == "full"),
        partial_days=sum(1 for c in days_in if c.status == "partial"),
    )


# ---------------------------------------------------------------- settings


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, error: str = "", db: Session = Depends(get_db)):
    st = request.app.state
    prefs = load_prefs(db, st.content)
    cfg = st.cfg
    return render(
        request,
        "settings.html",
        nav="settings",
        prefs=prefs,
        weekdays=WEEKDAYS,
        day_names=DAY_NAMES,
        notify_methods=NOTIFY_METHODS,
        units_options=UNITS,
        levels=progression.current_levels(db, st.content),
        push_ready=bool(cfg.push.get("vapid_public_key") and cfg.push.get("vapid_private_key")),
        email_ready=bool(cfg.email.get("app_password") and cfg.email.get("to")),
        backup=backup_status(cfg),
        saved=saved,
        error=error,
        reminder_sections=[s for s in st.content.sections.values() if s.group != "D"],
    )


@router.post("/settings")
async def settings_save(request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    form = await request.form()
    set_pref(db, "strength_days", validate_strength_days(form.getlist("strength_days")))
    if form.get("units") in UNITS:
        set_pref(db, "units", form.get("units"))
    if form.get("notify_method") in NOTIFY_METHODS:
        set_pref(db, "notify_method", form.get("notify_method"))
    reminders = []
    for i in range(6):
        t = form.get(f"r{i}_time")
        if t:
            reminders.append(
                {
                    "time": t,
                    "message": form.get(f"r{i}_message", ""),
                    "sections": [
                        s for s in form.getlist(f"r{i}_sections") if s in st.content.sections
                    ],
                }
            )
    set_pref(db, "reminders", validate_reminders(reminders))
    for slot_id, slot in st.content.slots.items():
        chosen = form.get(f"level_{slot_id}")
        current = progression.current_levels(db, st.content)[slot_id]
        if chosen and chosen in slot.ladder and chosen != current:
            progression.set_level(db, st.clock, st.content, slot_id, chosen)
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.post("/settings/pin")
def settings_pin(
    request: Request,
    current: str = Form(""),
    new: str = Form(""),
    confirm: str = Form(""),
    remove: str = Form(""),
    db: Session = Depends(get_db),
):
    st = request.app.state
    prefs = load_prefs(db, st.content)
    if prefs.pin_hash and not verify_pin(current, prefs.pin_hash):
        return RedirectResponse("/settings?error=pin-current", status_code=303)
    if remove:
        set_pref(db, "pin_hash", None)
        return RedirectResponse("/settings?saved=1", status_code=303)
    if not valid_new_pin(new) or new != confirm:
        return RedirectResponse("/settings?error=pin-new", status_code=303)
    set_pref(db, "pin_hash", hash_pin(new))
    request.session["auth"] = True
    return RedirectResponse("/settings?saved=1", status_code=303)


# ---------------------------------------------------------------- login


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if not request.app.state.pin_required():
        return RedirectResponse("/", status_code=303)
    return render(request, "login.html", nav="play", error="")


@router.post("/login", response_class=HTMLResponse)
def login(request: Request, pin: str = Form(""), db: Session = Depends(get_db)):
    from .auth import client_key

    st = request.app.state
    key = client_key(request)
    wait = st.limiter.locked_for(key)
    if wait > 0:
        mins = max(1, round(wait / 60))
        return render(
            request,
            "login.html",
            status_code=429,
            nav="play",
            error=f"Too many tries. Wait {mins} min.",
        )
    prefs = load_prefs(db, st.content)
    if verify_pin(pin, prefs.pin_hash):
        st.limiter.success(key)
        request.session["auth"] = True
        return RedirectResponse("/", status_code=303)
    st.limiter.miss(key)
    return render(
        request, "login.html", status_code=401, nav="play", error="That PIN didn't match."
    )


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------------------------------------------------------------- guide


@lru_cache(maxsize=1)
def guide_html() -> str:
    text = (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    html = markdown.markdown(text, extensions=["tables", "sane_lists", "toc"])
    # Open external links in a new tab, and keep the page's own CSP happy.
    return re.sub(
        r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', html
    )


@router.get("/guide", response_class=HTMLResponse)
def guide(request: Request):
    return render(request, "guide.html", nav="guide", guide=guide_html())


# ---------------------------------------------------------------- API & PWA


@router.get("/api/summary")
def api_summary(request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    day = st.clock.today()
    prefs = load_prefs(db, st.content)
    statuses = progress.status_for_day(db, st.content, day)
    streak = get_streak(db, st.content, day)
    shown = [s.id for s in progress.sections_for_day(st.content, prefs, day)]
    return JSONResponse(
        {
            "date": day.isoformat(),
            "strength_day": prefs.is_strength_day(day),
            "streak": {"current": streak.current, "best": streak.best},
            "today": {
                "complete": streak.today_counts,
                "sections": {sid: statuses[sid].state for sid in shown},
            },
        }
    )


@router.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(
        {
            "name": "Daily Stretch",
            "short_name": "Stretch",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#f5f7fa",
            "theme_color": "#169c8a",
            "icons": [
                {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        },
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
def service_worker(request: Request):
    js = (STATIC_DIR / "js" / "sw.js").read_text(encoding="utf-8")
    js = js.replace("__VERSION__", request.app.state.static_version)
    return Response(
        js,
        media_type="text/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@router.get("/icons/icon-{size}.png")
def icon(size: int):
    if size not in (180, 192, 512):
        raise HTTPException(404)
    return Response(
        icon_png(size), media_type="image/png", headers={"Cache-Control": "max-age=604800"}
    )


@router.get("/favicon.ico")
def favicon():
    return Response(
        icon_png(32), media_type="image/png", headers={"Cache-Control": "max-age=604800"}
    )
