---
name: oma-use
description: >
  Fast, zero-dependency Computer Use CLI for Omarchy Linux (Hyprland + Wayland) with an isolated
  hidden background display (own cursor, own keyboard, own clipboard) and 1-frame atomic tiling.
  Use whenever the user asks to inspect or rearrange desktop windows, run/test GUI apps without
  interrupting them, take screenshots, record the screen across turns, or discover Omarchy commands.
---

# Omarchy Computer Use (`oma-use`)

Use `oma-use` instead of guessing raw `hyprctl dispatch` syntax or touching the user's live seat when running background GUI work.

## Golden Rule: Background Work Stays Hidden (`oma-use bg`)

When launching/testing GUI apps, clicking, typing, or browsing in the background, use **`oma-use bg`** — it runs an isolated headless Wayland display with its **own Wayland socket, own cursor, own keyboard, own clipboard, own private D-Bus, and isolated Chromium profile**. The user's physical cursor, keyboard focus, and clipboard are NEVER touched.

```bash
oma-use bg [--session NAME] start [--size 1920x1080 | --monitor DP-1] [--gaps] [--disposable]
oma-use bg sessions [--json]                           # list all active hidden desktop sessions
oma-use bg reap [--json]                               # stop & delete disposable sessions whose owner exited
oma-use bg claim run --label "task" -- <cmd...>        # advisory OS-flock raw-input ownership claim
oma-use bg run --wait -- foot -e btop                  # Chromium/Brave get an isolated profile + AT-SPI2; XWayland is ready eagerly
oma-use bg windows [--json]
oma-use bg batch "swap 5 6" "resize 200 0 5" "layout splitv 6"   # 1-frame atomic tiling inside bg
oma-use bg split|move|swap|resize|float|fullscreen|layout ...

# Semantic in-window targeting, direct AT-SPI2 actions, reading & waiting:
oma-use bg tree [--window QUERY] [--all] [--json]
oma-use bg read [--window QUERY] [--ocr] [--json]                # dump visible text via AT-SPI2 (~40ms) or --ocr fallback
oma-use bg wait (--name Q | --title Q | --idle) [--timeout 10]   # wait deterministically for UI/title/frame settle
oma-use bg shot --som [--window QUERY] [--out FILE] [--json]     # numbered [1..N] boxes + ref table
oma-use bg shot --grid [200] [--out FILE]                        # pixel coordinate ruler overlay (PIL or magick)
oma-use bg click --ref 4 [--double] [--hold-ms 400] [--semantic] # click [4], hold-click (3D canvas), or semantic AT-SPI2 action
oma-use bg act --name "Apply" [--role button]                    # pointer-free AT-SPI2 Action.do_action()
oma-use bg click --name "Install" [--role button]                # find & click by accessible name
oma-use bg type --name "Search" --clear --enter "hyprland"       # real evdev keyboard (Wayland & XWayland + Unicode)

# Direct coordinates, keyboard, clipboard, viewing & human takeover:
oma-use bg click 640 400 [--button right] [--double] [--hold-ms 400]
oma-use bg move 640 400                        # cursor move (or `move left <id>` for window move)
oma-use bg scroll 3 [640 400]                  # +down / -up
oma-use bg drag 200 300 700 300 [--steps 12]
oma-use bg type "hello"
oma-use bg key ctrl+s Return F3                # real evdev keymap (works in Blender, GTK, Qt, Chromium, XWayland)
oma-use bg clip set "text" && oma-use bg clip get
oma-use bg vnc start|stop|status [--port PORT] [--view-only]     # loopback wayvnc server on 127.0.0.1
oma-use bg view start|stop|status [--mode watch|human] [--workspace auto|N] [--monitor DP-1]
                                               # silent focus-safe VNC viewer (human mode holds raw-input claim)
oma-use bg peek [start|stop|status] [--size 480x360] [--workspace auto|N]
oma-use bg record start [--out FILE] && oma-use bg record stop --json
oma-use bg clean                               # close all bg windows
oma-use bg stop
```

## Live Desktop Control (Fast 2-Turn Workflow)

When the user asks to inspect or rearrange their **live** Hyprland workspace:

1. **Observe in 1 call (<120ms, no screenshot needed unless reading visual content inside panes):**
   ```bash
   oma-use state                               # monitors, active workspace, windows + --proc, layout, recording, cursor
   ```
2. **Rearrange atomically in 1 compositor frame (~20ms, restores user focus automatically):**
   ```bash
   oma-use batch "split 0x..." "move l 0x..." "swap d 0x..." && oma-use windows --workspace active
   ```

## Full Live Command Reference

```bash
oma-use windows [--workspace ID|active] [--proc] [--json]
oma-use window focus|split|move|swap|resize|float|fullscreen|close ...
oma-use workspace list|focus|layout|move-monitor ...
oma-use shot [--monitor NAME|--window ADDR|--region X,Y,W,H] [--grid [200]] [--scale 1920] [--out FILE] [--json]
oma-use record start [--monitor NAME] [--out FILE] [--audio] [--mic] [--json]
oma-use record status [--json] && oma-use record stop [--json]
oma-use launch [--url|--tui|--app] [--wait] [--timeout 10] [--json] <target>
oma-use click <x> <y> [--button right] [--double]  # zero-root Wayland virtual pointer (only when user asks)
oma-use scroll <notches> [x y]
oma-use drag <x1> <y1> <x2> <y2> [--steps 12]
oma-use key <combo> [--window ADDR]            # send_key_state down/up (no stuck keys)
oma-use type [--window ADDR] <text>
oma-use find <query> [--json]                  # searches live `omarchy commands --json` + Hyprland Lua bindings
oma-use doctor [--json]
```

## Rules
- **Never pop any visual preview, image viewer, or QA window over the user's live desktop** — including `omarchy agent look plugin/app/theme` (which flashes a floating window on live Hyprland even with `no_initial_focus`), `imv`, `mpv`, `omaview`, or browser previews. Do all visual inspection, app/UI review, and screenshot QA inside `oma-use bg` (or by reading PNG files directly without opening a window on the user's workspace).
- Never run `ydotool` or send clicks/typing to the user's live desktop unless explicitly asked — use `oma-use bg` for background GUI work.
- Never run raw `omarchy screenrecord` across multiple tool calls — use `oma-use record start` / `stop` (or `oma-use bg record`).
- Never read the user's live clipboard (`oma-use clip get`) unless explicitly asked.
- For any stock Omarchy command not listed here, run `oma-use find <keyword>` first.
