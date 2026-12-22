"""receipts.py and then verify_pyqs.py on a printed PDF (2026-12-22): a dropped ending must block although the receipt
was made again from the shortened text, so that its crop no longer shows the dropped lines.

Synthetic paper (invented questions) in a new folder tests/_tmp/verify_endings_* per run (STUDYPREP_ROOT).
T1_VERIFY_TOOLS=<other tools folder> runs the suite against another copy of the tools (RED check).
"""
import copy, json, os, subprocess, sys, tempfile
from pathlib import Path
import fitz

HERE = Path(__file__).resolve().parent
(HERE / "_tmp").mkdir(exist_ok=True)
ROOT = Path(tempfile.mkdtemp(prefix="verify_endings_", dir=HERE / "_tmp"))
TOOLS = Path(os.environ.get("T1_VERIFY_TOOLS") or HERE.parent / "tools")
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8", errors="replace")
W = ROOT / "SYN" / "work"
for d in (W / "corpus", W / "endsem" / "receipts", ROOT / "SYN" / "papers"):
    d.mkdir(parents=True)

PAPER = [("1(a)", ["A sender uses a window of 7 frames over a link with a round trip time of 40 ms.",
                   "Frame 3 is lost and the timer expires after 60 ms.",
                   "Which frames must the sender retransmit? Justify your answer with a timeline."]),
         ("1(b)", ["Explain the difference between flow control and congestion control.",
                   "Give one example of each and state which layer is responsible for it."]),
         ("2(a)", ["Compare a hub with a switch in terms of the number of collision domains.",
                   "C. Draw a network of four hosts for each link layer."])]
doc, lines = fitz.open(), []
page = doc.new_page()
y = 80
for qno, text in PAPER:
    for k, line in enumerate(text):
        line = (f"{qno[0]}. ({qno[2]}) " if qno == "1(a)" else f"{qno[0]}. ({qno[2]}) " if qno[0] == "2" else f"({qno[2]}) ") * (k == 0) + line
        page.insert_text((60, y), line, fontsize=11)
        lines.append(line)
        y += 20
    y += 16
rel = "papers/syn.pdf"
doc.save(ROOT / "SYN" / rel)
doc.close()
(W / "corpus" / "PYQE_syn.md").write_text("## [PYQE_syn p1]\n" + "\n".join(lines) + "\n", "utf-8")
(W / "manifest.json").write_text(json.dumps({"files": {rel: {"slug": "PYQE_syn", "category": "pyq_endsem", "pages": 1,
                                                                  "quality": "GOOD"}}}), "utf-8")
(W / "endsem" / "blueprint.json").write_text(json.dumps({"units": [{"id": "U1", "topics": [{"id": "T01"}]}]}), "utf-8")
QS = [dict(paper="P", id="P-" + qno[0] + qno[2], qno=qno, text=" ".join(t), marks=5, compulsory=True, topic="T01", cluster="C01",
           type="theory", verified="vision", ocr_fixes="") for qno, t in PAPER]
fails = 0


def case(name, want, change):
    """Save the bank with one question changed, make the receipts again, run the gate."""
    global fails
    qs = copy.deepcopy(QS)
    change({q["id"]: q for q in qs})
    book = {"papers": [{"id": "P", "source_slug": "PYQE_syn", "full_marks": 15, "pattern": ""}], "questions": qs,
            "clusters": [{"id": "C01", "topic": "T01"}]}
    (W / "endsem" / "pyq_bank.json").write_text(json.dumps(book, ensure_ascii=False), "utf-8")
    env = dict(os.environ, STUDYPREP_ROOT=str(ROOT), PYTHONIOENCODING="utf-8")
    runs = [subprocess.run([sys.executable, str(TOOLS / t), "SYN", "--scope", "endsem"], env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace") for t in ("receipts.py", "verify_pyqs.py")]
    text = runs[1].stdout
    good = runs[0].returncode == 0 and (runs[1].returncode == 0) == want and (want or "that no question has" in text)
    print(("OK   " if good else "FAIL ") + ("passes: " if want else "blocks: ") + name)
    if not good:
        fails += 1
        print("\n".join("     | " + x for r in runs for x in (r.stdout + r.stderr).splitlines()[-8:]))


def cut(qid, a, b):
    def change(q):
        text = dict((x[0], x[1]) for x in PAPER)[q[qid]["qno"]]
        q[qid]["text"] = " ".join(text[a:b])
    return change


case("the paper as printed", True, lambda q: None)
case("last line of 1(a) dropped", False, cut("P-1a", 0, 2))
case("last line of 1(b) dropped", False, cut("P-1b", 0, 1))
case("last line dropped, it starts with 'C.'", False, cut("P-2a", 0, 1))
case("first line of 1(a) dropped", False, cut("P-1a", 1, 3))
case("last two words of 2(a) dropped", False, lambda q: q["P-2a"].update(text=q["P-2a"]["text"].rsplit(" ", 2)[0]))
case("last three words of 1(b) dropped", False, lambda q: q["P-1b"].update(text=q["P-1b"]["text"].rsplit(" ", 3)[0]))
print("OK test_verify_endings" if not fails else f"FAIL test_verify_endings: {fails} case(s)")
sys.exit(1 if fails else 0)
