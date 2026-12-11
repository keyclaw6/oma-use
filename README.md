# oma-use

**Fast, zero-dependency Computer Use CLI + Agent Skill for [Omarchy](https://omarchy.org) Linux (Hyprland + Wayland).**

Two flagship capabilities in one tiny Bash + `jq` toolkit (zero Python venvs, zero Rust builds, zero root, **zero MCP context-window tax**):

1. **Zero-Interruption Hidden Background Display (`oma-use bg`) + Native Omarchy Top-Bar Hover-Peek Widget:** Give background agents their **own Wayland display, own virtual mouse cursor, own keyboard, own clipboard, own private D-Bus + isolated AT-SPI2 accessibility bus, and isolated Chromium/Firefox profiles**. A native Omarchy Quickshell bar plugin (`0xkaitou.oma-use`) stays invisible when idle (0% CPU, zero polling) and lights up (`󱄄 2`) whenever a background agent is active — hover to open a **live-refreshing preview card** with quick **Pop Out / Clean / Stop** controls.
2. **20ms 1-Frame Atomic Tiling & Zero-Root Live Desktop Control (`oma-use`):** Inspect your live desktop in 1 call (`state`), execute complex multi-window rearranges in a single ~20ms `hyprctl --batch` compositor frame without stealing focus (`batch`), click/scroll/drag via native `zwlr_virtual_pointer_v1` with zero `ydotool`/sudo, overlay pixel grids (`shot --grid`), record persistent multi-turn 60fps videos (`record`), and search live Omarchy commands & Hyprland Lua bindings (`find`).

## Benchmark: Complex 8-Op Rearrange + Restore (16 Hyprland Ops)

| Method | Wall time | Compositor frames | Focus theft |
|---|---:|---:|---|
| Individual `hyprctl dispatch` agent turns | **2m 17s** (16 turns) | 16+ animated steps | Focus jumps every step |
| **`oma-use batch`** | **~20ms** (`23ms` forward, `18ms` back) | **1 atomic frame** | **Zero** (restores focus automatically) |

## Quick Install (Zero Sudo)

```bash
curl -fsSL https://raw.githubusercontent.com/keyclaw6/oma-use/main/install.sh | bash
```

Or from a local clone:

```bash
git clone https://github.com/keyclaw6/oma-use.git
cd oma-use
./install.sh
```

> **Note for `oma-use bg` (isolated hidden display):** Everything for live desktop control runs on 100% stock Omarchy packages (`hyprctl`, `jq`, `grim`, `wtype`, `wl-clipboard`, `systemd-run`). For `oma-use bg`, install `sway` (`omarchy pkg add sway`); optional interactive VNC viewing/takeover uses `wayvnc` + `tigervnc` (`vncviewer`), and XWayland Unicode typing uses `xdotool`.

Installs into `~/.local/bin/`, `~/.local/lib/oma-use/`, and `~/.agents/skills/oma-use/` (auto-symlinking into Claude Code, Codex, Gemini/Antigravity, and OpenCode skill directories). Never modifies `/usr/share/omarchy`. Uninstall anytime with `./uninstall.sh`.

## 1. Isolated Hidden Background Display (`oma-use bg`)

Your agent gets its own seat — **your physical cursor never moves, your keyboard focus never shifts, your clipboard stays untouched, and browsers never hijack your open tabs**:

```bash
# Start a hidden Wayland display (full-pixel borderless, eager XWayland, monitor-native or explicit size)
oma-use bg start --size 1920x1080
oma-use bg start --monitor DP-1 --disposable
oma-use bg --session agent2 start --size 1280x720
oma-use bg sessions
oma-use bg reap                                # clean up disposable sessions whose owner exited
oma-use bg claim run --label "task" -- <cmd>   # advisory OS-flock raw-input lock

# Launch any GUI app, TUI, X11/Wine app, or browser (Chromium/Firefox auto-get isolated profiles + AT-SPI2)
oma-use bg run --wait -- foot -e btop
oma-use bg run --wait -- chromium https://omarchy.org

# 1-frame atomic tiling inside the hidden display (zero touch to your live workspaces)
oma-use bg batch "swap 5 6" "resize 240 0 5" "layout splitv 6"
oma-use bg float toggle 5
oma-use bg fullscreen toggle 5

# Semantic in-window targeting, direct AT-SPI2 actions, reading & deterministic waits
oma-use bg tree                                # list clickable/editable elements [1..N] with exact global coords
oma-use bg read                                # dump visible text via AT-SPI2 (~40ms; --ocr fallback via tesseract)
oma-use bg wait --name "Manual" --timeout 10   # wait until UI element appears (or --title Q / --idle)
oma-use bg shot --som --out /tmp/som.png       # screenshot with numbered emerald [1..N] boxes + ref table
oma-use bg shot --grid 200 --out /tmp/grid.png # crisp pixel coordinate ruler overlay (PIL or stock magick)
oma-use bg click --ref 4                       # click element [4] directly from tree / --som
oma-use bg act --name "Apply"                  # pointer-free AT-SPI2 Action.do_action()
oma-use bg click --name "Get Omarchy"          # resolve & click by accessible name (optional --role button)
oma-use bg type --name "Search" --clear --enter "hyprland"

# Silent focus-safe VNC watching & interactive human takeover (wayvnc + vncviewer)
oma-use bg vnc start --json                    # loopback 127.0.0.1 wayvnc server
oma-use bg view start --mode watch             # silent read-only viewer on hidden agent workspace
oma-use bg view start --mode human             # interactive takeover (holds raw-input claim until closed)
oma-use bg view stop

# Agent's OWN cursor (zwlr_virtual_pointer_v1 — never touches your physical pointer)
oma-use bg move 640 400
oma-use bg click 640 400 --hold-ms 400         # --button right|middle, --double, --hold-ms for 3D canvas picking
oma-use bg scroll 3 640 400                   # +down / -up
oma-use bg drag 200 300 700 300 --steps 12

# Agent's OWN keyboard (real evdev XKB keymap — works in Blender, XWayland/Wine, GTK, Qt, Chromium) & clipboard
oma-use bg type "hello from hidden display"
oma-use bg key ctrl+s ctrl+l Return F3
oma-use bg clip set "isolated clip" && oma-use bg clip get

# Live 60fps screenshots & video recording of the hidden display while you work
oma-use bg shot --out /tmp/bg.png
oma-use bg record start --out ~/Videos/bg-demo.mp4
oma-use bg record stop --json

# Clean up windows or tear down the hidden display
oma-use bg clean
oma-use bg stop
```

## 2. Live Omarchy Desktop Control (`oma-use`)

### Observe (`state`, `windows`, `shot`)
```bash
oma-use state                                  # 1-call desktop snapshot (monitors, ws, windows+proc, layout, recording, cursor)
oma-use state --json
oma-use windows --workspace active --proc      # resolves terminal foreground commands (foot/kitty/ghostty)
oma-use shot --window 0x55a1... --scale 1280   # non-interactive grim PNG (no picker, no editor, no clipboard touch)
```

### 1-Frame Atomic Tiling (`batch`, `window`, `workspace`)
Dual-compatible with **Hyprland 0.57+ Lua (`hl.dsp.*`)** and **legacy `hyprctl dispatch`** syntax:

```bash
# Execute multiple swaps, splits, moves, and resizes in ONE compositor frame
oma-use batch \
  "swap l 0x55a1..." \
  "split 0x55a2..." \
  "move l 0x55a3..." \
  "resize 120 0 0x55a1..."

# Single-window & workspace control
oma-use window focus|split|move|swap|resize|float|fullscreen|close ...
oma-use workspace list|focus|layout|move-monitor ...
```

### Persistent Recording, Launch & Live Discovery (`record`, `launch`, `key`, `type`, `find`, `doctor`)
```bash
# Persistent screen recording via systemd-run --user (survives across agent tool turns)
oma-use record start && oma-use record stop --json

# Launch app/URL/TUI and block until its Hyprland window maps, returning its address
oma-use launch --url https://omarchy.org --wait --json

# Native Wayland input (zero root / zero ydotool — virtual pointer + send_key_state)
oma-use click 640 400                         # --button right|middle, --double
oma-use scroll 3 640 400                      # +down / -up
oma-use drag 200 300 700 300 --steps 12
oma-use key ctrl+r --window 0x55a1...
oma-use type --window 0x55a1... "hello"
oma-use shot --grid 200 --out /tmp/live-grid.png

# Live discovery over installed `omarchy commands --json` + default Hyprland Lua bindings
oma-use find screenrecord
oma-use doctor
```

## Upstream Compatibility

All `bin/omarchy-hyprland-window-*` helpers follow Omarchy's native `# omarchy:summary=` / `# omarchy:args=` / `# omarchy:examples=` metadata convention and pass `omarchy commands --check`.

## Testing

```bash
./test/run.sh
```

## License

[MIT](LICENSE)
