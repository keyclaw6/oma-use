#!/usr/bin/env python3
"""Native Wayland zwp_virtual_keyboard_v1 helper with a real standard evdev XKB keymap.

Unlike `wtype` (which uploads a synthetic sequential keymap starting at keycode 1 that breaks
evdev-aware apps like Blender and is ignored by XWayland), this helper compiles a real
standard `evdev` pc105 XKB keymap via `libxkbcommon.so.0` and sends genuine Linux evdev
keycodes + Wayland modifier masks.

For non-ASCII text (e.g. Danish æøå):
- On native Wayland windows, falls back to `wtype` for non-ASCII runs.
- On XWayland windows, routes non-ASCII runs through `xdotool` on the isolated X11 display.
"""

import argparse
import ctypes
import os
import select
import shutil
import socket
import struct
import subprocess
import sys
import time

# Standard Linux input-event-codes.h evdev keycodes (matching XKB evdev pc105 US layout)
MOD_KEYS = {
    "shift": (42, 0x01),       # KEY_LEFTSHIFT, Shift mask
    "ctrl": (29, 0x04),        # KEY_LEFTCTRL, Control mask
    "control": (29, 0x04),
    "alt": (56, 0x08),         # KEY_LEFTALT, Mod1 mask
    "super": (125, 0x40),      # KEY_LEFTMETA, Mod4 mask
    "meta": (125, 0x40),
    "logo": (125, 0x40),
}

# Special / named keys (case-insensitive lookup via lower())
NAMED_KEYS = {
    "escape": 1, "esc": 1,
    "backspace": 14,
    "tab": 15,
    "return": 28, "enter": 28, "kp_enter": 96,
    "space": 57,
    "capslock": 58, "caps_lock": 58,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    "print": 99, "sysrq": 99,
    "home": 102,
    "up": 103,
    "page_up": 104, "prior": 104, "pageup": 104,
    "left": 105,
    "right": 106,
    "end": 107,
    "down": 108,
    "page_down": 109, "next": 109, "pagedown": 109,
    "insert": 110,
    "delete": 111, "del": 111,
    "menu": 127,
    "control_l": 29, "control_r": 97,
    "shift_l": 42, "shift_r": 54,
    "alt_l": 56, "alt_r": 100,
    "super_l": 125, "super_r": 126,
    "minus": 12, "equal": 13, "bracketleft": 26, "bracketright": 27,
    "semicolon": 39, "apostrophe": 40, "grave": 41, "backslash": 43,
    "comma": 51, "period": 52, "slash": 53,
    "plus": (13, True), "underscore": (12, True),
}

# ASCII character -> (evdev_keycode, needs_shift) for standard US pc105 layout
CHAR_MAP: dict[str, tuple[int, bool]] = {
    "1": (2, False), "!": (2, True),
    "2": (3, False), "@": (3, True),
    "3": (4, False), "#": (4, True),
    "4": (5, False), "$": (5, True),
    "5": (6, False), "%": (6, True),
    "6": (7, False), "^": (7, True),
    "7": (8, False), "&": (8, True),
    "8": (9, False), "*": (9, True),
    "9": (10, False), "(": (10, True),
    "0": (11, False), ")": (11, True),
    "-": (12, False), "_": (12, True),
    "=": (13, False), "+": (13, True),
    "\t": (15, False),
    "q": (16, False), "Q": (16, True),
    "w": (17, False), "W": (17, True),
    "e": (18, False), "E": (18, True),
    "r": (19, False), "R": (19, True),
    "t": (20, False), "T": (20, True),
    "y": (21, False), "Y": (21, True),
    "u": (22, False), "U": (22, True),
    "i": (23, False), "I": (23, True),
    "o": (24, False), "O": (24, True),
    "p": (25, False), "P": (25, True),
    "[": (26, False), "{": (26, True),
    "]": (27, False), "}": (27, True),
    "\n": (28, False), "\r": (28, False),
    "a": (30, False), "A": (30, True),
    "s": (31, False), "S": (31, True),
    "d": (32, False), "D": (32, True),
    "f": (33, False), "F": (33, True),
    "g": (34, False), "G": (34, True),
    "h": (35, False), "H": (35, True),
    "j": (36, False), "J": (36, True),
    "k": (37, False), "K": (37, True),
    "l": (38, False), "L": (38, True),
    ";": (39, False), ":": (39, True),
    "'": (40, False), '"': (40, True),
    "`": (41, False), "~": (41, True),
    "\\": (43, False), "|": (43, True),
    "z": (44, False), "Z": (44, True),
    "x": (45, False), "X": (45, True),
    "c": (46, False), "C": (46, True),
    "v": (47, False), "V": (47, True),
    "b": (48, False), "B": (48, True),
    "n": (49, False), "N": (49, True),
    "m": (50, False), "M": (50, True),
    ",": (51, False), "<": (51, True),
    ".": (52, False), ">": (52, True),
    "/": (53, False), "?": (53, True),
    " ": (57, False),
}


def build_xkb_keymap(layout: str = "us") -> bytes:
    xkb = ctypes.CDLL("libxkbcommon.so.0")
    xkb.xkb_context_new.argtypes = [ctypes.c_int]
    xkb.xkb_context_new.restype = ctypes.c_void_p
    xkb.xkb_context_unref.argtypes = [ctypes.c_void_p]

    class RuleNames(ctypes.Structure):
        _fields_ = [
            ("rules", ctypes.c_char_p),
            ("model", ctypes.c_char_p),
            ("layout", ctypes.c_char_p),
            ("variant", ctypes.c_char_p),
            ("options", ctypes.c_char_p),
        ]

    xkb.xkb_keymap_new_from_names.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(RuleNames),
        ctypes.c_int,
    ]
    xkb.xkb_keymap_new_from_names.restype = ctypes.c_void_p
    xkb.xkb_keymap_get_as_string.argtypes = [ctypes.c_void_p, ctypes.c_int]
    xkb.xkb_keymap_get_as_string.restype = ctypes.c_char_p
    xkb.xkb_keymap_unref.argtypes = [ctypes.c_void_p]

    ctx = xkb.xkb_context_new(0)
    if not ctx:
        raise RuntimeError("xkb_context_new failed")
    try:
        names = RuleNames(b"evdev", b"pc105", layout.encode("ascii"), b"", b"")
        km = xkb.xkb_keymap_new_from_names(ctx, ctypes.byref(names), 0)
        if not km:
            raise RuntimeError(f"xkb_keymap_new_from_names({layout}) failed")
        try:
            raw = xkb.xkb_keymap_get_as_string(km, 1)  # XKB_KEYMAP_FORMAT_TEXT_V1
            if not raw:
                raise RuntimeError("xkb_keymap_get_as_string returned NULL")
            return raw + b"\x00"
        finally:
            xkb.xkb_keymap_unref(km)
    finally:
        xkb.xkb_context_unref(ctx)


def wl_string(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    pad = (4 - (len(raw) % 4)) % 4
    return struct.pack("<I", len(raw)) + raw + (b"\x00" * pad)


def wl_msg(obj_id: int, opcode: int, payload: bytes = b"") -> bytes:
    size = 8 + len(payload)
    return struct.pack("<II", obj_id, (size << 16) | opcode) + payload


def wl_parse_globals(buf: bytes):
    out = []
    pos = 0
    n = len(buf)
    while pos + 8 <= n:
        obj_id, word = struct.unpack_from("<II", buf, pos)
        size = word >> 16
        op = word & 0xFFFF
        if size < 8 or pos + size > n:
            break
        if obj_id == 2 and op == 0 and size >= 16:
            name, slen = struct.unpack_from("<II", buf, pos + 8)
            if 1 <= slen <= size - 16:
                iface = buf[pos + 16 : pos + 16 + slen - 1].decode("utf-8", "ignore")
                pad = (4 - (slen % 4)) % 4
                ver_off = pos + 16 + slen + pad
                if ver_off + 4 <= pos + size:
                    ver = struct.unpack_from("<I", buf, ver_off)[0]
                    out.append((name, iface, ver))
        pos += size
    return out


def now_ms() -> int:
    return int(time.monotonic() * 1000) & 0xFFFFFFFF


def socket_path() -> str:
    rt = os.environ.get("XDG_RUNTIME_DIR", "")
    wd = os.environ.get("WAYLAND_DISPLAY", "")
    if not rt or not wd:
        raise RuntimeError("XDG_RUNTIME_DIR and WAYLAND_DISPLAY must be set")
    return wd if os.path.isabs(wd) else os.path.join(rt, wd)


class VirtualKeyboard:
    def __init__(self, sock_path: str, layout: str = "us"):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(sock_path)
        self.s.sendall(
            wl_msg(1, 1, struct.pack("<I", 2)) + wl_msg(1, 0, struct.pack("<I", 3))
        )
        self.s.settimeout(1.5)
        buf = b""
        done = False
        while not done:
            chunk = self.s.recv(8192)
            if not chunk:
                break
            buf += chunk
            pos = 0
            while pos + 8 <= len(buf):
                oid, word = struct.unpack_from("<II", buf, pos)
                sz = word >> 16
                op = word & 0xFFFF
                if sz < 8 or pos + sz > len(buf):
                    break
                if oid == 3 and op == 0:
                    done = True
                pos += sz

        globs = wl_parse_globals(buf)
        seat = next(((n, v) for n, i, v in globs if i == "wl_seat"), None)
        mgr = next(
            ((n, v) for n, i, v in globs if i == "zwp_virtual_keyboard_manager_v1"),
            None,
        )
        if not seat or not mgr:
            self.s.close()
            raise RuntimeError("compositor missing wl_seat or zwp_virtual_keyboard_manager_v1")

        self.vk_id = 6
        self.next_id = 7
        self.depressed_mods = 0
        self.held_mod_codes: list[int] = []

        self.s.sendall(
            wl_msg(
                2,
                0,
                struct.pack("<I", seat[0])
                + wl_string("wl_seat")
                + struct.pack("<II", min(seat[1], 7), 4),
            )
            + wl_msg(
                2,
                0,
                struct.pack("<I", mgr[0])
                + wl_string("zwp_virtual_keyboard_manager_v1")
                + struct.pack("<II", 1, 5),
            )
            + wl_msg(5, 0, struct.pack("<II", 4, self.vk_id))
        )

        km = build_xkb_keymap(layout)
        fd = os.memfd_create("oma-use-xkb")
        try:
            os.write(fd, km)
            os.lseek(fd, 0, os.SEEK_SET)
            msg = wl_msg(self.vk_id, 0, struct.pack("<II", 1, len(km)))
            self.s.sendmsg(
                [msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", fd))]
            )
        finally:
            os.close(fd)
        self.sync()
        # Let the compositor and focused client finish installing the XKB keymap
        time.sleep(0.04)

    def sync(self):
        cb_id = self.next_id
        self.next_id += 1
        self.s.sendall(wl_msg(1, 0, struct.pack("<I", cb_id)))
        self.s.settimeout(1.0)
        try:
            while True:
                r, _, _ = select.select([self.s], [], [], 0.25)
                if not r:
                    break
                data = self.s.recv(4096)
                if not data or struct.pack("<II", cb_id, (12 << 16) | 0) in data:
                    break
        except OSError:
            pass

    def send_key(self, code: int, pressed: bool):
        self.s.sendall(
            wl_msg(self.vk_id, 1, struct.pack("<III", now_ms(), code, 1 if pressed else 0))
        )

    def send_mods(self, depressed: int):
        self.depressed_mods = depressed
        self.s.sendall(
            wl_msg(self.vk_id, 2, struct.pack("<IIII", depressed, 0, 0, 0))
        )

    def release_all_mods(self):
        for code in reversed(self.held_mod_codes):
            try:
                self.send_key(code, False)
            except OSError:
                pass
        self.held_mod_codes.clear()
        if self.depressed_mods:
            try:
                self.send_mods(0)
                self.sync()
            except OSError:
                pass

    def press_combo(self, mods: list[tuple[int, int]], keycode: int, hold_ms: int = 25):
        mask = 0
        try:
            for mcode, mmask in mods:
                self.send_key(mcode, True)
                self.held_mod_codes.append(mcode)
                mask |= mmask
            if mask:
                self.send_mods(mask)
                self.sync()
                time.sleep(max(0.015, hold_ms / 1000.0))

            self.send_key(keycode, True)
            self.sync()
            time.sleep(max(0.015, hold_ms / 1000.0))
            self.send_key(keycode, False)
            self.sync()

            if mask:
                time.sleep(0.015)
                self.release_all_mods()
        finally:
            if self.held_mod_codes or self.depressed_mods:
                self.release_all_mods()

    def type_ascii(self, text: str, delay_ms: int = 8):
        shift_code, shift_mask = MOD_KEYS["shift"]
        delay_s = max(0.002, delay_ms / 1000.0)
        shift_held = False
        try:
            for ch in text:
                entry = CHAR_MAP.get(ch)
                if entry is None:
                    continue
                code, need_shift = entry
                if need_shift and not shift_held:
                    self.send_key(shift_code, True)
                    self.held_mod_codes.append(shift_code)
                    self.send_mods(shift_mask)
                    self.sync()
                    time.sleep(0.012)
                    shift_held = True
                elif not need_shift and shift_held:
                    self.release_all_mods()
                    time.sleep(0.008)
                    shift_held = False
                self.send_key(code, True)
                self.sync()
                time.sleep(delay_s)
                self.send_key(code, False)
                self.sync()
                time.sleep(delay_s)
        finally:
            if shift_held or self.held_mod_codes or self.depressed_mods:
                self.release_all_mods()

    def close(self):
        try:
            self.release_all_mods()
        finally:
            self.s.close()


def parse_combo(combo: str) -> tuple[list[tuple[int, int]], int]:
    parts = [p for p in combo.split("+") if p != ""]
    if combo.endswith("+") and not parts:
        parts = ["+"]
    elif combo.endswith("+"):
        parts.append("+")
    if not parts:
        raise ValueError(f"Empty key combo: {combo!r}")

    mods: list[tuple[int, int]] = []
    seen_codes: set[int] = set()
    for raw_mod in parts[:-1]:
        m = MOD_KEYS.get(raw_mod.lower())
        if not m:
            raise ValueError(f"Unknown modifier {raw_mod!r} in combo {combo!r}")
        if m[0] not in seen_codes:
            mods.append(m)
            seen_codes.add(m[0])

    key_tok = parts[-1]
    low = key_tok.lower()
    if low in NAMED_KEYS:
        val = NAMED_KEYS[low]
        if isinstance(val, tuple):
            keycode, need_shift = val
            if need_shift and MOD_KEYS["shift"][0] not in seen_codes:
                mods.append(MOD_KEYS["shift"])
            return mods, keycode
        return mods, val

    if len(key_tok) == 1 and key_tok in CHAR_MAP:
        keycode, need_shift = CHAR_MAP[key_tok]
        if need_shift and MOD_KEYS["shift"][0] not in seen_codes:
            mods.append(MOD_KEYS["shift"])
        return mods, keycode

    if len(key_tok) == 1 and low in CHAR_MAP:
        keycode, _ = CHAR_MAP[low]
        return mods, keycode

    raise ValueError(f"Unsupported key {key_tok!r} in combo {combo!r}")


def send_non_ascii_run(run: str, shell: str, x11_display: str):
    if shell == "xwayland":
        if not x11_display:
            raise RuntimeError(
                f"Cannot type non-ASCII text {run!r} into XWayland window: missing isolated X11 DISPLAY"
            )
        if not shutil.which("xdotool"):
            raise RuntimeError(
                f"Cannot type non-ASCII text {run!r} into XWayland window: 'xdotool' is required"
            )
        env = os.environ.copy()
        env["DISPLAY"] = x11_display
        subprocess.run(
            ["xdotool", "type", "--delay", "12", "--", run],
            env=env,
            check=True,
        )
        return
    if shutil.which("wtype"):
        subprocess.run(["wtype", "-s", "40", "-d", "4", "--", run], check=True)
        return
    raise RuntimeError(
        f"Cannot type non-ASCII text {run!r}: wtype is required for Wayland Unicode input"
    )


def split_ascii_runs(text: str) -> list[tuple[bool, str]]:
    """Split text into contiguous (is_ascii_mapped, segment) runs."""
    runs: list[tuple[bool, str]] = []
    for ch in text:
        mapped = ch in CHAR_MAP
        if runs and runs[-1][0] == mapped:
            runs[-1] = (mapped, runs[-1][1] + ch)
        else:
            runs.append((mapped, ch))
    return runs


def main():
    ap = argparse.ArgumentParser(description="Real-evdev Wayland virtual keyboard helper for oma-use bg")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pk = sub.add_parser("key")
    pk.add_argument("combos", nargs="+")
    pk.add_argument("--hold-ms", type=int, default=25)

    pt = sub.add_parser("type")
    pt.add_argument("--delay-ms", type=int, default=8)
    pt.add_argument("--shell", default="xdg_shell")
    pt.add_argument("--x11-display", default="")
    pt.add_argument("text")

    args = ap.parse_args()

    if args.cmd == "key":
        parsed = [parse_combo(c) for c in args.combos]
        vk = VirtualKeyboard(socket_path())
        try:
            for i, (mods, keycode) in enumerate(parsed):
                vk.press_combo(mods, keycode, hold_ms=args.hold_ms)
                if i + 1 < len(parsed):
                    time.sleep(0.03)
        finally:
            vk.close()
        return

    if args.cmd == "type":
        runs = split_ascii_runs(args.text)
        has_ascii = any(is_ascii for is_ascii, _ in runs)
        vk = VirtualKeyboard(socket_path()) if has_ascii else None
        try:
            for is_ascii, seg in runs:
                if is_ascii and vk is not None:
                    vk.type_ascii(seg, delay_ms=args.delay_ms)
                else:
                    if vk is not None:
                        vk.sync()
                    send_non_ascii_run(seg, args.shell, args.x11_display)
        finally:
            if vk is not None:
                vk.close()


if __name__ == "__main__":
    main()
