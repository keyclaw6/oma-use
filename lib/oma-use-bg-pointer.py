#!/usr/bin/env python3
"""Minimal zero-dependency Wayland zwlr_virtual_pointer_v1 helper for oma-use bg.

Speaks directly to the isolated hidden display's Wayland socket (never the user's
live compositor, never uinput/ydotool). Provides keepalive, click, move, scroll,
and smooth drag using pure Python stdlib.
"""

import argparse
import os
import select
import signal
import socket
import struct
import sys
import time

BTN_CODES = {
    "left": 0x110,    # BTN_LEFT
    "right": 0x111,   # BTN_RIGHT
    "middle": 0x112,  # BTN_MIDDLE
}


def wl_string(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    pad = (4 - (len(raw) % 4)) % 4
    return struct.pack("<I", len(raw)) + raw + (b"\x00" * pad)


def wl_msg(obj_id: int, opcode: int, payload: bytes = b"") -> bytes:
    size = 8 + len(payload)
    return struct.pack("<II", obj_id, (size << 16) | opcode) + payload


def wl_fixed(val: float) -> int:
    return int(round(val * 256.0))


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


def connect_virtual_pointer(sock_path: str):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock_path)
    # wl_display(1)::get_registry(op=1)->2 + wl_display(1)::sync(op=0)->3
    s.sendall(wl_msg(1, 1, struct.pack("<I", 2)) + wl_msg(1, 0, struct.pack("<I", 3)))
    s.settimeout(1.5)
    buf = b""
    done = False
    while not done:
        chunk = s.recv(8192)
        if not chunk:
            break
        buf += chunk
        # wl_callback(3)::done(op=0) marks end of initial registry burst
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

    mgr = next(((n, v) for n, i, v in wl_parse_globals(buf) if i == "zwlr_virtual_pointer_manager_v1"), None)
    if not mgr:
        s.close()
        raise RuntimeError("compositor does not advertise zwlr_virtual_pointer_manager_v1")

    # wl_registry(2)::bind(op=0) -> id=4 (manager), then create_virtual_pointer(op=0, seat=0) -> id=5
    ver = min(mgr[1], 2)
    bind_payload = struct.pack("<I", mgr[0]) + wl_string("zwlr_virtual_pointer_manager_v1") + struct.pack("<II", ver, 4)
    create_payload = struct.pack("<II", 0, 5)  # seat=NULL(0), new_id=5
    s.sendall(wl_msg(2, 0, bind_payload) + wl_msg(4, 0, create_payload))
    return s, 5


def now_ms() -> int:
    return int(time.monotonic() * 1000) & 0xFFFFFFFF


def vp_motion_abs(vp_id: int, x: int, y: int, width: int, height: int) -> bytes:
    # zwlr_virtual_pointer_v1::motion_absolute(op=1): time, x, y, x_extent, y_extent
    return wl_msg(vp_id, 1, struct.pack("<IIIII", now_ms(), max(0, x), max(0, y), max(1, width), max(1, height)))


def vp_button(vp_id: int, code: int, pressed: bool) -> bytes:
    # zwlr_virtual_pointer_v1::button(op=2): time, button, state (1=pressed, 0=released)
    return wl_msg(vp_id, 2, struct.pack("<III", now_ms(), code, 1 if pressed else 0))


def vp_frame(vp_id: int) -> bytes:
    # zwlr_virtual_pointer_v1::frame(op=4)
    return wl_msg(vp_id, 4)


def vp_scroll(vp_id: int, notches: int) -> bytes:
    # axis_source(op=5, 0=wheel), axis_discrete(op=7, time, axis=0, value=fixed, discrete=step), frame(op=4)
    out = bytearray()
    step = 1 if notches > 0 else -1
    for _ in range(abs(notches)):
        t = now_ms()
        out += wl_msg(vp_id, 5, struct.pack("<I", 0))
        out += wl_msg(vp_id, 7, struct.pack("<IIii", t, 0, wl_fixed(15.0 * step), step))
        out += vp_frame(vp_id)
    return bytes(out)


def roundtrip(s: socket.socket, cb_id: int):
    s.sendall(wl_msg(1, 0, struct.pack("<I", cb_id)))
    s.settimeout(1.0)
    try:
        while True:
            r, _, _ = select.select([s], [], [], 0.25)
            if not r:
                break
            data = s.recv(4096)
            if not data:
                break
            if struct.pack("<II", cb_id, (12 << 16) | 0) in data:
                break
    except OSError:
        pass


def socket_path() -> str:
    rt = os.environ.get("XDG_RUNTIME_DIR", "")
    wd = os.environ.get("WAYLAND_DISPLAY", "")
    if not rt or not wd:
        raise RuntimeError("XDG_RUNTIME_DIR and WAYLAND_DISPLAY must be set")
    return wd if os.path.isabs(wd) else os.path.join(rt, wd)


def main():
    p = argparse.ArgumentParser(description="Wayland virtual pointer helper for oma-use bg")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("keepalive")

    pm = sub.add_parser("move")
    pm.add_argument("x", type=int)
    pm.add_argument("y", type=int)
    pm.add_argument("--width", type=int, required=True)
    pm.add_argument("--height", type=int, required=True)

    pc = sub.add_parser("click")
    pc.add_argument("x", type=int)
    pc.add_argument("y", type=int)
    pc.add_argument("--width", type=int, required=True)
    pc.add_argument("--height", type=int, required=True)
    pc.add_argument("--button", choices=sorted(BTN_CODES.keys()), default="left")
    pc.add_argument("--double", action="store_true")
    pc.add_argument("--hold-ms", type=int, default=25)

    ps = sub.add_parser("scroll")
    ps.add_argument("notches", type=int)
    ps.add_argument("--x", type=int, default=None)
    ps.add_argument("--y", type=int, default=None)
    ps.add_argument("--width", type=int, default=1920)
    ps.add_argument("--height", type=int, default=1080)

    pd = sub.add_parser("drag")
    pd.add_argument("x1", type=int)
    pd.add_argument("y1", type=int)
    pd.add_argument("x2", type=int)
    pd.add_argument("y2", type=int)
    pd.add_argument("--width", type=int, required=True)
    pd.add_argument("--height", type=int, required=True)
    pd.add_argument("--steps", type=int, default=12)
    pd.add_argument("--button", choices=sorted(BTN_CODES.keys()), default="left")

    args = p.parse_args()
    s, vp = connect_virtual_pointer(socket_path())
    # Wayland requires contiguous client object IDs (1..5 already allocated)
    next_id = 6

    def sync():
        nonlocal next_id
        roundtrip(s, next_id)
        next_id += 1

    try:
        if args.cmd == "keepalive":
            stop = False

            def _stop(_sig, _frm):
                nonlocal stop
                stop = True

            signal.signal(signal.SIGTERM, _stop)
            signal.signal(signal.SIGINT, _stop)
            sync()
            while not stop:
                r, _, _ = select.select([s], [], [], 1.0)
                if r:
                    if not s.recv(4096):
                        break
        elif args.cmd == "move":
            s.sendall(vp_motion_abs(vp, args.x, args.y, args.width, args.height) + vp_frame(vp))
            sync()
        elif args.cmd == "click":
            code = BTN_CODES[args.button]
            # Slight pre-move ensures apps register enter/hover before button press
            s.sendall(vp_motion_abs(vp, max(0, args.x - 1), args.y, args.width, args.height) + vp_frame(vp))
            s.sendall(vp_motion_abs(vp, args.x, args.y, args.width, args.height) + vp_frame(vp))
            sync()
            count = 2 if args.double else 1
            hold_s = max(0.001, args.hold_ms / 1000.0)
            for i in range(count):
                s.sendall(vp_button(vp, code, True) + vp_frame(vp))
                sync()
                time.sleep(hold_s)
                s.sendall(vp_button(vp, code, False) + vp_frame(vp))
                sync()
                if i + 1 < count:
                    time.sleep(0.05)
        elif args.cmd == "scroll":
            if args.x is not None and args.y is not None:
                s.sendall(vp_motion_abs(vp, args.x, args.y, args.width, args.height) + vp_frame(vp))
            s.sendall(vp_scroll(vp, args.notches))
            sync()
        elif args.cmd == "drag":
            code = BTN_CODES[args.button]
            steps = max(2, args.steps)
            s.sendall(vp_motion_abs(vp, args.x1, args.y1, args.width, args.height) + vp_frame(vp))
            sync()
            s.sendall(vp_button(vp, code, True) + vp_frame(vp))
            sync()
            for i in range(1, steps + 1):
                xi = int(round(args.x1 + (args.x2 - args.x1) * (i / steps)))
                yi = int(round(args.y1 + (args.y2 - args.y1) * (i / steps)))
                s.sendall(vp_motion_abs(vp, xi, yi, args.width, args.height) + vp_frame(vp))
                time.sleep(0.016)
            s.sendall(vp_button(vp, code, False) + vp_frame(vp))
            sync()
    finally:
        s.close()


if __name__ == "__main__":
    main()
