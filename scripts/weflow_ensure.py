"""WeFlow-Lite 1.2.1 watchdog & self-healing helper.

Root cause addressed:
  WeFlow-Lite v1.2.1's alpha-engine.exe closes internal SQLite handles at
  T+30m after startup, causing its 30s background ticker to deadlock the
  single-queue engine indefinitely (both GUI and 127.0.0.1:17870 time out).

This script:
  1. Probes 127.0.0.1:17870/v1/query (accounts.list) directly without proxy.
  2. Reads alpha-engine.exe uptime via Win32 API (zero subprocesses, zero flash).
  3. Restarts WeFlow-Lite cleanly and minimizes its window if:
     - The engine is unreachable / deadlocked (probe failed), OR
     - --proactive is passed and alpha-engine.exe uptime >= --max-age-min
       (skipping proactive restart if user is actively focused on WeFlow).
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import msvcrt
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone, timedelta

WEFLOW_EXE = os.environ.get(
    "WEFLOW_EXE",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\WeFlow\WeFlow-Lite.exe"),
)
MCP_CONFIG_PATH = os.environ.get(
    "MCP_CONFIG_PATH",
    os.path.expanduser(r"~\.gemini\config\mcp_config.json"),
)
BASE_URL = os.environ.get("WEFLOW_BASE_URL", "http://127.0.0.1:17870")
LOG_PATH = os.path.expanduser(r"~\Documents\DailyBriefing\weflow_watchdog.log")
LOCK_PATH = os.path.join(tempfile.gettempdir(), "weflow_ensure.lock")

TARGET_KILL_NAMES = {
    "weflow-lite.exe",
    "weflow-lite-runtime-release.exe",
    "weflow-lite-launch.exe",
    "alpha-engine.exe",
    "alpha-data-host.exe",
    "alpha-security-host.exe",
}
WECHAT_NAMES = {"weixin.exe", "wechat.exe"}

# Win32 constants
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
STARTF_USESHOWWINDOW = 0x00000001

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


def _tz_now_str() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def log_line(msg: str, quiet: bool = False) -> None:
    line = f"[{_tz_now_str()}] {msg}"
    if not quiet:
        print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 200_000:
            with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-400:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(tail)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def list_processes() -> list[tuple[int, str]]:
    """Return list of (pid, lowercase_exe_name) using Win32 Toolhelp32."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wintypes.HANDLE(-1).value:
        return []
    result: list[tuple[int, str]] = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            result.append((int(pe.th32ProcessID), pe.szExeFile.lower()))
            ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        kernel32.CloseHandle(snap)
    return result


def get_process_age_seconds(pid: int) -> float | None:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        ct, et, kt, ut = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not kernel32.GetProcessTimes(
            h, ctypes.byref(ct), ctypes.byref(et), ctypes.byref(kt), ctypes.byref(ut)
        ):
            return None
        ft = (ct.dwHighDateTime << 32) | ct.dwLowDateTime
        # Windows FILETIME epoch is 1601-01-01; Unix epoch delta is 11644473600s
        created_unix = (ft / 10_000_000.0) - 11644473600.0
        return max(0.0, time.time() - created_unix)
    finally:
        kernel32.CloseHandle(h)


def get_engine_uptime_seconds() -> float | None:
    ages = []
    for pid, name in list_processes():
        if name == "alpha-engine.exe":
            age = get_process_age_seconds(pid)
            if age is not None:
                ages.append(age)
    return max(ages) if ages else None


def is_wechat_running() -> bool:
    return any(name in WECHAT_NAMES for _, name in list_processes())


def is_weflow_foreground() -> bool:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    fg_pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(fg_pid))
    if not fg_pid.value:
        return False
    for pid, name in list_processes():
        if pid == fg_pid.value and name == "weflow-lite.exe":
            return True
    return False


def minimize_weflow_windows(target_pids: set[int]) -> int:
    """Minimize visible top-level windows belonging to target_pids."""
    if not target_pids:
        return 0
    minimized = [0]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in target_pids:
            if not user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)
                user32.ShowWindow(hwnd, SW_MINIMIZE)
                minimized[0] += 1
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return minimized[0]


def load_first_token() -> str:
    with open(MCP_CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for entry in cfg.get("mcpServers", {}).values():
        if not isinstance(entry, dict):
            continue
        url = entry.get("serverUrl") or entry.get("url") or ""
        if "127.0.0.1:17870" not in url and "localhost:17870" not in url:
            continue
        auth = (entry.get("headers") or {}).get("Authorization", "")
        if auth.startswith("Bearer "):
            tok = auth[len("Bearer "):].strip()
            if tok:
                return tok
    raise RuntimeError("No WeFlow Bearer token found in mcp_config.json")


def probe_weflow(token: str, timeout: float = 6.0) -> tuple[bool, int, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        f"{BASE_URL}/v1/query",
        data=json.dumps({"operation": "accounts.list", "input": {}}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
            items = body.get("data", {}).get("items", [])
            return True, len(items), ""
    except Exception as exc:
        return False, 0, f"{type(exc).__name__}: {exc}"


def terminate_weflow_processes() -> int:
    killed = 0
    for pid, name in list_processes():
        if name in TARGET_KILL_NAMES:
            h = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
            if h:
                try:
                    if kernel32.TerminateProcess(h, 1):
                        killed += 1
                finally:
                    kernel32.CloseHandle(h)
    return killed


def restart_weflow_and_wait(
    token: str,
    wait_timeout: float = 135.0,
    quiet: bool = False,
    max_attempts: int = 2,
) -> bool:
    if not os.path.exists(WEFLOW_EXE):
        log_line(f"ERROR: WeFlow-Lite.exe not found at {WEFLOW_EXE}", quiet)
        return False

    for attempt in range(1, max(1, max_attempts) + 1):
        killed = terminate_weflow_processes()
        log_line(
            f"[attempt {attempt}/{max_attempts}] Stopped {killed} WeFlow process(es); waiting 2s before relaunch...",
            quiet,
        )
        time.sleep(2.0)
        # Second pass in case a child respawned right during teardown
        terminate_weflow_processes()
        time.sleep(0.5)

        # Launch via explorer.exe so WeFlow-Lite.exe is owned by the interactive
        # desktop shell and is NEVER terminated when a caller's Job Object exits.
        subprocess.Popen(
            ["explorer.exe", WEFLOW_EXE],
            close_fds=True,
        )
        log_line("Launched WeFlow-Lite.exe via desktop shell; waiting for 17870 ready...", quiet)

        t0 = time.time()
        while time.time() - t0 < wait_timeout:
            time.sleep(2.0)
            ok, count, _ = probe_weflow(token, timeout=5.0)
            if ok and count > 0:
                weflow_pids = {
                    pid for pid, name in list_processes() if name == "weflow-lite.exe"
                }
                if minimize_weflow_windows(weflow_pids) > 0:
                    log_line("Minimized WeFlow-Lite window to taskbar after ready.", quiet)
                log_line(
                    f"WeFlow-Lite READY in {time.time() - t0:.1f}s (accounts={count}).",
                    quiet,
                )
                return True

        log_line(
            f"WARN: attempt {attempt}/{max_attempts} did not become ready within {wait_timeout:.0f}s.",
            quiet,
        )

    terminate_weflow_processes()
    log_line("ERROR: WeFlow-Lite failed to start after all attempts; cleaned up processes.", quiet)
    return False


def ensure_weflow_ready(
    max_age_minutes: float = 24.0,
    proactive: bool = True,
    force_restart: bool = False,
    wait_timeout: float = 150.0,
    quiet: bool = False,
) -> bool:
    """Acquire non-blocking lock and ensure WeFlow-Lite is healthy."""
    lock_file = open(LOCK_PATH, "a+b")
    try:
        try:
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            log_line("Another weflow_ensure instance is already running; skipping.", quiet)
            return True

        if not is_wechat_running():
            log_line("WeChat (Weixin.exe) is not running; skipping WeFlow check.", quiet)
            return False

        token = load_first_token()

        if force_restart:
            log_line("Force restart requested.", quiet)
            return restart_weflow_and_wait(token, wait_timeout=wait_timeout, quiet=quiet)

        ok, count, err = probe_weflow(token, timeout=6.0)
        uptime_s = get_engine_uptime_seconds()
        uptime_min = (uptime_s / 60.0) if uptime_s is not None else -1.0

        if not ok or count == 0:
            log_line(
                f"Probe FAILED (ok={ok}, accounts={count}, uptime={uptime_min:.1f}m, err={err}); triggering self-heal.",
                quiet,
            )
            return restart_weflow_and_wait(token, wait_timeout=wait_timeout, quiet=quiet)

        if proactive and uptime_s is not None and uptime_min >= max_age_minutes:
            if is_weflow_foreground():
                log_line(
                    f"Engine uptime {uptime_min:.1f}m >= {max_age_minutes:.0f}m, but user is actively using WeFlow window; deferring proactive refresh.",
                    quiet,
                )
                return True
            log_line(
                f"Engine uptime {uptime_min:.1f}m >= {max_age_minutes:.0f}m (approaching 30m v1.2.1 deadlock); triggering proactive silent refresh.",
                quiet,
            )
            return restart_weflow_and_wait(token, wait_timeout=wait_timeout, quiet=quiet)

        if not quiet:
            log_line(
                f"HEALTHY: accounts={count}, engine_uptime={uptime_min:.1f}m.",
                quiet=False,
            )
        return True
    finally:
        try:
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        lock_file.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ensure WeFlow-Lite 1.2.1 is healthy and auto-heal its 30m engine deadlock."
    )
    parser.add_argument(
        "--max-age-min",
        type=float,
        default=24.0,
        help="Proactively refresh alpha-engine.exe once uptime reaches this many minutes (default: 24)",
    )
    parser.add_argument(
        "--no-proactive",
        action="store_true",
        help="Only restart when probe fails; do not proactively refresh before 30m",
    )
    parser.add_argument(
        "--force-restart",
        action="store_true",
        help="Unconditionally restart WeFlow-Lite and wait until ready",
    )
    parser.add_argument(
        "--wait-timeout",
        type=float,
        default=150.0,
        help="Max seconds to wait for 17870 readiness after restart (default: 150)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress stdout and skip healthy log lines (for scheduled watchdog)",
    )
    args = parser.parse_args()

    ready = ensure_weflow_ready(
        max_age_minutes=args.max_age_min,
        proactive=not args.no_proactive,
        force_restart=args.force_restart,
        wait_timeout=args.wait_timeout,
        quiet=args.quiet,
    )
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
