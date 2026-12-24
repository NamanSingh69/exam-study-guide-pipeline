"""verify_pyqs.py: the year and the exam of a banked paper must be the ones its own header prints.

Synthetic subject (invented questions) in a new folder tests/_tmp/verify_header_* per run (STUDYPREP_ROOT). Every case
is one full gate run; only the header lines of the paper and the bank's "year" / "exam" / "session" change.
T1_VERIFY_TOOLS=<other tools folder> runs the suite against another copy of the gate (RED check).
"""
import json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "_tmp").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="verify_header_", dir=HERE / "_tmp"))
os.environ["STUDYPREP_ROOT"] = str(TMP)
sys.path.insert(0, os.environ.get("T1_VERIFY_TOOLS") or str(HERE.parent / "tools"))
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8", errors="replace")
import verify_pyqs as V  # noqa: E402

W = TMP / "SYN" / "work"
(W / "corpus").mkdir(parents=True)
(W / "endsem" / "receipts").mkdir(parents=True)
(W / "endsem" / "blueprint.json").write_text(json.dumps({"units": [{"id": "U1", "topics": [{"id": "T01"}]}]}), "utf-8")
(W / "endsem" / "receipts" / "x.png").write_bytes(b"\x89PNG")

TEXTS = {"1(a)": "A lighthouse keeper records the tide every 20 minutes for a whole night. Explain why the readings are "
                 "not evenly spread and justify your answer.",
         "1(b)": "Describe how a gardener would water 12 beds with one hose, and state which bed is served last."}
fails = 0


def gate(header, year, exam, session="autumn", footer=""):
    page = f"# SOURCE: Endsem PYQs/1998 Endsem.pdf\n\n## [PYQE_syn p1]\n{header}\n" + \
           "".join(f"{no} {text} [5]\n" for no, text in TEXTS.items()) + footer + "\n"
    (W / "corpus" / "PYQE_syn.md").write_text(page, "utf-8")
    qs = [{"id": f"P-{no}", "paper": "P", "qno": no, "marks": 5, "compulsory": True, "topic": "T01", "cluster": "C01",
           "type": "theory", "verified": "vision", "text": text} for no, text in TEXTS.items()]
    book = {"papers": [{"id": "P", "year": year, "session": session, "exam": exam, "source_slug": "PYQE_syn",
                        "full_marks": 10, "pattern": ""}], "questions": qs, "clusters": [{"id": "C01", "topic": "T01"}]}
    rec = {q["id"]: {"page": 1, "rect": [0, n, 9, n + 1], "match": 1.0, "file": "receipts/x.png",
                     "text_sha": V.receipt_sha(q)} for n, q in enumerate(qs)}
    (W / "endsem" / "pyq_bank.json").write_text(json.dumps(book, ensure_ascii=False), "utf-8")
    (W / "endsem" / "receipts" / "receipts.json").write_text(json.dumps(rec), "utf-8")
    lines = []
    ok, _b, _m = V.run("SYN", "endsem", out=lambda x="": lines.append(x))
    return ok, "\n".join(lines)


def check(name, good, text):
    global fails
    print(("OK   " if good else "FAIL ") + name)
    if not good:
        fails += 1
        print("\n".join("     | " + x for x in text.splitlines()[-6:]))


def passes(name, *a, **k):
    ok, text = gate(*a, **k)
    check("passes: " + name, ok, text)


def blocks(name, reason, *a, **k):
    ok, text = gate(*a, **k)
    check("blocks: " + name, not ok and any(x.startswith("PROBLEM paper P") and reason in x for x in text.splitlines()), text)


END19 = "AUTUMN END SEMESTER EXAMINATION-2019"
passes("year and exam as printed", END19, 2019, "endsem")
blocks("another year", "year 2025", END19, 2025, "endsem")
blocks("another exam", "exam 'midsem'", END19, 2019, "midsem")
blocks("another year and another exam", "year 2025", END19, 2025, "midsem")
blocks("a short header, another year", "year 2025", "End Semester 2019", 2025, "endsem")
blocks("a short header, another exam", "exam 'midsem'", "End Semester 2019", 2019, "midsem")
blocks("a mid-semester paper banked as end-semester", "exam 'endsem'", "SPRING MID-SEMESTER EXAMINATION-2024", 2024,
       "endsem", session="spring")
blocks("only a footer prints it", "year 2025", "", 2025, "endsem",
       footer="UNI/2019/Autumn End Semester Examination-2019")
# headers as OCR reads them
passes("digits read as letters", "SPRING END SEMESTER EXAIVIINATION-2o2s", 2025, "endsem", session="spring")
blocks("digits read as letters, another year", "year 2023", "AUTUMN END SEMESTER EXAMINATION.2O24", 2023, "endsem")
passes("one word for mid and sem", "SPRING MIDSEM Examination-2023", 2023, "midsem", session="spring")
passes("a split word", "AUTUMN END SEMESTER EXA MINATION-2023", 2023, "endsem")
passes("words between the exam and the year", "Online End Semester Examination(Spring Semester-2021)", 2021, "endsem",
       session="spring")
passes("an academic year, spring", "SPRING MID-SEMESTER EXAMINATION-2025-26", 2026, "midsem", session="spring")
passes("an academic year, autumn", "AUTUMN MID-SEMESTER EXAMINATION-2025-26", 2025, "midsem")
passes("one garbled footer beside a good header", END19, 2019, "endsem",
       footer="UNI/SOT Autumn End Semester Examination-2017")
# no header that can be read: nothing to compare with
passes("no header at all", "Semester: 5th", 2019, "endsem")
passes("a header whose year is cut off", "AUTUMN END SEMESTER EXAMINATION-20", 2019, "endsem")

print("OK test_verify_header" if not fails else f"FAIL test_verify_header: {fails} case(s)")
sys.exit(1 if fails else 0)
