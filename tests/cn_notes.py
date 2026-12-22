"""Notes the gate asks for on the CN bank since 2026-12-22: what OCR reads into a question's place on the page and the
question does not have (each checked on the page image; the real banks still lack these notes). Used by test_verify.py
and test_receipts.py on their copies of the bank."""
import collections, re

NOTES = {
    "MS2025-5i": "'2' after 'two' is a marks number, left out",
    "MS2025-5ii": "'2' after 'two' is a marks number, left out",
    "MS2025-5iii": "'2' after 'two' is a marks number, left out",
    "MS2022-4a": "'5' after 'two' is a marks number, left out",
    "MS2022-4b": "'5' after 'two' is a marks number, left out",
    "MS2022-4c": "'5' after 'two' is a marks number, left out",
    "MS2019-1a": "'51' after 'oriented' is a misread marks number, left out",
    "MS2023-1e": "'f' was misread in OCR; 'n' was misread in OCR (2 times); 'S' was misread in OCR; 'Sr' after 'are' is a misread formula, left out",
    "MS2026SP-1a": "'*10^' was '*10' in OCR; '1' after '8' is a number in the level column, left out",
    "MS2026SP-1b": "'1' after 'In' is a number in the level column, left out; '1' after 'of' is a number in the level column, left out",
    "MS2026SP-1d": "'2' after 'the' is a number in the level column, left out",
    "MS2026SP-Q2": "'1' after 'duration' is a number in the level column, left out",
    "MS2026SP-Q3": "'1' after 'diagram' is a number in the level column, left out",
    "MS2026SP-Q4": "'1' after 'codeword' is a number in the marks or level column, left out; '1', '2' after '10101111100' are a number in the marks or level column, left out",
    "MS2026SP-Q5": "'2' after 'at' is a number in the level column, left out",
    "MS2026SP-Q6": "'5' after 'vs' is a marks number, left out",
    "MS2026SP-Q7": "'1', '2' after 'the' are a number in the marks or level column, left out",
    "ES2018-1a": "'2', '10' after 'the' are a marks number, left out",
    "ES2018-6a": "'7' after '192.53.40.7' is a word misread by OCR (the question has it), left out",
    "ES2019-1i": "'-1' was '1' in OCR",
    "ES2019-8b": "'1' after 'ii' is a misread item label, left out",
    "ES2023-1f": "'S' was misread in OCR",
    "ES2024-6b": "'ee' after 'Figure' is a misread figure label, left out",
    "ES2025-3b": "'2' after 'costs' is a figure label, left out",
    "ES2025-5a": "'*10^' was '10\u00b0' in OCR",
}
ML_NOTES = {"ES2025B-5a": "'=0' was '>=0' in OCR",
            "ES2022B-3": "'1' after 'Movie' is the bar | read as 1, left out; '1' after 'movie' is the bar | read as 1, left out",
            "ES2022BS2-9b": "'A' was misread in OCR; 'B' was misread in OCR; 'C' was misread in OCR; 'Y' was misread in OCR",
            "ES2025D-5a": "'\u03b5' was misread in OCR",
            "MS2022-1a": "'1' after 'iii' is a misread item label, left out"}
# columns read across: the words of the question printed beside it (taken from the bank, so they are not repeated here)
BESIDE = {"ES2026SP-3a": ("after 'subnets'", "ES2026SP-3b"), "ES2026SP-3aOR": ("before 'An'", "ES2026SP-2aOR")}


def words(text, place, why):
    """A note for every word of a text printed beside the question, as often as the text has it."""
    n = collections.Counter(re.findall(r"[a-z]+", text.lower()))
    return "; ".join(f"'{w}' {place} is {why}, left out" + (f" ({n[w]} times)" if n[w] > 1 else "") for w in sorted(n))


def add(q, notes=NOTES, bank=()):
    """Append the note of question q, if it has one. bank: the questions, for the words of a neighbour."""
    note = notes.get(q["id"])
    if notes is NOTES and q["id"] in BESIDE:
        place, other = BESIDE[q["id"]]
        text = next(x["text"] for x in bank if x["id"] == other)
        note = words(text, place, "the neighbouring question's text")
    if note:
        q["ocr_fixes"] = "; ".join(x for x in (q.get("ocr_fixes"), note) if x)
