"""README.md states the hard gates of tools/metrics.py: the count and every name must match the code. The case study and
the site state the count in words."""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from metrics import HARD_GATES  # noqa: E402

readme = (HERE.parent / "README.md").read_text("utf-8")
block = re.search(r"hard gates must all be 0[^\n]*\n((?:[ \t]*- [^\n]*\n)+)", readme)
named = re.findall(r"(?m)^[ \t]*- `(\w+)`", block.group(1)) if block else []
counts = [int(n) for n in re.findall(r"(\d+)\s+hard-gate\s+defects", readme)]
words = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split()
said = {f: [w.lower() for w in re.findall(r"(\w+) hard gates must", (HERE.parent / f).read_text("utf-8"))]
        for f in ("docs/CASE_STUDY.md", "site/index.html")}
fails = 0
for name, ok, detail in [
    ("the README lists every hard gate of the code", sorted(named) == sorted(HARD_GATES),
     f"missing {sorted(set(HARD_GATES) - set(named))}, extra {sorted(set(named) - set(HARD_GATES))}"),
    ("the README states how many there are", bool(counts) and set(counts) == {len(HARD_GATES)},
     f"README says {counts}, the code has {len(HARD_GATES)}"),
    ("the case study and the site state the same number", all(w and set(w) == {words[len(HARD_GATES)]} for w in said.values()),
     f"{said}, the code has {len(HARD_GATES)}"),
]:
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"))
    fails += not ok
print("OK test_readme_gates" if not fails else f"FAIL test_readme_gates: {fails} check(s)")
sys.exit(1 if fails else 0)
