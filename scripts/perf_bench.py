#!/usr/bin/env python3
"""Application performance benchmark for SnackAttackTrack.

Runs the real application through a seeded walk of every screen transition and
records startup cost, per-transition responsiveness and per-screen idle CPU.

Usage:
    python scripts/perf_bench.py                     # 3 runs -> perf-results/perf.json
    python scripts/perf_bench.py --runs 1 --out before.json
    python scripts/perf_bench.py --out after.json
    python scripts/perf_bench.py before.json after.json
    python scripts/perf_bench.py --profile           # also collect cProfile hotspots

See docs/performance.md for metric definitions and caveats.
"""

# Kivy and application imports are deliberately deferred to the child process
# so the parent (compare mode) never imports Kivy or opens a window. The Kivy
# bootstrap mirrors GuiApp/tests/conftest.py on purpose.
# pylint: disable=import-outside-toplevel,too-many-lines,too-many-locals,duplicate-code

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIAPP_DIR = os.path.join(ROOT_DIR, "GuiApp")
DEFAULT_OUT = os.path.join(ROOT_DIR, "perf-results", "perf.json")

DEFAULT_RUNS = 3
DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 480
DEFAULT_IDLE_SECONDS = 0.25
DEFAULT_SETTLE_FRAMES = 2
DEFAULT_JANK_MS = 33.0
TRANSITION_TIMEOUT_S = 10.0

# Deterministic stress dataset: enough patrons for a scrolling login carousel,
# several names long enough to overflow the user tiles and table cells.
PATRON_NAMES = [
    ("Alexandria", "Applethwaite"),
    ("Bartholomew", "Bramblethorn"),
    ("Christabella", "Chesterton"),
    ("Demetrianne", "Davenport"),
    ("Elias", "Epping"),
    ("Freja", "Falk"),
    ("Giovanna", "Gillingham"),
    ("Hannes", "Hatherleigh"),
    ("Isabelle", "Inkpen"),
    ("Johan", "Jolly"),
    ("Katarina", "Kingsbridge"),
    ("Liam", "Loughborough"),
    ("Maja", "Micklethwaite"),
    ("Nils", "Netherwallop"),
    ("Olivia", "Ogglethorpe"),
    ("Petter", "Puddlecote"),
    ("Quintus", "Quickenham"),
    ("Rebecka", "Rotherhithe"),
    ("Sebastian", "Snodgrass"),
    ("Tove", "Tiddlywinks"),
    ("Ulrika", "Upplands"),
    ("Viktor", "Vasteras"),
    ("Wilhelmina", "Westergaard"),
    ("Xavier", "Xanthopoulos"),
]

SNACKS = [
    ("Salted Chips", 40, "TestImage1", "1.50"),
    ("Chocolate Bar", 25, "TestImage2", "2.00"),
    ("Sour Cream & Onion Chips", 30, "TestImage3", "1.75"),
    ("Granola Bar", 22, "TestImage4", "1.25"),
    ("Pretzel Sticks", 35, "TestImage5", "1.50"),
    ("Popcorn", 20, "TestImage6", "1.25"),
    ("Gummy Bears", 15, "TestImage7", "1.00"),
    ("Trail Mix", 18, "TestImage8", "2.50"),
    ("Crackers", 28, "TestImage9", "1.25"),
    ("Chocolate Chip Cookies", 18, "TestImage10", "2.00"),
    ("Beef Jerky", 12, "TestImage11", "3.00"),
    ("Mixed Nuts", 16, "TestImage12", "2.50"),
    ("Rice Cakes", 20, "TestImage13", "1.00"),
    ("Fruit Snacks", 24, "TestImage14", "1.25"),
    ("Protein Bar Peanut", 30, "TestImage15", "2.75"),
    ("Dark Chocolate", 10, "TestImage16", "3.50"),
]

_METRIC_KEYS = (
    "trigger_ms",
    "wall_ms",
    "work_ms",
    "frames",
    "median_gap_ms",
    "max_gap_ms",
    "jank_frames",
    "idle_work_ms",
    "idle_work_ms_per_s",
    "idle_frames",
    "idle_clock_events",
)
_STARTUP_KEYS = (
    "kivy_import_ms",
    "app_import_ms",
    "construct_ms",
    "first_frame_ms",
    "total_ms",
)
_COMPARE_METRICS = (
    ("trigger_ms", "trigger ms", "{:.2f}", 0.5),
    ("wall_ms", "wall ms", "{:.1f}", 5.0),
    ("work_ms", "clock work ms", "{:.2f}", 0.5),
    ("max_gap_ms", "max frame gap ms", "{:.2f}", 2.0),
    ("jank_frames", "jank frames", "{:.0f}", 0.99),
    ("idle_work_ms_per_s", "idle work ms/s", "{:.2f}", 0.5),
    ("idle_clock_events", "idle clock events", "{:.0f}", 0.99),
)
_STARTUP_COMPARE = (
    ("kivy_import_ms", "Kivy import", "{:.1f}", 2.0),
    ("app_import_ms", "app import", "{:.1f}", 2.0),
    ("construct_ms", "app construct + DB", "{:.1f}", 2.0),
    ("first_frame_ms", "build + first frame", "{:.1f}", 5.0),
    ("total_ms", "total startup", "{:.1f}", 5.0),
)


class _WorkMonitor:
    """Accumulates wall time spent inside Kivy's per-frame Clock processing.

    Kivy's event loop runs scheduled callbacks and animation updates inside
    ``Clock.post_idle`` and ``Clock.tick_draw``. Timing those calls with
    ``perf_counter`` gives microsecond-resolution "Python work" numbers, unlike
    OS CPU clocks which are quantized to ~15.6 ms on Windows.
    """

    def __init__(self, clock):
        target = (
            object.__getattribute__(clock, "_obj")
            if type(clock).__name__ == "ProxyContext"
            else clock
        )
        self.work_ms = 0.0
        monitor = self

        def _wrap(name):
            original = getattr(type(target), name)

            def timed(self_clock, *args):
                started = time.perf_counter()
                try:
                    return original(self_clock, *args)
                finally:
                    monitor.work_ms += (time.perf_counter() - started) * 1000.0

            setattr(type(target), name, timed)

        _wrap("post_idle")
        _wrap("tick_draw")


def _load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path, data):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def _git(*args):
    try:
        return subprocess.check_output(
            ["git", *args],
            cwd=ROOT_DIR,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def collect_meta(args):
    dirty = bool(_git("status", "--porcelain", "--untracked-files=no"))
    return {
        "harness_version": 1,
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": dirty,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "settings": {
            "runs": args.runs,
            "width": args.width,
            "height": args.height,
            "idle_seconds": args.idle_seconds,
            "settle_frames": args.settle_frames,
            "jank_ms": args.jank_ms,
            "profile": bool(args.profile),
        },
        "dataset": {"patrons": len(PATRON_NAMES), "snacks": len(SNACKS)},
    }


def _seed_database(db_path, connector_cls, credits_cls, snack_cls, lost_reason_cls):
    """Populate a fresh database with the deterministic benchmark dataset."""
    db = connector_cls(database_path=db_path)
    try:
        for index, (first, last) in enumerate(PATRON_NAMES):
            db.addPatron(
                first_name=first, last_name=last, employee_id=f"EMP{10000000 + index}"
            )
        for index in range(len(PATRON_NAMES)):
            db.addCredits(
                userId=index + 1, amount=credits_cls(f"{100 + index * 10}.00")
            )

        for name, quantity, image_id, price in SNACKS:
            db.addSnack(name, quantity, image_id, credits_cls(price))

        # Non-zero microseconds keep sqlite's stored text compatible with the
        # app's "%Y-%m-%d %H:%M:%S.%f" parser (datetime.now() always has them).
        base = datetime(2026, 1, 1, 8, 0, 0, 123000)
        for patron_id in range(1, len(PATRON_NAMES) + 1):
            db.addTopUpTransaction(
                patronID=patron_id,
                amountBeforeTransaction=credits_cls(f"{patron_id * 5}.00"),
                amountAfterTransaction=credits_cls(f"{patron_id * 5 + 60}.00"),
                transactionDate=base + timedelta(days=patron_id),
            )
            for k in range(4):
                snack_index = (patron_id + k) % len(SNACKS)
                name, _quantity, image_id, price = SNACKS[snack_index]
                db.addPurchaseTransaction(
                    patronID=patron_id,
                    amountBeforeTransaction=credits_cls("60.00"),
                    amountAfterTransaction=credits_cls("50.00"),
                    transactionDate=base + timedelta(days=patron_id, hours=2 + k),
                    transactionItems=[
                        snack_cls(
                            snackId=snack_index + 1,
                            snackName=name,
                            quantity=1,
                            imageID=image_id,
                            pricePerItem=credits_cls(price),
                        )
                    ],
                )

        for index in range(3):
            name, _quantity, _image_id, price = SNACKS[index]
            db.add_added_snack(
                snack_name=name,
                quantity=10 + index,
                value=credits_cls(price) * (10 + index),
            )
        for index in range(2):
            name, _quantity, _image_id, price = SNACKS[4 + index]
            reason = lost_reason_cls.STOLEN if index == 0 else lost_reason_cls.EXPIRED
            db.add_lost_snack(
                snack_name=name,
                reason=reason,
                quantity=2,
                total_value=credits_cls(price) * 2,
            )
    finally:
        db.close()


class _Transition:
    def __init__(self, name, target, trigger):
        self.name = name
        self.target = target
        self.trigger = trigger


def _build_walk(app, credits_cls):
    """Return the ordered list of screen transitions the benchmark drives."""
    manager = app.screenManager

    def current():
        return manager.current_screen

    def back():
        current().ids.header.ids.backButton.dispatch("on_release")

    def click_first_user():
        screen = current()
        grid = screen.ids["LoginScreenUserGridLayout"]
        users = [child for child in grid.children if hasattr(child, "first_name")]
        user = sorted(users, key=lambda widget: widget.first_name)[0]
        user.ids.clickableLayout.dispatch("on_release")

    def open_link_card():
        # The popup entry path dismisses a modal animation at the same time as
        # the screen change; drive the same state change and transition directly.
        manager.get_screen("linkCardScreen").set_card_to_link("99999999")
        manager.transitionToScreen("linkCardScreen")

    def top_up_payment():
        screen = current()
        screen.set_amount_to_add(credits_cls("50.00"))
        screen.ids.continueButton.dispatch("on_release")

    store = {screen.name: screen for screen in manager.screens}
    add_snack_screen = store["editSnacksScreen"]
    add_snack_identifier = add_snack_screen.ADD_SNACK_ENTRY_IDENTIFIER
    snack_id = app.database.getAllSnacks()[0].snackId
    patron_id = app.database.getAllPatrons()[0].patronId

    steps = [
        ("splashScreen->loginScreen", "loginScreen", lambda: current().onPressed()),
        (
            "loginScreen->createUserScreen",
            "createUserScreen",
            lambda: current().createNewUserButtonClicked(),
        ),
        (
            "createUserScreen->loginScreen",
            "loginScreen",
            lambda: current().ids.cancelButton.dispatch("on_release"),
        ),
        ("loginScreen->mainUserPage", "mainUserPage", click_first_user),
        (
            "mainUserPage->topUpAmountScreen",
            "topUpAmountScreen",
            lambda: current().ids.topUpOption.dispatch("on_release"),
        ),
        ("topUpAmountScreen->topUpPaymentScreen", "topUpPaymentScreen", top_up_payment),
        ("topUpPaymentScreen->topUpAmountScreen", "topUpAmountScreen", back),
        (
            "topUpAmountScreen->mainUserPage",
            "mainUserPage",
            lambda: current().ids.cancelButton.dispatch("on_release"),
        ),
        (
            "mainUserPage->buyScreen",
            "buyScreen",
            lambda: current().ids.buyOption.dispatch("on_release"),
        ),
        (
            "buyScreen->mainUserPage",
            "mainUserPage",
            lambda: current().ids.cancelButton.dispatch("on_release"),
        ),
        (
            "mainUserPage->wheelOfSnacksScreen",
            "wheelOfSnacksScreen",
            lambda: current().ids.gambleOption.dispatch("on_release"),
        ),
        ("wheelOfSnacksScreen->mainUserPage", "mainUserPage", back),
        (
            "mainUserPage->profileScreen",
            "profileScreen",
            lambda: current().ids.profileOption.dispatch("on_release"),
        ),
        (
            "profileScreen->historyScreen",
            "historyScreen",
            lambda: current().ids.historyOption.dispatch("on_release"),
        ),
        ("historyScreen->profileScreen", "profileScreen", back),
        (
            "profileScreen->userStatisticsScreen",
            "userStatisticsScreen",
            lambda: current().ids.statisticsOption.dispatch("on_release"),
        ),
        ("userStatisticsScreen->profileScreen", "profileScreen", back),
        ("profileScreen->mainUserPage", "mainUserPage", back),
        (
            "mainUserPage->adminScreen",
            "adminScreen",
            lambda: current().ids.header.settings_button.dispatch("on_release"),
        ),
        (
            "adminScreen->editSnacksScreen",
            "editSnacksScreen",
            lambda: current().ids.editSnacksOption.dispatch("on_release"),
        ),
        (
            "editSnacksScreen->addSnackScreen",
            "addSnackScreen",
            lambda: current().onEntryPressed(identifier=add_snack_identifier),
        ),
        ("addSnackScreen->editSnacksScreen", "editSnacksScreen", back),
        (
            "editSnacksScreen->editSnackScreen",
            "editSnackScreen",
            lambda: current().onEntryPressed(identifier=snack_id),
        ),
        ("editSnackScreen->editSnacksScreen", "editSnacksScreen", back),
        ("editSnacksScreen->adminScreen", "adminScreen", back),
        (
            "adminScreen->editUsersScreen",
            "editUsersScreen",
            lambda: current().ids.editUsersOption.dispatch("on_release"),
        ),
        (
            "editUsersScreen->editUserScreen",
            "editUserScreen",
            lambda: current().onUserEntryPressed(identifier=patron_id),
        ),
        ("editUserScreen->editUsersScreen", "editUsersScreen", back),
        ("editUsersScreen->adminScreen", "adminScreen", back),
        (
            "adminScreen->storeStatsScreen",
            "storeStatsScreen",
            lambda: current().ids.storeStatsOption.dispatch("on_release"),
        ),
        ("storeStatsScreen->adminScreen", "adminScreen", back),
        (
            "adminScreen->logScreen",
            "logScreen",
            lambda: current().ids.logOption.dispatch("on_release"),
        ),
        ("logScreen->adminScreen", "adminScreen", back),
        (
            "adminScreen->editSystemSettingsScreen",
            "editSystemSettingsScreen",
            lambda: current().ids.systemSettingsOption.dispatch("on_release"),
        ),
        ("editSystemSettingsScreen->adminScreen", "adminScreen", back),
        ("adminScreen->mainUserPage", "mainUserPage", back),
        ("mainUserPage->loginScreen", "loginScreen", back),
        ("loginScreen->linkCardScreen", "linkCardScreen", open_link_card),
        (
            "linkCardScreen->splashScreen",
            "splashScreen",
            lambda: current().cancel(),
        ),
    ]
    return [_Transition(name, target, trigger) for name, target, trigger in steps]


async def _drive_app(app, clock, credits_cls, args, startup, *, monitor):
    """Measure startup, then run the transition walk; returns the run payload."""
    import asyncio
    import cProfile

    loop = asyncio.get_running_loop()
    first_frame = loop.create_future()

    def _mark_first_frame(_dt):
        if not first_frame.done():
            first_frame.set_result(time.perf_counter())

    clock.schedule_once(_mark_first_frame, 0)
    run_started = time.perf_counter()
    kivy_task = asyncio.create_task(app.async_run(), name="kivy_event_loop")
    await asyncio.wait_for(first_frame, timeout=30.0)
    startup["first_frame_ms"] = round((first_frame.result() - run_started) * 1000.0, 2)
    startup["total_ms"] = round(sum(startup.values()), 2)
    await _next_frame(clock)

    probe = _FrameProbe(clock, args.jank_ms)
    transitions = []
    walk = _build_walk(app, credits_cls)
    try:
        for index, transition in enumerate(walk, 1):
            profiler = cProfile.Profile() if args.profiled else None
            stats = await _measure_transition(
                app.screenManager,
                transition,
                probe,
                args,
                profiler,
                monitor=monitor,
            )
            if profiler is not None:
                stats["hotspots"] = _extract_hotspots(profiler)
            transitions.append(stats)
            print(
                f"  [{index:02d}/{len(walk)}] {transition.name:<44}"
                f" wall={stats['wall_ms']:7.1f}ms work={stats['work_ms']:7.2f}ms"
                f" maxgap={stats['max_gap_ms'] if stats['max_gap_ms'] is not None else 0:6.2f}ms"
                f" jank={stats['jank_frames']:>2}"
                f" idle={stats['idle_work_ms_per_s']:6.2f}ms/s",
                flush=True,
            )
    finally:
        try:
            app.screenManager.RFIDReader.stop()
        except Exception:  # pylint: disable=broad-exception-caught
            pass
        kivy_task.cancel()
        try:
            await asyncio.wait_for(kivy_task, timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
        except Exception:  # pylint: disable=broad-exception-caught
            pass
        try:
            app.database.close()
        except Exception:  # pylint: disable=broad-exception-caught
            pass
    return {"startup": startup, "transitions": transitions}


class _FrameProbe:
    """Records the interval between Clock frames while a transition runs."""

    def __init__(self, clock, jank_ms):
        self.clock = clock
        self.jank_ms = jank_ms
        self._event = None
        self._stamps = []

    def start(self):
        self._stamps = []
        self._event = self.clock.schedule_interval(self._on_frame, 0)

    def _on_frame(self, _dt):
        self._stamps.append(time.perf_counter())

    def stop(self):
        if self._event is not None:
            self._event.cancel()
            self._event = None
        gaps = [
            (later - earlier) * 1000.0
            for earlier, later in zip(self._stamps, self._stamps[1:])
        ]
        stats = {
            "frames": len(self._stamps),
            "median_gap_ms": None,
            "max_gap_ms": None,
            "jank_frames": 0,
        }
        if gaps:
            stats["median_gap_ms"] = round(statistics.median(gaps), 2)
            stats["max_gap_ms"] = round(max(gaps), 2)
            stats["jank_frames"] = sum(1 for gap in gaps if gap > self.jank_ms)
        return stats


async def _next_frame(clock):
    import asyncio

    future = asyncio.get_running_loop().create_future()

    def _resolve(_dt):
        if not future.done():
            future.set_result(None)

    clock.schedule_once(_resolve, 0)
    await future


async def _wait_for_screen(screen_manager, target, clock):
    deadline = time.perf_counter() + TRANSITION_TIMEOUT_S
    while True:
        transition = getattr(screen_manager, "transition", None)
        if screen_manager.current == target and not getattr(
            transition, "is_active", False
        ):
            return
        if time.perf_counter() >= deadline:
            raise TimeoutError(
                f"Timed out waiting for {target}; current={screen_manager.current}"
            )
        await _next_frame(clock)


async def _measure_idle(clock, monitor, idle_seconds):
    try:
        event_count = len(clock.get_events())
    except (AttributeError, TypeError):
        event_count = None
    if idle_seconds <= 0:
        return {
            "idle_work_ms": 0.0,
            "idle_work_ms_per_s": 0.0,
            "idle_frames": 0,
            "idle_clock_events": event_count,
        }
    frames_before = clock.frames
    work_before = monitor.work_ms
    started = time.perf_counter()
    import asyncio

    await asyncio.sleep(idle_seconds)
    elapsed = time.perf_counter() - started
    work_after = monitor.work_ms
    frames_after = clock.frames
    work_ms = work_after - work_before
    return {
        "idle_work_ms": round(work_ms, 3),
        "idle_work_ms_per_s": round(work_ms / elapsed, 2),
        "idle_frames": int(frames_after - frames_before),
        "idle_clock_events": event_count,
    }


async def _measure_transition(
    screen_manager, transition, probe, args, profiler, *, monitor
):
    probe.start()
    work_before = monitor.work_ms
    started = time.perf_counter()
    if profiler is not None:
        profiler.enable()
    try:
        transition.trigger()
    except Exception:
        print(f"Trigger failed for {transition.name}", file=sys.stderr)
        raise
    trigger_ms = (time.perf_counter() - started) * 1000.0
    await _wait_for_screen(screen_manager, transition.target, probe.clock)
    for _ in range(max(0, args.settle_frames)):
        await _next_frame(probe.clock)
    if profiler is not None:
        profiler.disable()
    finished = time.perf_counter()
    work_after = monitor.work_ms
    gap_stats = probe.stop()
    idle_stats = await _measure_idle(probe.clock, monitor, args.idle_seconds)
    result = {
        "name": transition.name,
        "target": transition.target,
        "trigger_ms": round(trigger_ms, 2),
        "wall_ms": round((finished - started) * 1000.0, 2),
        "work_ms": round(work_after - work_before, 3),
        "frames": gap_stats["frames"],
        "median_gap_ms": gap_stats["median_gap_ms"],
        "max_gap_ms": gap_stats["max_gap_ms"],
        "jank_frames": gap_stats["jank_frames"],
    }
    result.update(idle_stats)
    return result


def _short_path(filename):
    if not filename or filename.startswith("<"):
        return filename
    try:
        relative = os.path.relpath(filename, ROOT_DIR)
    except ValueError:
        relative = filename
    normalized = relative.replace("\\", "/")
    if normalized.startswith(".."):
        parts = normalized.split("/")
        normalized = "/".join(parts[-2:])
    return normalized


def _is_profile_noise(name, filename):
    """Filter wall-clock waits that cProfile attributes to the event loop."""
    lowered = name.lower()
    if any(
        token in lowered
        for token in ("getqueuedcompletionstatus", "epoll_wait", "kevent", "select")
    ):
        return True
    return "/asyncio/" in filename.replace("\\", "/")


def _extract_hotspots(profiler, limit=12):
    import pstats

    entries = []
    for (filename, lineno, name), values in pstats.Stats(profiler).stats.items():
        _cc, nc, tt, ct = values[:4]
        if _is_profile_noise(name, filename):
            continue
        entries.append(
            {
                "function": name,
                "location": f"{_short_path(filename)}:{lineno}",
                "calls": nc,
                "tottime_ms": round(tt * 1000.0, 3),
                "cumtime_ms": round(ct * 1000.0, 3),
            }
        )
    entries.sort(key=lambda entry: entry["tottime_ms"], reverse=True)
    return entries[:limit]


def child_main(args):
    """Worker process: boot the app once, measure, write one run JSON."""
    import asyncio
    import logging

    started = time.perf_counter()

    os.environ.setdefault("KIVY_NO_ARGS", "1")
    os.environ.setdefault("KCFG_KIVY_LOG_LEVEL", "error")
    os.environ.setdefault("MOCK_RFID_READER", "1")
    if sys.platform == "win32":
        os.environ.setdefault("KIVY_DPI", "96")

    # pylint: disable=import-outside-toplevel,wrong-import-position,wrong-import-order,ungrouped-imports
    from kivy.config import Config

    Config.set("kivy", "pause_on_minimize", "0")
    if sys.platform == "win32":
        # Same hidden-window setup as the GUI test suite: no focus stealing and
        # no WM touch/pen providers, which crash on a hidden window's teardown.
        Config.set("graphics", "window_state", "hidden")
        Config.set("input", "wm_touch", "")
        Config.set("input", "wm_pen", "")

    from kivy.core.window import Window
    from kivy.clock import Clock

    kivy_import_ms = (time.perf_counter() - started) * 1000.0
    monitor = _WorkMonitor(Clock)

    workdir = tempfile.mkdtemp(prefix="snackattack-perf-child-")
    db_path = os.path.join(workdir, "perf.db")
    settings_path = os.path.join(workdir, "perf_settings.json")

    if GUIAPP_DIR not in sys.path:
        sys.path.insert(0, GUIAPP_DIR)
    import_started = time.perf_counter()
    import logger as app_logger

    app_logger.LOG_DIR = os.path.join(workdir, "logs")
    app_logger.LOG_FILE = os.path.join(app_logger.LOG_DIR, "snackattack.log")
    app_logger.setup_logging(log_level=logging.WARNING)

    from main import snackAttackTrackApp
    from app_types import Credits, LostSnackReason, SnackData
    from database import DatabaseConnector
    from widgets.settingsManager import SettingName

    app_import_ms = (time.perf_counter() - import_started) * 1000.0

    _seed_database(db_path, DatabaseConnector, Credits, SnackData, LostSnackReason)

    Window.size = (args.width, args.height)

    construct_started = time.perf_counter()
    app = snackAttackTrackApp(
        use_inspector=False, settings_path=settings_path, database_path=db_path
    )
    construct_ms = (time.perf_counter() - construct_started) * 1000.0

    # Fixed benchmark settings: payment configured so the top-up screens are
    # reachable, idle timers off so long idle samples cannot log the user out.
    app.settingsManager.set_setting_value(
        settingName=SettingName.PAYMENT_SWISH_NUMBER, value="1234567890"
    )
    app.settingsManager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )
    app.settingsManager.set_setting_value(
        settingName=SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE, value=False
    )

    startup = {
        "kivy_import_ms": round(kivy_import_ms, 2),
        "app_import_ms": round(app_import_ms, 2),
        "construct_ms": round(construct_ms, 2),
        "first_frame_ms": 0.0,
        "total_ms": 0.0,
    }

    payload = asyncio.run(
        _drive_app(app, Clock, Credits, args, startup, monitor=monitor)
    )
    import kivy

    payload["env"] = {
        "python": platform.python_version(),
        "kivy": kivy.__version__,
        "platform": platform.platform(),
        "window": [args.width, args.height],
        "profiled": bool(args.profiled),
    }
    shutil.rmtree(workdir, ignore_errors=True)
    _write_json(args.child_out, payload)


def _summarize(runs):
    summary = {"startup": {}, "transitions": {}}
    for key in _STARTUP_KEYS:
        values = [run["startup"].get(key) for run in runs if run.get("startup")]
        stats = _aggregate(values)
        if stats is not None:
            summary["startup"][key] = stats

    names = []
    for run in runs:
        for entry in run.get("transitions", []):
            if entry["name"] not in names:
                names.append(entry["name"])
    for name in names:
        summary["transitions"][name] = {}
        for key in _METRIC_KEYS:
            values = [
                entry.get(key)
                for run in runs
                for entry in run.get("transitions", [])
                if entry["name"] == name
            ]
            stats = _aggregate(values)
            if stats is not None:
                summary["transitions"][name][key] = stats
    return summary


def _aggregate(values):
    numbers = [float(value) for value in values if value is not None]
    if not numbers:
        return None
    return {
        "median": round(statistics.median(numbers), 3),
        "min": round(min(numbers), 3),
        "max": round(max(numbers), 3),
        "n": len(numbers),
    }


def _median(summary, section, key, metric):
    entry = summary.get(section, {}).get(key, {}).get(metric)
    return entry["median"] if entry else None


def run_command(args):
    meta = collect_meta(args)
    workdir = tempfile.mkdtemp(prefix="snackattack-perf-")
    runs = []
    profile_run = None
    shared = [
        "--width",
        str(args.width),
        "--height",
        str(args.height),
        "--idle-seconds",
        str(args.idle_seconds),
        "--settle-frames",
        str(args.settle_frames),
        "--jank-ms",
        str(args.jank_ms),
    ]
    try:
        for index in range(args.runs):
            print(f"Run {index + 1}/{args.runs}", flush=True)
            out_path = os.path.join(workdir, f"run-{index + 1}.json")
            code = subprocess.call(
                [
                    sys.executable,
                    os.path.abspath(__file__),
                    "--child",
                    "--child-out",
                    out_path,
                    *shared,
                ],
                cwd=ROOT_DIR,
            )
            if code != 0:
                print(f"Benchmark run {index + 1} failed (exit code {code}).")
                return code
            runs.append(_load_json(out_path))

        if args.profile:
            print("Profile run (cProfile enabled; timings distorted)", flush=True)
            out_path = os.path.join(workdir, "profile.json")
            code = subprocess.call(
                [
                    sys.executable,
                    os.path.abspath(__file__),
                    "--child",
                    "--profiled",
                    "--child-out",
                    out_path,
                    *shared,
                ],
                cwd=ROOT_DIR,
            )
            if code != 0:
                print(f"Profile run failed (exit code {code}).")
                return code
            profile_run = _load_json(out_path)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    if runs and runs[0].get("env"):
        meta["env"] = runs[0]["env"]
    document = {"meta": meta, "runs": runs, "summary": _summarize(runs)}
    if profile_run is not None:
        document["profile"] = profile_run
    _write_json(args.out, document)
    print_report(document)
    print(f"\nSaved {args.out}")
    return 0


def print_report(document):
    meta = document["meta"]
    summary = document["summary"]
    settings = meta.get("settings", {})
    env = meta.get("env", {})
    git_bits = (meta.get("git_commit") or "unknown")[:10]
    if meta.get("git_dirty"):
        git_bits += " (dirty)"
    print("\n=== SnackAttackTrack performance benchmark ===")
    print(
        f"git {git_bits} | python {env.get('python', meta.get('python'))}"
        f" | Kivy {env.get('kivy', '?')} | window {settings.get('width')}x{settings.get('height')}"
        f" | runs {settings.get('runs')} | idle sample {settings.get('idle_seconds')}s"
        f" | settle frames {settings.get('settle_frames')} | jank > {settings.get('jank_ms')}ms"
    )
    dataset = meta.get("dataset", {})
    print(f"dataset: {dataset.get('patrons')} patrons, {dataset.get('snacks')} snacks")

    print("\nStartup (median ms):")
    for key, label, fmt, _floor in _STARTUP_COMPARE:
        stats = summary["startup"].get(key)
        if not stats:
            continue
        value = fmt.format(stats["median"])
        spread = (
            f"  ({stats['min']:.1f} - {stats['max']:.1f})" if stats["n"] > 1 else ""
        )
        print(f"  {label:<24}{value:>10}{spread}")

    print(
        "\nTransitions (median):"
        f"\n  {'Transition':<42}{'wall ms':>8}{'trig ms':>8}{'work ms':>9}"
        f"{'max gap':>9}{'jank':>6}{'idle ms/s':>11}{'events':>8}"
    )
    for name, entry in summary["transitions"].items():
        wall = entry.get("wall_ms", {}).get("median")
        trigger = entry.get("trigger_ms", {}).get("median")
        work = entry.get("work_ms", {}).get("median")
        gap = entry.get("max_gap_ms", {}).get("median")
        jank = entry.get("jank_frames", {}).get("median", 0)
        idle = entry.get("idle_work_ms_per_s", {}).get("median")
        events = entry.get("idle_clock_events", {}).get("median")
        print(
            f"  {name:<42}{wall if wall is not None else 0:>8.1f}"
            f"{trigger if trigger is not None else 0:>8.1f}"
            f"{work if work is not None else 0:>9.1f}"
            f"{gap if gap is not None else 0:>9.1f}"
            f"{jank:>6.0f}{idle if idle is not None else 0:>11.2f}"
            f"{events if events is not None else 0:>8.0f}"
        )

    ranked = sorted(
        summary["transitions"].items(),
        key=lambda item: item[1].get("work_ms", {}).get("median", 0.0),
        reverse=True,
    )
    print("\nTop 5 transitions by clock work:")
    for name, entry in ranked[:5]:
        work = entry.get("work_ms", {}).get("median", 0.0)
        gap = entry.get("max_gap_ms", {}).get("median", 0.0) or 0.0
        trigger = entry.get("trigger_ms", {}).get("median", 0.0)
        print(
            f"  {name:<42}work  {work:7.1f} ms | trigger {trigger:6.1f} ms"
            f" | max gap {gap:6.1f} ms"
        )

    profile_run = document.get("profile")
    if profile_run:
        print_profile_report(profile_run)


def print_profile_report(profile_run):
    ranked = sorted(
        profile_run.get("transitions", []),
        key=lambda entry: entry.get("work_ms", 0.0),
        reverse=True,
    )
    print("\nProfile hotspots (top functions by tottime):")
    for entry in ranked[:5]:
        print(f"  {entry['name']}  (clock work {entry.get('work_ms', 0):.1f} ms)")
        for hotspot in entry.get("hotspots", [])[:5]:
            print(
                f"    {hotspot['tottime_ms']:8.2f}ms self"
                f" {hotspot['cumtime_ms']:8.2f}ms cum"
                f" {hotspot['calls']:>6} calls  {hotspot['function']}"
                f"  ({hotspot['location']})"
            )


def _change_noise(b_stats, a_stats, floor):
    return max(
        b_stats["max"] - b_stats["min"],
        a_stats["max"] - a_stats["min"],
        floor,
        0.05 * abs(b_stats["median"]),
    )


def _compare_startup(before, after, can_judge):
    print("\nStartup:")
    startup_changes = 0
    for key, label, fmt, floor in _STARTUP_COMPARE:
        b_stats = before["summary"]["startup"].get(key)
        a_stats = after["summary"]["startup"].get(key)
        if not b_stats or not a_stats:
            continue
        delta = a_stats["median"] - b_stats["median"]
        noise = _change_noise(b_stats, a_stats, floor)
        significant = can_judge and abs(delta) > noise
        startup_changes += int(significant)
        print(
            f"  {label:<24}{fmt.format(b_stats['median']):>9} ->"
            f" {fmt.format(a_stats['median']):>9}"
            f"  ({delta:+8.1f}){'*' if significant else ' '}"
        )
    return startup_changes


def _collect_transition_changes(before, after, can_judge):
    transitions = list(before["summary"]["transitions"].keys())
    for name in after["summary"]["transitions"]:
        if name not in transitions:
            transitions.append(name)
    changes = []
    for name in transitions:
        b_entry = before["summary"]["transitions"].get(name, {})
        a_entry = after["summary"]["transitions"].get(name, {})
        for metric, label, fmt, floor in _COMPARE_METRICS:
            b_stats = b_entry.get(metric)
            a_stats = a_entry.get(metric)
            if not b_stats or not a_stats:
                continue
            delta = a_stats["median"] - b_stats["median"]
            noise = _change_noise(b_stats, a_stats, floor)
            if can_judge and abs(delta) > noise:
                changes.append((name, label, b_stats, a_stats, delta, fmt, noise))
    return transitions, changes


def compare_command(before_path, after_path):
    before = _load_json(before_path)
    after = _load_json(after_path)
    b_meta, a_meta = before["meta"], after["meta"]
    b_runs = int(b_meta.get("settings", {}).get("runs", len(before.get("runs", []))))
    a_runs = int(a_meta.get("settings", {}).get("runs", len(after.get("runs", []))))
    can_judge = b_runs >= 2 and a_runs >= 2

    print("=== Performance comparison ===")
    print(
        f"before: {before_path} (git {(b_meta.get('git_commit') or '?')[:10]}, runs {b_runs})"
    )
    print(
        f"after:  {after_path} (git {(a_meta.get('git_commit') or '?')[:10]}, runs {a_runs})"
    )
    if not can_judge:
        print("Note: need at least 2 runs per side for noise-based significance marks.")

    startup_changes = _compare_startup(before, after, can_judge)

    print("\nTransition changes beyond noise:")
    transitions, changes = _collect_transition_changes(before, after, can_judge)
    if changes:
        grouped = {}
        for change in changes:
            grouped.setdefault(change[0], []).append(change)
        for name, rows in grouped.items():
            print(f"  {name}")
            for _name, label, b_stats, a_stats, delta, fmt, noise in rows:
                pct = (
                    f"{delta / b_stats['median'] * 100:+.0f}%"
                    if abs(b_stats["median"]) > 1e-9
                    else "n/a"
                )
                print(
                    f"    {label:<20}{fmt.format(b_stats['median']):>9} ->"
                    f" {fmt.format(a_stats['median']):>9}  ({fmt.format(delta)}, {pct})"
                    f"  noise {noise:.2f}"
                )
    else:
        print("  none" if can_judge else "  (noise-based marks unavailable)")
    unchanged = len(transitions) - len({change[0] for change in changes})
    print(
        f"\n{len(changes)} changed metric(s) across {len({c[0] for c in changes})}"
        f" transition(s) ({startup_changes} startup metric(s));"
        f" {unchanged} transition(s) unchanged beyond noise."
    )
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="Measure SnackAttackTrack startup, transition and idle performance."
    )
    parser.add_argument(
        "files",
        nargs="*",
        metavar="before.json after.json",
        help="compare two saved benchmark result files instead of running",
    )
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--idle-seconds", type=float, default=DEFAULT_IDLE_SECONDS)
    parser.add_argument("--settle-frames", type=int, default=DEFAULT_SETTLE_FRAMES)
    parser.add_argument("--jank-ms", type=float, default=DEFAULT_JANK_MS)
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--profiled", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--child-out", dest="child_out", help=argparse.SUPPRESS)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.child:
        if not args.child_out:
            parser.error("--child requires --child-out")
        child_main(args)
        return 0
    if len(args.files) == 2:
        return compare_command(args.files[0], args.files[1])
    if args.files:
        parser.error("provide either no files (run) or exactly two files (compare)")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.idle_seconds < 0:
        parser.error("--idle-seconds cannot be negative")
    if args.width <= 0 or args.height <= 0:
        parser.error("--width and --height must be positive")
    return run_command(args)


if __name__ == "__main__":
    sys.exit(main())
