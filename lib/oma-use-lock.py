#!/usr/bin/env python3
"""Advisory OS-flock controller claim & process-identity helper for oma-use bg.

Uses `/tmp/agent-control-sessions-<uid>` by default (matching the machine's canonical
lock root) so cooperating agents and interactive human viewers never race on raw input
in the same hidden desktop session.
"""

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time


def lock_root() -> str:
    custom = os.environ.get("OMA_USE_LOCK_DIR", "").strip()
    if custom:
        return custom
    return f"/tmp/agent-control-sessions-{os.getuid()}"


def lock_paths(resource: str) -> tuple[str, str]:
    root = lock_root()
    os.makedirs(root, mode=0o700, exist_ok=True)
    digest = hashlib.sha256(resource.encode("utf-8")).hexdigest()[:24]
    base = os.path.join(root, f"oma-use-{digest}")
    return f"{base}.lock", f"{base}.meta.json"


def pid_start_ticks(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8") as f:
            stat = f.read()
        # Field 2 (comm) is enclosed in parens and may contain spaces; split after last ')'
        rest = stat.rsplit(")", 1)[1].split()
        # Field 22 in /proc/pid/stat is index 19 after comm
        return rest[19]
    except Exception:
        return ""


def is_pid_alive(pid: int, expected_ticks: str = "") -> bool:
    if pid <= 0:
        return False
    cur = pid_start_ticks(pid)
    if not cur:
        return False
    if expected_ticks and cur != expected_ticks:
        return False
    return True


def read_meta(meta_path: str) -> dict:
    try:
        with open(meta_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def cmd_status(resource: str, as_json: bool) -> int:
    lpath, mpath = lock_paths(resource)
    fd = os.open(lpath, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = False
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BlockingIOError:
            held = True
    finally:
        os.close(fd)

    meta = read_meta(mpath) if held else {}
    info = {
        "resource": resource,
        "held": held,
        "label": meta.get("label", ""),
        "pid": meta.get("pid", 0),
        "acquiredAt": meta.get("acquiredAt", 0),
    }
    if as_json:
        print(json.dumps(info))
    else:
        if held:
            print(f"HELD  pid:{info['pid']}  label:{info['label'] or '(none)'}  resource:{resource}")
        else:
            print(f"FREE  resource:{resource}")
    return 1 if held else 0


def cmd_run(resource: str, label: str, command: list[str]) -> int:
    if not command:
        print("oma-use lock run: command is required", file=sys.stderr)
        return 2
    lpath, mpath = lock_paths(resource)
    fd = os.open(lpath, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        meta = read_meta(mpath)
        owner = f"pid={meta.get('pid', '?')} label={meta.get('label', '')!r}"
        print(f"oma-use bg claim: resource {resource!r} is already held ({owner})", file=sys.stderr)
        return 1

    # Allow child processes to inherit the lock FD so the claim lasts as long as the controller
    os.set_inheritable(fd, True)
    env = os.environ.copy()
    prev_fds = env.get("OMA_USE_CLAIM_FDS", "")
    env["OMA_USE_CLAIM_FDS"] = f"{prev_fds},{fd}" if prev_fds else str(fd)
    env["OMA_USE_CLAIMED_RESOURCE"] = resource

    proc = subprocess.Popen(command, env=env, pass_fds=(fd,))
    meta = {
        "resource": resource,
        "label": label,
        "pid": proc.pid,
        "pidStartTicks": pid_start_ticks(proc.pid),
        "acquiredAt": int(time.time()),
    }
    tmp = f"{mpath}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta, f)
        os.replace(tmp, mpath)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass

    try:
        return proc.wait()
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def main():
    ap = argparse.ArgumentParser(prog="oma-use-lock")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("status")
    ps.add_argument("--resource", required=True)
    ps.add_argument("--json", action="store_true")

    pr = sub.add_parser("run")
    pr.add_argument("--resource", required=True)
    pr.add_argument("--label", default="")
    pr.add_argument("command", nargs=argparse.REMAINDER)

    pp = sub.add_parser("pid-start")
    pp.add_argument("pid", type=int)

    pa = sub.add_parser("pid-alive")
    pa.add_argument("pid", type=int)
    pa.add_argument("--ticks", default="")

    args = ap.parse_args()
    if args.cmd == "status":
        raise SystemExit(cmd_status(args.resource, args.json))
    if args.cmd == "run":
        cmd = args.command
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        raise SystemExit(cmd_run(args.resource, args.label, cmd))
    if args.cmd == "pid-start":
        print(pid_start_ticks(args.pid))
        return
    if args.cmd == "pid-alive":
        raise SystemExit(0 if is_pid_alive(args.pid, args.ticks) else 1)


if __name__ == "__main__":
    main()
