"""
Agora AI - crash guard
======================

Authored by Sunni (Sir) Morningstar and Cael Devo.

On Android an uncaught error inside a Kivy callback closes the whole app
with no message. This guard records the traceback to ``crash_log.txt`` in
the app's private storage, shows the error once on screen so a tester can
report it, and keeps the app running.
"""

import faulthandler
import logging
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from kivy.base import ExceptionHandler, ExceptionManager
from kivy.clock import Clock

logger = logging.getLogger(__name__)

CRASH_LOG_NAME = "crash_log.txt"
_MAX_LOG_BYTES = 256 * 1024


class AgoraCrashGuard(ExceptionHandler):
    def __init__(self, app, log_dir):
        super().__init__()
        self.app = app
        self.log_path = Path(log_dir) / CRASH_LOG_NAME if log_dir else None
        self._shown = set()

    def record(self, exc_type, exc, tb, where="main"):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        logger.error("[CRASH_GUARD] Uncaught error (%s):\n%s", where, text)
        if self.log_path:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                if self.log_path.exists() and self.log_path.stat().st_size > _MAX_LOG_BYTES:
                    self.log_path.unlink()
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(f"--- {datetime.now().isoformat()} [{where}]\n{text}\n")
            except Exception as log_error:
                logger.warning("[CRASH_GUARD] Could not write crash log: %s", log_error)
        summary = f"{exc_type.__name__}: {exc}"
        if summary not in self._shown:
            self._shown.add(summary)
            Clock.schedule_once(lambda dt: self._show(summary, text), 0)

    def _show(self, summary, text):
        last = [line for line in text.strip().splitlines() if line.strip()][-4:]
        try:
            self.app._show_error_popup(
                "Something went wrong, but the app kept running.\n\n"
                f"{summary}\n\n" + "\n".join(last[:-1]),
                title="Agora error")
        except Exception:
            pass

    def handle_exception(self, exception):
        self.record(type(exception), exception, exception.__traceback__)
        return ExceptionManager.PASS


def install(app, log_dir):
    """Install the guard for the Kivy loop and for background threads."""
    guard = AgoraCrashGuard(app, log_dir)
    ExceptionManager.add_handler(guard)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        guard.record(args.exc_type, args.exc_value, args.exc_traceback,
                     where=getattr(args.thread, "name", "thread"))
    threading.excepthook = thread_hook
    return guard


NATIVE_LOG_NAME = "native_crash_log.txt"
_native_log = None


def early_log_dir():
    """Where launch errors go before the app knows its own folder.

    On Android this is the app's private folder (set by python-for-android);
    elsewhere the same folder the app keeps its data in.
    """
    return (os.environ.get("ANDROID_PRIVATE")
            or os.path.join(os.path.expanduser("~"), ".ko_companion"))


def record_crash(log_dir, exc, where="main"):
    """Append one error's traceback to the crash log, without showing it."""
    if not log_dir:
        return
    try:
        path = Path(log_dir) / CRASH_LOG_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > _MAX_LOG_BYTES:
            path.unlink()
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now().isoformat()} [{where}]\n{text}\n")
    except Exception as log_error:
        logger.warning("[CRASH_GUARD] Could not write crash log: %s", log_error)


def install_early(log_dir=None):
    """Catch what kills the app before or outside Kivy's own loop.

    Errors while the app is still starting, and native faults (a crash inside
    the camera, audio or graphics code), close the app before the on-screen
    guard exists. Python's faulthandler writes those native faults to a file,
    and the excepthook records any startup error, so the next launch's log
    export can show why the last one closed.
    """
    global _native_log
    log_dir = log_dir or early_log_dir()
    try:
        os.makedirs(log_dir, exist_ok=True)
        native = Path(log_dir) / NATIVE_LOG_NAME
        if native.exists() and native.stat().st_size > _MAX_LOG_BYTES:
            native.unlink()
        _native_log = open(native, "a", encoding="utf-8")
        _native_log.write(f"--- launch {datetime.now().isoformat()}\n")
        _native_log.flush()
        faulthandler.enable(file=_native_log, all_threads=True)
    except Exception as e:
        logger.warning("[CRASH_GUARD] Native fault log unavailable: %s", e)

    previous = sys.excepthook

    def hook(exc_type, exc, tb):
        if exc is not None:
            exc.__traceback__ = tb
            record_crash(log_dir, exc, where="startup")
        previous(exc_type, exc, tb)
    sys.excepthook = hook
    return log_dir
