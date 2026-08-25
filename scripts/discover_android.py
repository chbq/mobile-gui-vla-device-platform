#!/usr/bin/env python3
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mobile_gui_vla_platform.adb import discovery_main

raise SystemExit(discovery_main())
