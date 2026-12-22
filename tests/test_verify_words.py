"""verify_pyqs.py: no word, sign or sentence may differ from the paper without evidence (2026-12-22).

The gate used to let max(1, 4 %) words per question differ without explanation, so "is lost" -> "is not lost" passed.
Now a difference passes only with evidence: the word reads that way in the corpus or in the receipt's fresh OCR of the
crop, or the paper's reading is an OCR-plausible misread of it (split / joined words, rn/m, l/1, 0/O), or ocr_fixes
names it on a vision-checked question with a good receipt.

Synthetic subject (invented questions) in a new folder tests/_tmp/verify_words_* per run (STUDYPREP_ROOT). Every case
is one full gate run. T1_VERIFY_TOOLS=<other tools folder> runs the suite against another copy of the gate (RED check).
"""
import json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "_tmp").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="verify_words_", dir=HERE / "_tmp"))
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

BASE = ("A sender uses Go-Back-N with a window of 7 frames over a link with a round trip time of 40 ms. "
        "Frame 3 is lost and the timer expires after 60 ms. Which frames must the sender retransmit? Justify your "
        "answer without drawing the timeline.")
NEXT = "Explain the difference between flow control and congestion control with one example of each."
fails = 0


def gate(bank, paper=BASE, fresh="same", ocr=True, fixes="", verified="vision", match=1.0, after=NEXT, figure=None):
    """One gate run: `paper` is the corpus text, `fresh` the receipt's OCR text (default: the same as the corpus;
    None: a receipt without one), `bank` the transcription. Returns (passed, printed text)."""
    page = f"## [PYQE_syn p1]{' (OCR)' if ocr else ''}\n1. (a) {paper}\n(b) {after}\n"
    (W / "corpus" / "PYQE_syn.md").write_text(page, "utf-8")
    base = dict(paper="P", marks=5, compulsory=True, topic="T01", cluster="C01", type="theory", verified=verified)
    qs = [dict(base, id="P-1a", qno="1(a)", text=bank, ocr_fixes=fixes, figure=figure),
          dict(base, id="P-1b", qno="1(b)", text=after)]
    book = {"papers": [{"id": "P", "source_slug": "PYQE_syn", "full_marks": 10, "pattern": ""}], "questions": qs,
            "clusters": [{"id": "C01", "topic": "T01"}]}
    rec = {}
    for q, own in zip(qs, (paper if fresh == "same" else fresh, after)):
        rec[q["id"]] = {"page": 1, "rect": [0, 0, 9, 9], "match": match, "file": "receipts/x.png",
                        "text_sha": V.receipt_sha(q)}
        if own is not None:
            rec[q["id"]].update(ocr_text=own, ocr_is_ocr=ocr)
    (W / "endsem" / "pyq_bank.json").write_text(json.dumps(book, ensure_ascii=False), "utf-8")
    (W / "endsem" / "receipts" / "receipts.json").write_text(json.dumps(rec, ensure_ascii=False), "utf-8")
    lines = []
    ok, _b, _m = V.run("SYN", "endsem", out=lambda x="": lines.append(x))
    return ok, "\n".join(lines)


def case(name, want, *a, reason=None, **k):
    """want: True = the gate must pass, False = it must block question 1(a) (with `reason` in its row)."""
    global fails
    ok, text = gate(*a, **k)
    good = ok == want
    if good and not want:
        row = [x for x in text.splitlines() if x.split()[:1] == ["P-1a"]]
        good = bool(row) and (reason is None or reason in row[0])
    print(("OK   " if good else "FAIL ") + ("passes: " if want else "blocks: ") + name)
    if not good:
        fails += 1
        print("\n".join("     | " + x for x in text.splitlines()[-6:]))


def edit(old, new, src=BASE):
    assert old in src, old
    return src.replace(old, new, 1)


case("the untouched question", True, BASE)
case("the untouched question on a text-layer page", True, BASE, ocr=False)

# ------------------------------------------------------------------------------- one-word edits that change meaning
EDITS = [
    ("negation added", edit("is lost", "is not lost")),
    ("negation added (never)", edit("is lost", "is never lost")),
    ("'without' swapped for 'by'", edit("without drawing", "by drawing")),
    ("'without' dropped", edit("without drawing", "drawing")),
    ("instruction verb swapped", edit("Justify", "State")),
    ("content word swapped", edit("retransmit", "discard")),
    ("content word dropped", edit("retransmit?", "?")),
    ("content word added", edit("Which frames", "Which damaged frames")),
    ("short word swapped", edit("after 60", "before 60")),
    ("one-letter change to another word", edit("lost", "last")),
    ("plural dropped", edit("Which frames", "Which frame")),
    ("number dropped", edit("Frame 3 is", "Frame is")),
    ("unit swapped", edit("60 ms", "60 s")),
    ("unit ms -> \u00b5s", edit("60 ms", "60 \u00b5s")),
    ("minus sign added", edit("of 7 frames", "of -7 frames")),
    ("square added", edit("of 7 frames", "of 7\u00b2 frames")),
    ("percent sign added", edit("40 ms", "40% ms")),
    ("percent sign added after a space", edit("40 ms", "40 % ms")),
    ("decimal point added in front", edit("40 ms", ".40 ms")),
    ("relation added", edit("of 7 frames", "of <=7 frames")),
    ("relation added (one character)", edit("of 7 frames", "of \u2265 7 frames")),
    ("last words dropped", edit(" without drawing the timeline", "")),
    ("sentence added in another script",
     BASE + " \u0938\u092e\u091d\u093e\u0907\u090f \u0914\u0930 \u0932\u093f\u0916\u093f\u090f"),
    ("word in Cyrillic look-alikes", edit("Which frames", "Which \u043e\u043d frames")),
]
for name, text in EDITS:
    assert text != BASE, name
    case(name + " (scan)", False, text)
    case(name + " (text layer)", False, text, ocr=False)
    case(name + " (scan, receipt without OCR text)", False, text, fresh=None)

# the same, starting from a paper that has the negation, prefix, sign or relation
for name, src, old, new in [
    ("negation dropped", edit("is lost", "is not lost"), "is not lost", "is lost"),
    ("'cannot' -> 'can'", edit("must the sender", "cannot the sender"), "cannot", "can"),
    ("prefix un- dropped", edit("Which frames", "Which undirected frames"), "undirected", "directed"),
    ("prefix a- dropped", edit("Which frames", "Which asymmetric frames"), "asymmetric", "symmetric"),
    ("prefix a- added", edit("Which frames", "Which synchronous frames"), "synchronous", "asynchronous"),
    ("prefix non- dropped", edit("Which frames", "Which non-persistent frames"), "non-persistent", "persistent"),
    ("prefix non- added", edit("Which frames", "Which persistent frames"), "persistent", "non-persistent"),
    ("minus sign dropped", edit("of 7 frames", "of -7 frames"), "-7", "7"),
    ("<= -> >=", edit("of 7 frames", "of <= 7 frames"), "<=", ">="),
    ("\u2264 -> <", edit("of 7 frames", "of \u2264 7 frames"), "\u2264", "<"),
    ("percent dropped", edit("40 ms", "40% load"), "40%", "40"),
    ("modern -> modem (rn/m, but both are words)", edit("Which frames", "Which modern frames"), "modern", "modem"),
]:
    case(name + " (scan)", False, edit(old, new, src), paper=src)
    case(name + " (text layer)", False, edit(old, new, src), paper=src, ocr=False)

# ------------------------------------------------------------------------------- naming a difference in ocr_fixes
noisy = edit("retransmit", "rctrensnit")
case("an implausible misread that nobody named", False, BASE, paper=noisy, reason="retransmit")
case("the same misread named in ocr_fixes, vision-checked, with a receipt", True, BASE, paper=noisy,
     fixes="'retransmit' was 'rctrensnit' in OCR")
case("named, but the question was not vision-checked", False, BASE, paper=noisy, verified="ocr",
     fixes="'retransmit' was 'rctrensnit' in OCR", reason="retransmit")
case("the prose of ocr_fixes does not name a word", False, edit("is lost", "is not lost"),
     fixes="'(a)' is not in the text layer", reason="not")
case("a negation missing from a clean text layer cannot be excused by ocr_fixes", False,
     edit("is lost", "is not lost"), ocr=False, fixes="'not' was lost in the text layer", reason="not")
case("the fresh OCR of the crop settles a corpus misread", True, BASE, paper=noisy, fresh=BASE)
case("the fresh OCR settles a word the corpus lost", True, BASE, paper=edit("retransmit?", "?"), fresh=BASE)
case("the fresh OCR settles a sign the corpus lost", True, edit("of 7 frames", "of -7 frames"),
     fresh=edit("of 7 frames", "of -7 frames"))
case("a word only the corpus shows (text of the next column)", True, BASE,
     paper=edit("Which frames", "Which margin frames"), fresh=BASE)

case("a sign named with the question's own form", True, edit("of 7 frames", "of <= 7 frames"), paper=edit("of 7 frames", "of $ 7 frames"),
     fixes="'<= 7' was '$ 7' in OCR")
case("naming only the paper's sign does not excuse another one", False, edit("of 7 frames", "of 7\u00b2 frames"),
     paper=edit("of 7 frames", "of 7% frames"), fixes="'7' was '7%' in OCR; '2' was lost", reason="sign changed")
case("a note about a formula's square does not excuse a square in the prose", False,
     edit("of 7 frames", "of 7\u00b2 frames") + " Take $x^2$ as given.", paper=BASE + " Take x? as given.",
     fixes="'x^2' was 'x?' in OCR", reason="sign changed")

# a figure's labels are recorded in the question's "figure" note; they are not words left out of its text
drawn = edit("Which frames", "\nSender Channel Receiver\n7 12\nWhich frames")
note = "Sender and Receiver boxes joined by a Channel, 7 and 12 frames shown"
case("figure labels between two sentences that no note records", False, BASE, paper=drawn, reason="Channel")
case("the same labels recorded in the figure note", True, BASE, paper=drawn, figure=note)
case("a figure note does not excuse a word dropped inside a sentence", False, edit("Which frames", "Which"), paper=drawn,
     figure=note, reason="frames")
case("a figure note does not excuse a dropped negation", False, BASE, paper=edit("is lost", "is not lost"), figure=note + " not",
     reason="not")

# ------------------------------------------------------------------------------- more edits found on mutated real banks
for name, src, old, new in [
    ("word with an apostrophe dropped", edit("the sender retransmit", "the sender's host retransmit"), "sender's ", ""),
    ("first word dropped", edit("A sender", "Suppose a sender"), "Suppose a", "a"),
    ("last number dropped", BASE + " Take N as 16", " as 16", " as"),
    ("word beside a formula dropped", edit("round trip time of 40 ms", "round trip time of $T$ ms exactly"), " exactly", ""),
]:
    case(name + " (scan)", False, edit(old, new, src), paper=src)
    case(name + " (text layer)", False, edit(old, new, src), paper=src, ocr=False)

# ------------------------------------------------------------------------------- harmless differences still pass
for name, paper, bank in [
    ("line-end hyphenation", edit("retransmit", "retrans-\nmit"), BASE),
    ("ligature", edit("frames over", "\ufb01elds over"), edit("frames over", "fields over")),
    ("upper and lower case", edit("Justify your", "justify Your"), BASE),
    ("rn read for m", edit("timer", "tirner"), BASE),
    ("l read for 1 and O for 0", edit("round trip time of 40 ms", "round trip tirne of 4O ms"), BASE),
    ("two words run together", edit("is lost", "islost"), BASE),
    ("one word split", edit("retransmit", "retrans mit"), BASE),
    ("an article run into the next word", edit("A sender", "Asender"), BASE),
    ("an article run into the word before", edit("If a", "Ifa", edit("Frame 3", "If a frame waits, frame 3")),
     edit("Frame 3", "If a frame waits, frame 3")),
    ("dashes and spacing", edit("Go-Back-N", "Go\u2013Back\u2013N"), edit("60 ms", "60  ms")),
    ("percent sign spaced differently", edit("40 ms", "40 % load"), edit("40 ms", "40% load")),
    ("<= printed as one character", edit("of 7 frames", "of \u2264 7 frames"), edit("of 7 frames", "of <=7 frames")),
    ("'7-bit' or '7 bit'", edit("7 frames", "7-bit frames"), edit("7 frames", "7 bit frames")),
    ("page footer inside the question",
     edit("Which frames", "\nKIIT-DU/2024/SOT/Autumn End Semester Examination-2024\nWhich frames"), BASE),
    ("margin marks inside the question", edit("Which frames", "[5] Which frames"), BASE),
    ("British spelling when the paper prints it", edit("Which frames", "Which colour frames"),
     edit("Which frames", "Which colour frames")),
]:
    case(name, True, bank, paper=paper)
case("British spelling when the paper prints the American one", False, edit("Which frames", "Which colour frames"),
     paper=edit("Which frames", "Which color frames"))

# ---- round 2: single letters, operators, the case of a unit, exact notes, characters that print nothing
SYM = ("A graph has edges from A to B of cost 5 and from B to C of cost 9. If x > y and the file is 10 MB on a 40 Mbps "
       "link, prove that P(A|B) holds for the process Q but not for the process R with rate \u03bb and a gain of 20 K. "
       "Find the value of n^2 + m and a - b for a delay of 60 s when the filter is not causal in O(n log n) time.")
for ocr in (True, False):
    kind = "scan" if ocr else "text layer"
    case(f"letters and operators as printed ({kind})", True, SYM, paper=SYM, ocr=ocr)
    for name, old, new, why in [
        ("two nodes swapped", "from A to B", "from B to A", "letter(s) or operator(s)"),
        ("a letter changed", "B to C", "B to D", "letter(s) or operator(s)"),
        ("< for >", "x > y", "x < y", "letter(s) or operator(s)"),
        ("= for >", "x > y", "x = y", "letter(s) or operator(s)"),
        ("- for + between letters and numbers", "n^2 + m", "n^2 - m", "sign changed"),
        ("+ for - between letters", "a - b", "a + b", "letter(s) or operator(s)"),
        ("P(B|A) for P(A|B)", "P(A|B)", "P(B|A)", "letter(s) or operator(s)"),
        ("a letter before a power", "n^2", "m^2", "letter(s) or operator(s)"),
        ("a Greek letter", "\u03bb", "\u03bc", "letter(s) or operator(s)"),
        ("one-letter unit changed", "20 K", "20 M", None),
        ("one-letter unit dropped", "60 s", "60", None),
        ("a letter dropped", "O(n log n)", "O(log n)", "letter(s) or operator(s)"),
        ("MB to Mb", "MB", "Mb", "unit changed"),
        ("Mbps to MBps", "Mbps", "MBps", "unit changed"),
        ("'not' spelled with spaces", "is not causal", "is n o t causal", None),
    ]:
        case(f"{name} ({kind})", False, edit(old, new, SYM), paper=SYM, ocr=ocr, reason=why)
    # the letter ends one printed line and the next word opens another; a bullet read as a letter opens a line
    broken = edit("process Q but", "process Q\nbut", SYM)
    case(f"a letter dropped at a line break ({kind})", False, edit("process Q", "process", SYM), paper=broken, ocr=ocr,
         reason="letter(s) or operator(s)")
    opens = edit("Find the value of n^2 + m", "Solve\nT(n) = n^2 + m", SYM)
    case(f"a letter that opens a printed line dropped ({kind})", False, opens.replace("T(n)", "(n)"), paper=opens, ocr=ocr,
         reason="letter(s) or operator(s)")
    case(f"a speck read as 'E' before an option's label ({kind})", True, edit("Find the value", "(a) Find the value", SYM),
         paper=edit("Find the value", "\nE (a) Find the value", SYM), ocr=ocr)
    case(f"a bullet read as 'e' ({kind})", True, SYM, paper=edit("process Q but", "process Q\ne but", SYM), ocr=ocr)
    # characters that print nothing must not hide a negation
    for cp in ("\u200b", "\u200c", "\u200d", "\u2060", "\ufe0f", "\u00ad"):
        case(f"'not' hidden with U+{ord(cp):04X} ({kind})", False, edit("filter is not causal", f"filter is n{cp}o{cp}t causal",
             SYM), paper=edit("filter is not causal", "filter is causal", SYM), ocr=ocr, reason="unexplained")
case("a dropped 'not' that only the receipt reads", False, edit("is not causal", "is causal", SYM),
     paper=edit("when the filter is not causal", "wHeu tbc fi1ter 1s uot cau5al", SYM), fresh=SYM, reason="not")
case("the case of bps after a power that OCR lost", False, edit("10 MB", "10^7 Bps", SYM), paper=edit("10 MB", "10\u2019 bps", SYM),
     fixes="'10^7' was '10\u2019' in OCR", reason="unit changed")
# a note about text left out says nothing about the question's own words, numbers or letters
LEFT = "'high', 'data', '7', 'k' after 'time' are the neighbouring question's text, left out"
for name, new in [("word", "high delay of 60 s"), ("number", "7 delay of 60 s"), ("letter", "k delay of 60 s")]:
    case(f"a {name} of a left-out note put into the question", False, edit("delay of 60 s", new, SYM), paper=SYM, fixes=LEFT)
case("a word replaced by one of a left-out note", False, edit("for a delay", "for data delay", SYM), paper=SYM, fixes=LEFT)
case("a number replaced by one of a left-out note", False, edit("60 s", "7 s", SYM), paper=SYM, fixes=LEFT)
# "'x' was 'y'": the question prints x, so the note excuses x, not the misreading y somewhere in the question
SAID = "'delay' was 'flul' in OCR; 'process Q' was read as 'process 19'"
GARBLED = edit("delay", "flul", edit("process Q", "process 19", SYM))
case("a note about a misread word and letter", True, SYM, paper=GARBLED, fixes=SAID)
case("the misread form of a noted word put into the question", False, edit("holds for", "holds flul for", SYM), paper=GARBLED,
     fixes=SAID, reason="unexplained")
case("the misread form of a noted number put into the question", False, edit("holds for", "holds 19 for", SYM), paper=GARBLED,
     fixes=SAID, reason="number '19'")
# 'no' is n_0 of the maths only where the paper prints it as a symbol
NO = "Show that there is no constant c for which $f(n) \\le c g(n)$ holds for all $n \\ge n_0$ and give a proof of the claim."
NP = "Show that there is no constant c for which f(n) < c g(n) holds for all n > no and give a proof of the claim."
case("n_0 of the maths read as 'no'", True, NO, paper=NP)
NO = "Show that there is no $n_0$ for which the bound holds and give a proof of the claim for all inputs."
case("a dropped 'no' beside n_0 of the maths", False, edit("is no $", "is $", NO), paper=edit("$n_0$", "n0", NO))
# the other reading may show the letter; OCR look-alikes are not a change; a note may name a misread letter
case("a letter that only the receipt reads", True, SYM, paper=edit("process Q", "process", SYM), fresh=SYM)
case("a letter read as its look-alike", True, SYM, paper=edit("cost 5", "cost S", edit("x > y", "X > y", SYM)), fresh=SYM)
case("a letter misread and noted", True, SYM, paper=edit("process Q", "process G", SYM), fixes="'Q' was 'G' in OCR")
case("a letter misread and not noted", False, SYM, paper=edit("process Q", "process G", SYM), reason="letter(s)")
case("one note for a letter does not excuse two", False, SYM, paper=edit("process Q", "process G", edit("B to C", "B to G", SYM)),
     fixes="'Q' was 'G' in OCR", reason="letter(s)")
case("capitals throughout say nothing about bits or bytes", True, SYM, paper=edit("Mbps", "MBPS", SYM))

# left-out notes: never a negation, only as many as named, only at the named place
MARK = edit("Which frames", "5 Which frames")
case("a marks number noted with its place", True, BASE, paper=MARK, fixes="'5' after '60 ms' is a marks number, left out")
case("a left-out note without a place", False, BASE, paper=MARK, fixes="'5' is a marks number, left out", reason="missing")
case("a left-out note for another place", False, BASE, paper=MARK, fixes="'5' after 'timeline' is a marks number, left out",
     reason="missing")
case("one note does not excuse two", False, BASE, paper=edit("Which frames", "5 5 Which frames"),
     fixes="'5' after '60 ms' is a marks number, left out", reason="missing")
case("a note that says how many", True, BASE, paper=edit("Which frames", "5 5 Which frames"),
     fixes="'5' after '60 ms' is a marks number, left out (2 times)")
case("a dropped number under a note for another place", False, edit("of 7 frames", "of frames"), paper=MARK.replace("5 Which", "7 Which"),
     fixes="'7' after '60 ms' is a marks number, left out", reason="missing")
case("a left-out note never excuses 'not'", False, BASE, paper=edit("is lost", "is not lost"),
     fixes="'not' after 'Frame 3 is' is OCR noise, left out", reason="missing")
case("'not' added under a note, the paper prints nothing there", False, edit("is lost", "is not lost"),
     fixes="'not' was lost in OCR", reason="unexplained")

# a dropped ending or beginning when the receipt was made again: its crop shrank with the text
LINES = ("A sender uses Go-Back-N with a window of 7 frames over a link with a round\ntrip time of 40 ms and sends for an hour.\n"
         "Frame 3 is lost and the timer expires after 60 ms.\n")
for ocr in (True, False):
    kind = "scan" if ocr else "text layer"
    full = LINES + "Which frames must the sender retransmit? Justify it."
    case(f"complete question, new receipt ({kind})", True, " ".join(full.split()), paper=full, ocr=ocr)
    for name, tail in [("last sentence", "Which frames must the sender retransmit? Justify it."),
                       ("last sentence behind 'C.'", "C. Which frames must the sender retransmit? Justify it.")]:
        text = " ".join(LINES.split())
        case(f"{name} dropped, crop shrunk ({kind})", False, text, paper=LINES + tail, fresh=text, ocr=ocr, reason="printed after it")
    head, rest = full.split("\n", 2)[:2], full.split("\n", 2)[2]
    text = " ".join(rest.split())
    whole = " ".join(LINES.split())
    # words of the examination's own boilerplate are also words of questions; only the whole line is boilerplate
    for tail in ("Which method is the best for this link and why?", "How many candidates are left after the first pass?",
                 "Attempt to derive a formula for the size of the window.", "Part of the link fails; explain what the sender does.",
                 "Group the frames by delay and list each of them.", "Section headers are lost; explain what the receiver does.",
                 "Give the full marks that each student has in this semester."):
        case(f"dropped: '{tail[:22]}..' ({kind})", False, whole, paper=LINES + tail + "\n", fresh=whole, ocr=ocr, reason="printed after it")
    for tail in ("*** All the best ***", "KIIT-DU/2024/SOT/Autumn End Semester Examination-2024", "SECTION-B", "OR", "P.T.O.",
                 "Answer any FIVE questions", "Time: 30 Minutes Full Marks = 2 x 7 = 14 Marks", "Semester: 5th",
                 "The figures in the margin indicate full marks", "Section A (Answer any three questions)"):
        case(f"boilerplate: '{tail[:22]}..' ({kind})", True, whole, paper=LINES + tail + "\n", fresh=whole, ocr=ocr)
    case(f"first sentence dropped, crop shrunk ({kind})", False, text, paper=full, fresh=text, ocr=ocr, reason="printed before it")

# the receipt's own words are read by the rules of its method: a text-layer reading is not a scan
_c = dict(V._CACHE); V._CACHE.clear()
try:
    a = gate(BASE, paper=edit("timer", "tirner"), fresh=BASE, ocr=True)[0]
    rj = W / "endsem" / "receipts" / "receipts.json"
    rec = json.loads(rj.read_text("utf-8"))
    for r in rec.values():
        r["ocr_is_ocr"] = False
    rj.write_text(json.dumps(rec, ensure_ascii=False), "utf-8")
    V.run("SYN", "endsem", out=lambda x="": None)
    keys = [k[0] for k in V._CACHE if str(k[0]).startswith("receipt:")]
    good = a and len(set(keys)) == 4
except IndexError:
    good = False
print(("OK   " if good else "FAIL ") + "the receipt cache tells a scan from a text layer")
fails += not good

print("OK test_verify_words" if not fails else f"FAIL test_verify_words: {fails} case(s)")
sys.exit(1 if fails else 0)
