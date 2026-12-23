#!/usr/bin/env python3
"""Generate Lune.inc from the vendored solver, using upstream's own adapter.

Upstream builds with Clang and MSVC only. Its adapter leaves "inline" twice on the
always-inline functions, which GCC rejects, so the first one is dropped here.
"""
import re
import subprocess
import sys
from pathlib import Path

adapter = Path(__file__).resolve().parents[1] / "vendor/open_grand/plugin/adapt.py"
out = Path(sys.argv[1]).resolve()
subprocess.run([sys.executable, "-B", str(adapter), str(out)], check=True)
text = out.read_text(encoding="utf-8")
text, count = re.subn(r"^inline\s*\n(#if [^\n]*\n)?(?=LUNE_FORCE_INLINE)", lambda m: m[1] or "", text, flags=re.M)
if count != 2:
    sys.exit(f"gen.py: expected 2 duplicate inlines, fixed {count}. Review after the upstream update.")
out.write_text(text, encoding="utf-8")
