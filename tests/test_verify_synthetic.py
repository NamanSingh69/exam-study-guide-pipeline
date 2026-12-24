"""verify_pyqs.py on an invented bank that anyone can run: tamper with it in several ways, the gate blocks each.

The private attack suite (test_verify.py) needs real course material, which is not published; this one needs nothing.
Everything here is invented: one paper of four questions in a synthetic subject in a new folder
tests/_tmp/verify_synthetic_* per run (STUDYPREP_ROOT). Every case is one full gate run with stand-in receipts made
for the tampered bank, so the check named in the case has to catch it by itself (except the receipt cases).
T1_VERIFY_TOOLS=<other tools folder> runs the suite against another copy of the gate (RED check).
"""
import copy, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "_tmp").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="verify_synthetic_", dir=HERE / "_tmp"))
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

TEXTS = {
    "1(a)": "A lighthouse keeper records the tide every 20 minutes for a whole night. Explain why the readings are not "
            "evenly spread and justify your answer.",
    "1(b)": "Describe how a gardener would water 12 beds with one hose, and state which bed is served last.",
    "2(a)": "Compare a paper map with a globe for planning a long sea voyage. Give two advantages of each.",
    "2(b)": "A bakery sells 45 loaves before noon and 30 loaves after noon. Calculate the share sold before noon.",
}
HEADER = "AUTUMN END SEMESTER EXAMINATION-2019"
CORPUS = f"## [PYQE_syn p1]\n{HEADER}\n" + "".join(f"{no} {text} [5]\n" for no, text in TEXTS.items())
BOOK = {"papers": [{"id": "P", "year": 2019, "session": "autumn", "exam": "endsem", "source_slug": "PYQE_syn",
                    "full_marks": 20, "pattern": ""}],
        "questions": [{"id": f"P-{no}", "paper": "P", "qno": no, "marks": 5, "compulsory": True, "topic": "T01",
                       "cluster": "C01", "type": "theory", "verified": "vision", "text": text}
                      for no, text in TEXTS.items()],
        "clusters": [{"id": "C01", "topic": "T01"}]}
fails = 0


def gate(book, corpus=CORPUS, receipts=None):
    """One gate run. `receipts` edits the stand-in receipts in place. Returns (passed, printed text)."""
    (W / "corpus" / "PYQE_syn.md").write_text(corpus, "utf-8")
    rec = {q["id"]: {"page": 1, "rect": [0, n, 9, n + 1], "match": 1.0, "file": "receipts/x.png",
                     "text_sha": V.receipt_sha(q)} for n, q in enumerate(book["questions"])}
    if receipts:
        receipts(rec)
    (W / "endsem" / "pyq_bank.json").write_text(json.dumps(book, ensure_ascii=False), "utf-8")
    (W / "endsem" / "receipts" / "receipts.json").write_text(json.dumps(rec, ensure_ascii=False), "utf-8")
    lines = []
    ok, _b, _m = V.run("SYN", "endsem", out=lambda x="": lines.append(x))
    return ok, "\n".join(lines)


def check(name, ok, text):
    global fails
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        fails += 1
        print("\n".join("     | " + x for x in text.splitlines()[-8:]))


def blocks(name, reason, book=BOOK, **k):
    """The gate must block, and say `reason` in a question's row or a PROBLEM line."""
    ok, text = gate(book, **k)
    check("blocks: " + name, not ok and reason in text, text)


def passes(name, book=BOOK, **k):
    ok, text = gate(book, **k)
    check("passes: " + name, ok, text)


def tampered(change):
    book = copy.deepcopy(BOOK)
    change(book)
    return book


def edit(n, old, new):
    def change(book):
        q = book["questions"][n]
        assert old in q["text"], old
        q["text"] = q["text"].replace(old, new, 1)
    return tampered(change)


def put(n, **fields):
    return tampered(lambda book: book["questions"][n].update(fields))


passes("the untouched bank")

blocks("a negation dropped", "missing from the question: not", edit(0, "are not evenly", "are evenly"))
blocks("an instruction verb swapped", "'State' (the paper has 'justify')", edit(0, "justify", "State"))
blocks("a number changed", "number '21' out of place", edit(0, "20 minutes", "21 minutes"))
blocks("the last sentence dropped", "Give two advantages", edit(2, " Give two advantages of each.", ""))
blocks("marks changed", "banked marks add up to 23", put(1, marks=8))
blocks("a whole question deleted", "banked marks add up to 15", tampered(lambda b: b["questions"].pop(3)))
blocks("an invented question", "of its tokens found in the paper",
       put(3, text="Prove that every orchard with seven pear trees contains a ladder of exactly nine rungs."))
blocks("one question copied over another", "duplicates", put(3, text=TEXTS["2(a)"]))
blocks("a topic that the blueprint does not have", "not in blueprint", put(0, topic="T99"))
blocks("no receipt", "no receipt", receipts=lambda rec: rec.pop("P-1(a)"))
blocks("a receipt made before the text was edited", "stale",
       receipts=lambda rec: rec["P-1(a)"].update(text_sha=V.text_sha("an earlier text")))
blocks("a receipt that does not match", "low-match", put(0, verified="ocr"),
       receipts=lambda rec: rec["P-1(a)"].update(match=0.2))

print("OK test_verify_synthetic" if not fails else f"FAIL test_verify_synthetic: {fails} case(s)")
sys.exit(1 if fails else 0)
