#!/usr/bin/env python3
"""
KO Companion - Mobile Entry Point
=================================
Authors: Sunni (Sir) Morningstar & Cael Devo

Voice-first offline AI companion for mobile devices.
"""

import os
import sys

# Set environment for mobile
os.environ['KIVY_LOG_LEVEL'] = 'info'

# Record anything that closes the app while it starts, before Kivy's own
# on-screen guard exists (see app/crash_guard.py).
from app.crash_guard import install_early, early_log_dir, record_crash
install_early()

from app.main import KOCompanionApp

if __name__ == '__main__':
    try:
        KOCompanionApp().run()
    except Exception as exc:
        record_crash(early_log_dir(), exc, where="run")
        raise
