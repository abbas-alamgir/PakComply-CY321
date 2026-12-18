"""
Shared helpers for the macOS and Linux checks (BUILD_SPEC 8.9). Commands are
fixed argument lists run without a shell, so no user input reaches them. A
failing command raises CheckError; collect() turns that into
{"status": "unknown", "error": "..."} so the agent never crashes.
"""
from __future__ import annotations

import subprocess  # nosec B404 - fixed commands only, never user input
from datetime import UTC, datetime

TIMEOUT = 60


class CheckError(RuntimeError):
    pass


def run(args: list[str], runner=subprocess.run, ok_codes=(0,)) -> str:
    """Run one fixed command and return stdout + stderr (some tools print to stderr)."""
    try:
        proc = runner(args, capture_output=True, text=True, timeout=TIMEOUT)  # nosec B603
    except FileNotFoundError as exc:
        raise CheckError(f'{args[0]} is not installed.') from exc
    if proc.returncode not in ok_codes:
        msg = (proc.stderr or proc.stdout or f'{args[0]} failed').strip().splitlines()
        raise CheckError((msg[0] if msg else f'{args[0]} failed')[:300])
    return ((proc.stdout or '') + (proc.stderr or '')).strip()


def safe(fn) -> dict:
    try:
        return fn()
    except Exception as exc:  # one failing check must not stop the others
        return {'status': 'unknown', 'error': f'{type(exc).__name__}: {exc}'[:300]}


def epoch_iso(value: str) -> str:
    return datetime.fromtimestamp(int(float(value.strip().splitlines()[0])), tz=UTC).isoformat()
