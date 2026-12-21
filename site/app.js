/* Everything below the hero. No dependencies, no network calls, no inline styles in markup (CSP: self only). */
(function () {
  "use strict";
  document.documentElement.classList.add("js");
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var el = function (tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var whenSeen = function (node, at, fn) {
    if (!("IntersectionObserver" in window) || calm) { fn(); return; }
    var io = new IntersectionObserver(function (es) { if (es.some(function (e) { return e.isIntersecting; })) { io.disconnect(); fn(); } }, { threshold: at });
    io.observe(node);
  };

  /* ---------- the verbatim gate (simplified port of tools/verify_pyqs.py; the question is made up) ---------- */
  var SOURCE = "Q3 (a) A Go-Back-N sender uses 3-bit sequence numbers and a send window of 7 frames. The RTT is 40 ms. " +
               "Frames 0 to 6 are sent and the ACK for frame 2 is lost. Which frames does the sender retransmit after the timeout, and why? [5 marks]";
  var TAMPER = {
    number: function (t) { return t.replace("window of 7 frames", "window of 8 frames"); },
    paraphrase: function (t) { return t.replace("Which frames does the sender retransmit after the timeout, and why?", "Explain which frames are sent again once the timer expires."); },
    invent: function (t) { return t.replace(/\s*$/, "") + " (b) Compare this with Selective Repeat. [5 marks]"; },
    ocr: function (t) { return t.replace("Frames 0 to 6", "Frarnes 0 to 6").replace("Go-Back-N", "Go‐Back‐N"); },
    reset: function () { return SOURCE; }
  };
  var fold = function (w) { return w.toLowerCase().replace(/[‐-―]/g, "-").replace(/[‘’]/g, "'").replace(/rn/g, "m").replace(/^marks$/, "mark"); };
  var words = function (t) { return (t.match(/[A-Za-z0-9][A-Za-z0-9.\-‐-―']*[A-Za-z0-9]|[A-Za-z0-9]/g) || []); };
  var bag = function (list) { var m = {}; list.forEach(function (x) { m[x] = (m[x] || 0) + 1; }); return m; };
  var bagDiff = function (a, b) {
    var out = [], A = bag(a), B = bag(b);
    Object.keys(A).forEach(function (k) { if ((B[k] || 0) < A[k]) out.push("missing " + k); });
    Object.keys(B).forEach(function (k) { if ((A[k] || 0) < B[k]) out.push("extra " + k); });
    return out;
  };
  var diff = function (a, b) {                       // token LCS on folded words -> [op, word, folded?, paper word] with op in " ", "-", "+"
    var fa = a.map(fold), fb = b.map(fold), n = a.length, m = b.length, L = [], i, j;
    for (i = 0; i <= n; i++) { L.push(new Array(m + 1).fill(0)); }
    for (i = n - 1; i >= 0; i--) for (j = m - 1; j >= 0; j--) L[i][j] = fa[i] === fb[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    var out = []; i = 0; j = 0;
    while (i < n && j < m) {
      if (fa[i] === fb[j]) { out.push([" ", b[j], a[i] !== b[j], a[i]]); i++; j++; }
      else if (L[i + 1][j] >= L[i][j + 1]) { out.push(["-", a[i]]); i++; }
      else { out.push(["+", b[j]]); j++; }
    }
    while (i < n) out.push(["-", a[i++]]);
    while (j < m) out.push(["+", b[j++]]);
    return out;
  };
  var input = $("#gateInput"), verdict = $("#gateVerdict"), pairs = $("#pairs"), reasons = $("#gateReasons");
  var nums = function (ws) { return ws.filter(function (w) { return /^\d+(\.\d+)?$/.test(w); }); };
  var acr = function (ws) { return ws.filter(function (w) { return /^[A-Z]{2,}$/.test(w); }); };

  /* the two texts, one above the other, one character per column; characters the paper does not have fall out */
  var charPairs = function (a, b) {                  // character LCS of a swapped word -> [[paper char, typed char, same?]]
    var n = a.length, m = b.length, L = [], i, j, out = [];
    for (i = 0; i <= n; i++) L.push(new Array(m + 1).fill(0));
    for (i = n - 1; i >= 0; i--) for (j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    if (L[0][0] < Math.max(n, m) * .5) { for (i = 0; i < Math.max(n, m); i++) out.push([a[i] || "", b[i] || "", false]); return out; }
    i = j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && a[i] === b[j]) out.push([a[i++], b[j++], true]);
      else if (i < n && j < m && L[i + 1][j + 1] === L[i][j]) out.push([a[i++], b[j++], false]);
      else if (j >= m || (i < n && L[i + 1][j] >= L[i][j + 1])) out.push([a[i++], "", false]);
      else out.push(["", b[j++], false]);
    }
    return out;
  };
  var trim = function (t) {                          // the punctuation around each word: shown, but not compared
    var out = [], re = /[A-Za-z0-9][A-Za-z0-9.\-‐-―']*[A-Za-z0-9]|[A-Za-z0-9]/g, m;
    while ((m = re.exec(t))) out.push([/[^\sA-Za-z0-9]*$/.exec(t.slice(0, m.index))[0], /^[^\sA-Za-z0-9]*(?=\s|$)/.exec(t.slice(re.lastIndex)) || [""]].map(String));
    return out;
  };
  var pulled = 0;
  var cell = function (p, t, cls, pp, tp) {
    var w = el("span", "w" + (cls ? " " + cls : "")), a = el("span", "a"), b = el("span", "b"), n0 = Math.max(pp[0].length, tp[0].length);
    var side = function (row, x, k) { var v = k ? x[1] : new Array(n0 - x[0].length + 1).join(" ") + x[0]; if (v) row.appendChild(el("s", "", v)); };
    side(a, pp, 0); side(b, tp, 0);
    if (!cls || cls === "fold") { a.appendChild(document.createTextNode(p)); b.appendChild(document.createTextNode(t)); }
    else charPairs(p, t).forEach(function (c) {
      a.appendChild(el("i", c[2] || !c[0] ? "" : "miss", c[0] || " "));
      var o = el("i", c[2] || !c[1] ? "" : "out", c[1] || " ");
      if (!c[2] && c[1]) { var k = pulled++; o.style.setProperty("--rot", ((k * 47) % 17 - 8) + "deg"); o.style.setProperty("--dx", ((k * 31) % 3 - 1) + "px"); o.style.setProperty("--d", Math.min(k, 30) * 14 + "ms"); }
      b.appendChild(o);
    });
    side(a, pp, 1); side(b, tp, 1);
    w.appendChild(a); w.appendChild(b); return w;
  };
  var align = function (d) {
    var box = document.createDocumentFragment(), i = 0, P = trim(SOURCE), T = trim(input.value), ip = 0, it = 0, none = ["", ""]; pulled = 0;
    while (i < d.length) {
      if (d[i][0] === " ") { box.appendChild(cell(d[i][3], d[i][1], d[i][2] ? "fold" : "", P[ip++] || none, T[it++] || none)); i++; continue; }
      var gone = [], extra = [];
      while (i < d.length && d[i][0] !== " ") { (d[i][0] === "-" ? gone : extra).push(d[i][1]); i++; }
      for (var k = 0; k < Math.max(gone.length, extra.length); k++) box.appendChild(cell(gone[k] || "", extra[k] || "", gone[k] && !extra[k] ? "bad gone" : "bad", (k < gone.length && P[ip++]) || none, (k < extra.length && T[it++]) || none));
    }
    pairs.textContent = ""; pairs.appendChild(box);
  };
  var judge = function () {
    var a = words(SOURCE), b = words(input.value), d = diff(a, b);
    var gone = d.filter(function (x) { return x[0] === "-"; }).length, added = d.filter(function (x) { return x[0] === "+"; }).length;
    var folded = d.filter(function (x) { return x[0] === " " && x[2]; }).length;
    var nd = bagDiff(nums(a), nums(b)), ad = bagDiff(acr(a), acr(b));
    // "[5 Marks]", "[5  marks]" and "[5 mark]" are the same mark: compare the numbers, in order.
    var marks = function (t) { return (t.match(/\[\s*\d+\s*marks?\s*\]/gi) || []).map(function (m) { return m.replace(/\D/g, ""); }).join(" "); };
    var marksOk = marks(SOURCE) === marks(input.value);
    var checks = [
      [nd.length === 0, nd.length ? "Numbers differ from the paper: " + nd.join(", ") : "Every number matches the paper exactly"],
      [ad.length === 0, ad.length ? "Acronyms differ: " + ad.join(", ") : "Every acronym matches"],
      [gone === 0, gone ? gone + " word" + (gone > 1 ? "s" : "") + " on the paper " + (gone > 1 ? "are" : "is") + " missing from the transcription" : "No word of the paper is missing"],
      [added === 0, added ? added + " word" + (added > 1 ? "s" : "") + " in the transcription " + (added > 1 ? "are" : "is") + " not on the paper" : "Nothing was added"],
      [marksOk, marksOk ? "Marks match the paper" : "Marks do not match the paper"]
    ];
    var pass = checks.every(function (c) { return c[0]; });
    verdict.textContent = pass ? "Result pass" : "Result block";
    verdict.className = "call" + (pass ? " pass" : "");
    align(d);
    reasons.textContent = "";
    checks.forEach(function (c) { reasons.appendChild(el("li", c[0] ? "ok" : "no", c[1])); });
    if (folded) reasons.appendChild(el("li", "ok", folded + " OCR look-alike" + (folded > 1 ? "s" : "") + " folded (rn read as m, hyphen variants, letter case, mark/marks): still the same words"));
    if (!pass) reasons.appendChild(el("li", "no", "Stopped here. Nothing is written from this bank until it passes."));
  };
  input.value = SOURCE;
  var pending = 0;                       // judge at most once per 120 ms of typing; the diff is quadratic in words
  input.addEventListener("input", function () { clearTimeout(pending); pending = setTimeout(judge, 120); });
  $$("[data-tamper]").forEach(function (b) {
    b.addEventListener("click", function () { input.value = TAMPER[b.getAttribute("data-tamper")](input.value); judge(); });
  });
  judge();

  /* ---------- 2,310 bubbles: filled one by one, like a hand going down each column ---------- */
  var fillTo = function (svg, n) {
    var c = +svg.getAttribute("data-cols"), f = Math.floor(n / c), r = n % c, a = $(".f1", svg), b = $(".f2", svg);
    a.setAttribute("height", f * 10); b.setAttribute("y", f * 10); b.setAttribute("width", r * 10); b.setAttribute("height", r ? 10 : 0);
  };
  var fillIn = function (svgs, ms, gap) {
    if (calm) return;
    svgs.forEach(function (s) { fillTo(s, 0); });
    whenSeen(svgs[0].closest("section > *") || svgs[0], .2, function () {
      var t0 = 0, step = function (t) {
        t0 = t0 || t; var more = false;
        svgs.forEach(function (s, i) { var n = +s.getAttribute("data-n"), k = Math.max(0, Math.min(1, (t - t0 - i * gap) / ms)); k = 1 - Math.pow(1 - k, 2.2); fillTo(s, Math.round(n * k)); if (k < 1) more = true; });
        if (more) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  };
  fillIn($$("#courses .bub"), 1500, 110); fillIn($$(".attack .bub"), 900, 0); fillIn($$(".duel .bub"), 1300, 0);

  /* ---------- a run through the nine stages, stopped by two gates ---------- */
  var FAULT = { 0: ["Stopped. Only 8 of 16 slide decks came through.", "Recover the other 8 decks", "All 16 decks are in. The gate opens."],
                2: ["Stopped. The transcription says 8 frames; the paper says 7.", "Read the page image again", "The numbers match. The gate opens."] };
  var line = $("#line"), page = $("#page"), run = $("#run"), say = $("#runSay"), st = $$(".st", line), at = -1, clock = 0;
  var centre = function (i) { return st[i].offsetTop + st[i].offsetHeight / 2 - page.offsetHeight / 2; };
  var brink = function (i) { return st[i].offsetTop + st[i].offsetHeight - page.offsetHeight - 6; };
  var move = function (from, to, ms, done) {
    clearTimeout(clock);
    if (calm || !page.animate) { page.style.transform = "translateY(" + to + "px)"; clock = setTimeout(done, calm ? 350 : ms); return; }
    page.style.transform = "translateY(" + to + "px)";
    page.animate([{ transform: "translateY(" + from + "px)" }, { transform: "translateY(" + to + "px)" }], { duration: ms, easing: "cubic-bezier(.45,.05,.55,1)" }).onfinish = done;
  };
  var pos = 0, go = function (to, ms, done) { var f = pos; pos = to; move(f, to, ms, done); };
  var follow = function (i) { var b = st[i].getBoundingClientRect(); if (b.top < 170 || b.bottom > innerHeight - 20) st[i].scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" }); };
  var enter = function (i) {
    follow(i);
    at = i; st[i].classList.add("now"); say.textContent = "Stage " + (i + 1) + " of 9";
    go(centre(i), i ? 380 : 260, function () { clock = setTimeout(function () { leave(i); }, 330); });
  };
  var pass = function (i) {
    st[i].classList.remove("stuck"); st[i].classList.add("done", "open"); st[i].classList.remove("now");
    if (i < 8) { clock = setTimeout(function () { enter(i + 1); }, st[i].classList.contains("gated") ? 260 : 0); return; }
    go(st[8].offsetTop + st[8].offsetHeight + 8, 420, function () { line.classList.remove("running"); line.classList.add("ran"); say.textContent = "All five gates passed. The guide can be released."; run.textContent = "Run it again"; run.disabled = false; at = -1; });
  };
  var leave = function (i) {
    if (!st[i].classList.contains("gated")) { pass(i); return; }
    if (!FAULT[i]) { go(brink(i), 180, function () { pass(i); }); return; }
    go(brink(i), 240, function () {
      st[i].classList.add("stuck"); page.classList.add("bump"); setTimeout(function () { page.classList.remove("bump"); }, 450);
      say.textContent = FAULT[i][0]; run.textContent = FAULT[i][1]; run.disabled = false;
      if (st[i].contains(document.activeElement) || document.activeElement === document.body) run.focus({ preventScroll: true });
    });
  };
  run.addEventListener("click", function () {
    if (at >= 0 && FAULT[at] && st[at].classList.contains("stuck")) { run.disabled = true; say.textContent = FAULT[at][2]; run.textContent = "Running"; st[at].classList.remove("stuck"); st[at].classList.add("open"); var k = at; clock = setTimeout(function () { pass(k); }, 700); return; }
    st.forEach(function (s) { s.classList.remove("done", "open", "now", "stuck"); });
    line.classList.remove("ran"); line.classList.add("running"); run.disabled = true; run.textContent = "Running"; pos = -10; enter(0);
  });

  /* ---------- planner (illustrative numbers): one list in yield order, with a cut-off line that moves ---------- */
  var TOPICS = [["IPv4 fragmentation", 4, 0.5], ["Subnetting and CIDR", 7, 1], ["TCP congestion control", 6, 1], ["Sliding-window protocols", 8, 1.5],
    ["Error detection: CRC", 5, 1], ["Routing algorithms", 6, 1.5], ["DNS and HTTP", 4, 1], ["TCP connection management", 3, 1],
    ["Medium access: ALOHA, CSMA", 4, 1.5], ["Switching and delay", 2, 1], ["Line coding", 1, 1]];
  var list = $("#planTopics"), hours = $("#hours"), cut = el("li", "cut");
  list.textContent = "";                            // the page ships the 6-hour plan as plain HTML
  var items = TOPICS.map(function (t) {
    var li = el("li"), bs = el("span", "bs"); bs.setAttribute("aria-hidden", "true");
    for (var i = 0; i < t[1]; i++) { var b = el("i"); b.style.setProperty("--k", i); bs.appendChild(b); }
    li.appendChild(el("span", "", t[0])); li.appendChild(bs); li.appendChild(el("span", "m", t[1] + (t[1] === 1 ? " mark" : " marks"))); li.appendChild(el("span", "h", t[2] + " h"));
    list.appendChild(li); return li;
  });
  cut.setAttribute("aria-live", "polite");
  var pips = []; for (var pi = 0; pi < 12; pi++) { pips.push(el("i")); $("#pips").appendChild(pips[pi]); }
  var plan = function () {
    var budget = +hours.value, used = 0, marks = 0, count = 0;
    TOPICS.forEach(function (t, i) {
      var take = count === i && used + t[2] <= budget;
      if (take) { used += t[2]; marks += t[1]; count++; }
      items[i].classList.toggle("in", take);
    });
    $("#hoursOut").textContent = budget; pips.forEach(function (p, i) { p.classList.toggle("on", i < budget); });
    cut.textContent = budget + "-hour line: " + marks + " of 50 expected marks";
    list.insertBefore(cut, items[count] || null);
  };
  hours.addEventListener("input", plan);
  plan();

  /* ---------- the guide: a book you turn ---------- */
  var PAGES = [["radar", "the exam radar, marks per topic across past papers"], ["plans", "nested 3, 6 and 12-hour plans"], ["gbn-notes", "topic notes with intuition, definition and steps"],
    ["gbn-storyboard", "a storyboard, printed as frames and animated on screen"], ["tcp-congestion", "\u201cAsked in\u201d badges, generated from the question bank"], ["cidr-worked", "worked examples, each boxed answer backed by a check script"],
    ["night-before", "the night-before sheet, short recall questions by unit"]];
  var ALT = ["Exam radar page: a heat table of topics against past papers with expected marks", "Study plans page listing topics for 3, 6 and 12 hours", "Notes page on the Go-Back-N protocol with intuition, definition and window diagrams",
    "Storyboard figure showing Go-Back-N frame by frame with a timeline", "Notes page on TCP congestion control with past-paper badges and a window plot", "Worked subnetting examples with boxed answers", "Landscape night-before sheet of short questions by unit"];
  var first = true, spread = $("#spread"), prev = $("#prev"), next = $("#next"), cap = $("#cap"), now = 0, busy = false, one = window.matchMedia("(max-width:640px)");
  var url = function (k) { return "img/page-" + PAGES[k][0] + ".webp"; };
  var half = function (k, side, loose) {
    var a = el(loose ? "span" : "a", "half " + side + (k === 6 && !one.matches ? " wide" : ""));
    if (k !== null) { var i = new Image(k === 6 ? 1404 : 993, k === 6 ? 993 : 1404); if (first) i.loading = "lazy"; i.src = url(k); i.alt = loose || (k === 6 && side === "r" && !one.matches) ? "" : ALT[k]; if (k === 6 && one.matches) i.className = "flat"; a.appendChild(i); if (!loose) { a.href = url(k); a.setAttribute("data-k", k); } }
    return a;
  };
  var sides = function (n) { return one.matches ? [null, n] : n === 3 ? [6, 6] : [n * 2, n * 2 + 1]; };
  var count = function () { return one.matches ? 7 : 4; };
  var ready = function (ks) { return Promise.race([Promise.all(ks.filter(function (k) { return k !== null; }).map(function (k) { var i = new Image(); i.src = url(k); return i.decode ? i.decode().catch(function () {}) : 0; })), new Promise(function (r) { setTimeout(r, 1500); })]); };
  var set = function (n) {
    var s = sides(n); $$(".half", spread).forEach(function (x) { x.remove(); });
    spread.appendChild(half(s[0], "l")); spread.appendChild(half(s[1], "r"));
    prev.disabled = n === 0; next.disabled = n === count() - 1; now = n;
    cap.textContent = s[0] === null || s[0] === s[1] ? PAGES[s[1]][1].replace(/^./, function (c) { return c.toUpperCase(); }) + "." : "Left: " + PAGES[s[0]][1] + ". Right: " + PAGES[s[1]][1] + ".";
  };
  var turn = function (n) {
    if (busy || n < 0 || n >= count()) return; busy = true; first = false;
    var fwd = n > now, A = sides(now), B = sides(n);
    ready(B).then(function () {
      if (calm || !spread.animate) { set(n); busy = false; warm(); return; }
      var leaf = el("span", "leaf"); leaf.appendChild(half(fwd ? A[1] : B[1], "r", true)); leaf.appendChild(half(fwd ? B[0] : A[0], "l", true));
      var under = $$(".half", spread).filter(function (x) { return x.parentNode === spread; });
      spread.appendChild(leaf); spread.replaceChild(half(fwd ? A[0] : B[0], "l", true), under[0]); spread.replaceChild(half(fwd ? B[1] : A[1], "r", true), under[1]);
      var a = leaf.animate(fwd ? [{ transform: "rotateY(0deg)" }, { transform: "rotateY(-180deg)" }] : [{ transform: "rotateY(-180deg)" }, { transform: "rotateY(0deg)" }], { duration: 820, easing: "cubic-bezier(.5,.05,.25,1)", fill: "forwards" });
      a.onfinish = function () { set(n); leaf.remove(); busy = false; warm(); };
    });
  };
  var warm = function () { if (now + 1 < count()) sides(now + 1).forEach(function (k) { if (k !== null) new Image().src = url(k); }); };
  prev.addEventListener("click", function () { turn(now - 1); }); next.addEventListener("click", function () { turn(now + 1); });
  var x0 = null;
  spread.addEventListener("touchstart", function (e) { x0 = e.touches.length === 1 ? e.touches[0].clientX : null; }, { passive: true });
  spread.addEventListener("touchend", function (e) { if (x0 === null) return; var d = e.changedTouches[0].clientX - x0; if (Math.abs(d) > 45) turn(now + (d < 0 ? 1 : -1)); }, { passive: true });
  one.addEventListener("change", function () { set(0); });
  if (one.matches) set(0); else $$(".half", spread).forEach(function (a, k) { a.setAttribute("data-k", k); });
  whenSeen($("#book"), .3, function () { if (!calm || window.IntersectionObserver) warm(); });

  var reader = $("#reader"), full = $("#full");
  spread.addEventListener("click", function (e) {
    var a = e.target.closest("a[data-k]"); if (!a || !reader.showModal || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault(); var k = +a.getAttribute("data-k"); full.src = url(k); full.width = k === 6 ? 1404 : 993; full.height = k === 6 ? 993 : 1404; full.alt = ALT[k]; reader.showModal(); $(".scroll", reader).scrollTop = 0;
  });
  reader.addEventListener("click", function (e) { if (e.target === reader || e.target.id === "shut") reader.close(); });

  /* ---------- the timing marks: one turns blue where you are on the sheet, and so does the bubble of the section ---------- */
  var links = $$(".top nav a"), secs = $$("main > section"), head = $("#readhead"), queued = false;
  var where = function () {
    queued = false;
    var max = document.documentElement.scrollHeight - innerHeight, line2 = scrollY + (max > 0 ? scrollY / max : 0) * innerHeight, s = secs[0];
    secs.forEach(function (x) { if (x.offsetTop <= line2) s = x; });
    var pitch = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--pitch")) || 48, n = Math.max(1, Math.round(s.offsetHeight / pitch)), real = s.offsetHeight / n;
    var y = s.offsetTop + s.clientTop + Math.min(n - 1, Math.floor((line2 - s.offsetTop) / real)) * real - scrollY;
    head.style.transform = "translateY(" + y.toFixed(1) + "px) scaleX(1.45)";
    var mid = scrollY + innerHeight * .4, cur = ""; secs.forEach(function (x) { if (x.offsetTop <= mid) cur = x.id; });
    links.forEach(function (a) { var on = a.getAttribute("href") === "#" + cur; a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); });
  };
  var ask = function () { if (!queued) { queued = true; requestAnimationFrame(where); } };
  addEventListener("scroll", ask, { passive: true }); addEventListener("resize", ask); where();
})();
