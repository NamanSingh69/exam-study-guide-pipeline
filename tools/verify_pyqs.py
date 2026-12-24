"""
verify_pyqs.py: the hard gate against fabricated or mis-transcribed PYQs (Round 4).

Every question in <SUBJ>/work/<scope>/pyq_bank.json is aligned against the text of ITS OWN paper
(work/corpus/<source_slug>.md) with a fitting alignment: the whole question against the best-matching
window of the paper. Then:

  tokens      every token of >= 2 characters counts, plus every number of any length. Case-folded;
              ligatures, quotes, dashes and the multiplication sign are normalised; on OCR'd pages the
              l / 1 / I confusion is folded on both sides.
  tok         fraction of the question's tokens aligned to a token of the window        >= TOK_MIN
  tri         word-trigram containment of the question in the window                    >= TRI_MIN
  critical    every number and ALL-CAPS token (>= 2 letters) must be aligned exactly, in order, inside
              the matched window. A critical token that is in the window but not in place is tolerated
              only if the question is verified "vision" and its ocr_fixes names that token.
  words       no share of a question may differ unexplained. Every word must be printed that way in one of two
              readings of the page (the corpus text and the receipt's own OCR of the crop), or differ only by a
              space, a hyphen or an OCR look-alike (rn/m, l/1), or be named in ocr_fixes with verified: "vision" and
              a good receipt. A negation counts as named only inside quotes, and never against a clean text layer.
  signs       the signs at a number (-, <=, %, ^) and its one-letter unit must match one of the readings
  left out    a word of the paper inside or right beside the matched window that the question lacks, in every
              reading there is, blocks unless another question of the paper has it, it is a header, footer or margin
              note, or ocr_fixes says why it was left out
  short       a question of fewer than MIN_TOKENS tokens needs verified: "vision"
  unique      a question must own >= UNIQUE_MIN aligned tokens that no other question of the paper uses
              (blocks a sub-part duplicated over a dropped one)

Paper checks: >= 1 question; marks must be JSON numbers > 0; marks must add up to full_marks allowing for
choice (compulsory questions + k equal-valued optional questions, internal "any two" choice honoured; the
counts in the paper's `pattern` string are checked when it states them); the corpus file must exist.
Bank checks: non-empty; required keys; unique ids; known paper / cluster / blueprint topic; no paper banked
twice. Receipts (receipts.py): every question needs receipts/<qid>.png with a match >= RECEIPT_MIN for its
current text; a low match is accepted only with verified: "vision" plus a manual "receipt" rect.

  py _pipeline/tools/verify_pyqs.py CN --scope midsem [--all]
  exit 0 = RESULT PASS, 1 = RESULT BLOCKED, 2 = usage error
"""
import argparse, bisect, collections, hashlib, json, re, sys, unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import workdir  # noqa: E402

TOK_MIN = 0.80
TRI_MIN = 0.60
MIN_TOKENS = 4
UNIQUE_MIN = 2
RECEIPT_MIN = 0.60
REQUIRED = ("id", "paper", "qno", "marks", "text", "topic", "cluster", "type")

# ----------------------------------------------------------------------------- text normalisation
_TRANS = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "′": "'", "`": "'", "´": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "―": "-", "−": "-",
    "×": "x", "­": "", "​": "", "﻿": "",
})
TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)+[A-Za-z\u03bc]*|[A-Za-z0-9\u03bc]+(?:'[A-Za-z]+)?")
_FOLD = str.maketrans("i10\u03bc", "llou")  # after casefold: I/i/l/1 -> l, 0 -> o, mu -> u (OCR'd text only)
_SUPER_RE = re.compile("[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+")


# characters that print nothing (joiners, direction marks, variation selectors): "n\u200do\u200dt" reads "not"
_HIDDEN_RE = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f"
                        "\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb\U000e0000-\U000e0fff]")


def normalize(s):
    return unicodedata.normalize("NFKC", _HIDDEN_RE.sub("", s or "")).translate(_TRANS)


def _numcanon(t):
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)   # 1,000 -> 1000
    return t.replace(",", ".")                        # OCR 2,5 -> 2.5


class Tok:
    __slots__ = ("raw", "plain", "fold", "crit", "ocr", "page", "box", "strict", "pre", "post", "furn",
                 "pipe")

    def __init__(self, raw, ocr=False, page=None, box=None):
        self.raw = raw
        p = raw.casefold().replace("'", "")
        if any(ch.isdigit() for ch in p):
            p = _numcanon(p)
        self.plain = p
        self.fold = p.translate(_FOLD)
        if any(ch.isdigit() for ch in raw):
            self.crit = "number"
        elif len(raw) >= 2 and raw.isalpha() and raw.isupper():
            self.crit = "acronym"
        else:
            self.crit = None
        self.ocr, self.page, self.box = ocr, page, box
        self.strict = False      # OCR copy of a page that has a clean text layer: no OCR-damage excuse
        self.pre = self.post = ""   # the text between this token and its neighbours (signs, single letters)
        self.furn = False        # page header or footer, or a marks / course-outcome note in the margin
        self.pipe = False        # OCR printed a pipe here, not a digit

    def __repr__(self):
        return self.raw


DIGIT_RUN_RE = re.compile(r"(?<![\w.,])\d(?:[ \t]\d){2,}(?![\w.,])")


def _plain_latin(m):
    """An accented Latin letter as its base letter (the paper's "Na\u00efve" is "Naive" to OCR)."""
    d = unicodedata.normalize("NFD", m.group(0))
    return d[0] if d[0].isascii() and d[0].isalpha() else m.group(0)


def tokenize(s, ocr=False, page=None, box=None):
    s = _SUPER_RE.sub(lambda m: "^" + m.group(0), s or "")      # a superscript is not the same as a digit: 7^2, not 72
    s = re.sub(r"[^\x00-\x7f]", _plain_latin, normalize(s)).replace("\u2044", "/")
    pipes = []
    if ocr:                     # OCR reads a lone 1 (or l / I) as a pipe: "by | MSS"
        pipes = [ch == "|" for ch in s if ch in "1|"]
        s = s.replace("|", "1")
    # a printed digit string "5 4 3 1 6 7 8 2" (chromosomes, bit strings) is one string; OCR and text layers often
    # run it together ("54316782"), so both sides join runs of 3+ single digits (AI ES2023/ES2024/ES2025, 2026-11-10)
    s = DIGIT_RUN_RE.sub(lambda m: re.sub(r"\s+", "", m.group(0)), s)
    out, last = [], 0
    for m in TOKEN_RE.finditer(s):
        raw = m.group(0)
        if len(raw) >= 2 or raw.isdigit():
            t = Tok(raw, ocr, page, box)
            t.pre = s[last:m.start()]
            if raw == "1" and pipes:
                t.pipe = pipes[s.count("1", 0, m.start())]
            if out:
                out[-1].post = t.pre
            last = m.end()
            out.append(t)
    if out:
        out[-1].post = s[last:]
    return out


PAGE_RE = re.compile(r"^## \[(?P<slug>[^\]]+?) p(?P<page>\d+)\](?P<tag>[^\n]*)$", re.M)
ALT_OCR_RE = re.compile(r"^\[OCR of the page image[^\n]*\]\s*$", re.M)


MARKS_NOTE_RE = re.compile(r"([\[({])\s*(\d+(?:\.\d+)?)\s*(marks?)?\s*([\])}])", re.I)


def _is_marks_note(m):
    # '[5]', '[3 Marks]', '(2 marks)', OCR's '(5]' / '[5)'; never a bare '(2)' as in 'C1(2)'
    return bool(m.group(3)) or m.group(1) in "[{" or m.group(4) in "]}"


def strip_marks(text, marks):
    """Drop the margin's marks annotations ('[5]', '[3 Marks]', '(2 marks)') that OCR interleaves into question
    lines, when the number is one of the paper's sub-part marks. Other bracketed numbers stay."""
    if not marks:
        return text
    return MARKS_NOTE_RE.sub(lambda m: " " if _is_marks_note(m) and float(m.group(2)) in marks else m.group(0), text)


def mark_furniture(toks):
    """Flag the tokens of page headers and footers ('.../Autumn End Semester Examination-2024', 'Subject Name: ..'):
    a line with the word examination (or an OCR near-miss) next to a year or 'semester', or a header-table line."""
    lines, no = {}, 0
    for t in toks:
        no += t.pre.count("\n")
        lines.setdefault(no, []).append(t)
    for ln in lines.values():
        w = [t.plain for t in ln]
        exam = any(len(x) >= 8 and _lev_le(x, "examination", 4) for x in w)
        sem = any(len(x) >= 6 and _lev_le(x, "semester", 3) for x in w)
        year = any(re.search(r"20[0-3]\d", x) for x in w)
        luck = {"best", "luck"} <= set(w) or {"all", "best"} <= set(w) and len(w) <= 5
        if luck or exam and (sem or year) or sem and year or {"subject", "name"} <= set(w) or {"sub", "code"} <= set(w):
            for t in ln:
                t.furn = True
    return toks


# a paper's own header: '.. END SEMESTER EXAMINATION-2019' (also 'MIDSEM Examination-2023', '..(Spring Semester-2021)',
# '2025-26', or short: 'End Semester 2019'); OCR reads digits of the year as letters ('2o2s')
_YEAR = r"(?<!\d)2[0Oo][0-3OoIl][0-9OoIlSs](?![0-9A-Za-z])"
HEAD_RE = re.compile(rf"(?:(?<![a-z])|(?<=autumn)|(?<=spring))(mid|end)[\W_]{{0,3}}sem[a-z]{{0,6}}"
                     rf"(?:[\W_]{{0,3}}exa(?:[^\n]{{0,35}}?({_YEAR})(?:[ ]?-[ ]?(\d\d)(?!\d))?)?|[\W_]{{0,4}}({_YEAR}))", re.I)


def check_header(pid, paper, corpus, pages=None):
    """Problems where the bank's "year" or "exam" is not what the paper itself prints. A paper (or page range) whose
    header cannot be read gives nothing to compare with, and no problem."""
    if pages:
        parts = PAGE_RE.split(corpus)      # [before, slug, page, tag, body, slug, page, tag, body, ...]
        corpus = "\n".join(parts[i + 3] for i in range(1, len(parts), 4) if pages[0] <= int(parts[i + 1]) <= pages[1])
    corpus = re.sub(r"(?m)^##? .*$", "", corpus)      # ingest's own lines carry file names, which hold years too
    years, kinds = set(), set()
    for m in HEAD_RE.finditer(corpus):
        kinds.add(m.group(1).lower())
        y = m.group(2) or m.group(4)
        if y:
            y = int(y.translate(str.maketrans("OoIlSs", "001155")))
            years.add(y)
            if m.group(3) and int(m.group(3)) == (y + 1) % 100:   # an academic year, '2025-26'
                years.add(y + 1)
    probs = []
    if years and paper.get("year") is not None and str(paper["year"]) not in {str(y) for y in years}:
        probs.append(f"paper {pid}: bank says year {paper['year']}, the paper's header prints "
                     f"{', '.join(map(str, sorted(years)))}")
    kind = str(paper.get("exam", "")).lower()[:3]
    if kinds and kind in ("mid", "end") and kind not in kinds:
        probs.append(f"paper {pid}: bank says exam {paper.get('exam')!r}, the paper's header prints "
                     f"{' and '.join(sorted(kinds))} semester")
    return probs


_N = r"\d+(?:\.\d+)?"
MARGIN_SUM_RE = re.compile(rf"[\[({{]?[ \t]*({_N}(?:[ \t]*(?:[+x*]|marks?)[ \t]*{_N})+)[ \t]*(?:=[ \t]*{_N})?[ \t]*(?:marks?)?[ \t]*[\])}}]?", re.I)
MARGIN_CO_RE = re.compile(rf"(?:\bQ[ .]*\d+[ \t]+)?(?:(?<=\s){_N}[ \t]+)?\bCO[ \t-]*\d\b(?:[ \t]+{_N}(?=\s|$))?|\bCOs?\b(?![ \t]*[a-z])", re.I)
MARGIN_MARKS_RE = re.compile(rf"\b({_N})[ \t]*marks?\b", re.I)
MARGIN_END_RE = re.compile(rf"(?<=\s)\([ \t]*({_N})[ \t]*\)(?=[ \t]*(?:\n|$))|(?<=\n)[ \t]*({_N})[ \t]*(?=\n|$)")


def mark_margin(toks, marks, totals):
    """Flag the tokens of marks and course-outcome notes that stand beside a question ('[2+3]', '2x10', '5 Marks',
    'CO-2 5', '(5)' at a line end). A number is only a marks note when it is one of the paper's marks (marks: of its
    sub-parts, totals: of its questions)."""
    text, at = "", []
    for t in toks:
        text += t.pre
        at.append(len(text))
        text += t.raw
    text += toks[-1].post if toks else ""
    known = set(marks or ()) | set(totals or ())
    spans = []
    for m in MARGIN_SUM_RE.finditer(text):
        n = [float(x) for x in re.findall(_N, m.group(1))]
        prod = 1.0
        for x in n:
            prod *= x
        if m.group(0)[:1] in "[({" or m.group(0)[-1:] in "])}":
            if (prod if re.search(r"[x*m]", m.group(1), re.I) else sum(n)) in known:
                spans.append(m.span())
    spans += [m.span() for m in MARGIN_CO_RE.finditer(text)]
    spans += [m.span() for m in MARGIN_MARKS_RE.finditer(text) if float(m.group(1)) in known]
    spans += [m.span() for m in MARGIN_END_RE.finditer(text) if float(m.group(1) or m.group(2)) in known]
    for a, b in spans:
        for k in range(bisect.bisect_left(at, a), bisect.bisect_left(at, b)):
            toks[k].furn = True
    return toks


def corpus_tokens(text, marks=None, pages=None, rough=(), totals=()):
    """Tokens of an ingest corpus file, tagged with page number and whether that text is OCR quality.

    marks: the paper's sub-part marks (annotations with these numbers are dropped); pages: (first, last) when
    several papers share one PDF; rough: pages whose *text layer* is itself OCR (a scanner's invisible text
    over the page image, or a file ingest rated POOR): they count as OCR for the OCR-damage rules."""
    toks = []
    heads = list(PAGE_RE.finditer(text))
    for k, h in enumerate(heads):
        body = text[h.end(): heads[k + 1].start() if k + 1 < len(heads) else len(text)]
        page, ocr = int(h.group("page")), "(OCR)" in h.group("tag")
        if pages and not pages[0] <= page <= pages[1]:
            continue
        parts = ALT_OCR_RE.split(body, maxsplit=1)
        toks += mark_furniture(tokenize(strip_marks(parts[0], marks), ocr=ocr or page in rough, page=page))
        if len(parts) > 1:
            alt = mark_furniture(tokenize(strip_marks(parts[1], marks), ocr=True, page=page))
            if not ocr and page not in rough:     # the page has a clean text layer: it decides
                for t in alt:
                    t.strict = True
            toks += alt
    return mark_margin(toks, marks, totals)


def scan_layer_pages(pdf):
    """Pages of a PDF whose text layer is a scanner's OCR: (almost) all of its text invisible (render mode 3)
    over an image covering (almost) the whole page."""
    out = set()
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
    except Exception:  # noqa
        return out
    for i, page in enumerate(doc, start=1):
        try:
            chars = inv = 0
            for tr in page.get_texttrace():
                n = len(tr["chars"])
                chars += n
                inv += n if tr["type"] == 3 else 0
            if not chars or inv < 0.9 * chars:
                continue
            area = abs(page.rect) or 1
            cover = max((abs(pymupdf.Rect(im["bbox"]) & page.rect) / area for im in page.get_image_info()), default=0)
            if cover >= 0.9:
                out.add(i)
        except Exception:  # noqa
            continue
    return out


def page_range(paper):
    """(first, last) from a paper's "pages": [first, last] (several papers in one PDF), else None."""
    p = paper.get("pages")
    if isinstance(p, list) and len(p) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in p) \
            and 1 <= p[0] <= p[1]:
        return (p[0], p[1])
    return None


# ----------------------------------------------------------------------------- visual-only content
TABLE_MARK = "[table]"
MATH_MAX = 0.60      # at most this share of a question's tokens may sit inside $...$


def math_spans(t):
    """([(start, end, content)], unmatched_dollar_positions) of $...$ maths in a question text.
    '\\$' is a literal dollar. A '$' before a digit is currency ('$17,000 and ...') unless its span is a compact
    formula with an operator and no spaces ('$1/2$', '$10^8$')."""
    pos = [m.start() for m in re.finditer(r"(?<!\\)\$", t)]
    spans, loose, i = [], [], 0
    while i < len(pos):
        a = pos[i]
        if i + 1 < len(pos):
            content = t[a + 1:pos[i + 1]]
            digit_start = content[:1].isdigit()
            if content.strip() and (not digit_start or (re.search(r"[/^_\\=+*{}()]", content)
                                                        and not re.search(r"\s", content))):
                spans.append((a, pos[i + 1] + 1, content))
                i += 2
                continue
        if not t[a + 1:a + 2].isdigit():
            loose.append(a)                      # an opening $ with no partner
        i += 1
    return spans, loose


def match_text(q, cut=" "):
    """The question's prose for the text-window match: the [table] placeholder and $...$ maths removed (cut: what
    stands in their place)."""
    t = (q.get("text") or "").replace(TABLE_MARK, cut)
    spans, _loose = math_spans(t)
    for a, b, _c in reversed(spans):
        t = t[:a] + cut + t[b:]
    return t


def visual_parts(q):
    """(has_visual, problems) for a question's table and $...$ maths, which only the page image can confirm."""
    t, probs = q.get("text") or "", []
    tab = q.get("table")
    has = False
    if tab is not None:
        has = True
        if TABLE_MARK not in t:
            probs.append(f"has a table but no {TABLE_MARK} placeholder in its text")
        elif t.count(TABLE_MARK) > 1:
            probs.append(f"{t.count(TABLE_MARK)} {TABLE_MARK} placeholders for one table")
        hdr, rows = (tab.get("header"), tab.get("rows")) if isinstance(tab, dict) else (None, None)
        if not isinstance(hdr, list) or not hdr or not isinstance(rows, list) or not rows \
                or not all(isinstance(r, list) for r in rows):
            probs.append("malformed table: needs {\"header\": [..], \"rows\": [[..], ..]} with at least one row")
        else:
            for i, r in enumerate(rows, 1):
                if len(r) != len(hdr):
                    probs.append(f"table row {i} has {len(r)} cell(s), header has {len(hdr)}")
            cells = [("header", c) for c in hdr] + [(f"row {i}", c) for i, r in enumerate(rows, 1) for c in r]
            empty = [w for w, c in cells if not isinstance(c, (str, int, float)) or isinstance(c, bool)
                     or (str(c).strip() == "")]
            if empty:
                probs.append(f"table has an empty cell in {empty[0]} (write '-' for a printed dash)")
    elif TABLE_MARK in t:
        probs.append(f"{TABLE_MARK} placeholder but no table field")
    found, loose = math_spans(t)
    spans = [c for _a, _b, c in found]
    if loose:
        probs.append("unbalanced $ (write maths as $...$; a literal dollar as \\$)")
    if spans:
        has = True
        n_in = len(tokenize(" ".join(spans)))
        n_out = len(tokenize(match_text(q)))
        if n_in + n_out and n_in / (n_in + n_out) > MATH_MAX:
            probs.append(f"{n_in} of {n_in + n_out} tokens are inside $...$ (max {MATH_MAX:.0%}): only formulas "
                         f"go in $...$, the prose is matched against the paper")
    return has, probs


def receipt_sha(q):
    """What a receipt certifies: the question text, plus its table when it has one."""
    t = q.get("text") or ""
    if q.get("table") is not None:
        t += "\n" + json.dumps(q["table"], sort_keys=True, ensure_ascii=False)
    return text_sha(t)


# ----------------------------------------------------------------------------- alignment
def _lev_le(a, b, k):
    """True if the edit distance of a and b is <= k (small k, short words)."""
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > k:
            return False
        prev = cur
    return prev[-1] <= k


_EQ = {}


def tok_eq(q, c):
    """2 = same token, 1 = OCR-typo-close word (never for numbers/acronyms), 0 = different."""
    if (q.fold == c.fold) if c.ocr else (q.plain == c.plain):
        return 2
    if q.crit or c.crit == "number" or len(q.plain) < 4 or not q.plain.isalpha():
        return 0
    key = (q.fold, c.fold)
    r = _EQ.get(key)
    if r is None:
        r = 1 if _lev_le(q.fold, c.fold, max(1, len(q.fold) // 5)) else 0
        _EQ[key] = r
    return r


MATCH, FUZZY, MISMATCH, QGAP, CGAP = 2.0, 1.0, -1.0, -1.0, -0.25


def _fit(q, c):
    """Fitting alignment: all of q against a free-ended stretch of c. Returns (score, pairs)."""
    n, m = len(q), len(c)
    prev = [0.0] * (m + 1)
    ptrs = []
    for i in range(1, n + 1):
        qi = q[i - 1]
        eqrow = [tok_eq(qi, cj) for cj in c]
        cur = [prev[0] + QGAP] + [0.0] * m
        p = bytearray(m + 1)
        p[0] = 1
        for j in range(1, m + 1):
            e = eqrow[j - 1]
            d = prev[j - 1] + (MATCH if e == 2 else FUZZY if e == 1 else MISMATCH)
            u = prev[j] + QGAP
            l = cur[j - 1] + CGAP
            if d >= u and d >= l:
                cur[j] = d; p[j] = 0
            elif u >= l:
                cur[j] = u; p[j] = 1
            else:
                cur[j] = l; p[j] = 2
        ptrs.append((p, eqrow))
        prev = cur
    j = max(range(m + 1), key=lambda x: prev[x])
    score = prev[j]
    pairs = []   # (qi, cj or None, e)
    i = n
    while i > 0:
        p, eqrow = ptrs[i - 1]
        mv = p[j] if j > 0 else 1
        if mv == 0:
            pairs.append((i - 1, j - 1, eqrow[j - 1])); i -= 1; j -= 1
        elif mv == 1:
            pairs.append((i - 1, None, 0)); i -= 1
        else:
            j -= 1
    pairs.reverse()
    return score, pairs


def align(q, c, extra=0):
    """Align question tokens q against corpus tokens c. Seeds the DP on the densest stretches; extra widens the
    window for paper tokens that the question's prose leaves out (its table)."""
    n, M = len(q), len(c)
    res = {"pairs": [], "lo": None, "hi": None, "score": float("-inf")}
    if n == 0 or M == 0:
        return res
    qp, qf = {t.plain for t in q}, {t.fold for t in q}
    hits = [1 if ((t.fold in qf) if t.ocr else (t.plain in qp)) else 0 for t in c]
    w = max(n, 5)
    pre = [0]
    for h in hits:
        pre.append(pre[-1] + h)
    sums = [(pre[min(M, s + w)] - pre[s], s) for s in range(0, max(1, M - w + 1))]
    sums.sort(reverse=True)
    seeds = []
    for _sum, s in sums:
        if all(abs(s - t) >= w for t in seeds):
            seeds.append(s)
        if len(seeds) == 2:
            break
    for s in seeds:
        lo, hi = max(0, s - n - 10), min(M, s + 2 * n + 10 + extra)
        score, pairs = _fit(q, c[lo:hi])
        if score > res["score"]:
            pairs = [(qi, (cj + lo) if cj is not None else None, e) for qi, cj, e in pairs]
            res = {"pairs": pairs, "score": score}
    al = [cj for _qi, cj, e in res["pairs"] if cj is not None and e]
    res["lo"], res["hi"] = (min(al), max(al)) if al else (None, None)
    return res


def assess(q, c, al, ordered_only=False):
    """Containment metrics of question tokens q in corpus tokens c, given align() output. ordered_only (the receipt
    rescue of a vision-checked crop): word order is judged on the matched paper tokens only, so OCR speck noise
    between words ('me ef', 'ce me') does not break the trigrams."""
    n = len(q)
    aligned = {qi: (cj, e) for qi, cj, e in al["pairs"] if cj is not None and e}
    subs = {qi: cj for qi, cj, e in al["pairs"] if cj is not None and not e}
    tok = len(aligned) / n if n else 0.0
    lo, hi = al["lo"], al["hi"]
    window = c[lo:hi + 1] if lo is not None else []
    if n >= 3 and window:
        keys = [c[aligned[i][0]].fold if i in aligned else q[i].fold for i in range(n)]
        wk = ([c[cj].fold for cj in sorted(cj for cj, _e in aligned.values())] if ordered_only
              else [t.fold for t in window])
        wtri = {tuple(wk[k:k + 3]) for k in range(len(wk) - 2)}
        qtri = [tuple(keys[k:k + 3]) for k in range(n - 2)]
        tri = sum(t in wtri for t in qtri) / len(qtri)
    else:
        tri = tok
    return {"tok": tok, "tri": tri, "aligned": aligned, "subs": subs, "window": window,
            "lo": lo, "hi": hi}


# ----------------------------------------------------------------------------- bank helpers
WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10}


def _num(s):
    s = s.lower()
    return int(s) if s.isdigit() else WORDNUM.get(s)


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def group_key(qno):
    """'3(a) [2nd Q3]' -> '3 [2nd Q3]'; '1(j)' -> '1'; '2(iv)' -> '2'; either-or alternative
    '1(b) OR' / '1(b)OR' / '1 OR (b)' -> '1 OR'. None if no question number."""
    m = re.match(r"\s*Q?\s*(\d+)", str(qno), re.I)
    if not m:
        return None
    rest = str(qno)[m.end():]
    alt_re = r"(?<![A-Za-z])OR(?![A-Za-z])"          # upper-case OR only
    alt = bool(re.search(alt_re, rest))
    rest = re.sub(alt_re, " ", rest)
    while True:                                       # nested sub-labels too: 2b(i), 2(b)(ii), 5a(I), 3 (b) (i)
        nxt = re.sub(r"^\s*[.)]?\s*\(?\s*(?:[ivxlc]+|[a-z])\s*(?:\)|\.(?=\s)|(?=[\s(\[]|$))", "", rest, count=1,
                     flags=re.I)
        if nxt == rest:
            break
        rest = nxt
    key = (m.group(1) + " " + rest.strip()).strip()
    return key + " OR" if alt else key


def text_sha(s):
    return hashlib.sha1(normalize(s).encode("utf-8")).hexdigest()[:16]


ALT_POOL_RE = re.compile(r"\[\s*alt\s+(\d+)\s+of\s+(\d+)\s*\]\s*$", re.I)


def check_marks(pid, paper, qs):
    """Marks must add up to full marks allowing for choice. Returns (problems, summary); a passing paper with
    printed_gaps names each gap in its summary."""
    probs, summary = _check_marks(pid, paper, qs)
    gaps = paper.get("printed_gaps") or {}
    if summary and gaps:
        summary += " (" + "; ".join(f"printed gap Q{g}: {d.get('note', '')}" for g, d in gaps.items()) + ")"
    return probs, summary


def _check_marks(pid, paper, qs):
    probs = []
    fm = paper.get("full_marks")
    if not is_number(fm) or fm <= 0:
        return [f"paper {pid}: full_marks {fm!r} is not a positive number"], ""
    if any(not is_number(q.get("marks")) or q["marks"] <= 0 for q in qs):
        return [], ""   # reported per question
    groups = {}
    for q in qs:
        g = group_key(q.get("qno", ""))
        if g is None:
            probs.append(f"paper {pid}: cannot read a question number from qno {q.get('qno')!r} ({q.get('id')})")
            continue
        groups.setdefault(g, []).append(q)
    if probs:
        return probs, ""
    comp, opt, gv = 0.0, {}, {}
    for g, gq in groups.items():
        flags = {bool(q.get("compulsory")) for q in gq}
        if len(flags) > 1:
            probs.append(f"paper {pid}: Q{g} mixes compulsory and optional sub-parts")
            continue
        marks = sorted((float(q["marks"]) for q in gq), reverse=True)
        k_in = None
        # a choice across the group's sub-parts is stated in its stem, which is banked with the FIRST sub-part;
        # "any one of the following approaches" in 5(b) is 5(b)'s own content (AI ES2023, 2026-11-10)
        for q in sorted(gq, key=lambda x: str(x.get("qno", "")))[:1]:
            t = normalize(q.get("text", ""))
            m = re.search(r"\b(?:any|attempt)\s+(\w+)\b", t, re.I)
            if not (m and _num(m.group(1)) and len(gq) > 1):
                continue
            # "any two of the following: i. .. ii. .. iii. .." inside ONE sub-part is that sub-part's own
            # choice (it carries its full marks); only a choice across banked sub-parts is group-level. "Any two:
            # (i) .. (ii) .." over exactly its own two items (labels that are not the group's banked sub-parts) is
            # also its own wording (HPC ES2024 7(b), 2026-11-08)
            items = set(x.lower() for x in re.findall(r"(?:^|[\s(])([ivx]+|[a-h]|\d{1,2})[.)]\s", t[m.end():], re.I))
            banked = {x.lower() for b in gq for x in re.findall(r"\(([ivx]+|[a-z])\)", b.get("qno", ""), re.I)}
            if len(items) > _num(m.group(1)) or len(items - banked) >= _num(m.group(1)):
                continue
            # a group-level choice names its choice set: "any two of the following", "answer any two", or the
            # banked sub-part labels right after it ("(any two). (i) ..."). A free "examine any two distance
            # measures" is the question's own content, not a choice over sub-parts.
            tail = t[m.end():m.end() + 40]
            if not (re.search(r"\b(?:of|from)\s+the\s+following\b", tail, re.I)
                    or re.search(r"\b(?:answer|attempt)\s+any\b", t[max(0, m.start() - 8):m.end()], re.I)
                    or re.match(r"[\s).,:;\]]*\(?(?:[ivx]+|[a-h])[.)]\s", tail, re.I)
                    or re.search(r"\bshort\s+notes?\b", t[:m.end()], re.I)):
                continue
            k_in = _num(m.group(1))
        if k_in and k_in >= len(gq):
            probs.append(f"paper {pid}: Q{g} says 'any {k_in}' but only {len(gq)} part(s) are banked: "
                         f"a sub-part is missing")
            continue
        gv[g] = (sum(marks[:k_in] if k_in else marks), flags == {True})
    # a question printed incomplete on the paper (header "[5+5=10]", only 5(a) printed): the paper entry names it
    # in printed_gaps {"5": {"header_marks": 10, "note": "..."}}; the slot counts its header marks, the summary says so
    gaps = paper.get("printed_gaps") or {}
    for gn, gd in gaps.items():
        hm = gd.get("header_marks") if isinstance(gd, dict) else None
        if not is_number(hm) or not str(gd.get("note", "")).strip():
            probs.append(f"paper {pid}: printed_gaps Q{gn} needs header_marks and a note saying what is missing")
        elif gn not in gv:
            probs.append(f"paper {pid}: printed_gaps names Q{gn}, which has no banked part")
        else:
            gv[gn] = (float(hm), gv[gn][1])
    # either-or pairs ("Qn ... OR ..."): Qn and Qn OR are ONE choice slot worth one alternative; so is an
    # alternative pool "Qn [alt k of N]" (IPA ES2021SP: every question offers N equal alternatives, answer one)
    slots, pool_n = {}, {}
    for g in gv:
        pm = ALT_POOL_RE.search(g)
        if pm:
            base = g[:pm.start()].strip()
            pool_n.setdefault(base, set()).add(int(pm.group(2)))
        else:
            base = g[:-3] if g.endswith(" OR") else g
        slots.setdefault(base, []).append(g)
    for base, alts in slots.items():
        if base in pool_n:
            ns = pool_n[base]
            if len(ns) > 1 or len(alts) != next(iter(ns)) or any(not ALT_POOL_RE.search(a) for a in alts):
                probs.append(f"paper {pid}: Q{base} alternative pool has {len(alts)} banked of "
                             f"{'/'.join(map(str, sorted(ns)))}: an alternative is missing or mislabelled")
                continue
            if len({(round(gv[a][0], 6), gv[a][1]) for a in alts}) > 1:
                probs.append(f"paper {pid}: Q{base} alternatives carry different marks "
                             f"({', '.join(f'{gv[a][0]:g}' for a in alts)}): sub-part missing or extra?")
                continue
            val, is_comp = gv[alts[0]]
            if is_comp:
                comp += val
            else:
                opt[base] = val
            continue
        if base not in gv:
            probs.append(f"paper {pid}: Q{base} OR is banked but its first alternative Q{base} is not")
            continue
        if len(alts) == 2:
            (v1, c1), (v2, c2) = gv[base], gv[base + " OR"]
            if abs(v1 - v2) > 1e-6 or c1 != c2:
                probs.append(f"paper {pid}: Q{base} ({v1:g}) and its OR alternative ({v2:g}) carry different "
                             f"marks: sub-part missing or extra?")
                continue
        val, is_comp = gv[base]
        if is_comp:
            comp += val
        else:
            opt[base] = val
    if probs:
        return probs, ""
    pat = normalize(paper.get("pattern", ""))
    want_k = want_n = None
    m = re.search(r"\bany\s+(\w+)\s+(?:questions?\s+)?(?:of|from)\s+(?:Q\.?\s*(\d+)\s*(?:-|to)\s*Q?\.?\s*(\d+)|the\s+(?:remaining|rest|other)\s+(\w+))",
                  pat, re.I)
    if m:
        want_k = _num(m.group(1))
        if m.group(2):
            want_n = int(m.group(3)) - int(m.group(2)) + 1
        elif m.group(4):
            want_n = _num(m.group(4))
    m = re.search(r"Q\.?\s*(\d+)\s+compulsory\s*\(?\s*(\d+)\s*x\s*(\d+(?:\.\d+)?)", pat, re.I)
    if m:
        g = m.group(1)
        gq = groups.get(g, [])
        n1, m1 = int(m.group(2)), float(m.group(3))
        if len(gq) != n1 or any(abs(float(q["marks"]) - m1) > 1e-6 for q in gq):
            probs.append(f"paper {pid}: pattern says Q{g} is {n1} x {m1:g} marks, bank has "
                         f"{len(gq)} part(s) worth {[q['marks'] for q in gq]}")
    if not opt:
        if abs(comp - fm) > 1e-6:
            probs.append(f"paper {pid}: banked marks add up to {comp:g}, full marks {fm:g} (no optional questions)")
        return probs, f"{comp:g} compulsory = {fm:g}"
    # sectioned choice: two or more "any k of Qa-Qb" clauses (e.g. "any 1 of Q2-Q3; any 1 of Q4-Q5") are separate
    # sections; marks are equal within a section, and compulsory + sum(k x section marks) = full marks
    secs = [(_num(a), int(lo), int(hi)) for a, lo, hi in
            re.findall(r"\bany\s+(\w+)\s+(?:questions?\s+)?(?:of|from)\s+Q\.?\s*(\d+)\s*(?:-|to)\s*Q?\.?\s*(\d+)", pat, re.I)]
    if len(secs) > 1 and all(s[0] for s in secs):
        total, parts, seen = comp, [], set()
        for k_s, lo, hi in secs:
            want = [str(n) for n in range(lo, hi + 1)]
            have = [g for g in want if g in opt]
            seen.update(have)
            if len(have) != len(want):
                probs.append(f"paper {pid}: pattern section Q{lo}-Q{hi} lists {len(want)} question(s), bank has "
                             f"{len(have)} ({', '.join('Q' + g for g in have)})")
                continue
            sv = sorted(set(round(opt[g], 6) for g in have))
            if len(sv) > 1:
                probs.append(f"paper {pid}: section Q{lo}-Q{hi} carries unequal marks "
                             f"({', '.join(f'Q{g}={opt[g]:g}' for g in have)}): sub-part missing or extra?")
                continue
            if not (1 <= k_s <= len(have)):
                probs.append(f"paper {pid}: section Q{lo}-Q{hi} says any {k_s} of {len(have)}")
                continue
            total += k_s * sv[0]
            parts.append(f"{k_s} of Q{lo}-Q{hi} x {sv[0]:g}")
        stray = [g for g in opt if g not in seen]
        if stray:
            probs.append(f"paper {pid}: optional {', '.join('Q' + g for g in stray)} outside every pattern section")
        if not probs and abs(total - fm) > 1e-6:
            probs.append(f"paper {pid}: compulsory {comp:g} + sections ({'; '.join(parts)}) = {total:g}, "
                         f"full marks {fm:g}")
        return probs, ("" if probs else f"{comp:g} compulsory + " + " + ".join(parts) + f" = {fm:g}")
    vals = sorted(set(round(v, 6) for v in opt.values()))
    if len(vals) > 1:
        detail = ", ".join(f"Q{g}={v:g}" for g, v in opt.items())
        probs.append(f"paper {pid}: optional questions carry unequal marks ({detail}): sub-part missing or extra?")
        return probs, ""
    v = vals[0]
    k = (fm - comp) / v
    if abs(k - round(k)) > 1e-6 or not (1 <= round(k) <= len(opt)):
        probs.append(f"paper {pid}: compulsory {comp:g} + k x {v:g} cannot make full marks {fm:g} "
                     f"with {len(opt)} optional question(s)")
        return probs, ""
    k = round(k)
    if want_k is not None and want_k != k:
        probs.append(f"paper {pid}: pattern says answer {want_k} optional questions, the marks imply {k}")
    n_alts = sum(len(slots[b]) for b in opt)       # a pattern may count either-or alternatives separately
    if want_n is not None and want_n not in (len(opt), n_alts):
        probs.append(f"paper {pid}: pattern lists {want_n} optional questions, bank has {len(opt)} "
                     f"({', '.join('Q' + g for g in opt)})")
    ors = sum(1 for b in opt if len(slots[b]) == 2 and b not in pool_n)
    return probs, (f"{comp:g} compulsory + {k} of {len(opt)} x {v:g} = {fm:g}"
                   + (f" ({ors} either-or pair(s))" if ors else ""))


def receipts_path(work):
    return work / "receipts" / "receipts.json"


# ----------------------------------------------------------------------------- word and sign evidence
CUT = "\ufffc"            # stands where a [table] or $...$ span was taken out of a question's text
NEG_WORDS = frozenset("no not non never none nor neither cannot without except unless".split())
# printed look-alikes (rn/m, cl/d, i/l) that are both real words: a misread is not a safe explanation for these
REAL_LOOKALIKES = frozenset(
    "modern modem corn com burn bum barn bam torn tom born bom darn dam stern stem turn tum clear dear close dose "
    "clock dock click dick clip dip clam clan dan clash dash clot dot cloth doth fail fall mail mall tail tall hail "
    "hall bail ball pail pall ail all wail wall sail aim alm".split())
# words that ocr_fixes notes are written in: they name a difference only inside quotes
FIX_PROSE = frozenset(
    "a an and any are as at be by both but for from has have image in into is it its line lost missing no not of on one "
    "only or out page paper printed question read reads same scan shows table text than that the then there this to two "
    "was were with without word words written ocr layer token tokens never none each all".split())
QUOTED_RE = re.compile(r"(?<![A-Za-z0-9])'([^']+)'(?![A-Za-z0-9])|\"([^\"]+)\"")
SIGN_PAIRS = (("<=", "\u2264"), ("=<", "\u2264"), (">=", "\u2265"), ("!=", "\u2260"), ("+/-", "\u00b1"))
SIGNS_LEFT = "-+\u00b1<>\u2264\u2265=\u2260~\u2248$\u20b9\u20ac\u00a3^\u221a*/."
SIGNS_RIGHT = "%\u2030\u00b0^!*/+-=<>\u2264\u2265\u2260\u00b1"
LABEL_RE = re.compile(r"[(\[]\s*[A-Za-z]{1,4}\s*[)\]]|(?:^|\s)[A-Za-z]{1,3}\s*[).]\s|\bOR\b")
LINE_LABEL_RE = re.compile(r"\n\W*[A-Za-z]{1,4}\s*[).\]]\s|[(\[]\s*[A-Za-z]{1,4}\s*[)\]]|\bOR\b")


def _pack(g):
    for a, b in SIGN_PAIRS:
        g = g.replace(a, b)
    return g


def sign_left(t, prev):
    """The signs printed directly before a number ('-', '<=', '$', '.'); None if unknown (a formula was cut there)."""
    g = _pack(t.pre)
    if g.rstrip().endswith("."):                       # '.40' is a decimal; '. 40' and 'fig.40' are punctuation
        return "." if g.endswith(".") and not g[-2:-1].isalnum() and (len(g) > 1 or prev is None) else ""
    m = re.search(r"[\s" + re.escape(SIGNS_LEFT) + r"]*$", g)
    run = re.sub(r"\s", "", m.group(0))
    if CUT in g[max(0, m.start() - 1):]:
        return None
    before = g[:m.start()].rstrip()
    if run[:1] == "*" and not (before[-1:].isalnum() or before[-1:] in tuple(")]") or not before and prev is not None
                               and "\n" not in g):
        run = run[1:]                                  # '* CS201': a bullet, not a product
    if run == "-" and (g == "-" and prev is not None and not prev.crit      # 'Go-Back-7': a hyphen
                       or g.endswith((" ", "\n")) and not before[-1:].isalnum() and before[-1:] not in tuple(")]")
                       and not (prev is not None and prev.crit and not before)):
        return ""                                      # ': - 7 nodes': a dash or a bullet
    return run.replace(".", "")


def sign_right(t):
    """The signs printed directly after a number ('%', '^', a degree sign); None if unknown."""
    g = _pack(t.post)
    m = re.match(r"[\s" + re.escape(SIGNS_RIGHT) + "]*", g)
    run = re.sub(r"\s", "", m.group(0))
    if CUT in g[:m.end() + 1]:
        return None
    if run == "-" and (g[1:2].isalpha() or m.end() == len(g)):
        return ""                                      # '7-bit', or a dash before the next word
    return run


def _signs(toks, j):
    return sign_left(toks[j], toks[j - 1] if j else None), sign_right(toks[j])


UNIT_LETTERS = "ABCFHJKLNTVWbghlmsv"


def _unit(t):
    """A one-letter unit right after a number ('60 s'), or None."""
    m = re.match(rf"\s*([{UNIT_LETTERS}])(?![A-Za-z0-9)\].'(])", t.post)
    return m.group(1).casefold() if m else None


def _unit_case(toks, j):
    """What the case of a unit says: 'b' or 'B' (bits, bytes) and 'm' or 'M' (milli, mega; only after a number). None
    where it says nothing (another word, or a unit in capitals throughout, 'MBPS')."""
    raw = re.sub(r"^[\d.,]+", "", toks[j].raw)
    after = raw != toks[j].raw or j and toks[j - 1].crit == "number" and not toks[j].pre.strip()
    if len(raw) > 2 and raw.isupper():
        return None
    m = re.fullmatch(r"([KMGTPkmgtp]?i?)([bB])(?:ps|/?s)?", raw)
    if m and (after or m.group(1) or raw.lower() == "bps"):
        return (m.group(1)[:1] if m.group(1)[:1] in ("m", "M") else "") + m.group(2)
    m = re.fullmatch(r"([mM])(?:[WVAJ]|Hz)", raw)
    return m.group(1) if m and after else None


def same_signs(a, b, ocr):
    """OCR may lose or add a lone '=' ('m = 3' read as 'm 3'); every other sign counts."""
    return all(x is None or y is None or x == y or ocr and {x, y} == {"=", ""} for x, y in zip(a, b))


def _atoms(toks, a, b):
    """[(letters and digits, token index or None)] strictly between token a and token b, single letters included."""
    out = []
    for k in range(a + 1, b + 1):
        gap = toks[k].pre if k < len(toks) else (toks[-1].post if toks else "")
        out += [(x, None) for x in re.findall(r"[A-Za-z0-9\u03bc]+", gap)]
        if k < b:
            out.append((toks[k].raw, k))
    return out


GREEK = "\u0391-\u03a9\u03b1-\u03c9\u03d0-\u03f6"
OPERATORS = "<>\u2264\u2265\u2260+*\u00f7\u00b1=|\u2208\u2209\u2282\u2286\u222a\u2229\u2227\u2228\u00ac\u2192\u2190\u2194\u21d2\u2200\u2203\u221a\u221e\u2211\u220f/-"
SYMBOL_RE = re.compile(rf"[A-Za-z{GREEK}]|[{re.escape(OPERATORS)}]")
# what OCR prints for a symbol it cannot read; anything else in its place is another symbol
OCR_SHAPES = ["l1Ii|!", "0OoQ\u03b8\u0398\u03c3", "5Ss", "2Zz", "8B\u03b2", "xX*\u00d7", "vV\u2228", "aA\u03b1\u2200\u2227", "uU\u03bc", "wW\u03c9",
              "pP\u03c1", "yY\u03b3", "nN\u03b7", "eE\u03b5\u2203\u2211", "kK\u03ba", "cC", "tT\u03c4", "jJ", "mM"]
OCR_GREEK = {"\u03bb": "A2a4XxhiN", "\u03bc": "uplHwyj4n", "\u03b1": "aoxcq0", "\u03b2": "BfpP86", "\u03b4": "85d6oS", "\u03b8": "0O68@9Q", "\u03c3": "oc0OGa",
             "\u03b3": "yYvV", "\u03b5": "eEcs", "\u03b7": "nN", "\u03c0": "nmTa", "\u03c6": "0Oo9dpg@", "\u03c9": "wWo0", "\u03c4": "tTr",
             "\u2211": "Y2EX>", "\u221a": "vVNJ", "\u2208": "eEcC", "\u2264": "S$s", "\u2265": "2z", "\u2192": "-", "\u2229": "nNMm", "\u222a": "uUyV"}


def _gap(toks, k):
    """The text before token k (k = len(toks): the text after the last one)."""
    return toks[k].pre if k < len(toks) else (toks[-1].post if toks else "")


def _parts(toks, a, b):
    """[(text, token index or None, (gap, position) of a single letter or operator or None)] strictly between tokens a
    and b. A hyphen or slash is an operator only between single letters or brackets, and an operator that touches a
    number belongs to the number's own check (same_signs)."""
    out = []
    for k in range(a + 1, b + 1):
        g = _pack(_gap(toks, k))
        lead = re.match(r"[\s" + re.escape(SIGNS_RIGHT) + "]*", g).end() if k and toks[k - 1].crit == "number" else 0
        tail = len(g) - len(re.search(r"[\s" + re.escape(SIGNS_LEFT) + "]*$", g).group(0)) \
            if k < len(toks) and toks[k].crit == "number" else len(g)
        for m in SYMBOL_RE.finditer(g):
            x = m.group(0)
            if x in OPERATORS and not lead <= m.start() < tail:
                continue
            if x == "|" and "(" not in g[:m.start()]:           # a table's border, not P(A|B)
                continue
            if x in "-/":
                left, right = g[:m.start()].rstrip()[-1:], g[m.end():].lstrip()[:1]
                if not ((left.isalpha() or left in tuple(")]}")) and (right.isalpha() or right in tuple("([{"))):
                    continue
            out.append((x, None, (k, m.start())))
        if k < b:
            out.append((toks[k].raw, k, None))
    return out


def _alike(a, b, ocr):
    """3 = the same letter, operator or word, 2 = an OCR shape of it, 0 = another one."""
    if a == b:
        return 3
    if len(a) > 1 or len(b) > 1:
        return 3 if (a.casefold().translate(_FOLD) == b.casefold().translate(_FOLD) if ocr else a.casefold() == b.casefold()) else 0
    if not ocr:
        return 0
    return 2 if any(a in g and b in g for g in OCR_SHAPES) or b in OCR_GREEK.get(a, "") or a in OCR_GREEK.get(b, "") else 0


def _skeleton(s, ocr):
    s = re.sub(r"[^a-z0-9.\u03bc]", "", s.casefold())
    if ocr:
        s = s.translate(_FOLD).replace("rn", "m").replace("vv", "w").replace("cl", "d")
    return s


def _real_swap(a, b):
    a, b = a.casefold(), b.casefold()
    return a != b and a in REAL_LOOKALIKES and b in REAL_LOOKALIKES


def _label(t):
    """A question number or sub-part label ('5.', 'ii)', 'Q3'), or the OR between two alternatives."""
    return bool(t.raw == "OR" or re.fullmatch(r"[ivxl1]+|q?\d{1,2}[a-z]?", t.plain)
                and (re.match(r"\s*[).:]", t.post) and not re.match(r"[.:]\d", t.post) or "\n" in t.pre))


class Reading:
    """One reading of the paper (its corpus text, or the fresh OCR of the receipt crop) aligned to the question."""

    def __init__(self, qt, toks, a):
        self.qt, self.toks, self.a = qt, toks, a
        self.exact = {i: cj for i, (cj, e) in a["aligned"].items()
                      if e == 2 and not _real_swap(qt[i].raw, toks[cj].raw)}
        self.keys = sorted(self.exact)
        self.joined_q, self.joined_c = set(), set()
        self._joins()

    def around(self, i):
        """The exactly matched question tokens before and after token i (or None)."""
        k = bisect.bisect_left(self.keys, i)
        after = next((x for x in self.keys[k:k + 2] if x > i), None)
        return (self.keys[k - 1] if k else None), after

    def _joins(self):
        """Words that differ only by a space, a line-end hyphen or an OCR look-alike (rn/m, l/1, 0/O) between two
        matched words: runs of 1-6 pieces with the same letters."""
        n, done = len(self.qt), set()
        for i in range(n):
            if i in self.exact:
                continue
            x, y = self.around(i)
            if (x, y) in done or (x is None and y is None):
                continue
            done.add((x, y))
            cx = self.exact[x] if x is not None else max(-1, self.exact[y] - (y + 6))
            cy = self.exact[y] if y is not None else min(len(self.toks), self.exact[x] + (n - x) + 6)
            qa = _atoms(self.qt, x if x is not None else -1, y if y is not None else n)
            ca = _atoms(self.toks, cx, cy)
            ocr = any(t.ocr and not t.strict for t in self.toks[max(cx, 0):cy + 1])
            runs = {}
            for p in range(len(ca)):
                s = ""
                for r in range(p, min(len(ca), p + 6)):
                    s += ca[r][0]
                    runs.setdefault(_skeleton(s, ocr), (p, r))
            p = 0
            while p < len(qa):
                s, hit = "", None
                for r in range(p, min(len(qa), p + 6)):
                    s += qa[r][0]
                    sk = _skeleton(s, ocr)
                    if len(sk) >= 2 and sk in runs and any(k is not None for _x, k in qa[p:r + 1]):
                        c0, c1 = runs[sk]
                        neg = [any(x.casefold() in NEG_WORDS for x, _k in z) for z in (qa[p:r + 1], ca[c0:c1 + 1])]
                        if not (r == p and c0 == c1 and _real_swap(qa[p][0], ca[c0][0])) and neg[0] == neg[1]:
                            hit = (r, c0, c1)
                if hit:
                    self.joined_q |= {k for _x, k in qa[p:hit[0] + 1] if k is not None}
                    self.joined_c |= {k for _x, k in ca[hit[1]:hit[2] + 1] if k is not None}
                    p = hit[0] + 1
                else:
                    p += 1

    def symbols(self):
        """(the question's letters and operators that this reading shows, {(gap, position)}; what it prints instead of
        the others, {(gap, position): text}; letters and operators that only the paper has, {(gap, letter)})."""
        shown, instead, extra = set(), {}, set()
        n, keys = len(self.qt), self.keys
        if not keys:
            return shown, instead, extra
        ends = [(-1, max(-1, self.exact[keys[0]] - keys[0] - 6))] + [(i, self.exact[i]) for i in keys]
        ends.append((n, min(len(self.toks), self.exact[keys[-1]] + n - keys[-1] + 6)))
        for (x, cx), (y, cy) in zip(ends, ends[1:]):
            qa = _parts(self.qt, x, y)
            mine = [p for p, a in enumerate(qa) if a[2]]
            tight = x >= 0 and y < n and y == x + 1 and cy == cx + 1 and CUT not in _gap(self.qt, y)
            if not mine and not tight or cy <= cx:
                continue
            ca = _parts(self.toks, cx, cy)[:200]
            ocr = any(t.ocr and not t.strict for t in self.toks[max(cx, 0):cy + 1])
            best = [[0] * (len(ca) + 1) for _ in range(len(qa) + 1)]
            for p in range(len(qa) - 1, -1, -1):
                for r in range(len(ca) - 1, -1, -1):
                    e = _alike(qa[p][0], ca[r][0], ocr)
                    best[p][r] = max(best[p + 1][r], best[p][r + 1], e + best[p + 1][r + 1] if e else 0)
            p = r = 0
            took = set()
            while p < len(qa) and r < len(ca):
                e = _alike(qa[p][0], ca[r][0], ocr)
                if e and best[p][r] == e + best[p + 1][r + 1]:
                    if qa[p][2]:
                        shown.add(qa[p][2])
                    took.add(r); p += 1; r += 1
                elif best[p][r] == best[p + 1][r]:
                    p += 1
                else:
                    r += 1
            # a letter run into its neighbour ('A is' read as 'Ais', 'A|B' as 'A1B')
            runs = set()
            for r in range(len(ca)):
                w = ""
                for u in range(r, min(len(ca), r + 6)):
                    if ca[u][0] in OPERATORS and ca[u][0] != "|":
                        break
                    w += ca[u][0].replace("|", "l")
                    runs.add(_skeleton(w, ocr))
            for p in mine:
                if qa[p][2] in shown or qa[p][0] in OPERATORS and qa[p][0] != "|":
                    continue
                for a in range(max(0, p - 5), p + 1):
                    for b in range(p + 1, min(len(qa), a + 6) + 1):
                        run = [z[0] for z in qa[a:b]]
                        if len(run) > 1 and not any(z in OPERATORS and z != "|" for z in run) \
                                and _skeleton("".join(run).replace("|", "l"), ocr) in runs:
                            shown.add(qa[p][2])
            said = " ".join(z[0] for r, z in enumerate(ca) if r not in took)[:24]
            for p in mine:
                if qa[p][2] not in shown:
                    instead[qa[p][2]] = said or "nothing"
            if tight:
                # (an operator beside a number of the question is that number's own check)
                num = any(0 <= k < n and self.qt[k].crit == "number" or 0 <= k < n and any(c.isdigit() for c in self.qt[k].raw)
                          for k in (x, y))
                # (nor is a mark that opens a printed line, a bullet read as 'e' or '*', a letter of the text, unless a
                # bracket or an operator follows: 'T(n) =')
                extra |= {(y, z[0]) for r, z in enumerate(ca) if r not in took and z[2] and not (num and z[0] in OPERATORS)
                          and not (re.search(r"\n\s*$", _pack(_gap(self.toks, z[2][0]))[:z[2][1]])
                                   and not re.match(r".(?:[(^_]|\s*[=<>\u2264\u2265+])", _pack(_gap(self.toks, z[2][0]))[z[2][1]:]))}
        return shown, instead, extra

    def there(self, i):
        """What this reading shows at question token i, for the message."""
        j = self.a["aligned"][i][0] if i in self.a["aligned"] else self.a["subs"].get(i)
        return self.toks[j].raw if j is not None else "nothing"

    def left_out(self):
        """[(paper token index, anchor before, anchor after, kind)] of paper tokens inside the matched window that the
        question does not have. kind: 'cut' beside a table or formula, 'line' alone between two matched words of one
        line, 'block' in a stretch of several lines (a figure's place), else ''."""
        used = {cj for cj, _e in self.a["aligned"].values()} | self.joined_c
        out = []
        for x, y in zip(self.keys, self.keys[1:]):
            cx, cy = self.exact[x], self.exact[y]
            if cy - cx < 2:
                continue
            gaps = [self.toks[j].pre for j in range(cx + 1, cy + 1)]
            kind = ("cut" if any(CUT in self.qt[k].pre for k in range(x + 1, y + 1)) else
                    "line" if cy - cx == 2 and y == x + 1 and not "".join(gaps).strip(" ") else
                    "block" if cy - cx > 3 and "\n" in "".join(gaps) else "")
            # '(i)' read as '(1)': the single letters and signs of the question at this spot
            mine = {a.casefold().translate(_FOLD) for k in range(x + 1, y + 1)
                    for a in re.findall(r"[A-Za-z]", self.qt[k].pre)} if self.toks[cx].ocr else set()
            out += [(j, x, y, kind) for j in range(cx + 1, cy) if j not in used and self.toks[j].fold not in mine]
        return out

    def beyond(self):
        """Paper tokens printed right before and right after the matched text, up to the next label, header or
        margin number: words cut off the question's start or end. Two lists of token indexes."""
        if not self.keys:
            return [], []
        toks, head, tail = self.toks, [], []
        lo, hi = self.exact[self.keys[0]], self.exact[self.keys[-1]]
        page = toks[hi].page
        # where the reading keeps its printed lines a label starts a line: 'C. Justify' or 'n) time' inside one is text
        label = LINE_LABEL_RE if any("\n" in t.pre for t in toks) else LABEL_RE
        if self.keys[-1] == len(self.qt) - 1 and CUT not in self.qt[-1].post:
            for j in range(hi + 1, min(len(toks), hi + 13)):
                if label.search(toks[j].pre) or toks[j].page != page or toks[j].furn or _label(toks[j]) \
                        or toks[j].crit == "number" and re.match(r"['\"\s]*[.?!)\]]", toks[j].pre):
                    break
                tail.append(j)
        page = toks[lo].page
        if self.keys[0] == 0 and CUT not in self.qt[0].pre:
            for j in range(lo - 1, max(-1, lo - 13), -1):
                if label.search(toks[j + 1].pre) or toks[j].page != page or toks[j].furn or _label(toks[j]) \
                        or toks[j].crit == "number" and j and toks[j - 1].raw in ("No", "NO", "Question", "QUESTION"):
                    break
                head.insert(0, j)
        return head, tail


UNITS = frozenset("ns us ms sec min hr hz khz mhz ghz bps kbps mbps gbps kb mb gb tb kib mib bit bits byte bytes mm cm km kg mg "
                  "kw mw rs inr usd db".split())


def _wordy(t, vocab=()):
    """A paper token that counts when it is missing from the question: a number, or a word. A 2-3 letter token is a
    word only if the bank uses it elsewhere (vocab), or it is a unit or a negation: OCR makes many out of figures."""
    if t.crit == "number":
        if t.pipe and ("\n" in t.pre or "\n" in t.post):
            return False                              # a rule or table border at a line's edge
        return bool(re.fullmatch(r"\d+(?:\.\d+)?(?:st|nd|rd|th)?", t.plain))
    return t.raw.replace("'", "").isalpha() and (
        len(t.raw) >= 4 or not t.ocr or t.strict or t.plain in NEG_WORDS or t.plain in UNITS
        or t.plain in PROSE or t.plain in vocab)


def foreign_runs(s):
    """Runs of letters that are neither Latin nor single Greek symbols (another script, look-alike letters)."""
    out = []
    for m in re.finditer(r"[^\W\d_]+", normalize(s)):
        w = m.group(0)
        other = [c for c in w if not c.isascii() and not unicodedata.name(c, "").startswith(("LATIN", "GREEK"))]
        greek = [c for c in w if unicodedata.name(c, "").startswith("GREEK")]
        if other or len(greek) >= 4:
            out.append(w)
    return out


LEFT_OUT_RE = re.compile(r"left out|omitted|removed|not part|noise|belongs? to|figure|margin|marks", re.I)
PLACE_RE = re.compile(r"\b(after|before) (?:'([^']+)'|\"([^\"]+)\")")
TIMES_RE = re.compile(r"\((\d+) times\)")


def left_clause(clause):
    """The place (a match) of a clause about paper text that the question leaves out, or None."""
    return PLACE_RE.search(clause) if LEFT_OUT_RE.search(clause) else None


def own_fixes(q):
    """ocr_fixes without the clauses about left-out text: those name words of the paper that the question does not have,
    so they excuse nothing that the question does have."""
    return "; ".join(c for c in re.split(r";\s", normalize(q.get("ocr_fixes") or ""))
                     if not (left_clause(c) or re.search(r"\bleft out\b", c, re.I)))


MISREAD_RE = re.compile(r"\b(was|were)\s+(?:[a-z]+\s+){0,2}(?:" + QUOTED_RE.pattern + ")")


def noted_text(q):
    """own_fixes without the paper's side of "'x' was 'y'": the question prints x, so y excuses nothing in it."""
    return MISREAD_RE.sub(r"\1 ", own_fixes(q))


def _noted_forms(q):
    """What ocr_fixes quotes as the question's own form, without spaces: (single letters and operators with how often
    they are noted, "(3 times)" counts), longer forms). A longer form counts only where it stands in the question."""
    singles, longer = collections.Counter(), []
    for clause in re.split(r"[;,]\s", own_fixes(q)):
        ours = re.split(r"\bwas\b|\bwere\b", clause)[0]
        for m in QUOTED_RE.finditer(ours):
            w = re.sub(r"\s", "", _pack(m.group(1) or m.group(2)))
            if len(w) == 1:
                times = TIMES_RE.search(clause)
                singles[w] += int(times.group(1)) if times else 1
            elif w:
                longer.append(w)
    return singles, longer


def named_words(q):
    """(words ocr_fixes names, words it names inside quotes)."""
    fx = noted_text(q)
    quoted = {t.plain for m in QUOTED_RE.finditer(fx) for t in tokenize(m.group(1) or m.group(2))}
    return quoted | {t.plain for t in tokenize(fx) if t.plain not in FIX_PROSE}, quoted


class LeftOut:
    """Paper words that ocr_fixes accounts for although the question lacks them. A clause names each one, says why, and
    where: "'5' after 'any two' is a marks number, left out". It excuses as many as it names ("(3 times)"), at that
    place only, and never a negation. The paper's side of "'x' was 'y'" is excused beside x."""

    def __init__(self, q, qt):
        self.qt, self.items = qt, []                   # [word, how many, side, plain word it stands beside]
        for clause in re.split(r";\s", normalize(q.get("ocr_fixes") or "")):
            parts = re.split(r"\bwas\b|\bwere\b", clause)
            if len(parts) > 1:
                ours = [t.plain for t in tokenize(parts[0])]
                for m in QUOTED_RE.finditer(" ".join(parts[1:])):
                    self.items += [[t.plain, 1, "beside", w] for t in tokenize(m.group(1) or m.group(2))
                                   if t.plain not in ours for w in ours[:1]]
            place = left_clause(clause)
            if not place:
                continue
            words = tokenize(place.group(2) or place.group(3))
            words = [t.plain for t in words] or re.findall(r"[^\W_]", place.group(2) or place.group(3))
            if not words:
                continue
            times = TIMES_RE.search(clause)
            rest = clause[:place.start()] + clause[place.end():]
            for m in QUOTED_RE.finditer(rest):
                w = (m.group(1) or m.group(2)).strip()
                near = (words[-1] if place.group(1) == "after" else words[0]).casefold()
                self.items += [[x, int(times.group(1)) if times else 1, place.group(1), near]
                               for x in ([w] if len(w) == 1 and not w.isdigit() else [t.plain for t in tokenize(w)])]

    def __call__(self, word, x, y):
        """True (and one use of the note is spent) if the paper's word, printed between the question's tokens x and y,
        is noted as left out there."""
        if word in NEG_WORDS:
            return False
        sides = {"after": range(max(x, 0), min(y, len(self.qt))), "before": range(max(x + 1, 0), min(y + 1, len(self.qt)))}
        for it in self.items:
            if it[0] != word or it[1] < 1:
                continue
            near = [self.qt[i] for side in (("after", "before") if it[2] == "beside" else (it[2],)) for i in sides[side]]
            gaps = " ".join(_gap(self.qt, i) for i in range(max(x, 0), min(y + 1, len(self.qt) + 1)))
            if any(t.plain == it[3] for t in near) or len(it[3]) == 1 and re.search(rf"\b{re.escape(it[3])}\b", gaps, re.I):
                it[1] -= 1
                return True
        return False


def _plain(w):
    w = w.casefold().replace("'", "")
    return _numcanon(w) if any(c.isdigit() for c in w) else w


def check_evidence(q, qt, one, two, may_name, vocab=()):
    """Every word and every sign at a number needs evidence. one: the reading that decides; two: the other reading
    or None; may_name: vision-checked with a good receipt, so ocr_fixes may name a difference.
    Returns (reasons, notes, left) - left: paper words the question lacks [(token index or None, word)], which the
    caller clears when they belong to another question of the paper."""
    reasons, notes = [], []
    named, quoted = named_words(q)
    fixes = re.sub(r"\s", "", _pack(own_fixes(q)))
    maths = re.sub(r"\s", "", _pack(normalize(" ".join(x for _a, _b, x in math_spans(q.get("text") or "")[0]))))
    gone = LeftOut(q, qt) if may_name else (lambda *_a: False)
    clean = any(not t.ocr or t.strict for r in (one, two) if r is not None for t in r.a["window"][:1])

    def excused(i, t):
        there = _plain(one.there(i))
        if t.plain in NEG_WORDS:                       # the paper must print something there, misread
            return may_name and not clean and t.plain in quoted and there != "nothing"
        # another word of the course, legible in that place and not in the note: a swap, not a misread
        if min(len(there), len(t.plain)) >= 4 and there in vocab and there not in named and there != "nothing" and not _lev_le(there, t.plain, 2):
            return False
        return may_name and t.plain in named

    bad = []
    judged = {one.a["subs"][i] for i, t in enumerate(qt) if t.crit and i in one.a["subs"]}     # by the number rule
    for i, t in enumerate(qt):
        if t.crit or i in one.exact or i in one.joined_q:
            continue
        if two is not None and (i in two.exact or i in two.joined_q):
            continue
        judged.add(one.a["subs"].get(i))
        if excused(i, t):
            notes.append(f"'{t.raw}' for '{one.there(i)}' (ocr_fixes; see the receipt)")
        else:
            bad.append(f"'{t.raw}' (the paper has '{one.there(i)}')")
    if bad:
        reasons.append(f"{len(bad)} unexplained edit(s) vs the paper (name OCR fixes in ocr_fixes): "
                       + ", ".join(bad[:6]))
    # signs and one-letter units at a number
    for i, t in enumerate(qt):
        if t.crit != "number":
            continue
        mine, seen = _signs(qt, i), [(r, r.exact[i]) for r in (one, two) if r is not None and i in r.exact]
        if seen and not any(same_signs(mine, _signs(r.toks, j), r.toks[j].ocr) for r, j in seen):
            r, j = seen[0]
            theirs = _signs(r.toks, j)
            show = [f"{a or ''}{t.raw}{b or ''}" for a, b in (mine, theirs)]
            # the note must name the question's own sign (the paper's, if the question has none), and more often than
            # the $...$ maths uses it: "'x^2' was .." about a formula does not excuse '10^2' in the prose
            w = show[0] if show[0] != t.raw else show[1]
            if may_name and w != t.raw and fixes.count(w) > maths.count(w):
                notes.append(f"sign at '{show[0]}' (ocr_fixes; see the receipt)")
            else:
                reasons.append(f"sign changed at a number: '{show[0]}' (the paper has '{show[1]}')")
    for i, t in enumerate(qt):
        seen = [(r, r.exact[i]) for r in (one, two) if r is not None and i in r.exact]
        u = _unit_case(qt, i)
        if u and seen and all(_unit_case(r.toks, j) not in (None, u) for r, j in seen):
            reasons.append(f"unit changed: '{t.raw}' (the paper has '{seen[0][0].toks[seen[0][1]].raw}')")
        if t.crit != "number":
            continue
        u = _unit(t)
        if u and seen and all(_unit(r.toks[j]) not in (None, u) for r, j in seen):
            reasons.append(f"unit changed: '{t.raw} {u}' (the paper has '{t.raw} {_unit(seen[0][0].toks[seen[0][1]])}')")
    # single letters and the operators between them
    views = [r.symbols() for r in (one, two) if r is not None]
    shown = set().union(*(v[0] for v in views))
    odd = {}
    for v in views:
        for key, said in v[1].items():
            if key not in shown:
                odd.setdefault(key, said)
    flat, at = "", {}
    for k in range(len(qt) + 1):
        g = _pack(_gap(qt, k))
        for z, ch in enumerate(g):
            at[(k, z)] = len(flat)
            flat += "" if ch.isspace() else ch
        flat += qt[k].raw if k < len(qt) else ""
    singles, longer = _noted_forms(q) if may_name else (collections.Counter(), [])
    wrong = []
    for (k, z), said in sorted(odd.items()):
        x, pos = _pack(_gap(qt, k))[z], at[(k, z)]
        if any(flat.startswith(w, o) for w in longer for o in range(max(0, pos - len(w) + 1), pos + 1)):
            notes.append(f"'{x}' for '{said}' (ocr_fixes; see the receipt)")
        elif singles[x]:
            singles[x] -= 1
            notes.append(f"'{x}' for '{said}' (ocr_fixes; see the receipt)")
        else:
            word = qt[k - 1].raw + " " if k else ""
            wrong.append(f"'{x}' after '{word.strip()}' (the paper has '{said}')")
    if wrong:
        reasons.append(f"{len(wrong)} letter(s) or operator(s) the paper does not show: " + ", ".join(wrong[:6]))
    lost = set.intersection(*(v[2] for v in views)) if views else set()
    lost = [(k, x) for k, x in sorted(lost) if not any(o[0] == k for o in odd) and not gone(x, k - 1, k)]
    if lost:
        reasons.append(f"{len(lost)} letter(s) or operator(s) of the paper missing: "
                       + ", ".join(f"'{x}' after '{qt[k - 1].raw}'" for k, x in lost[:6]))
    # another script
    have = {w for r in (one, two) if r is not None for x in r.toks for w in foreign_runs(x.pre + " " + x.post)}
    strange = [w for w in foreign_runs(match_text(q)) if w not in have]
    if strange:
        reasons.append(f"text in another script that the paper does not have: {' '.join(strange[:4])}")
    # paper words the question lacks: both readings must show them
    left, other = [], None
    if two is not None:
        h2, t2 = two.beyond()
        other = collections.Counter(two.toks[j].fold for j, _x, _y, _c in two.left_out())
        ends2 = [{two.toks[j].fold for j in h2}, {two.toks[j].fold for j in t2}]
    # the labels and numbers inside a figure are recorded in the question's "figure" note, not in its text
    fig = {t.fold for t in tokenize(str(q.get("figure") or ""))} - {t.translate(_FOLD) for t in NEG_WORDS} if may_name else set()
    for j, x, y, kind in one.left_out():
        c = one.toks[j]
        # in the OCR of a table, a formula or a recorded figure only a word the course uses is surely prose
        prose = c.plain in NEG_WORDS or len(c.plain) >= 4 and c.plain in vocab
        if kind == "cut" and c.plain == "no" and re.search(r"n_?\{?0", maths):
            # n_0 of the $...$ maths, not the word 'no': 'n > no' or 'c1, c2, and no'
            u, v = one.toks[max(j - 1, 0)], one.toks[max(j - 2, 0)]
            if re.search(r"[<>=\u2264\u2265]\s*$", c.pre) or u.plain == "and" and "," in u.pre and re.fullmatch(r"[A-Za-z]\d", v.raw):
                continue
        if (kind == "cut" or kind == "block" and fig) and not prose or kind == "block" and c.fold in fig:
            continue
        if not (_wordy(c, vocab) or kind == "line" and c.raw.isalpha()) or c.furn or j in judged:
            continue
        if other is not None:
            if not other[c.fold]:
                continue
            other[c.fold] -= 1
        elif c.ocr and any("\n" in t.pre for t in one.toks[one.exact[x] + 1:one.exact[y] + 1]):
            continue           # one OCR reading only: it cannot tell a lost word from a margin or figure at a line's end
        if not gone(c.plain, x, y):
            left.append((j, c))
    # a negation that one reading shows between two matched words of one line needs no second reading
    if two is not None:
        said = collections.Counter(c.plain for _j, c in left)
        for c in {(x, r.toks[j].plain): (r.toks[j], x, y) for r in (one, two)
                  for j, x, y, kind in r.left_out() if kind == "line" and r.toks[j].plain in NEG_WORDS}.values():
            if said[c[0].plain]:
                said[c[0].plain] -= 1
            elif not gone(c[0].plain, c[1], c[2]):
                reasons.append(f"negation of the paper missing from the question: '{c[0].raw}' after '{qt[c[1]].raw}'")
    for k, side in enumerate(one.beyond()):
        for j in (side if k else reversed(side)):
            c = one.toks[j]
            if two is None and c.ocr and "\n" in (one.toks[j].pre if k else one.toks[j].post):
                break
            if c.fold in fig and "\n" in (one.toks[j].pre if k else one.toks[j].post) + one.toks[j].pre:
                break                                  # the figure starts (or ends) here
            if _wordy(c, vocab) and not c.pipe and (two is None or c.fold in ends2[k]) \
                    and not gone(c.plain, *((len(qt) - 1, len(qt)) if k else (-1, 0))):
                left.append((j, c))
    return reasons, notes, left, gone


# ----------------------------------------------------------------------------- the gate
_CACHE = {}


def _clean_crit(t):
    """A legible number or acronym (a mismatch with one may be a swap)."""
    if t.crit == "number":
        return bool(re.fullmatch(r"\d+(?:\.\d+)?(?:st|nd|rd|th)?", t.plain))
    return t.crit == "acronym"


def _subseq(short, long):
    it = iter(long)
    return len(short) < len(long) and all(ch in it for ch in short)


LOOKALIKE = str.maketrans({"5": "s", "0": "o", "1": "l", "i": "l", "8": "b", "2": "z", "6": "g"})


def is_swap(t, other):
    """The paper shows a DIFFERENT legible number/acronym where the question has t: a swap, never excused.
    OCR near-misses are not swaps: a number whose digits survive as a strict subsequence ('$00,000' for
    '800,000'), an acronym within edit distance 1 (2 from 5 letters: 'EPRAME' for 'FRAME')."""
    if other is None or not _clean_crit(other) or other.fold == t.fold:
        return False
    if len(t.plain) == len(other.plain) and t.plain.translate(LOOKALIKE) == other.plain.translate(LOOKALIKE):
        return False      # OCR letter/digit look-alikes only ('M5' read as 'MS', 'B0' as 'BO'); digit swaps stay swaps
    if t.crit == "number" and other.crit == "number":
        if re.sub(r"\D", "", other.plain) == re.sub(r"\D", "", t.plain):
            return False   # same digits, OCR only added or dropped punctuation ('2392128.5' for '23921285')
        return not _subseq(other.plain, t.plain)
    if t.crit == "acronym" and other.crit == "acronym":
        return not _lev_le(t.fold, other.fold, 1 if len(t.plain) <= 4 else 2)
    return True


def question_words(q):
    """(a question's words, its table's and maths' words, the maths' letters): what paper words it accounts for."""
    tab = q.get("table") if isinstance(q.get("table"), dict) else {}
    cells = " ".join(str(x) for r in ([tab.get("header") or []] + list(tab.get("rows") or [])) for x in (r or []))
    maths = " ".join(x for _a, _b, x in math_spans(q.get("text") or "")[0])
    own = [t.fold for t in tokenize(cells)] + [t.fold for t in tokenize(maths)]
    letters = [x.casefold().translate(_FOLD) for x in re.findall(r"[A-Za-z0-9]+", maths)]      # '\\log n' as OCR's 'logn'
    return " " + " ".join([t.fold for t in tokenize(q.get("text") or "")] + own) + " ", set(own), letters


# a printed line that ends the question: a worked answer, a section heading, a general instruction, a page's end. The
# whole line must be one of these (OCR variants included), since questions use the same words
LOOSE_STOP = re.compile("|".join([
    r"(?:sol|soln|solution|ans|answers?)\W*(?:[:=-].*)?", r"or\W*(?:or\W*)?", r"(?:p\W*t\W*o|turn over)\W*",
    r"section\W*(?:\w{1,2}\W*|\w*s{3}\w*\W*)?(?:\(?\s*answer (?:any|all)\b.*)?", r"(?:group|part)\W*(?:[a-d]|[ivx]+|\d)\W*",
    r"(?:.*\W)?a[lt1|]{2} the best\W*", r"answer (?:any|all) (?:\w+ )?questions?\W*", r"attempt \w+ one question each from sections?\W*",
    r".*all parts of a question should be answered\b.*", r"question paper consists of\b.*", r"\(?for \d{4} \W? ?previous admitted batch\w*\W*",
    r"candidates are required to give\b.*own words\b.*", r".*figures in the (?:margin|right.hand side) indicate full marks\b.*",
    r"(?:time\b.*\W)?full marks\W*\d.*", r".*\bsemester \S{6,}[-\u2013] ?[\d)]{4,}.{0,12}", r"(?:\w\W+)?semester ?:.*",
    r"(?:\w+ )?\d\w{0,3} semester", r"invigilator\W?s signature\b.*", r"(?:kiit )?deemed to be university\W*"]), re.I)


def _stops(text):
    return bool(LOOSE_STOP.fullmatch(re.sub(r"\s+", " ", re.sub(r"^\W+", "", text)).strip()))


# a line of prose has one of these: figure labels, table cells and OCR of a drawing do not
PROSE = frozenset("""the is are was be to of in for with and what why how when where which who if not that this it its your you
 by on as an from at or explain justify discuss describe define find show draw state compare calculate compute write give list
 determine derive prove differentiate illustrate mention assume consider also using use suitable example""".split())


def _lines(toks):
    out = []
    for j, t in enumerate(toks):
        if not out or "\n" in t.pre or t.page != toks[j - 1].page or t.strict != toks[j - 1].strict:
            out.append([])
        out[-1].append(j)
    return out


def loose_ends(toks, placed, by_id, vocab):
    """[(question id, 'after' or 'before', words)]: printed lines right after a question's matched text, or between its
    label and its first word, that no question of the paper has. A line has an owner when one question, or on a
    page of two columns read as one several together, have most of its word pairs (the page may hold two readings, so
    positions do not decide). placed: {id: metrics}."""
    lines, at = _lines(toks), {}
    for k, ln in enumerate(lines):
        at.update((j, k) for j in ln)
    pairs = []
    for q in by_id.values():
        f = [t.fold for t in tokenize(" ".join([str(q.get("text") or ""), str(q.get("figure") or ""), json.dumps(q.get("table") or "")]))]
        pairs.append((set(zip(f, f[1:])), set(f)))

    def words(js):
        return [toks[j] for j in js if toks[j].raw.isalpha() and _wordy(toks[j], vocab) and not toks[j].furn]

    def unnumbered(js):
        """The line without its question number ('Q.No:3 ...')."""
        for k in range(min(3, len(js))):
            if toks[js[k]].crit == "number" and all(toks[j].plain in ("q", "no", "qno") for j in js[:k]):
                return js[k + 1:]
        return js

    def owned(js):
        js = unnumbered(js)
        f = [toks[j].fold for j in js]
        two = list(zip(f, f[1:]))
        if len(two) >= 5 and sum(any(x in ps for ps, _ws in pairs) for x in two) >= 0.6 * len(two):
            return True
        return any(sum(x in ps for x in two) >= 0.5 * len(two) if len(two) > 1 else set(f) <= ws for ps, ws in pairs)

    def loose(js, own, runs_on=False):
        """runs_on: the words stand on the line of the question's last word, so they need no function word to be prose."""
        js = unnumbered(js)
        w = [t for t in words(js) if t.fold not in own]
        real = [j for j in js if not toks[j].furn]
        sure = [t for t in w if t.plain in PROSE or t.plain in vocab]
        return w if len(sure) >= (2 if runs_on else 2) and 2 * len(w) >= len(real) and (any(t.plain in PROSE for t in w) or runs_on and not all(t.raw.isupper() for t in w)) else []

    def text(js):
        return "".join(toks[j].pre + toks[j].raw for j in js).strip()

    out = []
    for qid, met in placed.items():
        (lo, hi), q, gone = met["placed"], by_id[qid], met.get("gone")
        n = len(gone.qt) if isinstance(gone, LeftOut) else 0

        own = {t.fold for t in tokenize(json.dumps(q.get("table") or "", ensure_ascii=False))}

        def keep(js, x, y, runs_on=False):
            return [t.raw for t in loose(js, own, runs_on) if not (n and gone(t.plain, x, y))]
        found = []
        k = at[hi]
        rest = [j for j in lines[k] if j > hi]
        for js in [rest] + lines[k + 1:k + 9]:
            if not js:
                continue
            if toks[js[0]].strict != toks[hi].strict or js is not rest and _stops(text(js)) or len(js) > 1 and owned(js):
                break
            found += keep(js, n - 1, n, js is rest and not _stops(text(js)))
        if found:
            out.append((qid, "after", found))
        # before: only up to the question's own label
        lab = own_label(q.get("qno", ""))
        num = re.match(r"\s*Q?\s*(\d+)", str(q.get("qno", "")), re.I)
        marks = [re.escape(x) for x in (lab, num and num.group(1)) if x]
        if not marks:
            continue
        start = re.compile(r"^\W{0,3}(?:Q\s*\.?\s*)?(?:" + "|".join(marks) + r")\s*[.):\]}]", re.I)
        k, found = at[lo], []
        for back in range(5):
            if k - back < 0:
                break
            js = [j for j in lines[k - back] if j < lo]
            whole = lines[k - back]
            if back and (_stops(text(whole)) or len(whole) > 1 and owned(whole)):
                break
            found = keep(js, -1, 0) + found
            if start.match(text(whole)):
                if found:
                    out.append((qid, "before", found))
                break
    return out


def own_label(qno):
    """The sub-part label of '1(a)' or '5 (ii)', or None."""
    m = re.match(r"\s*Q?\s*\d+\s*[.(]?\s*\(?\s*([ivx]+|[a-z])\s*\)", str(qno), re.I)
    return m.group(1).lower() if m else None


def check_question(q, ctoks, ckey, receipt_ok=False, rescue=False, second=None, vocab=()):
    """Text checks of one question against its paper's tokens. Returns (metrics, reasons, notes).

    A number or ALL-CAPS token not aligned in place is excused only when ALL of these hold: the matched window
    is OCR text (never a text layer); the question is verified "vision"; the token is named in its ocr_fixes;
    its receipt image exists with match >= RECEIPT_MIN; and the paper does not show a different legible
    number/acronym at that spot (a swap is never excused).

    Words and the signs at numbers need evidence too (check_evidence). second: (tokens, key) of the other reading of
    the paper; paper words the question lacks come back in metrics["left"], for the caller to judge."""
    text = q.get("text")
    reasons, notes = [], []
    if not isinstance(text, str) or not text.strip():
        return {"tok": 0.0, "tri": 0.0, "n": 0}, ["empty question text"], notes
    vision = q.get("verified") == "vision"
    # a table and $...$ maths cannot be read reliably by OCR: only the page image (receipt) confirms them
    has_visual, vprobs = visual_parts(q)
    reasons += vprobs
    if has_visual and not (vision and receipt_ok):
        reasons.append("its table / $...$ maths can only be checked on the page image: needs verified: \"vision\" "
                       "and a good receipt")
    elif has_visual:
        notes.append("table / maths confirmed by vision + receipt")
    text = match_text(q, f" {CUT} ")
    qt = tokenize(text)
    if len(qt) < MIN_TOKENS and not vision:
        reasons.append(f"only {len(qt)} token(s) and not vision-verified")
    if not qt:
        return {"tok": 0.0, "tri": 0.0, "n": 0}, reasons or ["no tokens"], notes
    def read(toks, key, ordered):
        k = (key, text, ordered)
        if k not in _CACHE:
            # a table sits inside the question on the paper but not in its matched prose: widen the search window by
            # its cells (OCR roughly doubles a garbled grid), or the prose after the table falls outside (DMDW ES2023 7(b))
            tab = q.get("table") if isinstance(q.get("table"), dict) else {}
            cells = [str(x) for r in ([tab.get("header") or []] + list(tab.get("rows") or [])) for x in (r or [])]
            _CACHE[k] = assess(qt, toks, align(qt, toks, extra=2 * len(tokenize(" ".join(cells)))), ordered_only=ordered)
        return _CACHE[k]
    a = read(ctoks, ckey, rescue)
    sure = a["aligned"] and a["tok"] >= TOK_MIN
    met = {"placed": (a["lo"], a["hi"]) if sure else None, "tok": a["tok"], "tri": a["tri"], "n": len(qt), "lo": a["lo"], "hi": a["hi"],
           "cpos": {cj for cj, _e in a["aligned"].values()}}
    if a["tok"] < TOK_MIN:
        reasons.append(f"only {a['tok']:.0%} of its tokens found in the paper (need {TOK_MIN:.0%})")
    if a["tri"] < TRI_MIN:
        reasons.append(f"word-trigram containment {a['tri']:.0%} (need {TRI_MIN:.0%})")
    wplain = {t.plain for t in a["window"]}
    wfold = {t.fold for t in a["window"] if t.ocr}
    fix_toks = {t.plain for t in tokenize(noted_text(q))}
    if a["aligned"]:            # verbatim means: only OCR damage fixed, and every fix has evidence
        two = Reading(qt, second[0], read(second[0], second[1], False)) if second and second[0] else None
        r2, n2, met["left"], met["gone"] = check_evidence(q, qt, Reading(qt, ctoks, a), two, vision and receipt_ok, vocab)
        reasons += r2
        notes += n2
    ocr_window = bool(a["window"]) and all(t.ocr and not t.strict for t in a["window"])
    for i, t in enumerate(qt):
        if not t.crit:
            continue
        if i in a["aligned"] and a["aligned"][i][1] == 2:
            continue
        present = t.plain in wplain or t.fold in wfold
        other = ctoks[a["subs"][i]] if i in a["subs"] else None
        swap = is_swap(t, other)
        if present or swap:
            why = f"{t.crit} '{t.raw}' out of place (the paper has '{other.raw if other else 'nothing'}' there)"
        else:
            why = f"{t.crit} '{t.raw}' not in the matched paper text"
        if not swap and ocr_window and vision and t.plain in fix_toks and receipt_ok:
            notes.append(f"{t.crit} '{t.raw}' read through OCR damage (ocr_fixes; see the receipt)")
        else:
            reasons.append(why)
    return met, reasons, notes


PYQ_CATEGORIES = ("pyq_midsem", "pyq_endsem")


def check_no_papers(bank, shared, topics, probs, out):
    """Weak-input mode: a bank with "no_papers": true passes only if the subject really has no papers."""
    if bank.get("papers") or bank.get("questions"):
        probs.append(f"no_papers is true but the bank has {len(bank.get('papers') or [])} paper(s) and "
                     f"{len(bank.get('questions') or [])} question(s)")
    man = shared / "manifest.json"
    if not man.exists():
        probs.append("manifest.json missing: cannot confirm the subject has no past papers (run ingest.py)")
    else:
        try:
            files = json.loads(man.read_text("utf-8")).get("files", {})
            pyq = sorted(rel for rel, m in files.items() if m.get("category") in PYQ_CATEGORIES)
            if pyq:
                probs.append(f"no_papers is true but ingest found {len(pyq)} past-paper file(s): "
                             f"{', '.join(pyq[:5])}{' ...' if len(pyq) > 5 else ''}: bank them")
        except (ValueError, AttributeError) as e:
            probs.append(f"manifest.json unreadable: {e}")
    clusters = bank.get("clusters") or []
    if not clusters:
        probs.append("no_papers bank has no clusters (they come from the syllabus and the seniors' lists)")
    seen = set()
    for c in clusters:
        cid = c.get("id")
        if cid in seen:
            probs.append(f"duplicate cluster id {cid}")
        seen.add(cid)
        if topics and c.get("topic") not in topics:
            probs.append(f"cluster {cid}: topic {c.get('topic')} not in blueprint")
    out(f"no_papers bank: {len(clusters)} cluster(s), 0 papers (weak-input mode)")
    for p in probs:
        out(f"PROBLEM {p}")
    if probs:
        return False, [f"{len(probs)} bank/paper problem(s)"], None
    return True, [], "no papers: weak-input mode"


def run(subject, scope, show_all=False, out=print):
    """Run the gate. Returns (ok, blockers, mode); mode is a note for the PASS line or None."""
    _subj, shared, work = workdir.resolve(subject, scope)
    blockers = []
    bank_path = work / "pyq_bank.json"
    if not bank_path.exists():
        out(f"no bank at {bank_path}")
        return False, ["pyq_bank.json missing"], None
    try:
        bank = json.loads(bank_path.read_text("utf-8"))
    except (ValueError, OSError) as e:
        out(f"cannot read {bank_path}: {e}")
        return False, ["pyq_bank.json unreadable"], None
    papers_l = bank.get("papers") or []
    questions = bank.get("questions") or []

    topics = None
    bp_path = work / "blueprint.json"
    if bp_path.exists():
        try:
            bp = json.loads(bp_path.read_text("utf-8"))
            topics = {t["id"] for u in bp.get("units", []) for t in u.get("topics", [])}
        except (ValueError, KeyError, TypeError):
            pass
    probs = []
    if topics is None:
        probs.append("blueprint.json missing or unreadable: topics cannot be checked")
        topics = set()

    if bank.get("no_papers") is True:
        return check_no_papers(bank, shared, topics, probs, out)
    if "no_papers" in bank and bank["no_papers"] is not False:
        out(f"no_papers must be true or false, not {bank['no_papers']!r}")
        return False, ["bad no_papers flag"], None
    if not papers_l or not questions:
        out(f"empty bank: {len(papers_l)} paper(s), {len(questions)} question(s)"
            + ("" if papers_l else " (a subject with no past papers at all needs \"no_papers\": true)"))
        return False, ["empty bank"], None

    papers = {}
    for p in papers_l:
        if p.get("id") in papers:
            probs.append(f"duplicate paper id {p.get('id')}")
        papers[p.get("id")] = p
    clusters = {c.get("id"): c for c in bank.get("clusters") or []}
    for cid, c in clusters.items():
        if topics and c.get("topic") not in topics:
            probs.append(f"cluster {cid}: topic {c.get('topic')} not in blueprint")

    # several papers in one PDF (question sets): each needs its own "pages": [first, last], without overlap
    by_slug = {}
    for pid, p in papers.items():
        by_slug.setdefault(p.get("source_slug"), []).append(pid)
        if isinstance(p.get("pages"), list) and page_range(p) is None:
            probs.append(f"paper {pid}: pages {p.get('pages')!r} must be [first, last] page numbers")
    for slug, pids in by_slug.items():
        if slug and len(pids) > 1:
            rngs = {pid: page_range(papers[pid]) for pid in pids}
            if any(r is None for r in rngs.values()):
                probs.append(f"papers {', '.join(pids)} share source_slug {slug}: give each its \"pages\": "
                             f"[first, last] so each is checked against its own pages only")
            else:
                s = sorted(rngs.items(), key=lambda kv: kv[1])
                for (a, ra), (b, rb) in zip(s, s[1:]):
                    if rb[0] <= ra[1]:
                        probs.append(f"papers {a} {list(ra)} and {b} {list(rb)} overlap in {slug}")

    manifest = {}
    if (shared / "manifest.json").exists():
        try:
            manifest = json.loads((shared / "manifest.json").read_text("utf-8")).get("files", {})
        except ValueError:
            manifest = {}
    ctoks, ckeys, pmarks, sums = {}, {}, {}, {}
    for q in questions:
        if is_number(q.get("marks")):
            pmarks.setdefault(q.get("paper"), set()).add(float(q["marks"]))
            g = sums.setdefault(q.get("paper"), collections.Counter())
            g[group_key(q.get("qno", ""))] += float(q["marks"])
    totals = {pid: set(g.values()) for pid, g in sums.items()}
    vocab = {t.plain for q in questions if isinstance(q.get("text"), str)
             for t in tokenize(match_text(q)) if t.raw.isalpha()}
    rough_cache = {}
    for pid, p in papers.items():
        f = shared / "corpus" / f"{p.get('source_slug', '')}.md"
        if not p.get("source_slug") or not f.exists():
            probs.append(f"paper {pid}: corpus file {f.name} not found")
            continue
        slug = p["source_slug"]
        if slug not in rough_cache:          # pages whose text layer is itself OCR
            rough = set()
            for rel, m in manifest.items():
                if m.get("slug") == slug:
                    if str(m.get("quality", "")).upper().startswith("POOR"):
                        rough = set(range(1, int(m.get("pages") or 0) + 1))
                    elif rel.lower().endswith(".pdf") and (_subj / rel).exists():
                        rough = scan_layer_pages(_subj / rel)
            rough_cache[slug] = rough
        t = f.read_text("utf-8", errors="replace")
        rng, mk = page_range(p), pmarks.get(pid, set())
        probs += check_header(pid, p, t, rng)
        ctoks[pid] = corpus_tokens(t, marks=mk, pages=rng, rough=rough_cache[slug], totals=totals.get(pid))
        ckeys[pid] = hashlib.sha1((t + repr((sorted(mk), rng, sorted(rough_cache[slug])))).encode("utf-8")).hexdigest()

    rpath = receipts_path(work)
    receipts = None
    if rpath.exists():
        try:
            receipts = json.loads(rpath.read_text("utf-8"))
        except ValueError:
            probs.append(f"{rpath.name} unreadable")
    receipts = receipts or {}

    rows, seen, per_paper, metrics = [], set(), {}, {}
    n_receipt = 0
    for q in questions:
        qid = str(q.get("id", "?"))
        reasons, notes = [], []
        for k in REQUIRED:
            if k not in q:
                reasons.append(f"missing key '{k}'")
        if qid in seen:
            reasons.append("duplicate question id")
        seen.add(qid)
        if "marks" in q and (not is_number(q["marks"]) or q["marks"] <= 0):
            reasons.append(f"marks {q['marks']!r} is not a positive number")
        if q.get("cluster") not in clusters:
            reasons.append(f"unknown cluster {q.get('cluster')}")
        if topics and q.get("topic") not in topics:
            reasons.append(f"topic {q.get('topic')} not in blueprint")
        # receipts (checked first: an OCR-damage excuse needs a good receipt)
        rec = receipts.get(qid)
        manual = isinstance(q.get("receipt"), (dict, list)) and q.get("verified") == "vision"
        rr = None
        if not rec:
            rr = "no receipt (run receipts.py)"
        elif not rec.get("file") or not (work / rec["file"]).exists():
            rr = "receipt image missing"
        elif rec.get("text_sha") != receipt_sha(q):
            rr = "receipt is stale (question text changed since receipts.py ran)"
        elif not manual and (not is_number(rec.get("match")) or rec["match"] < RECEIPT_MIN):
            rr = f"low-match receipt ({rec.get('match')}; needs >= {RECEIPT_MIN} or vision + manual rect)"
        # a good receipt: fresh image with match >= RECEIPT_MIN, or a vision-checked manual rect (spec exemption)
        receipt_ok = rr is None and (manual or (is_number(rec.get("match")) and rec["match"] >= RECEIPT_MIN))
        pid = q.get("paper")
        met = {"tok": 0.0, "tri": 0.0, "n": 0}
        if pid not in papers:
            reasons.append(f"unknown paper {pid}")
        else:
            per_paper.setdefault(pid, []).append(q)
            if pid in ctoks:
                fresh = None        # the receipt's own OCR of the crop: a second reading of the same print
                if receipt_ok and isinstance(rec.get("ocr_text"), str) and rec["ocr_text"].strip():
                    mk = pmarks.get(pid, set())
                    fresh = (mark_margin(tokenize(strip_marks(rec["ocr_text"], mk), ocr=bool(rec.get("ocr_is_ocr", True))),
                                         mk, totals.get(pid)),
                             f"receipt:{text_sha(rec['ocr_text'])}:{bool(rec.get('ocr_is_ocr', True))}:{sorted(mk)}")
                met, r2, notes = check_question(q, ctoks[pid], ckeys[pid], receipt_ok, second=fresh, vocab=vocab)
                if r2 and fresh:
                    # the corpus OCR is damaged here: run the SAME checks on receipts.py's fresh 300 dpi OCR
                    # (or text layer) of the cropped region; it decides only if it passes in full
                    rt = fresh[0]
                    m2, r3, n3 = check_question(q, rt, fresh[1], receipt_ok, second=(ctoks[pid], ckeys[pid]), vocab=vocab,
                                                rescue=bool(manual and q.get("verified") == "vision"))
                    if r3 and met["tok"] < TOK_MIN <= m2["tok"]:
                        r2, notes = r3, n3 + ["corpus text damaged; judged on the receipt's fresh OCR"]
                    if not r3:
                        notes = n3 + [f"corpus text damaged ({'; '.join(r2)[:80]}...): matched the receipt's "
                                      f"fresh OCR (tok {m2['tok']:.2f}, tri {m2['tri']:.2f})"]
                        # the corpus alignment failed, so its positions are stray: they must not take part
                        # in the duplicate check (that would block it, or a neighbour, as a copy). A rescued
                        # question is checked for copies by its text and its receipt region instead.
                        met = dict(met, tok=m2["tok"], tri=m2["tri"], cpos=set(), left=m2.get("left"), gone=m2.get("gone"),
                                   left_in=rt,
                                   rescued=(rec.get("page"), tuple(rec.get("rect") or ()),
                                            " ".join(t.fold for t in rt)))
                        r2 = []
                reasons += r2
                metrics[qid] = (pid, met)
            else:
                reasons.append("paper corpus missing: text cannot be verified")
        if rr:
            reasons.append(rr)
            n_receipt += 1
        rows.append((qid, met, reasons, notes, rr))      # rr: this row's receipt reason (or None)

    # questions of one paper must not be copies of each other
    # (either-or alternatives "Qn" and "Qn OR", and the alternatives of a pool "Qn [alt k of N]", are not compared
    # with each other: they may share wording)
    def branch(q):
        g = group_key(q.get("qno", "")) or ""
        pm = ALT_POOL_RE.search(g)
        if pm:
            return (g[:pm.start()].strip(), "alt" + pm.group(1))
        return (g[:-3], True) if g.endswith(" OR") else (g, False)

    for pid, qs in per_paper.items():
        mine = [(str(q.get("id")), branch(q), metrics[str(q.get("id"))][1].get("cpos") or set())
                for q in qs if str(q.get("id")) in metrics]
        for row in rows:
            qid, met = row[0], row[1]
            if qid not in metrics or metrics[qid][0] != pid or not met.get("cpos"):
                continue
            me = next((b for i, b, _c in mine if i == qid), None)
            others = set()
            for i, b, c in mine:
                if i == qid or (me and b[0] == me[0] and b[1] != me[1]):
                    continue
                others |= c
            own = sum(1 for cj in met["cpos"] if cj not in others)
            if own < min(UNIQUE_MIN, len(met["cpos"])):
                row[2].append(f"duplicates another question of {pid} (owns {own} aligned token(s))")
        # receipt-rescued questions (no usable corpus positions): a copy has the same words, or was located on
        # the same receipt region (same page, rect and fresh OCR text)
        fold = {str(q.get("id")): " ".join(t.fold for t in tokenize(match_text(q))) for q in qs}
        for row in rows:
            qid, met = row[0], row[1]
            if qid not in metrics or metrics[qid][0] != pid or "rescued" not in met:
                continue
            me = next((b for i, b, _c in mine if i == qid), None)
            for i, b, _c in mine:
                if i == qid or (me and b[0] == me[0] and b[1] != me[1]):
                    continue
                other = metrics[i][1]
                same_text = fold.get(i) and fold.get(i) == fold.get(qid)
                same_spot = "rescued" in other and other["rescued"] == met["rescued"] and met["rescued"][1]
                if same_text or same_spot:
                    row[2].append(f"duplicates another question of {pid} ({i}: same "
                                  f"{'words' if same_text else 'receipt region'})")
                    break

    # paper words that no question has: text left out of a transcription
    for pid, qs in per_paper.items():
        said = {str(q.get("id")): question_words(q) for q in qs}
        for row in rows:
            qid, met = row[0], row[1]
            if qid not in metrics or metrics[qid][0] != pid or not met.get("left"):
                continue
            # a word is another question's when that question is matched to the same spot, or when a run of two or
            # more left-out words is that question's wording (interleaved columns; rescued questions have no spots)
            owned = set() if "left_in" in met else set().union(*(m.get("cpos") or set() for i, (p, m) in metrics.items()
                                                                 if p == pid and i != qid))
            runs = []
            for j, t in met["left"]:
                if runs and runs[-1][-1][0] == j - 1:
                    runs[-1].append((j, t))
                else:
                    runs.append([(j, t)])
            out_ = []
            for r in runs:
                words = " " + " ".join(t.fold for _j, t in r) + " "
                if len(r) >= 2 and any(words in x for i, (x, _v, _l) in said.items() if i != qid):
                    continue
                out_ += [t.raw for j, t in r if (j not in owned or t.plain in NEG_WORDS) and t.fold not in said[qid][1]
                         and not (len(t.fold) >= 4 and t.fold in "".join(said[qid][2]))]
            if out_:
                row[2].append(f"{len(out_)} word(s) of the paper missing from the question: {' '.join(out_[:12])}")

    # printed text between two questions that no question has: a dropped ending or beginning. The receipt cannot show
    # it (its crop follows the question's own text), so the corpus alone decides.
    for pid, qs in per_paper.items():
        if pid not in ctoks:
            continue
        placed = {r[0]: r[1] for r in rows if r[0] in metrics and metrics[r[0]][0] == pid and r[1].get("placed")}
        for qid, side, words in loose_ends(ctoks[pid], placed, {str(q.get("id")): q for q in qs}, vocab):
            next(r for r in rows if r[0] == qid)[2].append(
                f"{len(words)} word(s) printed {side} it that no question has: {' '.join(words[:12])}")

    # papers
    summaries = {}
    for pid, p in papers.items():
        qs = per_paper.get(pid, [])
        if not qs:
            probs.append(f"paper {pid}: no questions banked")
            continue
        pr, summ = check_marks(pid, p, qs)
        probs += pr
        summaries[pid] = summ
    ids = list(per_paper)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a = [" ".join(t.fold for t in tokenize(q.get("text", ""))) for q in per_paper[ids[i]]]
            b = {" ".join(t.fold for t in tokenize(q.get("text", ""))) for q in per_paper[ids[j]]}
            same = sum(1 for x in a if x and x in b)
            if a and b and same / min(len(a), len(b)) > 0.6:
                probs.append(f"papers {ids[i]} and {ids[j]} look like the SAME paper ({same} identical "
                             f"questions): bank it once, note the duplicate in warnings")

    # report
    out(f"verify_pyqs {subject} --scope {scope}: {len(papers)} paper(s), {len(questions)} question(s)")
    for pid, p in papers.items():
        out(f"  paper {pid} [{p.get('source_slug')}]: {len(per_paper.get(pid, []))} question(s); "
            f"marks {summaries.get(pid) or 'see problems'}")
    bad = [r for r in rows if r[2]]
    show = rows if show_all else bad
    if show:
        out(f"\n{'id':16s} {'tok':>5s} {'tri':>5s} {'n':>4s}  reason")
        for qid, met, reasons, notes, _rr in show:
            why = "; ".join(reasons) if reasons else "ok"
            if notes:
                why += "  [" + "; ".join(notes) + "]"
            out(f"{qid:16s} {met.get('tok', 0):5.2f} {met.get('tri', 0):5.2f} {met.get('n', 0):4d}  {why}")
    for p in probs:
        out(f"PROBLEM {p}")
    n_text = sum(1 for r in bad if any(x is not r[4] for x in r[2]))   # any reason other than the receipt's
    if n_text:
        blockers.append(f"{n_text} question(s) failed text checks")
    if n_receipt:
        blockers.append(f"{n_receipt} receipt(s) missing/stale/low-match")
    if probs:
        blockers.append(f"{len(probs)} bank/paper problem(s)")
    return not blockers, blockers, None


def main():
    workdir.setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subject")
    ap.add_argument("--scope", required=True, choices=workdir.SCOPES)
    ap.add_argument("--all", action="store_true", help="print every question's row, not only failures")
    a = ap.parse_args()
    ok, blockers, mode = run(a.subject, a.scope, a.all)
    if ok:
        print("\nRESULT PASS" + (f" ({mode})" if mode else ""))
    else:
        print(f"\nRESULT BLOCKED: {'; '.join(blockers)}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
