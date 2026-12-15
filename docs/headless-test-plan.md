# Headless test execution evaluation

Measured 2026-12-14 in worktree `t_235a1a26` (branch `wt/t_235a1a26`, base `a3f4c00`).
Environment: Windows 11 host, Python 3.9.13, Kivy 2.3.1 (`kivy-deps.sdl2` 0.8.0,
`kivy-deps.glew` 0.3.1, `kivy-deps.angle` 0.4.0), pytest 8.4.2 + pytest-asyncio 1.2.0,
repo venv `venv\Scripts\python.exe`. Companion profile of the suite: `docs/test-perf-audit.md`
(191 tests, sleep budget, focus/minimize behaviour).

## 1. What the tests depend on

| Item | Finding |
|---|---|
| UI toolkit | Kivy 2.3.1. On Windows the only registered window provider is SDL2 (`WindowSDL`, `kivy/core/window/__init__.py:2505-2515`); it creates a real OpenGL context. There is no mock window provider in Kivy 2.3.1. |
| Display import | `GuiApp/tests/conftest.py:1-7` sets `kivy.pause_on_minimize=0` before Kivy imports; `conftest.py:16-32` imports `kivy.core.window.Window` and sets `Window.size = (1280, 800)` at module scope. Pytest imports conftest for any selection under `GuiApp/tests`, so **all 191 tests — including the 77 pure-Python ones — create the SDL2/GL window at collection time**. |
| GUI tests | 114 async tests build a real `snackAttackTrackApp` per test (`conftest.py:107-130`) and run `app.async_run()` as an asyncio task; they rely on the real Kivy `Clock` (screen transitions, `TextInput` focus, animations, auto-logout timers) plus `asyncio.sleep`. |
| CI | Linux: `xvfb-run -a -s "-screen 0 1280x720x24" python -m pytest ...` (`.github/workflows/pytest.yml:70-83`) — already headless via a virtual X server. |
| Window focus | Plain focus loss has no effect on this suite; only Windows **minimize** with Kivy's `pause_on_minimize=1` blocks the event loop (audit §5.2). conftest already sets it to `0`. |

## 2. Options enumerated for Kivy/SDL2 on Windows

| # | Mechanism | How | Outcome |
|---|---|---|---|
| A | Kivy built-in hidden window | `KCFG_GRAPHICS_WINDOW_STATE=hidden` (+ companions below) | **Viable** with three companion settings; window exists but is never shown (`IsWindowVisible=0` for every test call). |
| B | SDL dummy video driver | `SDL_VIDEODRIVER=dummy` (with or without `KIVY_GL_BACKEND=mock`) | Rejected. `kivy.core.window.Window` is `None`: `sdl2 - RuntimeError: b'OpenGL support is either not configured in SDL or not available in current SDL video driver (dummy) or platform'`. Tests cannot even set `Window.size`. |
| C | SDL offscreen video driver | `SDL_VIDEODRIVER=offscreen` | Rejected. `Window` is `None`: `sdl2 - RuntimeError: b'offscreen not available'`. |
| D | Mock GL backend | `KIVY_GL_BACKEND=mock` | Rejected as headless option: window is still created **visible and focused** (`IsWindowVisible=1`, `Window.focus=True`); no speed gain; `[ERROR] [Shader] ... failed to compile (gl:0)` at startup. |
| E | Linux virtual framebuffer | `xvfb-run -a -s "-screen 0 1280x720x24" ...` (existing CI) | Keep for Linux CI; no Xvfb equivalent exists on Windows. |

`KCFG_*` values are Kivy's environment config overrides (`KCFG_<SECTION>_<KEY>`), read when
`kivy.config` loads, before the window is created.

## 3. Prototype results

Representative subset (28 tests): `test_login.py` (8), `test_auto_logout.py` (4),
`test_buy.py::test_buy_one_cheap_snack` (popup animation), `test_top_up.py::test_less_than_one_amount_selected`
and `::test_virtual_keyboard_does_not_double_characters` (TextInput focus + virtual keyboard),
`test_credits.py` (13 pure-Python tests). A scratch pytest plugin enumerated the process's Win32
windows and read `Window.focus` on every test call.

| Run | Settings | Pytest result | Pytest time | Wall time | Visible window / focus |
|---|---|---|---:|---:|---|
| Baseline | none | 28 passed | 23.06 s | 33.57 s | 28/28 calls visible, `focus=True` |
| Hidden only | `KCFG_GRAPHICS_WINDOW_STATE=hidden` | 4 failed, 24 passed | 20.17 s | 28.18 s | 0/28 visible, `focus=False` |
| Hidden + no WM providers | `...=hidden KCFG_INPUT_WM_TOUCH= KCFG_INPUT_WM_PEN=` | 4 failed, 24 passed | 21.64 s | 31.76 s | 0/28 visible, `focus=False` |
| **Hidden + no WM + DPI pin** | `...=hidden KCFG_INPUT_WM_TOUCH=none KCFG_INPUT_WM_PEN=none KIVY_DPI=96` | **28 passed** | **23.02 s** | **33.61 s** | 0/28 visible, `focus=False` |
| Hidden + no WM + mock GL | `... + KIVY_GL_BACKEND=mock` | 4 failed, 24 passed | 20.87 s | 30.94 s | 0/28 visible, `focus=False` |
| Mock GL only | `KIVY_GL_BACKEND=mock` | 28 passed | 22.30 s | 32.58 s | 28/28 visible, `focus=True` |
| Conftest-defaults variant (§5) | scratch plugin, no env vars | 28 passed | 22.93 s | 33.33 s | 0/28 visible, `focus=False` |

An earlier run of the "Hidden + no WM + DPI pin" row with empty WM-provider values (bash only)
was 28 passed in 22.63 s; `none` is the portable form recommended in §5.

### 3.1 Why the bare hidden window fails (two independent Kivy bugs)

`KCFG_GRAPHICS_WINDOW_STATE=hidden` alone failed 4/28 tests
(`test_login_from_login_screen_with_card`, `test_alphabet_scroll_centers_widget`,
`test_less_than_one_amount_selected`, `test_virtual_keyboard_does_not_double_characters`).
Two mechanisms, both triggered because a never-shown SDL window is not the thread's active window
(`GetActiveWindow()` returns NULL):

1. **Windows touch/pen providers crash on teardown.** `WM_PenProvider.start()`
   (`wm_pen.py:85-91`) installs a Win32 window-procedure hook on `GetActiveWindow()`; with a
   hidden window that is NULL (`0`). At every app teardown `EventLoop.stop()` calls
   `WM_PenProvider.stop()` (`wm_pen.py:117-119`), which raises
   `AttributeError: 'WM_PenProvider' object has no attribute 'hwnd'` in the test logs (a bare
   probe raises `ctypes.ArgumentError: argument 3 ...` from the same
   `SetWindowLong_WndProc_wrapper` call). That kills the `kivy_event_loop` task and leaves the
   event loop broken for later tests.
   This is the same provider family the audit saw as background-run noise (audit §5.4).
   **Fix:** disable the two Windows-native providers by pointing them at an unknown provider name
   (`KCFG_INPUT_WM_TOUCH=none`, `KCFG_INPUT_WM_PEN=none`; empty values work in POSIX shells too).
   Kivy logs `[WARNING] [Base] Unknown <none> provider` twice per app start.
2. **Zero window density kills scroll effects.** `Window._update_density_and_dpi()`
   (`kivy/core/window/window_sdl2.py:393-402`) reads `GetDpiForWindow(GetActiveWindow())`; with a
   hidden window that is `0`, so `Window.dpi=0` and `Window._density=0`, and `kivy.metrics.sp()`
   returns `0`. Any `RecycleView` damped-scroll tick then raises
   `ZeroDivisionError: float division by zero` at `kivy/effects/dampedscroll.py:113`
   (`distance /= 1. + os / sp(200.)`), again killing `kivy_event_loop`.
   **Fix:** `KIVY_DPI=96` (or `KIVY_METRICS_DENSITY=1`) makes `kivy.metrics` use 96 dpi / density
   1.0 instead of querying the window. `KIVY_DPI=96` alone is sufficient; `sp(10)`/`dp(10)` return
   the same values as baseline on this 100 %-scale host.

With both fixes the subset passes 28/28 with no tracebacks and no visible window for the entire run.

### 3.2 Full suite under the recommended settings

Full run: `python -m pytest -q --schema-version=v3 --junitxml=junit_full_hidden.xml` with
`KCFG_GRAPHICS_WINDOW_STATE=hidden KCFG_INPUT_WM_TOUCH= KCFG_INPUT_WM_PEN= KIVY_DPI=96`
(empty WM-provider values, equivalent to `none`; the `none` form was verified on the 28-test
subset above).

| Metric | Baseline (audit run 2, `t_0fcb4a03`) | Hidden + companions |
|---|---|---|
| Result | 191 passed | **191 passed** (0 failures, 0 errors, 0 skipped, 0 tracebacks) |
| Pytest session time | 216.29 s | 217.29 s (+1.0 s, +0.5 %) |
| Shell wall time | 301 s | 300.35 s |
| Post-summary shutdown | ~85 s | ~83 s |
| Test calls with a visible Win32 window | not probed (normal window) | **0 / 191** |
| `Window.focus` during test calls | `True` | **`False` for all 191** |

The baseline is the audit's full run 2 on the same commit, venv and machine (it used
`-vv --durations=0 --durations-min=0.01 --junitxml`, this run used `-q --junitxml` plus the
visibility probe plugin). There is no meaningful runtime difference: headless mode removes the
window but does not shorten the suite; the ~83 s shutdown tail and the 160 s sleep budget are
unchanged.

### 3.3 Behavioural probes (hidden + fixes vs baseline)

| Probe | Baseline | Hidden + fixes |
|---|---|---|
| Win32 visible window per test call | 28/28 (subset probe) | 0/28 subset probe; 0/191 full run |
| `Window.focus` | `True` | `False` throughout |
| Kivy Clock ticks in 1 s (`schedule_interval 0.05`) | 21 ticks, max gap 0.048 s | 18 ticks, max gap 0.055 s |
| 0.4 s `Animation` completion | 0.425 s | 0.416–0.424 s |
| OpenGL context | GLEW; `GL_VERSION` 4.6.0 NVIDIA 617.14 | GLEW; same `GL_VERSION` / renderer (real GL context, no mock) |
| Frames drawn during a 0.5 s position animation (`on_draw` / `on_flip`) | 32 / 32 | 38 / 38 (rendering loop still runs) |
| `Window.dpi` / `Window._density` | 96.0 / 1.0 | 0.0 / 0.0 (`kivy.metrics` pinned to 96 dpi / density 1.0 by `KIVY_DPI=96`) |

## 4. Coverage check — does the headless path still exercise the intended logic?

- **No test becomes a no-op.** All tests still construct the real app, widgets, database, Kivy
  `Clock` and asyncio event loop and assert on real state. No test was skipped or changed.
- **No pixel/rendering assertions.** No test references `texture`, `canvas`, `screenshot`,
  `export_to_data`, `grab` or pixel reads (grep across `GuiApp/tests/*.py`). Real GL context is
  preserved anyway (`KIVY_GL_BACKEND` stays GLEW), so texture/font creation still goes through GL.
- **No OS-level input injection.** Every match (265) for `dispatch(`, `triggerFakeRead`,
  `on_key_up`, `on_release`, `focus =` across `GuiApp/tests/*.py` is widget-level:
  `triggerFakeRead()` (fake RFID read), `.dispatch("on_release")`, `vkb.dispatch("on_key_up", ...)`
  (`test_top_up.py:697-722`), `creditsToAdd.focus = True` (widget `TextInput.focus`, not
  `Window.focus`). No test injects mouse/keyboard/touch events through the SDL window.
- **Timer/animation-dependent tests** (the ones that fail whenever the event loop stalls:
  `test_top_up.py::test_auto_logout_while_entering_amount`,
  `::test_less_than_one_amount_selected`, `::test_virtual_keyboard_does_not_double_characters`,
  `test_login.py::test_alphabet_scroll_centers_widget`,
  `test_auto_logout.py` timer tests, `test_statistics.py` wheel animation tests) run with a live
  Clock under hidden mode: 0.4 s transitions/animations complete at the same rate as baseline
  and the subset above passes.
- **Residual risks / coverage not exercised under hidden mode** (none affect current tests):
  1. **OS window & input path**: focus/enter/leave/minimize events, SDL mouse/keyboard events and
     the Windows `wm_touch`/`wm_pen` providers are absent (providers disabled). If tests are later
     added for `main.py:94-122` `Window.on_key_down` F10/F11/F12 shortcuts or the
     `Window.on_touch_down` dedup patch (`customScreenManager.py:38-80`), hidden mode will not
     deliver those events; they must dispatch widget/`Window` events directly or run with a visible
     window. Those paths are already uncovered today (audit §5.4).
  2. **`Window.dpi` / `Window._density` stay 0**: only `kivy.metrics` is pinned. No `GuiApp` code
     reads them today (only `Window.size`/`Window.bind` in `main.py` and conftest). Anything that
     uses `Window._density` directly — e.g. real mouse position scaling in
     `_fix_mouse_pos` — would see 0 under hidden mode.
  3. **Display scaling**: `KIVY_DPI=96` pins density to 1.0. On a Windows desktop with 125 %/150 %
     scaling, a visible-window run uses density 1.25/1.5 while the headless run uses 1.0 —
     tests become host-independent (good for determinism) but do not match a scaled visible run.
     On this host (96 dpi, 100 %) the values are identical.
  4. **Mock GL** (`KIVY_GL_BACKEND=mock`, not recommended): tests still pass because they never
     read pixels, but shader compilation/GL calls become no-ops (observed
     `Shader ... failed to compile (gl:0)` errors), losing any rendering-related signal.
  5. **`Window.screenshot()`** (F12 dev shortcut) and on-screen presentation are not exercised by
     the suite in either mode.

## 5. Recommendation

**Primary (Windows): Kivy's built-in hidden window plus the three companion settings.**

```
KCFG_GRAPHICS_WINDOW_STATE=hidden KCFG_INPUT_WM_TOUCH=none KCFG_INPUT_WM_PEN=none KIVY_DPI=96
```

`none` is simply an unknown provider name, so Kivy skips those two input entries. (An empty
value works in bash/MSYS too; `none` is used here because PowerShell/cmd cannot hold an empty
environment variable — setting one to `""` deletes it.)

Run from the repo root with the repo venv:

```bash
# git-bash (MSYS)
KCFG_GRAPHICS_WINDOW_STATE=hidden KCFG_INPUT_WM_TOUCH=none KCFG_INPUT_WM_PEN=none KIVY_DPI=96 \
  venv/Scripts/python.exe -m pytest --schema-version=v3

# PowerShell
$env:KCFG_GRAPHICS_WINDOW_STATE="hidden"; $env:KCFG_INPUT_WM_TOUCH="none"; $env:KCFG_INPUT_WM_PEN="none"; $env:KIVY_DPI="96"
.\venv\Scripts\python.exe -m pytest --schema-version=v3

# cmd.exe
set "KCFG_GRAPHICS_WINDOW_STATE=hidden" && set "KCFG_INPUT_WM_TOUCH=none" && set "KCFG_INPUT_WM_PEN=none" && set "KIVY_DPI=96" && venv\Scripts\python.exe -m pytest --schema-version=v3
```

- **Mechanism**: `KCFG_GRAPHICS_WINDOW_STATE=hidden` creates the real SDL2/OpenGL window hidden
  (never shown, not in the taskbar, `Window.focus=False` throughout). `KCFG_INPUT_WM_TOUCH=none` /
  `KCFG_INPUT_WM_PEN=none` skip the Windows touch/pen providers that otherwise crash on teardown
  with a hidden window. `KIVY_DPI=96` keeps `dp()`/`sp()` at 96 dpi / density 1.0 because the
  hidden window reports dpi 0.
- **Expected runtime improvement**: effectively none. Subset: 23.02 s vs 23.06 s pytest time,
  33.61 s vs 33.57 s wall time. Full suite: 217.29 s vs 216.29 s pytest time (+0.5 %), 300.35 s
  vs 301 s wall time (§3.2). Headless mode is a determinism / background-run fix (no window to
  focus, minimize, or disappear behind others); the meaningful speedups are the sleep/fixture/
  Clock-teardown fixes in `docs/test-perf-audit.md`.
- **Fallback**: the current visible-window run (`pause_on_minimize=0` in conftest) remains valid
  if a future Kivy upgrade changes hidden-window behaviour — focus loss alone does not affect the
  suite and minimize with `pause_on_minimize=0` does not stall it (audit §5.2). On Linux CI keep
  the existing `xvfb-run -a -s "-screen 0 1280x720x24"` command.
- **Making it the default (optional follow-up, not applied here)**: the same settings can be set
  at the top of `GuiApp/tests/conftest.py` before any Kivy import (validated via an equivalent
  scratch pytest plugin: 28/28 passed in 22.93 s pytest / 33.33 s wall, 0/28 visible windows, no
  env vars):
  ```python
  import os
  os.environ.setdefault("KIVY_DPI", "96")
  from kivy.config import Config
  Config.set("graphics", "window_state", "hidden")
  Config.set("input", "wm_touch", "")
  Config.set("input", "wm_pen", "")
  ```
  Guard the hidden-window/input changes with `sys.platform == "win32"` if CI/Linux behaviour is
  not verified; the Linux CI path already runs headless under Xvfb.

### Rejected options (evidence in §2–§3)

- `SDL_VIDEODRIVER=dummy` / `offscreen`: Kivy's SDL2 window provider cannot create an OpenGL
  context (`RuntimeError: b'OpenGL support ... not available in current SDL video driver (dummy)'`
  / `b'offscreen not available'`); `Window` is `None`, so the suite cannot even be collected.
- `KIVY_GL_BACKEND=mock`: keeps a visible focused window, logs shader compile errors, and gives
  no speedup — only loss of GL coverage.
- Bare `KCFG_GRAPHICS_WINDOW_STATE=hidden`: fails 4/28 tests through the wm_pen teardown crash and
  zero-density scroll `ZeroDivisionError` described in §3.1; both companions above are required.
