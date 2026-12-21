"""Pre-deploy gate for the static showcase in site/:  py tests/test_site.py   (exit 0 = safe to deploy)

Checks the files as they would be served: every local reference resolves, nothing is loaded from another
origin, no inline script/style (the CSP in vercel.json forbids them), security and cache headers are set,
size budgets hold, and no private string (local path, e-mail, Drive link, key pattern, redaction term) is
in any served file. Prints the request count and bytes of one page view and projects monthly edge requests.
"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent / "site"
bad = []


def check(name, ok, detail=""):
    print(("OK   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        bad.append(name)


need = ["index.html", "404.html", "vercel.json", "robots.txt", "favicon.svg", "styles.css", "app.js", "ink.js"]
missing = [n for n in need if not (SITE / n).is_file()]
check("required files exist", not missing, str(missing))
if missing:
    print("RESULT FAIL")
    sys.exit(1)

pages = sorted(SITE.glob("*.html"))
ref_re = re.compile(r'(?:href|src|poster)\s*=\s*"([^"]+)"|srcset\s*=\s*"([^"]+)"', re.I)
first_view = set()
for page in pages:
    html = page.read_text("utf-8")
    refs = []
    for a, b in ref_re.findall(html):
        refs += [a] if a else [p.strip().split(" ")[0] for p in b.split(",")]
    dangling, external_loads = [], []
    for r in refs:
        if r.startswith(("#", "mailto:", "data:")):
            continue
        if re.match(r"https?://", r):
            continue                     # outbound links are checked below: only <a> may point off-site
        target = (SITE / (r.split("#")[0].split("?")[0].lstrip("/") or "index.html"))
        if not target.is_file():
            dangling.append(r)
        elif page.name == "index.html" and not r.endswith(".html"):
            first_view.add(target)
    for tag, attr in re.findall(r"<(script|link|img|source|iframe|video|audio)\b([^>]*)>", html, re.I):
        m = re.search(r'(?:src|href|srcset)\s*=\s*"(https?:)?//', attr, re.I)
        if m and not (tag.lower() == "link" and re.search(r'rel\s*=\s*"canonical"', attr, re.I)):
            external_loads.append(f"<{tag}{attr[:60]}>")
    check(f"{page.name}: local references resolve", not dangling, str(dangling[:5]))
    check(f"{page.name}: nothing loaded from another origin", not external_loads, str(external_loads[:3]))
    check(f"{page.name}: no inline <script>", not re.search(r"<script(?![^>]*\bsrc=)(?![^>]*application/ld\+json)", html, re.I))
    check(f"{page.name}: no inline <style> or style attribute",
          not re.search(r"<style\b|\sstyle\s*=\s*\"", html, re.I))
    check(f"{page.name}: has title, description and viewport",
          all(re.search(p, html, re.I) for p in (r"<title>[^<]{10,}", r'name="description"', r'name="viewport"')))
    check(f"{page.name}: every <img> has alt, width and height",
          all(re.search(r"\balt=", t) and re.search(r"\bwidth=", t) and re.search(r"\bheight=", t)
              for t in re.findall(r"<img\b[^>]*>", html, re.I)))
    check(f"{page.name}: outbound links open safely",
          all('rel="noopener' in t for t in re.findall(r'<a\b[^>]*target="_blank"[^>]*>', html, re.I)))

# CSS url() references
css = (SITE / "styles.css").read_text("utf-8")
css_bad = [u for u in re.findall(r"url\(([^)]+)\)", css)
           if not u.strip("'\"").startswith("data:") and not (SITE / u.strip("'\"").lstrip("/")).is_file()]
check("styles.css: url() targets exist and are local", not css_bad, str(css_bad))
first_view |= {SITE / u.strip("'\"").lstrip("/") for u in re.findall(r"url\(([^)]+)\)", css)
               if (SITE / u.strip("'\"").lstrip("/")).is_file()}          # web fonts are part of a cold page view

# the gate demo: every changed question must be blocked, every harmless OCR difference must pass
src = re.search(r'id="gateSource">([^<]+)<', (SITE / "index.html").read_text("utf-8")).group(1)
sub = lambda a, b, n=1: src.replace(a, b, n)
GATE_PASS = {
    "unchanged": src, "rn read as m": sub("Frames 0", "Frarnes 0"), "hyphen variants": src.replace("-", "\u2010"), "minus for hyphen": src.replace("-", "\u2212"),
    "letter case": sub("Which", "which"), "mark for marks": sub("[5 marks]", "[ 5  Mark]"), "line breaks": src.replace(" ", "\n"), "no-break space": sub("7 frames", "7\u00a0frames"),
    "comma lost": sub("timeout,", "timeout"), "curly quotes": sub("is lost", "\u2018is lost\u2019"), "full-width digit": sub("window of 7", "window of \uff17"),
}
GATE_BLOCK = {
    "minus sign": sub("of 7", "of -7"), "spaced minus": sub("of 7", "of - 7"), "true minus": sub("of 7", "of \u22127"), "plus-minus": sub("of 7", "of \u00b17"), "about": sub("40 ms", "~40 ms"),
    "squared": sub("7 frames", "7\u00b2 frames"), "power of zero": sub("40 ms", "4\u2070 ms"), "subscript": sub("7 frames", "7\u2082 frames"), "a half": sub("7 frames", "7\u00bd frames"),
    "percent": sub("40 ms", "40% ms"), "spaced percent": sub("40 ms", "40 % ms"), "leading point": sub("40 ms", ".40 ms"), "trailing point": sub("40 ms", "40. ms"), "decimal comma": sub("40 ms", "4,0 ms"),
    "factorial": sub("0 to 6", "0 to 6!"), "prime": sub("7 frames", "7\u2032 frames"), "degree": sub("40 ms", "40\u00b0 ms"), "currency": sub("40 ms", "$40 ms"), "fraction": sub("7 frames", "7/2 frames"),
    "micro": sub("40 ms", "40 \u00b5s"), "micro with m": sub("40 ms", "40 \u00b5ms"), "mega": sub("40 ms", "40 Ms"), "unit joined": sub("40 ms", "40ms"), "circled digit": sub("window of 7", "window of \u2466"),
    "arabic digit": sub("window of 7", "window of \u0667"), "roman numeral": sub("window of 7", "window of \u2166"),
    "added Russian": src + " \u041e\u0431\u044a\u044f\u0441\u043d\u0438\u0442\u0435 \u043e\u0442\u0432\u0435\u0442.", "added Hindi": src + " \u0905\u092a\u0928\u093e \u0909\u0924\u094d\u0924\u0930 \u0938\u092e\u091d\u093e\u0907\u090f\u0964",
    "added Chinese": src + " \u8bf7\u89e3\u91ca", "emoji": sub("lost.", "lost \U0001f600."), "Cyrillic a in ACK": sub("ACK", "\u0410CK"), "Greek o in lost": sub("lost", "l\u03bfst"), "accent": sub("window", "wind\u00f6w"),
    "struck through": sub("lost", "l\u0336o\u0336s\u0336t\u0336"), "zero-width space": sub("ACK", "AC\u200bK"), "zero-width joiner": sub("40", "4\u200d0"), "right-to-left override": sub("40 ms", "\u202e40\u202c ms"),
    "blank letter": sub("lost.", "lost \u3164."), "soft hyphen": sub("timeout", "time\u00adout"), "variation selector": sub("7 frames", "7\ufe0f frames"),
    "words swapped": sub("sender retransmit", "retransmit sender"), "numbers swapped": sub("7 frames", "40 frames").replace("is 40 ms", "is 7 ms"), "range reversed": sub("0 to 6", "6 to 0"),
    "sentence repeated": sub("The RTT is 40 ms.", "The RTT is 40 ms. The RTT is 40 ms."), "word dropped": sub("is lost", "lost"), "not added": sub("does the sender", "does the sender not"),
    "retransmit to discard": sub("retransmit", "discard"), "one digit": sub("7 frames", "8 frames"), "acronym": sub("ACK", "NAK"), "acronym case": sub("ACK", "Ack"), "marks": sub("[5 marks]", "[6 marks]"),
    "marks unbracketed": sub("[5 marks]", "5 marks"), "sub-part": src + " (b) Compare this with Selective Repeat. [5 marks]", "either-or": sub("and why", "and/or why"), "empty": "", "script tag": src + " <b></b>",
}
js = (SITE / "app.js").read_text("utf-8")
block = re.search(r"/\* gate:begin.*?\*/(.*?)/\* gate:end \*/", js, re.S)
check("app.js: gate rule block found, and its question is the one in the page", bool(block) and json.dumps(src)[1:-1] in re.sub(r'"\s*\+\s*"', "", js))
if block and shutil.which("node"):
    prog = block.group(1) + "\nconst [s, c] = JSON.parse(require('fs').readFileSync(0, 'utf8')); console.log(JSON.stringify(c.map(t => gateRule(s, t).pass)));"
    cases = [(n, t, True) for n, t in GATE_PASS.items()] + [(n, t, False) for n, t in GATE_BLOCK.items()]
    run = subprocess.run(["node", "-e", prog], input=json.dumps([src, [t for _, t, _ in cases]]), capture_output=True, text=True, encoding="utf-8")
    got = json.loads(run.stdout) if run.returncode == 0 else [None] * len(cases)
    same = [n for n, t, _ in cases if t == src and n != "unchanged"]
    wrong = [n for (n, _, want), g in zip(cases, got) if g is not want]
    check(f"gate demo: {len(GATE_BLOCK)} changed questions blocked, {len(GATE_PASS)} harmless ones pass", not wrong and not same, f"{wrong} {same} {run.stderr[:300]}")
elif block:
    print("INFO gate demo cases not run: node is not installed")

# vercel.json: headers
vj = json.loads((SITE / "vercel.json").read_text("utf-8"))
hdrs = {}
for block in vj.get("headers", []):
    for h in block.get("headers", []):
        hdrs.setdefault(h["key"].lower(), []).append((block.get("source"), h["value"]))
csp = " ".join(v for _, v in hdrs.get("content-security-policy", []))
check("vercel.json: CSP is self-only with no unsafe-inline/eval",
      "default-src 'none'" in csp and "script-src 'self'" in csp and "unsafe" not in csp and "frame-ancestors 'none'" in csp)
for key in ("x-content-type-options", "referrer-policy", "permissions-policy", "strict-transport-security"):
    check(f"vercel.json: {key} set", key in hdrs)
check("vercel.json: immutable cache for /img",
      any(src and "img" in src and "immutable" in v for src, v in hdrs.get("cache-control", [])))
check("vercel.json: no functions, rewrites to other hosts or builds",
      not any(k in vj for k in ("functions", "builds", "routes")) and
      not any(re.match(r"https?://", r.get("destination", "")) for r in vj.get("rewrites", [])))

# size budgets
files = [f for f in SITE.rglob("*") if f.is_file()]
total = sum(f.stat().st_size for f in files)
big = [(f.name, f.stat().st_size) for f in files if f.stat().st_size > 400_000]
check("no served file above 400 kB", not big, str(big))
check("whole site under 3 MB", total < 3_000_000, f"{total} bytes")
check("no sourcemaps or stray files", not [f.name for f in files if f.suffix in (".map", ".bak", ".py", ".tex", ".json")
                                             and f.name not in ("vercel.json", "site.webmanifest")])

# leak scan over every text file that is served
terms = []
# local only; absent in a fresh clone. A git worktree can name the list with SITE_REDACT_TERMS=<path>.
priv = Path(os.environ.get("SITE_REDACT_TERMS") or HERE.parent.parent / "_publish" / "_private" / "redact.json")
if priv.is_file():
    r = json.loads(priv.read_text("utf-8"))
    def flat(v):                       # "redact" is {guide code: [text | [text, replacement], ...]}; only the text is a term
        if isinstance(v, dict):
            return [t for x in v.values() for t in flat(x)]
        if isinstance(v, list):
            return [str(x[0]) if isinstance(x, list) and x else str(x) for x in v if x]
        return [str(v)] if v else []
    terms = [t for k in ("redact", "scan_terms") for t in flat(r.get(k, [])) if len(t) > 3]
patterns = {
    "local path": r"[A-Za-z]:\\\\?Users|/c/Users|/home/[a-z]",
    "e-mail": r"[\w.+-]+@(?!users\.noreply)[\w-]+\.(?:com|in|org|ac\.in)\b",
    "drive link": r"drive\.google|docs\.google",
    "private ip": r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+",
    "key pattern": r"sk-[A-Za-z0-9]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,}|-----BEGIN",
}
leaks = []
for f in files:
    if f.suffix.lower() in (".html", ".css", ".js", ".json", ".txt", ".xml", ".svg", ".webmanifest"):
        t = f.read_text("utf-8", errors="replace")
        leaks += [f"{f.name}: {n}" for n, p in patterns.items() if re.search(p, t)]
        leaks += [f"{f.name}: redaction term" for x in terms if x and x.lower() in t.lower()]
check("leak scan: no private strings in served files" + ("" if terms else " (redaction list not present: patterns only)"),
      not leaks, str(leaks[:5]))

# request projection for one first page view (index + its static references)
req = 1 + len(first_view)
kb = ((SITE / "index.html").stat().st_size + sum(f.stat().st_size for f in first_view)) / 1000
cap = 1_000_000
print(f"INFO one page view: {req} requests, {kb:.0f} kB uncompressed (repeat views hit the immutable cache)")
print(f"INFO Hobby cap {cap:,} edge requests/month = {cap // req:,} cold page views/month before the cap")
check("a cold page view stays under 30 requests and 1.5 MB", req <= 30 and kb <= 1500, f"{req} req, {kb:.0f} kB")

print("RESULT " + ("FAIL" if bad else "PASS"))
sys.exit(1 if bad else 0)
