"""Safe local launcher for explicitly configured offline voice targets."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable, Mapping
import webbrowser


def _find_windows_program(name: str) -> str | None:
    """Resolve a configured Windows executable without invoking a shell."""
    found = shutil.which(name)
    if found:
        return found
    lower = Path(name).name.casefold()
    roots = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
             Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
             Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))]
    candidates: dict[str, tuple[str, ...]] = {
        "winword": ("Microsoft Office/root/Office16/WINWORD.EXE", "Microsoft Office/root/Office15/WINWORD.EXE"),
        "excel": ("Microsoft Office/root/Office16/EXCEL.EXE", "Microsoft Office/root/Office15/EXCEL.EXE"),
        "chrome": ("Google/Chrome/Application/chrome.exe",),
        "msedge": ("Microsoft/Edge/Application/msedge.exe",),
        "zalo": ("Zalo/Zalo.exe", "Programs/Zalo/Zalo.exe", "Zalo/Zalo-*.exe"),
    }
    executable = lower if lower.endswith(".exe") else lower + ".exe"
    stem = Path(lower).stem
    if stem in {"notepad", "calc"}:
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        candidate = system_root / "System32" / executable
        if candidate.is_file():
            return str(candidate)
    for root in roots:
        for relative in candidates.get(stem, ()):
            if "*" in relative:
                matches = sorted(root.glob(relative))
                if matches:
                    return str(matches[0])
            else:
                candidate = root / relative
                if candidate.is_file():
                    return str(candidate)
    if stem == "zalo" and os.name == "nt":
        # Zalo's installer location varies; inspect local uninstall metadata only.
        # Never execute the registry's uninstall command.
        try:
            import winreg
            uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
            locations = ((winreg.HKEY_CURRENT_USER, uninstall),
                         (winreg.HKEY_LOCAL_MACHINE, uninstall),
                         (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"))
            for hive, key_path in locations:
                try:
                    root_key = winreg.OpenKey(hive, key_path)
                except OSError:
                    continue
                with root_key:
                    for index in range(winreg.QueryInfoKey(root_key)[0]):
                        try:
                            sub_name = winreg.EnumKey(root_key, index)
                            with winreg.OpenKey(root_key, sub_name) as app_key:
                                display = str(winreg.QueryValueEx(app_key, "DisplayName")[0])
                                if "zalo" not in display.casefold():
                                    continue
                                for value_name in ("InstallLocation", "DisplayIcon"):
                                    try:
                                        raw = str(winreg.QueryValueEx(app_key, value_name)[0])
                                    except OSError:
                                        continue
                                    raw = os.path.expandvars(raw.strip().strip('"').split(',')[0])
                                    candidate = Path(raw)
                                    if candidate.is_file() and candidate.suffix.casefold() == ".exe":
                                        return str(candidate)
                                    if candidate.is_dir():
                                        matches = sorted(candidate.glob("Zalo*.exe"))
                                        if matches:
                                            return str(matches[0])
                        except OSError:
                            continue
        except (ImportError, OSError):
            pass
    return None


def open_voice_target(target: Mapping[str, Any], *, live: bool,
                      popen: Callable[..., Any] = subprocess.Popen,
                      open_url: Callable[[str], Any] = webbrowser.open) -> tuple[bool, str]:
    """Open a configured app or URL only in LIVE; dry-run returns a simulation result."""
    label = str(target.get("label", target.get("id", "ứng dụng")))
    kind = str(target.get("kind", "app"))
    if not live:
        return True, f"Đã mô phỏng mở {label}"
    try:
        if kind == "url":
            url = str(target.get("url", ""))
            if not url.startswith(("https://", "http://")):
                return False, f"Địa chỉ của {label} không hợp lệ"
            if open_url(url) is False:
                return False, f"Không mở được {label} bằng trình duyệt mặc định"
        else:
            raw = str(target.get("path", target.get("app", ""))).strip()
            if not raw:
                return False, f"Chưa cấu hình ứng dụng {label}"
            expanded = os.path.expandvars(os.path.expanduser(raw))
            executable = expanded if Path(expanded).is_file() else _find_windows_program(expanded)
            if executable is None:
                return False, f"Không tìm thấy {label}; kiểm tra đường dẫn trong cài đặt"
            popen([executable], close_fds=True)
        return True, f"Đã mở thành công {label}"
    except (OSError, ValueError, RuntimeError) as exc:
        return False, f"Không mở được {label}: {exc}"
