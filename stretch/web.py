"""Pages and actions. Everything a person sees and changes belongs to their profile."""

from __future__ import annotations

import calendar as _cal
import re
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import markdown
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import __version__, backup, profiles, progress, progression, reminders
from . import push as pushmod
from .auth import client_key
from .config import ROOT, STATIC_DIR
from .content import WEEKDAYS, Content, render_lengths
from .guard import current, sign_in, sign_out, trusted_ids
from .icons import icon_png
from .models import Profile, SessionLog
from .plan import Step
from .prefs import (
    NOTIFY_METHODS,
    UNITS,
    load_prefs,
    set_pref,
    validate_reminders,
    validate_strength_days,
)
from .streaks import completed_sections_by_day, everyone_done, get_streak, month_grid

router = APIRouter()
DAY_NAMES = dict(zip(WEEKDAYS, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], strict=True))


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


def me(request: Request) -> int:
    pid = current(request).get("id")
    if not pid:
        raise HTTPException(401)
    return pid


def render(request: Request, template: str, status_code: int = 200, **kw) -> HTMLResponse:
    st = request.app.state
    data = {
        "request": request,
        "content": st.content,
        "clock": st.clock,
        "version": __version__,
        "profile": current(request),
    } | kw
    return st.templates.TemplateResponse(request, template, data, status_code=status_code)


def wants_partial(request: Request) -> bool:
    return bool(request.headers.get("hx-request"))


def go(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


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
        "harder": content.exercises.get(ex.harder) if ex.harder else None,
        "easier": content.exercises.get(ex.easier) if ex.easier else None,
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


def week_strip(
    db: Session, content: Content, pid: int, today: date, rest: frozenset[date] = frozenset()
) -> list[dict]:
    """Monday-to-Sunday dots for the current week."""
    start = today - timedelta(days=today.weekday())
    by_day = completed_sections_by_day(db, pid, start, start + timedelta(days=6))
    need = set(content.streak_sections)
    out = []
    for i in range(7):
        d = start + timedelta(days=i)
        secs = by_day.get(d, set())
        if d > today:
            state = "future"
        elif need <= secs:
            state = "full"
        elif d in rest:
            state = "rest"
        else:
            state = "partial" if secs else "none"
        out.append({"label": DAY_NAMES[WEEKDAYS[i]][0], "state": state, "today": d == today})
    return out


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


# ---------------------------------------------------------------- setup & profiles


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request, db: Session = Depends(get_db)):
    if not profiles.needs_setup(db):
        return go("/")
    placeholder = next((p for p in profiles.all_profiles(db) if not p.pin_hash), None)
    return render(request, "setup.html", nav="bare", error="", migrated=bool(placeholder))


@router.post("/setup", response_class=HTMLResponse)
def setup(
    request: Request,
    name: str = Form(""),
    pin: str = Form(""),
    confirm: str = Form(""),
    db: Session = Depends(get_db),
):
    if not profiles.needs_setup(db):
        return go("/")
    try:
        if pin != confirm:
            raise profiles.ProfileError("The two PINs didn't match.")
        owner = profiles.finish_owner_setup(db, request.app.state.clock, name, pin)
    except profiles.ProfileError as exc:
        return render(
            request, "setup.html", nav="bare", status_code=400, error=str(exc), migrated=False
        )
    sign_in(request, owner.id, trust=True)
    return go("/")


@router.get("/who", response_class=HTMLResponse)
def who(request: Request, db: Session = Depends(get_db)):
    if profiles.needs_setup(db):
        return go("/setup")
    people = profiles.all_profiles(db)
    return render(request, "who.html", nav="bare", people=people, trusted=trusted_ids(request))


@router.post("/who/{profile_id}")
def pick(profile_id: int, request: Request, db: Session = Depends(get_db)):
    if db.get(Profile, profile_id) is None:
        raise HTTPException(404)
    if profile_id in trusted_ids(request):
        sign_in(request, profile_id, trust=False)
        return go("/")
    return go(f"/who/{profile_id}/pin")


@router.get("/who/{profile_id}/pin", response_class=HTMLResponse)
def pin_page(profile_id: int, request: Request, db: Session = Depends(get_db)):
    person = db.get(Profile, profile_id)
    if person is None:
        raise HTTPException(404)
    return render(request, "pin.html", nav="bare", person=person, error="")


@router.post("/who/{profile_id}/pin", response_class=HTMLResponse)
def pin_check(
    profile_id: int, request: Request, pin: str = Form(""), db: Session = Depends(get_db)
):
    st = request.app.state
    person = db.get(Profile, profile_id)
    if person is None:
        raise HTTPException(404)
    key = f"{client_key(request)}:{profile_id}"
    wait = st.limiter.locked_for(key)
    if wait > 0:
        mins = max(1, round(wait / 60))
        return render(
            request, "pin.html", nav="bare", status_code=429, person=person,
            error=f"Too many tries. Wait {mins} min.",
        )  # fmt: skip
    if profiles.check_pin(person, pin):
        st.limiter.success(key)
        sign_in(request, profile_id, trust=True)
        return go("/")
    st.limiter.miss(key)
    return render(
        request, "pin.html", nav="bare", status_code=401, person=person,
        error="That PIN didn't match.",
    )  # fmt: skip


@router.post("/signout")
def signout(request: Request):
    sign_out(request)
    return go("/who")


# ---------------------------------------------------------------- Home


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    st = request.app.state
    content, clock, pid = st.content, st.clock, me(request)
    day = clock.today()
    prefs = load_prefs(db, content, pid)
    levels = progression.current_levels(db, content, pid)
    statuses = progress.status_for_day(db, content, pid, day)
    cards = [
        {
            "section": s,
            "status": statuses[s.id],
            "minutes": progress.section_minutes(content, s, levels),
        }
        for s in progress.sections_for_day(content, prefs, day)
    ]
    people, all_done = everyone_done(db, content, day)
    snack = content.sections.get("D")
    streak = get_streak(db, content, pid, day)
    return render(
        request,
        "home.html",
        nav="home",
        day=day,
        cards=cards,
        streak=streak,
        week=week_strip(db, content, pid, day, streak.rest_days),
        next_id=next_section_id(content, prefs, statuses, day),
        a_done=all(statuses[s].state == "done" for s in content.streak_sections),
        together=all_done and people >= 2,
        people=people,
        strength_today=prefs.is_strength_day(day),
        strength=content.sections.get("C"),
        snack=snack,
        snack_minutes=progress.section_minutes(content, snack, levels) if snack else 0,
        suggestions=progression.all_suggestions(db, content, pid),
        failure=reminders.latest_failure(
            db, pid, day, reminders.METHODS.get(prefs.notify_method, ())
        ),
        backup_problem=_backup_problem(request),
    )


def _backup_problem(request: Request) -> str | None:
    """The owner sees a banner when backups are set up, or used to work, and aren't now."""
    if not current(request).get("is_admin"):
        return None
    st = request.app.state
    s = backup.summary(st.cfg, st.clock)
    return s.problem if not s.ok and (s.configured or s.last_ok_at) else None


@router.post("/suggestion/{slot_id}/{action}")
def suggestion_action(slot_id: str, action: str, request: Request, db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    if slot_id not in st.content.slots:
        raise HTTPException(404)
    sug = progression.suggestion_for(db, st.content, pid, slot_id)
    if sug and action == "accept":
        progression.accept(db, st.clock, st.content, pid, sug)
    elif action == "dismiss":
        progression.dismiss(db, st.clock, st.content, pid, slot_id)
    return go("/")


# ---------------------------------------------------------------- player


@router.get("/play/{section_id}")
def play(section_id: str, request: Request, again: int = 0, db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    try:
        progress.section_for(st.content, section_id)
    except KeyError as exc:
        raise HTTPException(404) from exc
    levels = progression.current_levels(db, st.content, pid)
    log = progress.start_or_resume(
        db, st.clock, st.content, pid, section_id, levels, again=bool(again)
    )
    db.flush()
    return go(f"/session/{log.id}")


def _load_log(request: Request, db: Session, log_id: int) -> SessionLog:
    log = db.get(SessionLog, log_id)
    if log is None or log.profile_id != me(request):
        raise HTTPException(404)
    return log


def _player_context(request: Request, db: Session, log) -> dict:
    st = request.app.state
    content, pid = st.content, me(request)
    prefs = load_prefs(db, content, pid)
    section = progress.section_for(content, log.section_id)
    view = step_view(content, log, prefs.units)
    data = {"log": log, "section": section, "view": view, "single": section.group == "single"}
    if view is None:  # finished
        day = st.clock.today()
        statuses = progress.status_for_day(db, content, pid, day)
        people, all_done = everyone_done(db, content, day)
        data.update(
            streak=get_streak(db, content, pid, day),
            next_id=next_section_id(content, prefs, statuses, day),
            a_done=all(statuses[s].state == "done" for s in content.streak_sections),
            together=all_done and people >= 2,
            people=people,
            done_count=log.exercises_done,
        )
    return data


@router.get("/session/{log_id}", response_class=HTMLResponse)
def session_page(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(request, db, log_id)
    return render(request, "player.html", nav="play", **_player_context(request, db, log))


def _after_action(request: Request, db: Session, log) -> Response:
    db.flush()
    if wants_partial(request):
        return render(request, "_player.html", **_player_context(request, db, log))
    return go(f"/session/{log.id}")


@router.post("/session/{log_id}/next")
def session_next(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(request, db, log_id)
    progress.mark_and_advance(log, request.app.state.clock, "done")
    return _after_action(request, db, log)


@router.post("/session/{log_id}/skip")
def session_skip(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(request, db, log_id)
    progress.mark_and_advance(log, request.app.state.clock, "skipped")
    return _after_action(request, db, log)


@router.post("/session/{log_id}/back")
def session_back(log_id: int, request: Request, db: Session = Depends(get_db)):
    log = _load_log(request, db, log_id)
    progress.go_back(log, request.app.state.clock)
    return _after_action(request, db, log)


@router.post("/session/{log_id}/swap")
def session_swap(
    log_id: int, request: Request, direction: str = Form(...), db: Session = Depends(get_db)
):
    if direction not in ("easier", "harder"):
        raise HTTPException(400)
    st = request.app.state
    log = _load_log(request, db, log_id)
    progress.swap_current(log, st.clock, st.content, direction)
    return _after_action(request, db, log)


@router.post("/session/{log_id}/rate")
def session_rate(
    log_id: int, request: Request, rating: str = Form(...), db: Session = Depends(get_db)
):
    if rating not in progression.RATINGS:
        raise HTTPException(400)
    st = request.app.state
    log = _load_log(request, db, log_id)
    step = progress.current_step(log)
    if step is not None and step.rate and log.completed_at is None:
        progression.record_feedback(
            db, st.clock, log.profile_id, log.day, step.exercise_id, step.slot_id, rating
        )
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
            by_group.append((gid, label, content.exercises_for_group(gid)))
    prefs = load_prefs(db, content, me(request))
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
    pid = me(request)
    prefs = load_prefs(db, content, pid)
    slot = content.slot_for(ex_id)
    levels = progression.current_levels(db, content, pid)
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
    progression.set_level(db, st.clock, st.content, me(request), slot.id, ex_id)
    return go(f"/exercise/{ex_id}")


# ---------------------------------------------------------------- calendar


@router.get("/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, month: str = "", db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    today_ = st.clock.today()
    m = re.fullmatch(r"(\d{4})-(\d{2})", month or "")
    year, mon = (int(m.group(1)), int(m.group(2))) if m else (today_.year, today_.month)
    if not 1 <= mon <= 12 or not 2000 <= year <= 2100:
        year, mon = today_.year, today_.month
    prev_y, prev_m = (year - 1, 12) if mon == 1 else (year, mon - 1)
    next_y, next_m = (year + 1, 1) if mon == 12 else (year, mon + 1)
    prefs = load_prefs(db, st.content, pid)
    grid = month_grid(db, st.content, prefs, pid, year, mon, today_)
    days_in = [c for w in grid for c in w if c.in_month and c.status != "future"]
    return render(
        request,
        "calendar.html",
        nav="calendar",
        grid=grid,
        title=f"{_cal.month_name[mon]} {year}",
        prev=f"{prev_y}-{prev_m:02d}",
        next=f"{next_y}-{next_m:02d}" if date(next_y, next_m, 1) <= today_ else None,
        streak=get_streak(db, st.content, pid, today_),
        full_days=sum(1 for c in days_in if c.status == "full"),
        rest_days=sum(1 for c in days_in if c.status == "rest"),
        partial_days=sum(1 for c in days_in if c.status == "partial"),
    )


# ---------------------------------------------------------------- settings


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, error: str = "", db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    cfg = st.cfg
    is_admin = current(request).get("is_admin")
    return render(
        request,
        "settings.html",
        nav="settings",
        prefs=load_prefs(db, st.content, pid),
        weekdays=WEEKDAYS,
        day_names=DAY_NAMES,
        notify_methods=NOTIFY_METHODS,
        units_options=UNITS,
        levels=progression.current_levels(db, st.content, pid),
        push_ready=bool(cfg.push.get("vapid_public_key") and cfg.push.get("vapid_private_key")),
        email_ready=bool(cfg.email.get("app_password") and cfg.email.get("username")),
        backup=backup_status(cfg),
        saved=saved,
        error=error,
        reminder_sections=[s for s in st.content.sections.values() if s.group != "D"],
        people=profiles.all_profiles(db) if is_admin else [],
        vapid_key=st.push.public_key,
        sub_count=pushmod.subscription_count(db, pid),
        log_today=reminders.todays_log(db, pid, st.clock.today()),
        flash=request.session.pop("flash", None),
    )


@router.post("/settings")
async def settings_save(request: Request, db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    form = await request.form()
    set_pref(db, pid, "strength_days", validate_strength_days(form.getlist("strength_days")))
    if form.get("units") in UNITS:
        set_pref(db, pid, "units", form.get("units"))
    if form.get("notify_method") in NOTIFY_METHODS:
        set_pref(db, pid, "notify_method", form.get("notify_method"))
    email = str(form.get("email", "")).strip()
    if email == "" or (re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) and len(email) <= 120):
        set_pref(db, pid, "email", email)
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
    set_pref(db, pid, "reminders", validate_reminders(reminders))
    levels = progression.current_levels(db, st.content, pid)
    for slot_id, slot in st.content.slots.items():
        chosen = form.get(f"level_{slot_id}")
        if chosen and chosen in slot.ladder and chosen != levels[slot_id]:
            progression.set_level(db, st.clock, st.content, pid, slot_id, chosen)
    return go("/settings?saved=1")


@router.post("/settings/pin")
def settings_pin(
    request: Request,
    current_pin: str = Form(""),
    new: str = Form(""),
    confirm: str = Form(""),
    db: Session = Depends(get_db),
):
    person = db.get(Profile, me(request))
    if not profiles.check_pin(person, current_pin):
        return go("/settings?error=pin-current")
    if new != confirm:
        return go("/settings?error=pin-new")
    try:
        profiles.set_pin(db, person, new)
    except profiles.ProfileError:
        return go("/settings?error=pin-new")
    return go("/settings?saved=1")


@router.post("/settings/name")
def settings_name(request: Request, name: str = Form(""), db: Session = Depends(get_db)):
    person = db.get(Profile, me(request))
    try:
        person.name = profiles.clean_name(name)
    except profiles.ProfileError:
        return go("/settings?error=name")
    return go("/settings?saved=1")


def _admin(request: Request) -> None:
    if not current(request).get("is_admin"):
        raise HTTPException(403)


@router.post("/settings/people/add")
def people_add(
    request: Request,
    name: str = Form(""),
    pin: str = Form(""),
    db: Session = Depends(get_db),
):
    _admin(request)
    try:
        profiles.create_profile(db, request.app.state.clock, name, pin)
    except profiles.ProfileError:
        return go("/settings?error=person")
    return go("/settings?saved=1")


@router.post("/settings/people/{profile_id}/pin")
def people_reset_pin(
    profile_id: int, request: Request, pin: str = Form(""), db: Session = Depends(get_db)
):
    _admin(request)
    person = db.get(Profile, profile_id)
    if person is None:
        raise HTTPException(404)
    try:
        profiles.set_pin(db, person, pin)
    except profiles.ProfileError:
        return go("/settings?error=person")
    return go("/settings?saved=1")


# ---------------------------------------------------------------- notifications


@router.post("/push/subscribe")
async def push_subscribe(request: Request, db: Session = Depends(get_db)):
    st, pid = request.app.state, me(request)
    try:
        data = await request.json()
    except ValueError as exc:
        raise HTTPException(400) from exc
    if not isinstance(data, dict):
        raise HTTPException(400)
    try:
        pushmod.save_subscription(db, st.clock, pid, data, request.headers.get("user-agent", ""))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "phones": pushmod.subscription_count(db, pid)})


@router.post("/push/unsubscribe")
async def push_unsubscribe(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
    except ValueError as exc:
        raise HTTPException(400) from exc
    endpoint = str((data or {}).get("endpoint", "")) if isinstance(data, dict) else ""
    removed = pushmod.remove_subscription(db, me(request), endpoint)
    return JSONResponse({"ok": True, "removed": removed})


@router.post("/notify/test")
def notify_test(request: Request, db: Session = Depends(get_db)):
    """Send a test reminder right now, the way this profile's reminders are sent."""
    st, pid = request.app.state, me(request)
    person = db.get(Profile, pid)
    prefs = load_prefs(db, st.content, pid)
    methods = reminders.METHODS.get(prefs.notify_method) or ("push",)
    msg = reminders.Message("Daily Stretch", "Test: your reminders are working.", "/", ())
    lines = []
    for method in methods:
        status, detail = reminders.deliver(db, st.push, st.cfg.email, person, prefs, method, msg)
        reminders.record_test(db, st.clock, pid, method, status, detail)
        label = "Phone notification" if method == "push" else "Email"
        lines.append(
            {
                "ok": status == "sent",
                "text": f"{label}: {'sent ' + detail if status == 'sent' else detail}",
            }
        )
        if status != "sent":
            reminders.log.warning("test %s for profile %s failed: %s", method, pid, detail)
    request.session["flash"] = lines
    return go("/settings#phone")


# ---------------------------------------------------------------- guide


@lru_cache(maxsize=1)
def guide_html() -> str:
    text = (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    html = markdown.markdown(text, extensions=["tables", "sane_lists", "toc"])
    return re.sub(
        r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', html
    )


@router.get("/guide", response_class=HTMLResponse)
def guide(request: Request):
    return render(request, "guide.html", nav="guide", guide=guide_html())


# ---------------------------------------------------------------- API & PWA


@router.get("/api/summary")
def api_summary(request: Request, db: Session = Depends(get_db)):
    """For the family dashboard: only whether everyone finished section A today."""
    day = request.app.state.clock.today()
    people, all_done = everyone_done(db, request.app.state.content, day)
    return JSONResponse(
        {"date": day.isoformat(), "people": people, "everyone_done_today": all_done}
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
            "background_color": "#141414",
            "theme_color": "#141414",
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
