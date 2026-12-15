# Test suite performance and focus/display audit

Measured on 2026-12-14 in worktree `t_0fcb4a03` (branch `wt/t_0fcb4a03`, base `a3f4c00`).

Environment: Windows 11 host, Python 3.9.13, Kivy 2.3.1, pytest 8.4.2, pytest-asyncio 1.2.0,
running from the repo's `venv` (`C:\Users\dougl\GitHub\snackAttackTrack\venv\Scripts\python.exe`).

## 1. Runner, config and suite shape

| Item | Detail |
|---|---|
| Runner | pytest 8.4.2 + pytest-asyncio 1.2.0 (strict mode, `@pytest.mark.asyncio`) |
| Config | `pytest.ini`: `pythonpath = GuiApp`, `testpaths = GuiApp/tests` |
| How invoked locally | `venv\Scripts\python.exe -m pytest --schema-version=v3` (default `v3`) |
| How invoked in CI | `.github/workflows/pytest.yml:70-83`: installs `xvfb`, `x11-utils`, SDL2/GL/Mesa packages, then runs `xvfb-run -a -s "-screen 0 1280x720x24" python -m pytest -vv -s --schema-version=<v1\|v2\|v3> --cov=GuiApp ... --junitxml=...` in a `schema_version: [v1, v2, v3]` matrix (`.github/workflows/pytest.yml:16-19`) |
| Tests collected | 191 |
| GUI / event-loop tests | 114 async tests in 10 files, all using `app*` fixtures from `GuiApp/tests/conftest.py`; 77 non-GUI tests in 7 files (`test_credits.py`, `test_database_migration.py`, `test_error_popup_logging.py`, `test_logger.py`, `test_settingsManager.py`, `test_SnackReorderer.py`, `test_usb_manager.py`) |
| Test-side Kivy config | `GuiApp/tests/conftest.py:5-7` sets `Config.set("kivy", "pause_on_minimize", "0")` before Kivy imports; `conftest.py:16-32` imports `kivy.core.window.Window` and sets `Window.size = (1280, 800)` at module import time |

## 2. Baseline (actual measurements)

Two full runs were made on the same code with no changes:

| Run | Command | Pytest result | Pytest-reported duration | Shell wall time |
|---|---|---|---|---|
| 1 | `python -m pytest -vv --schema-version=v3 --durations=50 --durations-min=0.05` | 3 failed, 188 passed | **213.40 s** | **305.8 s** (22:54:27 → 22:59:33) |
| 2 | `python -m pytest --schema-version=v3 --durations=0 --durations-min=0.01 --junitxml=junit.xml -vv` | **191 passed** | **216.29 s** | **301 s** (start → end, log timestamps) |

The ~85 s difference between pytest's reported session time and the shell wall time is spent
after pytest prints its summary, during interpreter shutdown/cleanup. It scales with the number
of GUI app fixtures: a single GUI test exits in ~0 s (1.52 s pytest → 2 s shell), `test_login.py`
(8 GUI tests) reports 8.93 s but the process takes 15 s (~5 s after `pytest_unconfigure`), while
the full 114-GUI-test suite adds ~85 s. `test_credits.py` (13 pure tests) completes in 1 s wall.

### Run 1 failures (order-dependent, not focus-related)

Run 1 failed:

- `GuiApp/tests/test_top_up.py::test_less_than_one_amount_selected` — `AssertionError: assert '' == '0.99'`
- `GuiApp/tests/test_top_up.py::test_auto_logout_while_entering_amount` — `AssertionError: assert 'topUpAmountScreen' == 'splashScreen'`
- `GuiApp/tests/test_top_up.py::test_virtual_keyboard_does_not_double_characters` — `AssertionError: Expected '5' after one press, got ''`

The same file passes in isolation: `pytest GuiApp/tests/test_top_up.py --schema-version=v3 -v`
→ **16 passed in 47.85 s**. Run 2 (same code) passed all 191 tests. The failure mechanism was
reproduced in an instrumented `test_statistics.py` + `test_top_up.py` run:

- `GuiApp/tests/test_statistics.py::test_user_statistics_with_gamble_transactions` and
  `test_store_statistics_with_gamble_transactions` press `spin_button`, which starts an
  **8-second** `Animation` in `GuiApp/widgets/uiElements/WheelOfSnacksWidget.py:461`
  (`Animation(wheel_angle=new_angle, duration=8, t="out_quint")`). The tests finish after
  ~0.5 s and the fixture closes the app's SQLite database (`conftest.py:128-130`).
- The widget still lives in the global Kivy `Clock`. ~8 s later, during a later test, the
  animation completes and calls `on_spin_complete` → `self.manager.database.getAllSnacks()`
  (`GuiApp/widgets/wheelOfSnacksScreen.py:168`) on the **closed** database →
  `sqlite3.ProgrammingError: Cannot operate on a closed database.` (`GuiApp/database.py:653`).
  Observed in the failing test's captured log: `[INFO] Gamble result: patronId=3 won='Snack3'`
  immediately before the task traceback.
- The exception propagates out of `Clock.async_tick` → Kivy `EventLoop.async_mainloop` → kills
  that test's `kivy_event_loop` asyncio task. From then on the Kivy event loop is dead for
  subsequent tests until the EventLoop state is rebuilt.
- Tests that need the Kivy loop then fail: `test_less_than_one_amount_selected` and
  `test_virtual_keyboard_does_not_double_characters` (Kivy `TextInput._lines` is not populated
  without a Clock tick, so `insert_text` returns early: `kivy/uix/textinput.py:759`) and
  `test_auto_logout_while_entering_amount` (20 s `Clock.schedule_once` auto-logout never fires).
- In run 1's failure logs the visible task error is
  `AttributeError: 'WM_PenProvider' object has no attribute 'hwnd'` from
  `kivy/input/providers/wm_pen.py:119` during `EventLoop.stop()`, masking/compounding the
  original callback error; see §5.4.

## 3. Top 20 slowest tests (run 2, full `--durations=0` data)

Aggregated per test across setup+call+teardown, sorted by total.

| # | Test | Setup (s) | Call (s) | Teardown (s) | Total (s) |
|---|------|-----------|----------|--------------|-----------|
| 1 | `test_top_up.py::test_auto_logout_while_entering_amount` | 0.53 | 21.01 | 0.00 | 21.54 |
| 2 | `test_top_up.py::test_return_from_top_up_amount_with_cancel_button_with_buy_screen_as_referee` | 8.98 | 1.09 | 0.00 | 10.07 |
| 3 | `test_statistics.py::test_store_inventory_stats_displayed` | 8.14 | 0.01 | 0.00 | 8.15 |
| 4 | `test_statistics.py::test_user_favorite_snack_is_most_purchased` | 0.57 | 6.48 | 0.00 | 7.05 |
| 5 | `test_edit_users.py::test_edit_user_duplicate_card_id_rejected` | 5.65 | 0.46 | 0.00 | 6.11 |
| 6 | `test_database_migration.py::test_migration_3_rollback_on_failure` | 0.06 | 5.56 | 0.00 | 5.62 |
| 7 | `test_statistics.py::test_store_statistics_with_gamble_transactions` | 0.58 | 4.80 | 0.00 | 5.38 |
| 8 | `test_statistics.py::test_user_statistics_with_gamble_transactions` | 0.55 | 4.81 | 0.00 | 5.36 |
| 9 | `test_statistics.py::test_user_total_credits_spent_after_multiple_purchases` | 0.58 | 4.58 | 0.00 | 5.16 |
| 10 | `test_edit_users.py::test_edit_users_screen_displays_users` | 4.75 | 0.24 | 0.00 | 4.99 |
| 11 | `test_statistics.py::test_user_total_snacks_purchased_counts_correctly` | 0.55 | 3.57 | 0.00 | 4.12 |
| 12 | `test_statistics.py::test_user_total_credits_spent_after_single_purchase` | 0.55 | 3.54 | 0.00 | 4.09 |
| 13 | `test_edit_snacks.py::test_edit_snack_change_to_empty_name_rejected` | 3.73 | 0.22 | 0.00 | 3.95 |
| 14 | `test_statistics.py::test_store_statistics_skips_non_purchase_non_gamble` | 0.60 | 3.02 | 0.00 | 3.62 |
| 15 | `test_top_up.py::test_less_than_one_amount_selected` | 0.60 | 3.01 | 0.00 | 3.61 |
| 16 | `test_top_up.py::test_virtual_keyboard_does_not_double_characters` | 0.51 | 2.98 | 0.00 | 3.49 |
| 17 | `test_edit_snacks.py::test_edit_snacks_screen_displays_snacks` | 3.13 | 0.21 | 0.00 | 3.34 |
| 18 | `test_statistics.py::test_store_profit_calculation` | 0.62 | 2.50 | 0.00 | 3.12 |
| 19 | `test_statistics.py::test_store_sold_stats_update_after_purchase` | 0.57 | 2.55 | 0.00 | 3.12 |
| 20 | `test_statistics.py::test_store_lost_stats` | 0.58 | 2.50 | 0.00 | 3.08 |

### Run 2 phase totals (all 191 tests)

| Phase | Total (s) | Share |
|---|---:|---:|
| setup | 114.41 | 53.1% |
| call | 100.14 | 46.5% |
| teardown | 0.93 | 0.4% |
| **pytest session** | **215.48 (sum of phases; pytest reports 216.29)** | 100% |

Per-file breakdown (tests with a phase >= 0.01 s):

| File | Setup (s) | Call (s) | Total (s) |
|---|---:|---:|---:|
| `test_statistics.py` | 21.18 | 40.88 | 62.06 |
| `test_top_up.py` | 17.24 | 34.81 | 52.45 |
| `test_edit_users.py` | 19.39 | 6.66 | 26.05 |
| `test_edit_snacks.py` | 16.55 | 5.44 | 22.04 |
| `test_buy.py` | 18.15 | 0.15 | 18.44 |
| `test_login.py` | 4.30 | 4.17 | 8.55 |
| `test_create_user.py` | 6.76 | 0.65 | 7.55 |
| `test_add_snacks.py` | 6.56 | 0.39 | 7.07 |
| `test_database_migration.py` | 0.29 | 5.60 | 5.89 |
| `test_auto_logout.py` | 3.99 | 1.39 | 5.38 |
| Other 6 pure-Python files (67 tests) | — | — | < 0.3 |

## 4. Pathological patterns

### 4.1 Fixed real-time sleeps dominate the suite

Static AST count of `asyncio.sleep(<literal>)` in `GuiApp/tests/` plus fixture chains in
`conftest.py`:

- **203** `asyncio.sleep` calls in test bodies, **89.8 s** of literal sleep time across 191 tests.
- **70.5 s** of literal fixture sleep time across the 114 GUI tests
  (`app_with_nothing` 0.5 s ×114; `app_on_buy_screen` +0.5 s; `app_on_user_statistics_screen`
  +2.0 s; `app_on_store_statistics_screen` +1.0 s; resolved transitively through fixture args).
- **Combined unconditional sleep budget: 160.3 s across 191 tests** — about **75%** of the
  213–216 s pytest session time.

| File | Tests | Sleep calls in bodies | Body sleep (s) | Fixture sleep (s) | Combined (s) |
|---|---:|---:|---:|---:|---:|
| `test_statistics.py` | 15 | 78 | 38.60 | 13.50 | 52.10 |
| `test_top_up.py` | 16 | 28 | 34.50 | 8.00 | 42.50 |
| `test_edit_users.py` | 19 | 46 | 6.30 | 9.50 | 15.80 |
| `test_edit_snacks.py` | 20 | 31 | 4.50 | 10.00 | 14.50 |
| `test_buy.py` | 14 | 0 | 0.00 | 14.00 | 14.00 |
| `test_login.py` | 8 | 11 | 4.00 | 4.00 | 8.00 |
| `test_create_user.py` | 9 | 1 | 0.50 | 4.50 | 5.00 |
| `test_add_snacks.py` | 9 | 0 | 0.00 | 4.50 | 4.50 |
| `test_auto_logout.py` | 4 | 8 | 1.40 | 2.50 | 3.90 |
| 7 pure-Python files | 77 | 0 | 0.00 | 0.00 | 0.00 |

Largest single test-body sleeps:

| Test | Sleep total (s) | Calls |
|---|---:|---:|
| `test_top_up.py::test_auto_logout_while_entering_amount` | 21.00 | 1 × 21 s |
| `test_statistics.py::test_user_statistics_with_gamble_transactions` | 4.80 | 10 |
| `test_statistics.py::test_store_statistics_with_gamble_transactions` | 4.80 | 10 |
| `test_statistics.py::test_user_total_credits_spent_after_multiple_purchases` | 4.50 | 9 |
| `test_statistics.py::test_user_favorite_snack_is_most_purchased` | 4.50 | 9 |
| `test_statistics.py::test_user_total_credits_spent_after_single_purchase` | 3.50 | 7 |
| `test_statistics.py::test_user_total_snacks_purchased_counts_correctly` | 3.50 | 7 |
| `test_top_up.py::test_less_than_one_amount_selected` | 3.00 | 6 |
| `test_top_up.py::test_virtual_keyboard_does_not_double_characters` | 3.00 | 8 |

Nearly all of these sleeps are either (a) waiting for a 0.4 s `SlideTransition`
(`TransitionBase.duration = NumericProperty(.4)`, `kivy/uix/screenmanager.py:328`) even though
`CustomScreenManager.transitionToScreen` sets `self.current` synchronously
(`GuiApp/widgets/customScreenManager.py:234-245`) and screen `on_pre_enter` runs synchronously
at transition start, or (b) waiting for a `ModalView`/`Animation`/Kivy `Clock` callback.

### 4.2 Per-test full Kivy app bootstrap and shutdown

Every one of the 114 GUI tests executes `app_with_nothing` (`conftest.py:107-130`):

- deletes/recreates the SQLite database, constructs a brand-new `snackAttackTrackApp` with 21
  screens (`GuiApp/main.py:145-173`), calls `Builder.load_file("kv/main.kv")` again (each run
  prints 40+ `kv/... has already been included!` warnings), starts `app.async_run()` as an
  extra asyncio task, and sleeps 0.5 s (`conftest.py:124`).
- Measured setup total for the 114 GUI tests: **114.12 s** (mean 1.00 s, median 0.55 s, max
  8.98 s). Of that, 70.5 s is the literal fixture sleeps above; the remaining **~43.6 s** is
  actual app construction/async_run startup. 25 tests had setup > 1 s (sum of excess over 1 s:
  38.7 s), 11 > 2 s, 3 > 5 s.
- The whole-process shutdown tail (~85 s after pytest's summary, see §2) also scales with the
  number of app-fixture tests, so each extra app instance costs boot time *and* teardown time.

Biggest measured setup outliers (run 2): `test_top_up.py::test_return_from_top_up_amount_with_cancel_button_with_buy_screen_as_referee`
(8.98 s), `test_statistics.py::test_store_inventory_stats_displayed` (8.14 s),
`test_edit_users.py::test_edit_user_duplicate_card_id_rejected` (5.65 s),
`test_edit_users.py::test_edit_users_screen_displays_users` (4.75 s),
`test_edit_snacks.py::test_edit_snack_change_to_empty_name_rejected` (3.73 s),
`test_edit_snacks.py::test_edit_snacks_screen_displays_snacks` (3.13 s),
`test_statistics.py::test_user_statistics_back_button` (2.57 s),
`test_buy.py::test_auto_logout_after_purchase` (2.58 s),
`test_statistics.py::test_user_sees_initial_zero_statistics` (2.55 s),
`test_create_user.py::test_create_user_blank_last_name` (2.56 s),
`test_buy.py::test_moving_all_of_one_snack_to_cart_and_back` (2.28 s).

### 4.3 Cross-test Kivy Clock / Animation leakage

`conftest.py:70-86` (`tear_down`) cancels only asyncio tasks and deletes the DB/settings files.
Kivy's `Clock` and `Animation` registries are process-global and are **not** cleaned between
tests. Leftover scheduled work from a finished test keeps running on the next test's event loop
while pointing at the previous test's widgets/closed database:

- **8 s wheel animation**: `GuiApp/widgets/uiElements/WheelOfSnacksWidget.py:461`.
  Triggered by `test_statistics.py::test_user_statistics_with_gamble_transactions` and
  `test_statistics.py::test_store_statistics_with_gamble_transactions` (both press
  `spin_button` at `test_statistics.py:653` / `:731`). Its completion callback accesses the old
  closed DB (`wheelOfSnacksScreen.py:168`), which is the confirmed source of the run 1 failures
  in `test_top_up.py` (§2).
- **Credits popup timers**: `GuiApp/widgets/popups/creditsAnimationPopup.py:24,40`
  schedules a 60 Hz `Clock.schedule_interval` + 1 s dismiss `Clock.schedule_once` (2 s animation
  + 1 s start delay). Opened by every purchase (`buyScreen.py:283`) and top-up confirm
  (`topUpPaymentScreen.py:68`), i.e. by `test_buy.py::test_buy_one_cheap_snack`,
  `test_buy.py::test_buy_all_of_one_snack`, `test_buy.py::test_buy_five_of_each_snack`,
  `test_buy.py::test_auto_logout_after_purchase`, `test_top_up.py::test_add_hundred_credits`,
  `test_top_up.py::test_top_up_with_buy_screen_as_referee`,
  `test_top_up.py::test_top_up_with_wheel_of_snacks_screen_as_referee`, and other
  purchase/top-up tests; the interval keeps ticking against destroyed popups in later tests.
- **10 s login-screen auto-return timer**: `GuiApp/widgets/loginScreen.py:53-58,121-125`
  schedules `go_to_splash_screen` for every `on_pre_enter`/touch on the login screen; left
  pending after tests that visit `loginScreen` (e.g. `test_login.py` tests,
  `test_create_user.py::test_create_user_blank_first_name`, etc.).
- **Auto-logout timer**: `GuiApp/widgets/customScreenManager.py:126-130` schedules a
  `Clock.schedule_once` per login (default 120 s). Tests that log in but don't log out
  (`test_auto_logout.py`, `test_login.py`, most `test_buy.py`/`test_edit_users.py` fixtures)
  leave timers pending.
- **0.3 s RecycleView scroll animation**: `GuiApp/widgets/uiElements/interactiveRecycleView.py:93-105`
  (`Clock.schedule_interval(_anim_step, 0)`); tests that return early can leave the interval
  running.

### 4.4 Screen transitions are animation-coupled

Kivy `ScreenManager` dispatches `screen_in.dispatch('on_enter')` only from
`TransitionBase._on_complete` (`kivy/uix/screenmanager.py:419`), after the default 0.4 s
animation. `CustomScreenManager.transitionToScreen` creates a fresh `SlideTransition` for every
navigation (`customScreenManager.py:244`). Fixtures and tests wait 0.5 s for that (e.g.
`conftest.py:241,259-273,297-303`; `test_login.py:52`; all `test_statistics.py` tests), while
`test_edit_users.py` and `test_edit_snacks.py` sleep only 0.1–0.2 s after changing
`screenManager.current` (e.g. `test_edit_users.py::test_navigate_to_edit_users_screen:14-21`,
`test_edit_snacks.py::test_navigate_to_edit_snacks_screen:14-21`,
`test_edit_snacks.py::test_edit_snacks_screen_displays_snacks:30-41`). Those assertions pass
today only because `current`/`on_pre_enter` are synchronous; anything depending on `on_enter`
(e.g. `editUserScreen.on_enter` / `createUserScreen.on_enter` starting `RFIDReader`,
`loginScreen.on_enter`) is racing the 0.4 s transition.

### 4.5 CI matrix multiplies cost by 3

`.github/workflows/pytest.yml:16-19` runs the entire 191-test suite for each of `v1`, `v2`,
`v3`. The `--schema-version` option only changes the per-test pre-migration DB build in
`conftest.py:112-115`; migrations themselves are already covered by `test_database_migration.py`
(10 tests). Measured per-schema cost on `test_login.py`: v1 9.01 s, v2 8.96 s, v3 8.93 s — the
`SchemaBuilder.build` overhead is < 0.1 s per run, so the matrix mostly triples wall time
(≈ 3 × 216 s ≈ 10.8 min of pytest per CI run, before coverage/xvfb overhead).

### 4.6 Other patterns checked

No network calls, subprocess spawns, GPU compute, or per-test display creation were found in
the tests. Only real `time.sleep` besides `asyncio.sleep` is the Windows SQLite file-removal
retry (`conftest.py:89-98`, `test_database_migration.py:95-105`).

## 5. Focus / display dependence

### 5.1 Display dependency (all tests, including 77 pure tests)

`GuiApp/tests/conftest.py:16-32` imports `kivy.core.window.Window` and sets `Window.size` at
module import time. pytest imports `conftest.py` for any selection in `GuiApp/tests`, so the
SDL2/GL window is created even when running only pure-Python tests. CI compensates by
installing `xvfb` + GL/SDL packages and wrapping pytest in `xvfb-run` (`.github/workflows/pytest.yml:70-83`).

All 191 tests therefore require a usable display/GL stack at collection time; the 77
non-GUI tests in `test_credits.py`, `test_database_migration.py`, `test_error_popup_logging.py`,
`test_logger.py`, `test_settingsManager.py`, `test_SnackReorderer.py`, `test_usb_manager.py`
have no direct Kivy dependency of their own. (This was verified from the imports: none of
those files or their production modules import Kivy; the window comes solely from `conftest.py`.)

### 5.2 Window focus vs minimize — measured

Probe method: a scratch pytest plugin (not committed) inspected the Win32 foreground window
with `GetForegroundWindow`/`FindWindowW("Snack Attack Track")`, read Kivy's `Window.focus`,
and drove `ShowWindowAsync(SW_MINIMIZE/SW_RESTORE)` during a specific test call. The Kivy
window was **never the Win32 foreground window** in any probe run (foreground belonged to
another application window, `fg_is_kivy=False` in every logged test call), yet tests ran and
passed normally — plain lack of focus does not break this suite. Kivy's own
`Window.focus` property stayed `True` during these runs; Kivy only flips `_focus` on
`windowfocuslost` (`kivy/core/window/window_sdl2.py:709-710`), and nothing in `kivy/clock.py`,
`kivy/base.py`, or the window layer reads it elsewhere (grep).

The real sensitivity is **minimization**, governed by Kivy's `pause_on_minimize` config:

- `kivy/core/window/window_sdl2.py:692-695`: on `windowminimized`, dispatches `on_minimize`
  and, if `Config.getboolean('kivy', 'pause_on_minimize')`, calls `self.do_pause()`.
- `do_pause()` (`window_sdl2.py:813-856`) enters a blocking `self._win.poll()` loop in the
  same thread as asyncio + Kivy `Clock` until `windowrestored` (or app foreground/resume).
  While blocked, no asyncio task (including all `await asyncio.sleep` waits) and no Kivy
  `Clock` callback can run.
- `GuiApp/tests/conftest.py:1-7` sets `pause_on_minimize=0` (added by commit `2432cf4`,
  "Make executing tests in the background work"). The comment mentions focus loss, but the
  Kivy code path that actually blocks is the minimize path.

Measured probe results:

| Scenario | Test | Setting | Outcome | Timing |
|---|---|---|---|---|
| Normal background run, window not focused | `test_login.py::test_alphabet_scroll_centers_widget` | `pause_on_minimize=0` (conftest) | PASS | 1.49 s (isolated baseline 1.48–1.53 s) |
| Window minimized for 2.0 s during call | `test_login.py::test_alphabet_scroll_centers_widget` | **0** (conftest) | PASS while `IsIconic=True` for 2 s | 1.53 s, no stall |
| Window minimized for 2.0 s during call | `test_login.py::test_alphabet_scroll_centers_widget` | **1** (Kivy default, override in probe) | PASS after restore, but event loop blocked from `on_minimize` until restore | 3.55 s → **~2.0 s stall** |
| Window minimized 0.5 s during call | `test_top_up.py::test_less_than_one_amount_selected` | 0 vs 1 | PASS both | 3.63 s (pause=0) vs 3.55 s (pause=1); 0.5 s stall absorbed by its 1.5 s sleep |

Consequence: with Kivy's default (`pause_on_minimize=1`), if the window is minimized and stays
minimized while pytest runs, the fixture's `await asyncio.sleep(0.5)` and every subsequent
GUI test's waits freeze indefinitely (a hang, not an assertion failure). The conftest override
eliminates that for up to arbitrary minimize duration. Focus *loss alone* without minimize had
no effect in these measurements.

### 5.3 Tests that depend on the Kivy event loop, real timers or animations

These tests fail or become unreliable whenever the Kivy `Clock`/event-loop task is not ticking
(minimized/blocked window, killed `kivy_event_loop` task, or dead loop after leaked exception):

| Test(s) | Dependency / suspected failure mechanism | Evidence |
|---|---|---|
| `test_top_up.py::test_auto_logout_while_entering_amount` | 20 s `Clock.schedule_once` auto-logout timer (`customScreenManager.py:126-130`, `_logout_deadline = Clock.get_time() + timeToLogout`) + **21 s** real `asyncio.sleep(21)` (`test_top_up.py:348`); if Clock stops, stays on `topUpAmountScreen` and assertion fails | Failed in run 1 (`assert 'topUpAmountScreen' == 'splashScreen'`); passed 21.01 s call in run 2 with live loop |
| `test_top_up.py::test_less_than_one_amount_selected` | Popup opens via `creditsToAdd.focus = True` binding; `TextInputWithHeader` schedules `init_ui` through `Clock.schedule_once(..., 0)` (`textInputs.py:12`); Kivy `TextInput.insert_text` no-ops when `_lines` is empty (`kivy/uix/textinput.py:759`), which happens if the Kivy loop never ticks | Failed in run 1 (`'' == '0.99'`) and in instrumented `statistics+top_up` run; task traceback shows `sqlite3.ProgrammingError` from stale wheel callback; passes in isolation |
| `test_top_up.py::test_virtual_keyboard_does_not_double_characters` | Same TextInput/virtual-keyboard popup path; same `_lines` / Clock dependency (`test_top_up.py:672-727`) | Failed in run 1 (`''` vs `'5'`) |
| `test_login.py::test_alphabet_scroll_centers_widget` | `InteractiveRecycleView.scroll_to_index` animates with `Clock.schedule_interval(_anim_step, 0)` + `perf_counter` 0.3 s (`interactiveRecycleView.py:93-105`); test waits 0.6 s and asserts `rv.scroll_x != 0.5` | Passes when loop alive (0.99 s call); probes with minimize=0 pass; relies on Clock ticks for `_anim_step` |
| `test_login.py::test_get_user_widget_for_missing_letter_returns_none` | Same RecycleView scroll effect; waits 0.5 s + 0.3 s and asserts scroll position unchanged (`test_login.py:104-120`) | Relies on Clock-scheduled scroll settling |
| `test_auto_logout.py::test_auto_logout_timer_created_on_login` | Compares `id(log_out_timer)` before/after `_reset_idle_timer()` with 0.3 s/0.05 s sleeps; Clock timer creation/cancel (`customScreenManager.py:124-130`) | Uses real sleeps + Kivy Clock events |
| `test_auto_logout.py::test_buy_screen_touches_reset_timer` | Same timer id comparison; uses `app_on_buy_screen` (transition wait) + `await asyncio.sleep(0.5)` in fixture | Real sleeps + fixture animation wait |
| `test_auto_logout.py::test_auto_logout_fires_when_no_touch` | Calls `auto_logout()` directly, then 0.3 s waits for screen transition (`test_auto_logout.py:110-138`) | Transition/Clock wait |
| `test_auto_logout.py::test_on_activity_survives_exceptions` | Timer reset + 0.3 s/0.05 s waits (`test_auto_logout.py:142-170`) | Timer/Clock |
| `test_statistics.py::test_user_statistics_with_gamble_transactions`, `test_statistics.py::test_store_statistics_with_gamble_transactions` | Press `spin_button` → starts 8 s `Animation` (`WheelOfSnacksWidget.py:461`); they finish early and leave the animation pending → callback fires on a later test against closed DB (see §2) | Confirmed source of `Gamble result` + `sqlite3.ProgrammingError` traceback in failing test's log; these tests also wait 4.8 s each in sleeps |
| `test_buy.py::test_buy_one_cheap_snack`, `test_buy.py::test_buy_all_of_one_snack`, `test_buy.py::test_buy_five_of_each_snack`, `test_buy.py::test_auto_logout_after_purchase`, and other purchase tests | Purchase opens `CreditsAnimationPopup` (`buyScreen.py:283`), which schedules a 60 Hz `Clock.schedule_interval` for 3 s and a 1 s dismiss `Clock.schedule_once` (`creditsAnimationPopup.py:24,40`); left pending after test teardown | Code + teardown scope (`conftest.py:70-86` cancels no Clock events) |
| `test_top_up.py::test_add_hundred_credits`, `test_top_up.py::test_top_up_with_buy_screen_as_referee`, `test_top_up.py::test_top_up_with_wheel_of_snacks_screen_as_referee`, and other confirm tests | Top-up confirm opens the same `CreditsAnimationPopup` (`topUpPaymentScreen.py:68`) | Code path |
| All GUI tests via fixtures: `conftest.py::app_with_nothing` (0.5 s), `app_on_buy_screen` (+0.5 s `conftest.py:241`), `app_on_user_statistics_screen` (4 × 0.5 s `conftest.py:259-273`), `app_on_store_statistics_screen` (2 × 0.5 s `conftest.py:297-303`) | Waits sized for the 0.4 s `SlideTransition` animation, not for an event/signal | `kivy/uix/screenmanager.py:328` default duration .4 s; `test_edit_users.py`/`test_edit_snacks.py` sleep 0.1–0.2 s while the transition is still running (safe only because state is set synchronously) |

### 5.4 Additional focus/touch state hazards

- `GuiApp/widgets/customScreenManager.py:96-99` sets the module-global `_screen_manager_ref`
  only if it is `None`. Since each test creates a new `CustomScreenManager`, every test after
  the first leaves `_screen_manager_ref` pointing at the **first** test's screen manager. The
  `Window.on_touch_down` dedup patch (`customScreenManager.py:44-73`) calls
  `_screen_manager_ref._reset_idle_timer()` on real window touches, so a real touch in a later
  test resets a stale manager's timer (and `_touch_dedup_state` persists across tests).
  `test_auto_logout.py` currently bypasses this by calling `app.screenManager._reset_idle_timer()`
  directly (`test_auto_logout.py:45,67,164`); the Window-touch path in
  `test_buy_screen_touches_reset_timer` is only exercised via that direct call.
- Kivy's Windows native input providers depend on `GetActiveWindow()` at start
  (`kivy/input/providers/wm_touch.py:67`, `wm_pen.py:91`). In background/unfocused runs that
  value can be NULL; provider teardown then raises (`ArgumentError` in direct probe;
  `AttributeError: 'WM_PenProvider' object has no attribute 'hwnd'` in run 1 failure logs)
  inside `EventLoop.stop()`, masking the original exception. Run 1's failed tests show this
  error in captured setup logs; run 2 and isolated runs don't hit it.

## 6. Ranked highest-leverage fixes

| Rank | Fix | Files / tests affected | Expected impact |
|---|---|---|---|
| 1 | **Cancel Kivy `Clock` events and animations in fixture teardown** (and reset `_screen_manager_ref`/`_touch_dedup_state`). In `conftest.py:70-130` `tear_down`/`app_with_nothing` finally block: cancel all `Clock.get_events()`, call `Animation.cancel_all` on app widgets/root, unschedule interval events, clear window children. | `GuiApp/tests/conftest.py:70-130`; fixes flakiness in `test_top_up.py::test_less_than_one_amount_selected`, `test_top_up.py::test_virtual_keyboard_does_not_double_characters`, `test_top_up.py::test_auto_logout_while_entering_amount`; closes leaks from `test_statistics.py::test_user_statistics_with_gamble_transactions`, `test_statistics.py::test_store_statistics_with_gamble_transactions` (`WheelOfSnacksWidget.py:461`), purchase/top-up tests (`creditsAnimationPopup.py:24,40`), `test_login.py` (`loginScreen.py:53,125`), `test_auto_logout.py` (`customScreenManager.py:126`) | Removes the order/timing-dependent failures seen in run 1 (188/191); may also shrink the ~85 s shutdown tail (mechanism not isolated); low risk, no test semantics change |
| 2 | **Replace the 21 s wall sleep in `test_auto_logout_while_entering_amount`** with a controllable timer: capture the `Clock.schedule_once` callback passed to `_reset_idle_timer` or shorten the timeout via a test double/monkeypatch (settings validation caps the real setting at min 20 s), then invoke/advance it. | `GuiApp/tests/test_top_up.py::test_auto_logout_while_entering_amount` (`test_top_up.py:319-357`), `GuiApp/widgets/customScreenManager.py:126-130` | Saves ~20–21 s (≈10% of pytest session) |
| 3 | **Replace fixed sleeps with condition waits and zero-duration transitions where animation is not under test**: wait for `screenManager.current`/state predicates with timeout; set `SlideTransition.duration = 0` (or bypass transition) in tests that only navigate; remove sleeps after synchronous dispatches in statistics/edit tests; drop redundant fixture sleeps in `conftest.py:124,241,259-273,297-303`. | Static sleep budget: 160.3 s (75% of session). Targets: `test_statistics.py` (52.1 s combined), `test_top_up.py` (42.5 s), `test_edit_users.py` (15.8 s), `test_edit_snacks.py` (14.5 s), `test_buy.py` (14.0 s fixture), `test_login.py` (8.0 s), `test_create_user.py` (5.0 s), `test_add_snacks.py` (4.5 s), `test_auto_logout.py` (3.9 s); specific sleeps e.g. `test_statistics.py::test_user_total_credits_spent_after_single_purchase` (7×0.5 s), `test_statistics.py::test_user_favorite_snack_is_most_purchased` (9×0.5 s), `test_edit_users.py::test_navigate_to_edit_users_screen` (2×0.1 s), `test_login.py::test_alphabet_scroll_centers_widget` (0.3+0.6 s) | Upper bound ~160 s of the 216 s session; even removing only fixture and statistics/top_up waits targets >100 s |
| 4 | **Avoid rebuilding the full Kivy app per test**: use a module/session-scoped app with explicit state reset (DB reopen/recreate, screen reset, cancel Clock events), or a factory that reuses loaded KV (`Builder.load_file` once; `main.py:145-173`), rather than 114 full `snackAttackTrackApp` constructions. | `GuiApp/tests/conftest.py:107-130`; `GuiApp/main.py:145-173`; all 114 GUI tests, especially setup outliers `test_top_up.py::test_return_from_top_up_amount_with_cancel_button_with_buy_screen_as_referee` (8.98 s), `test_statistics.py::test_store_inventory_stats_displayed` (8.14 s), `test_edit_users.py::test_edit_user_duplicate_card_id_rejected` (5.65 s), `test_edit_users.py::test_edit_users_screen_displays_users` (4.75 s), `test_edit_snacks.py::test_edit_snack_change_to_empty_name_rejected` (3.73 s), `test_edit_snacks.py::test_edit_snacks_screen_displays_snacks` (3.13 s) | Non-sleep setup is 43.6 s across 114 tests plus an unknown share of the ~85 s shutdown tail; requires careful DB/settings isolation |
| 5 | **Scope the schema-version CI matrix**: run full suite once at `v3`; run `v1`/`v2` only on migration-relevant tests (or a small GUI smoke subset) instead of all 191 tests ×3. | `.github/workflows/pytest.yml:16-19,77-83`; `conftest.py:56-67,101-115`; `test_database_migration.py` (10 tests already cover migrations); `test_login.py` measured v1 9.01 s / v2 8.96 s / v3 8.93 s | Cuts ~2/3 of CI pytest wall time (~2 × 216 s ≈ 7.2 min per run) with negligible loss of schema coverage |
| 6 | **Decouple non-GUI tests from the display / Kivy window import**: move `from kivy.core.window import Window` and `Window.size = (1280, 800)` out of `conftest.py` module scope into a GUI-only fixture/plugin (or a `pytest_collection_modifyitems` marker), so `test_credits.py` (13), `test_database_migration.py` (10), `test_error_popup_logging.py` (4), `test_logger.py` (13), `test_settingsManager.py` (11), `test_SnackReorderer.py` (5), `test_usb_manager.py` (21) run headless without Xvfb/GL. | `GuiApp/tests/conftest.py:1-32`; `.github/workflows/pytest.yml:70-83`; listed pure test files | Allows 77 tests to run without display; removes window/GL startup from non-GUI runs; still needs xvfb for GUI tests |
| 7 | **Disable Windows native touch/pen providers in tests**: set `Config.set("input", "wm_touch", "")` / `wm_pen` (or remove from test config) before Kivy import in conftest top; avoids `GetActiveWindow()` NULL dependency and `WM_PenProvider` teardown errors seen in run 1. | `GuiApp/tests/conftest.py:1-7`; `GuiApp/main.py:13-20`; affects every GUI test (window provider setup/teardown), documented in run 1 failure logs (`wm_pen.py:119`) | Removes Windows-background failure noise/masking; not benchmarked for time |
| 8 | **Fix stale touch-dedup global**: update `_screen_manager_ref = self` on every `CustomScreenManager` creation and reset `_touch_dedup_state` per fixture; make `test_auto_logout.py::test_buy_screen_touches_reset_timer` exercise a real `Window` touch dispatch. | `GuiApp/widgets/customScreenManager.py:29-31,96-99`; `GuiApp/tests/test_auto_logout.py:57-106` and other `test_auto_logout.py` tests | Correctness/isolation fix for touch resets across tests (no direct timing gain measured) |

## 7. Reproducibility notes

- Baseline commands used the repo venv and worktree cwd:
  - `venv/Scripts/python.exe -m pytest -vv --schema-version=v3 --durations=50 --durations-min=0.05`
  - `venv/Scripts/python.exe -m pytest --schema-version=v3 --durations=0 --durations-min=0.01 --junitxml=... -vv`
- Static sleep inventory was computed by AST-parsing `GuiApp/tests/test_*.py` for literal
  `asyncio.sleep(<number>)` calls and resolving `conftest.py` fixture dependency chains
  (`app_with_nothing` 0.5 s; `app_on_buy_screen` +0.5 s; `app_on_user_statistics_screen` +2.0 s;
  `app_on_store_statistics_screen` +1.0 s).
- Focus/minimize probes used a scratch pytest plugin (not committed) driving
  `ShowWindowAsync`/`GetForegroundWindow` on the `"Snack Attack Track"` window and reading
  `kivy.core.window.Window.focus`, plus a Tk helper window attempting foreground steal; the
  Kivy window never held Win32 foreground in any probe run.
- Everything in this report was measured on the Windows host. The Linux/Xvfb display
  dependency is inferred from `.github/workflows/pytest.yml` and Kivy's window creation code;
  the suite's Linux CI behavior was not re-run here.

## 8. Post-rework verification: determinism and measured speedup

Measured 2026-12-14 23:54 – 2026-12-15 00:04 in worktree `t_f186861f` (branch `wt/t_f186861f`;
rework commits `8fd03b0`..`6317f34` plus fix `23ec58c`), same host and repo venv as §2
(Windows 11, Python 3.9.13, Kivy 2.3.1, pytest 8.4.2, pytest-asyncio 1.2.0). 191 tests collected.

### 8.1 Five consecutive unfocused runs

Command per run (cwd = worktree root):
`venv\Scripts\python.exe -m pytest --schema-version=v3 --junitxml=<run>.xml -p probe_plugin`,
where `probe_plugin` is a scratch plugin (not committed) that samples, at the start of every test
call, the Win32 foreground window, every visible top-level window owned by the pytest process,
and `kivy.core.window.Window.focus`.

Unfocused condition: the desktop session was locked for the whole measurement window;
`GetForegroundWindow()` returned `Windows Default Lock Screen` (`LockApp.exe`, pid 5076) for
all 955 sampled test calls (191 × 5). A visible Tk helper window (`FocusStealer`) additionally
called `SetForegroundWindow` plus an ALT key tap every 150 ms throughout; Windows does not
hand foreground to applications while the lock screen is up, so the lock screen kept
ownership. The pytest process never held foreground and never showed a window.

| Run | Result | Pytest time (s) | Wall (s) | Calls | Calls with visible pytest window | Calls with `Window.focus=True` |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 191 passed | 15.52 | 16.33 | 191 | 0 | 0 |
| 2 | 191 passed | 15.58 | 16.37 | 191 | 0 | 0 |
| 3 | 191 passed | 15.27 | 16.07 | 191 | 0 | 0 |
| 4 | 191 passed | 17.78 | 18.60 | 191 | 0 | 0 |
| 5 | 191 passed | 15.16 | 15.98 | 191 | 0 | 0 |
| **Median** | **191 passed** | **15.52** | **16.33** | 955 total | **0** | **0** |

Identical result every run: 191 passed, 0 failed, 0 errors, 0 skipped (per-run junit xml).
Run 4 is a 2.3 s outlier above the others with the same result. In 25 of the 955 calls (the 5
pure-Python tests that ran before the first GUI test) no Kivy window existed yet; in the other
930 it existed hidden and was never visible or focused.

Plain documented command once (README, no probe/junit flags):
`python -m pytest --schema-version=v3` → 191 passed, 15.45 s pytest, 16.24 s wall.

### 8.2 Two concurrent headless runs

Two suite processes started 4 ms apart from the same worktree directory (each with its own
junit file, probe log and pytest `tmp_path_factory` temp dir):

| Run | Result | Pytest time (s) | Wall (s) |
|---|---:|---:|---:|
| par_a | 191 passed | 16.73 | 17.78 |
| par_b | 191 passed | 16.87 | 17.83 |
| Combined wall (first start → last exit) | | | **17.84** |

Both overlapping runs passed 191/191: no shared database, settings-file, temp-file or port
contention. Each run is ~1.2 s slower than the sequential median (CPU contention between two
Kivy sessions), not a failure.

### 8.3 Randomized order

Test order was shuffled with a scratch pytest plugin (`random.Random(seed).shuffle(items)` in
`pytest_collection_modifyitems`, loaded with `-p randomize_plugin`, `SHUFFLE_SEED=<n>`;
pytest-randomly is not installed in the venv).

| Seed | Code | Result | Pytest time (s) |
|---|---|---:|---:|
| 20261214 | pre-fix | 191 passed | 15.10 |
| 1337 | pre-fix | 191 passed | 15.09 |
| 7 | **pre-fix** | **2 failed, 189 passed** | 15.44 |
| 7 | post-fix (`23ec58c`) | 191 passed | 15.82 |
| 1 | post-fix | 191 passed | 15.83 |
| 2 | post-fix | 191 passed | 15.85 |
| 3 | post-fix | 191 passed | 15.63 |
| 42 | post-fix | 191 passed | 15.66 |
| 100 | post-fix | 191 passed | 15.52 |
| 555 | post-fix | 191 passed | 16.08 |
| 9001 | post-fix | 191 passed | 15.72 |

All shuffled runs were also unfocused/headless (0 visible pytest windows, `Window.focus` never
True).

### 8.4 Timing comparison against baseline

Baseline numbers are from §2 of this document and §3.2 of `docs/headless-test-plan.md`, same host
and venv, same 191 tests, pre-rework code:

| Configuration | Pytest time (s) | Wall (s) |
|---|---:|---:|
| Baseline run 1 (188 passed, 3 order-dependent failures) | 213.40 | 305.8 |
| Baseline run 2 (191 passed) | 216.29 | 301 |
| Headless eval full suite, manual KCFG env (191 passed) | 217.29 | 300.35 |
| **Rework, median of 5 unfocused runs** | **15.52** | **16.33** |
| **Speedup vs baseline run 2** | **13.9×** | **18.4×** |
| Speedup vs baseline run 1 | 13.7× | 18.7× |
| Speedup vs headless-eval baseline | 14.0× | 18.4× |

Time saved per run vs baseline run 2: 200.8 s of pytest time and 284.7 s of wall clock (5 runs:
83.4 s wall vs 1505 s). The wall speedup is larger than the pytest speedup because the ~85 s
post-summary shutdown tail of per-test app construction is gone too (session-scoped app).
The concurrent pair (§8.2) keeps a 12.9×/12.8× pytest-time speedup and the shuffled runs
15.5–16.1 s pytest time.

### 8.5 Flake found by randomized order and fixed

Seed 7 failed two tests:

- `GuiApp/tests/test_create_user.py::test_create_user_blank_last_name` — `assert 'loginScreen'
  == 'createUserScreen'`; log showed `User created: firstName='FirstName'
  lastName='User2LastName'` (stale last name/card from an earlier test).
- `GuiApp/tests/test_create_user.py::test_create_user_blank_first_name` — same assertion,
  `User created: firstName='FirstName' lastName='LastName'` (stale first name).

Deterministic minimal reproduction (failed before fix `23ec58c`, passes after):

```
venv\Scripts\python.exe -m pytest ^
  "GuiApp/tests/test_create_user.py::test_create_user_with_card_id" ^
  "GuiApp/tests/test_create_user.py::test_create_user_blank_last_name" ^
  --schema-version=v3
```

Classification: **ordering-dependent shared-app state leak**, not timing or focus.
`CreateUserScreen.on_leave` clears `firstNameInput`/`lastNameInput`/`cardIdInput`, and Kivy
dispatches `on_leave` only from `TransitionBase._on_complete`. When a test ended right after a
navigation (rework transitions are zero-duration and complete on the next Clock tick), the next
test's reset ran `_cancel_clock_events()` and `sm.transition.stop()` first. `stop()` cancels the
animation without dispatching the screen hooks, so `on_leave` never ran and the typed form text
survived into the next test that visited the create-user screen.

Fix (`23ec58c`, `GuiApp/tests/conftest.py`): `_reset_app` now awaits
`_complete_pending_transition(sm)` before stopping the RFID reader and cancelling Clock events;
if `sm.transition.is_active`, it waits (at most one Clock tick at duration 0) for the transition
to complete normally so the `on_enter`/`on_leave` hooks fire. Verified: the minimal repro
passes, seed 7 passes 191/191, and 8 shuffled seeds pass 191/191.

### 8.6 Reproducing the verification

- The unfocused/headless condition is the Windows default set in `GuiApp/tests/conftest.py`
  (hidden Kivy window plus companion settings `graphics.window_state=hidden`,
  `input.wm_touch=""`, `input.wm_pen=""`, `KIVY_DPI=96`); `python -m pytest --schema-version=v3`
  needs no environment variables.
- Focus/window probe: scratch pytest plugin sampling `GetForegroundWindow`, `EnumWindows`
  (visible windows owned by `os.getpid()`) and `kivy.core.window.Window.focus` in a
  `pytest_runtest_call` hookwrapper; loaded with `-p probe_plugin` (not committed).
- Timings: wall clock measured around the subprocess by a harness process; pytest time taken
  from the final `N passed in X s` summary line and cross-checked against the junit
  `testsuite` aggregate. Probe and focus-stealer scripts are uncommitted scratch files.
