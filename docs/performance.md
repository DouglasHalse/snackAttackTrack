# Application performance benchmark

`scripts/perf_bench.py` measures the real application:

- **Startup** in phases: Kivy import, app import, app construct + DB, build + first frame.
- **Every screen transition** (39 steps covering all 21 screens) with frame pacing and Python work per transition.
- **Idle cost** of each screen: Kivy Clock work and scheduled events while the screen sits untouched.

Each run is a separate process with its own freshly seeded database and settings file in a temp directory, so runs do not share state and a stuck or crashed run cannot poison the others.

## Run

```shell
venv\Scripts\python.exe scripts\perf_bench.py
# Linux / Raspberry Pi
venv/bin/python scripts/perf_bench.py
```

Prints a summary and writes `perf-results/perf.json` (`perf-results/` is gitignored).

| Option | Default | Meaning |
|---|---|---|
| `--runs N` | 3 | Independent process runs; the summary reports medians |
| `--out PATH` | `perf-results/perf.json` | Where the JSON result is written |
| `--profile` | off | Adds one separate cProfile run for hotspot attribution |
| `--idle-seconds S` | 0.25 | Idle sample per arrived screen |
| `--settle-frames N` | 2 | Extra frames waited after the transition completes |
| `--jank-ms MS` | 33.0 | Frame-gap threshold for `jank_frames` |
| `--width/--height` | 800 / 480 | Window size (matches the Pi touchscreen) |

One run takes roughly 25 s (39 transitions, ~0.7 s each including the 0.4 s slide animation and idle sample).

## Metrics

| Metric | Definition |
|---|---|
| `trigger_ms` | Wall time of the synchronous trigger call (tap handler / `transitionToScreen`). Screen `on_pre_enter` work that runs synchronously lands here. |
| `wall_ms` | Trigger to transition finished + settle frames. Includes the 0.4 s slide transition (`CanvasSlideTransition`). |
| `work_ms` | Wall time spent inside Kivy Clock per-frame processing (`Clock.post_idle` and `Clock.tick_draw`: scheduled callbacks, animations, triggers). Window GL drawing is excluded. |
| `frames`, `median_gap_ms`, `max_gap_ms` | Frame intervals sampled by a per-frame Clock probe while the transition runs. Pacing follows the display/GL swap (60 Hz on the Pi, the desktop's refresh otherwise). |
| `jank_frames` | Frames with an interval above `--jank-ms` (33 ms = two missed 60 Hz frames). |
| `idle_work_ms_per_s` | Clock work per second during the idle sample taken after the screen settles. |
| `idle_clock_events` | Scheduled Kivy Clock events present during the idle sample (overflowing `AutoScrollingLabel` intervals, timers, triggers). |
| `idle_frames` | Frames ticked during the idle sample. |

The frame probe is scheduled only while a transition is measured and removed before the idle sample, so idle numbers reflect the application's own callbacks. CPU time from the OS is not reported: Windows quantizes it to ~15.6 ms, which is coarser than the events being measured.

## Compare two results

```shell
venv\Scripts\python.exe scripts\perf_bench.py perf-results/before.json perf-results/after.json
```

Both files must come from the same machine and settings. The comparison reports startup deltas and transition metrics that changed beyond noise. `*` marks a change larger than `max(before run spread, after run spread, 5% of before, metric floor)`. At least 2 runs per side are required; with 1 run the numbers are printed without significance marks.

Typical A/B flow:

```shell
venv\Scripts\python.exe scripts\perf_bench.py --out perf-results/before.json
# edit code
venv\Scripts\python.exe scripts\perf_bench.py --out perf-results/after.json
venv\Scripts\python.exe scripts\perf_bench.py perf-results/before.json perf-results/after.json
```

## Profile hotspots

```shell
venv\Scripts\python.exe scripts\perf_bench.py --profile --out perf-results/after.json
```

The profile run runs cProfile around each transition and stores the top 12 functions by `tottime` per transition under `"profile"` in the JSON. cProfile inflates timings, so use the profile run only for attribution; timing metrics come from the unprofiled runs. Event-loop waits (selector/overlapped I/O) are filtered out.

## Dataset and fixed test conditions

- 24 patrons with mixed name lengths (several overflow the login tiles and table cells), 16 snacks, 6 transactions per patron, 3 added-snack and 2 lost-snack records. Deterministic; no randomness or clock-dependent values.
- Payment number is preconfigured so the top-up screens are reachable; auto-logout and go-to-splash timers are disabled so long runs cannot log the user out.
- On Windows the window is hidden using the same Kivy config as the GUI test suite; on Linux it opens a normal window.
- Only compare results from the same machine, display and window size. Absolute numbers on a desktop are not Raspberry Pi numbers; run the script on the Pi for target figures (use `xvfb-run -a` when no display is attached).
