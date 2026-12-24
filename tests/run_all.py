"""Run every regression test:  py _pipeline/tests/run_all.py   (exit 0 only if all pass)

Each tests/test_*.py is a standalone script: it prints 'OK <name>' lines and exits 0, or prints
'FAIL ...' and exits non-zero. Tests must never write inside a subject folder: they copy what they
need into tests/_tmp/<test name>/ (gitignored) and run the tools against that copy via
ROOT-independent arguments or the STUDYPREP_ROOT environment variable.

A few tests work on real course folders beside _pipeline/, which are not published. On a clone without them each is
named as SKIP with the missing folders and counted in the last line.
"""
import subprocess, sys, time
from pathlib import Path

here = Path(__file__).parent
for _s in (sys.stdout, sys.stderr):   # cp1252 consoles/pipes: a failing test's Unicode output crashed the runner
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
PRIVATE = {   # test file -> the course folders it reads, beside _pipeline/
    "test_ingest.py": ("ML/Notes", "DMDW/Notes", "CN/Midsem PYQs"),
    "test_metrics.py": ("CN/work",),
    "test_receipts.py": ("CN/work",),
    "test_verify.py": ("CN/work",),
}
bad = 0
skipped = 0
for t in sorted(here.glob("test_*.py")):
    # The public copy (_publish/pipeline) ships without tests/fixtures (real course content). Tests that need them
    # are reported as SKIP with the reason, never silently passed. Locally the fixtures exist and nothing is skipped.
    if "fixtures" in t.read_text("utf-8", errors="replace") and not (here / "fixtures").is_dir():
        skipped += 1
        print(f"SKIP  {t.name}  (needs tests/fixtures/, which holds course content and is not published)")
        continue
    gone = [d for d in PRIVATE.get(t.name, ()) if not (here.resolve().parents[1] / d).is_dir()]
    if gone:
        skipped += 1
        missing = ", ".join(f"../{d}" for d in gone)
        print(f"SKIP  {t.name}  (needs {missing}: private course material, not published)")
        continue
    t0 = time.time()
    r = subprocess.run([sys.executable, str(t)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = r.returncode == 0
    bad += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {t.name}  ({time.time() - t0:.0f}s)")
    if not ok:
        print((r.stdout + r.stderr)[-3000:])
print(("ALL PASS" if not bad else f"{bad} test file(s) failed") + (f" ({skipped} skipped)" if skipped else ""))
sys.exit(1 if bad else 0)
