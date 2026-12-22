"""SSHpeg entry point.

Run from the project folder on Windows:

    .venv\\Scripts\\python.exe main.py
"""

from __future__ import annotations

import logging
import sys


def _enable_dpi_awareness() -> None:
    """Crisp fonts on high-DPI Windows displays (must run before Tk starts)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _setup_logging() -> None:
    from sshpeg.config import LOG_PATH

    handlers: list[logging.Handler] = []
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(LOG_PATH, encoding="utf-8"))
    except OSError:
        pass  # logging to the console is still fine
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
    )


def main() -> int:
    _enable_dpi_awareness()
    _setup_logging()
    try:
        import customtkinter  # noqa: F401
        import paramiko  # noqa: F401
    except ImportError as exc:
        print(
            f"Missing dependency: {exc.name}.\n"
            "Install the requirements first:\n"
            "    pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 1

    from sshpeg.ui import theme
    from sshpeg.ui.app import SSHpegApp

    theme.apply_theme()
    app = SSHpegApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
