"""Install a user-owned daily refresh on macOS, Windows, or systemd Linux."""
import ctypes
import hashlib
import os
import platform
import plistlib
import re
import subprocess
import sys
from pathlib import Path
import store
import decodo


def run(args, check=True):
    result = subprocess.run(args, capture_output=True, text=True)
    if check and result.returncode:
        raise ValueError(
            result.stderr.strip()
            or result.stdout.strip()
            or "Could not set the daily schedule."
        )
    return result.returncode


def unit_arg(value):
    if any(ord(c) < 32 or ord(c) == 127 for c in str(value)):
        raise ValueError("Use a workspace path without control characters.")
    return (
        '"'
        + str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("%", "%%")
        .replace("$", "$$")
        + '"'
    )


def configure(clock, off=False):
    if not off and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock):
        raise ValueError("Choose a time in HH:MM format.")
    if not off and not decodo.saved_key():
        raise ValueError(
            "Save a key in Settings first. A scheduled job cannot rely on your terminal environment."
        )
    root = Path(__file__).resolve().parent
    label = "research-board-" + hashlib.sha256(str(root).encode()).hexdigest()[:12]
    cmd = [sys.executable, str(root / "research.py"), "refresh"]
    system = platform.system()
    if system == "Darwin":
        domain = "gui/" + str(os.getuid())
        path = Path.home() / "Library/LaunchAgents" / (label + ".plist")
        run(["launchctl", "bootout", domain + "/" + label], False)
        if off:
            path.unlink(missing_ok=True)
        else:
            hour, minute = map(int, clock.split(":"))
            data = {
                "Label": label,
                "ProgramArguments": cmd,
                "StartCalendarInterval": {"Hour": hour, "Minute": minute},
                "StandardErrorPath": str(store.DATA / "daily-error.log"),
            }
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(plistlib.dumps(data))
            run(["launchctl", "bootstrap", domain, str(path)])
    elif system == "Windows":
        directory = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetSystemDirectoryW(directory, len(directory))
        if not 0 < length < len(directory):
            raise OSError("Could not locate Windows Task Scheduler.")
        scheduler = str(Path(directory.value) / "schtasks.exe")
        if off:
            run([scheduler, "/Delete", "/TN", label, "/F"])
        else:
            run(
                [
                    scheduler,
                    "/Create",
                    "/TN",
                    label,
                    "/TR",
                    subprocess.list2cmdline(cmd),
                    "/SC",
                    "DAILY",
                    "/ST",
                    clock,
                    "/F",
                ]
            )
    elif system == "Linux":
        exec_start = " ".join(map(unit_arg, cmd))
        units = Path.home() / ".config/systemd/user"
        timer, service = units / (label + ".timer"), units / (label + ".service")
        if off:
            run(["systemctl", "--user", "disable", "--now", timer.name])
            timer.unlink(missing_ok=True)
            service.unlink(missing_ok=True)
            run(["systemctl", "--user", "daemon-reload"])
        else:
            units.mkdir(parents=True, exist_ok=True)
            service.write_text(
                "[Unit]\nDescription=Refresh Research Board\n[Service]\nType=oneshot\nExecStart="
                + exec_start
                + "\n"
            )
            timer.write_text(
                "[Unit]\nDescription=Daily research refresh\n[Timer]\nOnCalendar=*-*-* "
                + clock
                + ":00\nPersistent=true\n[Install]\nWantedBy=timers.target\n"
            )
            run(["systemctl", "--user", "daemon-reload"])
            run(["systemctl", "--user", "enable", "--now", timer.name])
            run(["systemctl", "--user", "restart", timer.name])
    else:
        raise ValueError(
            "Use your system scheduler to run python3 research.py refresh."
        )
    with store.connect() as db:
        store.put(db, "config", "daily", None if off else clock)
    return {"daily": None if off else clock}
