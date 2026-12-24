"""ingest.py on text notes saved as UTF-16 (some Windows editors and shells do): the words must arrive, not garbage.

Synthetic subject (invented sentences) in a new folder tests/_tmp/ingest_text_* per run (STUDYPREP_ROOT).
INGEST_TOOL=<path> runs another ingest.py against the same files (RED check).
"""
import os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "_tmp").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="ingest_text_", dir=HERE / "_tmp"))
TOOL = os.environ.get("INGEST_TOOL") or str(HERE.parent / "tools" / "ingest.py")
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8", errors="replace")

TEXT = "A lighthouse keeper records the tide \u2014 every 20 minutes.\r\nThe caf\u00e9 opens at noon."
FILES = {"plain utf8": TEXT.encode("utf-8"),
         "utf16 little endian": b"\xff\xfe" + TEXT.encode("utf-16-le"),
         "utf16 big endian": b"\xfe\xff" + TEXT.encode("utf-16-be")}
notes = TMP / "SYN" / "Notes"
notes.mkdir(parents=True)
for name, data in FILES.items():
    (notes / f"{name}.txt").write_bytes(data)

r = subprocess.run([sys.executable, TOOL, "SYN"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                   env=dict(os.environ, STUDYPREP_ROOT=str(TMP)), timeout=300)
corpus = {p.name: p.read_text("utf-8") for p in (TMP / "SYN" / "work" / "corpus").glob("*.md")}
fails = 0
for name in FILES:
    own = [t for t in corpus.values() if f"{name}.txt" in t.split("\n", 1)[0]]
    ok = r.returncode == 0 and len(own) == 1 and all(x in own[0] for x in TEXT.split("\r\n")) and "\x00" not in own[0]
    print(("OK   " if ok else "FAIL ") + f"the words of a {name} note reach the corpus")
    if not ok:
        fails += 1
        print(f"     | rc={r.returncode} corpus={own[:1]!r}"[:600])

print("OK test_ingest_text" if not fails else f"FAIL test_ingest_text: {fails} check(s)")
sys.exit(1 if fails else 0)
