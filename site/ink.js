/* The exam paper that never existed.
   Real ink on real paper, near enough: a small fluid solver (WebGL2) carries a map of where every speck of ink came
   from. Behind the scanner light the ink wets, feathers along the paper fibres, runs under its own weight and is
   soaked up. Because the map remembers the way back, moving the light up lets the ink return to its letters.
   Without WebGL2, or with reduced motion, the same bar simply hides what it has passed. */
(function () {
  "use strict";
  document.documentElement.classList.add("js");
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var exam = $("#exam"), sheet = $("#sheet"), print = $("#print"), canvas = $("#ink"), bar = $("#bar"), grip = $("#grip"), play = $("#play"), ctl = $("#ctl");
  if (!exam) return;
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var rows = Array.prototype.slice.call(print.querySelectorAll("li"));
  var W = 0, H = 0, ends = [], y = 0, goal = null, auto = false, light = 0, ink = null, shown = -1, seen = false, played = false;

  /* ---------- the fluid ---------- */
  var VS = "#version 300 es\nin vec2 a;out vec2 uv;uniform float flip;void main(){uv=a*.5+.5;gl_Position=vec4(a.x,a.y*flip,0,1);}";
  var HEAD = "#version 300 es\nprecision highp float;precision highp sampler2D;in vec2 uv;out vec4 o;uniform vec2 size;uniform float bar,dt,time;" +
    "float h1(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}" +
    "float ns(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y);}" +
    "float fb(vec2 p){return ns(p)*.5+ns(p*2.03+7.1)*.3+ns(p*4.1+3.7)*.2;}";
  var FS = {
    /* paper: r height of the felted fibres, g flecks, b slow cockle, a permeability */
    paper: "void main(){vec2 p=uv*size;float t=0.;for(int i=0;i<7;i++){float f=float(i),an=f*2.4+ns(p*.006+f*9.)*2.2;vec2 d=vec2(cos(an),sin(an));vec2 q=vec2(dot(p,d)*.045,dot(p,vec2(-d.y,d.x))*.75)+f*31.;t+=pow(1.-abs(ns(q)*2.-1.),5.)*.22;}" +
      "float g=ns(p*1.7)*.35+ns(p*.8+4.)*.25;o=vec4(clamp(t*.55+g,0.,1.),step(.9965,h1(floor(p*.8)))*ns(p*.3),fb(p*.0085+2.),clamp(fb(p*vec2(.105,.022))*.95+t*.18-.02,0.,1.));}",
    /* velocity: carried by itself, pulled down by the weight of ink, slowed by the paper */
    vel: "uniform sampler2D vel,map,txt,pap;uniform float dpr;void main(){vec2 p=uv*size;float LOD=log2(dpr);vec2 v=texture(vel,uv-texture(vel,uv).xy*dt/size).xy;vec4 m=texture(map,uv);" +
      "float wet=smoothstep(.015,.10,m.z)*(1.-smoothstep(.6,1.,m.z));float d=textureLod(txt,(p+m.xy)/size,2.2+LOD).r;float pr=texture(pap,uv).a;" +
      "float c=d*wet;vec2 f=vec2(0.,3300.*c);vec2 q=p*.021;float e=.6;float a=ns(q+vec2(0,e)+time*.12)-ns(q-vec2(0,e)+time*.12),b=ns(q+vec2(e,0)+time*.12)-ns(q-vec2(e,0)+time*.12);f+=vec2(a,-b)*700.*wet*(.12+3.*d);" +
      "f.y-=900.*c*(1.-smoothstep(.02,.13,m.z));v+=f*dt;v*=exp(-dt*mix(12.,1.9,smoothstep(.3,.68,pr)));v*=smoothstep(bar+1.,bar-7.,p.y);" +
      "vec2 w=min(p,size-p);v*=smoothstep(0.,14.,min(w.x,w.y));o=vec4(v,0,1);}",
    div: "uniform sampler2D vel;uniform vec2 px;void main(){float l=texture(vel,uv-vec2(px.x,0)).x,r=texture(vel,uv+vec2(px.x,0)).x,t=texture(vel,uv-vec2(0,px.y)).y,b=texture(vel,uv+vec2(0,px.y)).y;o=vec4(.5*(r-l+b-t),0,0,1);}",
    pres: "uniform sampler2D prs,dv;uniform vec2 px;void main(){float l=texture(prs,uv-vec2(px.x,0)).x,r=texture(prs,uv+vec2(px.x,0)).x,t=texture(prs,uv-vec2(0,px.y)).x,b=texture(prs,uv+vec2(0,px.y)).x;o=vec4((l+r+t+b-texture(dv,uv).x)*.25,0,0,1);}",
    grad: "uniform sampler2D prs,vel;uniform vec2 px;void main(){float l=texture(prs,uv-vec2(px.x,0)).x,r=texture(prs,uv+vec2(px.x,0)).x,t=texture(prs,uv-vec2(0,px.y)).x,b=texture(prs,uv+vec2(0,px.y)).x;o=vec4(texture(vel,uv).xy-.5*vec2(r-l,b-t),0,1);}",
    /* map: xy = where this ink came from, z = how far it has gone (0 dry print, 1 blank) */
    map: "uniform sampler2D vel,map,pap;uniform float fresh;void main(){vec2 p=uv*size;if(fresh>.5){o=vec4(0,0,step(p.y,bar),1);return;}vec2 v=texture(vel,uv).xy;vec2 b=p-v*dt;vec4 m=texture(map,b/size);m.xy+=b-p;float q=texture(pap,uv).a;" +
      "float past=step(p.y,bar);float down=dt/mix(4.1,2.9,q);if(past>.5){m.z=min(1.,m.z+down);}else{m.z=max(0.,m.z-dt/.85);m.xy*=exp(-dt*(5.+9.*(1.-m.z)));if(m.z<=0.)m.xy*=exp(-dt*16.);}m.xy=clamp(m.xy,-size,size);o=m;}",
    /* what you see: Beer-Lambert ink over lit fibres */
    show: "uniform sampler2D map,txt,pap;uniform float light,dpr;void main(){vec2 p=uv*size;vec4 m=texture(map,uv);vec4 t=texture(pap,uv);float a=m.z;" +
      "float e=1.1;vec2 g=vec2(texture(pap,uv+vec2(e,0)/size).r-t.r,texture(pap,uv+vec2(0,e)/size).r-t.r);" +
      "float wet=smoothstep(0.,.12,a)*(1.-smoothstep(.55,1.,a));" +
      "vec2 k=vec2(texture(pap,uv+vec2(9,0)/size).b-t.b,texture(pap,uv+vec2(0,9)/size).b-t.b);" +
      "vec2 fold=vec2(0);float fy=p.y-size.y*.5,fx=p.x-size.x*.5;fold.y=sign(fy)*exp(-abs(fy)/2.6);fold.x=sign(fx)*exp(-abs(fx)/2.6);" +
      "vec3 n=normalize(vec3(-g*1.15-k*(1.6+9.*wet)-fold*.22,1.));" +
      "float dy=bar-p.y;float fall=light/(1.+dy*dy/5200.);vec3 L=normalize(vec3((size.x*.5-p.x)*.12,dy,46.));" +
      "float amb=dot(n,normalize(vec3(-.35,-.5,1.)));vec3 col=vec3(.985,.975,.977)*(.90+.095*amb);" +
      "col*=1.-vec3(.036,.048,.042)*light*(1.-fall);col+=vec3(.93,.965,1.05)*fall*(max(dot(n,L),0.)-.42)*.26;col-=t.g*.10;" +
      "float c0,c1;" +
      "if(a<=.0005&&dot(m.xy,m.xy)<.01){c0=c1=-log(1.-textureLod(txt,uv,0.).r*.963)/3.3;}else{" +
      "float s=smoothstep(.04,.8,a);float an=ns(p*.035)*7.;vec2 d=vec2(cos(an),sin(an)*1.3);float sp=.7*smoothstep(0.,.05,a)+7.*s;vec2 j=(vec2(t.r,texture(pap,uv+vec2(.013,.017)).r)-.45)*(2.6*smoothstep(0.,.08,a)+7.*s);float lod=log2(1.+sp*.5*dpr);" +
      "vec2 q=p+j;c0=c1=0.;for(int i=-2;i<=2;i++){float w=i==0?.3:(i==1||i==-1?.22:.13);vec2 r=q+d*float(i)*sp*.5;c0+=w*textureLod(txt,(r+m.xy*.95)/size,lod).r;c1+=w*textureLod(txt,(r+m.xy)/size,lod+.6*s).r;}" +
      "float sw=1.+1.1*smoothstep(0.,.08,a)*(1.-smoothstep(.15,.6,a));float gone=1.-smoothstep(.16,1.,a+(t.a-.5)*.22*smoothstep(.05,.3,a));vec2 c=min(vec2(c0,c1)*sw,1.);c=-log(1.-c*.963)/3.3*pow(gone,1.7);c0=c.x;c1=c.y;}" +
      "vec3 T=exp(-(c0*vec3(2.5,2.45,2.2)+c1*vec3(1.0,1.75,.75))*(.94+.12*t.r));" +
      "col*=T;float cm=c0;vec3 hv=normalize(L+vec3(0,0,1));vec3 nw=normalize(vec3(n.xy*.5,1.));col+=vec3(.85,.92,1.)*pow(max(dot(nw,hv),0.),42.)*fall*wet*smoothstep(.05,.5,cm)*.75;" +
      "float hot=light*exp(-abs(dy)/7.);col=mix(col,col*vec3(.80,.87,1.06)+vec3(.02,.05,.10),light*.55*exp(-abs(dy)/34.));col+=hot*vec3(.30,.34,.42);" +
      "o=vec4(col+(h1(p+time)-.5)/255.,1);}"
  };

  function Ink() {
    var gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false, powerPreference: "high-performance" });
    if (!gl || !(gl.getExtension("EXT_color_buffer_float") || gl.getExtension("EXT_color_buffer_half_float"))) return null;
    var P = {}, T = {}, dpr = 1, ok = true, clock = 0, self = this;
    var sh = function (type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    var vs = sh(gl.VERTEX_SHADER, VS);
    Object.keys(FS).forEach(function (k) {
      var p = gl.createProgram(); gl.attachShader(p, vs); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, HEAD + FS[k])); gl.bindAttribLocation(p, 0, "a"); gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { ok = false; return; }
      var u = {}, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
      for (var i = 0; i < n; i++) { var a = gl.getActiveUniform(p, i); u[a.name] = [gl.getUniformLocation(p, a.name), a.type]; }
      P[k] = { p: p, u: u };
    });
    if (!ok) return null;
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    var tex = function (w, h, i, f, t) {
      var x = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, x); gl.texImage2D(gl.TEXTURE_2D, 0, i, w, h, 0, f, t, null);
      [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]].forEach(function (q) { gl.texParameteri(gl.TEXTURE_2D, q[0], q[1]); });
      var b = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, b); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, x, 0);
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) ok = false;
      return { t: x, b: b, w: w, h: h };
    };
    var pass = function (name, to, set) {
      var q = P[name], unit = 0; gl.useProgram(q.p);
      gl.bindFramebuffer(gl.FRAMEBUFFER, to ? to.b : null); gl.viewport(0, 0, to ? to.w : canvas.width, to ? to.h : canvas.height);
      set.size = [W, H]; set.flip = to ? 1 : -1; set.time = clock;
      Object.keys(q.u).forEach(function (n) {
        var u = q.u[n], v = set[n];
        if (u[1] === gl.SAMPLER_2D) { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, v.t); gl.uniform1i(u[0], unit++); }
        else if (u[1] === gl.FLOAT_VEC2) gl.uniform2fv(u[0], v); else gl.uniform1f(u[0], v);
      });
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    var swap = function (a) { var x = T[a]; T[a] = T[a + "2"]; T[a + "2"] = x; };
    /* the print: the page's own words, drawn at the exact place the browser set them */
    var letters = function () {
      var c = document.createElement("canvas"); c.width = canvas.width; c.height = canvas.height;
      var g = c.getContext("2d"), o = sheet.getBoundingClientRect(); g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height); g.scale(c.width / W, c.height / H); g.fillStyle = "#fff"; g.textBaseline = "alphabetic";
      print.querySelectorAll(".q").forEach(function (q) {
        var w = document.createTreeWalker(q, NodeFilter.SHOW_TEXT), n, r = document.createRange();
        while ((n = w.nextNode())) {
          var s = getComputedStyle(n.parentNode), re = /[^\s-]+-?|-/g, m; g.font = s.fontWeight + " " + s.fontSize + " " + s.fontFamily;
          while ((m = re.exec(n.data))) {
            r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length); var b = r.getClientRects()[0]; if (!b) continue;
            var f = g.measureText(m[0]); g.fillText(m[0], b.left - o.left, b.top - o.top + (b.height - f.fontBoundingBoxAscent - f.fontBoundingBoxDescent) / 2 + f.fontBoundingBoxAscent);
          }
        }
      });
      print.querySelectorAll(".rule").forEach(function (q) { var b = q.getBoundingClientRect(); g.fillRect(b.left - o.left, b.top - o.top, b.width, b.height); });
      return c;
    };
    this.size = function (cap) {
      Object.keys(T).forEach(function (k) { gl.deleteTexture(T[k].t); if (T[k].b) gl.deleteFramebuffer(T[k].b); }); T = {};
      dpr = Math.min(window.devicePixelRatio || 1, 2, cap || 2); canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      var a = [Math.round(W / 4), Math.round(H / 4)], b = [Math.round(W / 2), Math.round(H / 2)], F = gl.RGBA16F, R = gl.RGBA, HF = gl.HALF_FLOAT;
      ["vel", "vel2", "prs", "prs2", "dv"].forEach(function (k) { T[k] = tex(a[0], a[1], F, R, HF); }); T.map = tex(b[0], b[1], F, R, HF); T.map2 = tex(b[0], b[1], F, R, HF);
      T.pap = tex(Math.round(W * Math.min(dpr, 1.5)), Math.round(H * Math.min(dpr, 1.5)), gl.RGBA8, R, gl.UNSIGNED_BYTE);
      var x = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, x); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, gl.RED, gl.UNSIGNED_BYTE, letters()); gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      T.txt = { t: x }; pass("paper", T.pap, {}); pass("map", T.map, { fresh: 1, bar: y, dt: 0, vel: T.vel, map: T.map2, pap: T.pap }); return ok;
    };
    this.dpr = function () { return dpr; };
    this.step = function (dt) {
      var px = [1 / T.vel.w, 1 / T.vel.h]; clock += dt;
      pass("vel", T.vel2, { vel: T.vel, map: T.map, txt: T.txt, pap: T.pap, bar: y, dt: dt, dpr: dpr }); swap("vel");
      pass("div", T.dv, { vel: T.vel, px: px });
      for (var i = 0; i < 12; i++) { pass("pres", T.prs2, { prs: T.prs, dv: T.dv, px: px }); swap("prs"); }
      pass("grad", T.vel2, { prs: T.prs, vel: T.vel, px: px }); swap("vel");
      pass("map", T.map2, { vel: T.vel, map: T.map, pap: T.pap, bar: y, dt: dt, fresh: 0 }); swap("map");
    };
    this.draw = function () { pass("show", null, { map: T.map, txt: T.txt, pap: T.pap, bar: y, light: light, dpr: dpr }); };
    canvas.addEventListener("webglcontextlost", function (e) { e.preventDefault(); ink = null; exam.classList.remove("inked"); exam.classList.add("cut"); place(y); });
    this.ok = function () { return ok; };
    return self;
  }

  /* ---------- the bar ---------- */
  function measure() {
    var o = sheet.getBoundingClientRect(); W = o.width; H = o.height;
    ends = rows.map(function (r) { var b = r.getBoundingClientRect(); return b.bottom - o.top + 2; });
  }
  function place(v) {
    y = Math.max(0, Math.min(H, v)); bar.style.transform = "translateY(" + y.toFixed(2) + "px)";
    if (!ink) print.style.setProperty("--y", y.toFixed(1) + "px");
    var n = 0; while (n < 13 && ends[n] <= y) n++;
    if (n !== shown) {
      shown = n; rows.forEach(function (r, i) { r.classList.toggle("hit", i < n || (calm && !touched)); });
      grip.setAttribute("aria-valuenow", n); grip.setAttribute("aria-valuetext", n + " of 13 questions checked, 0 found in the real exam");
    }
    exam.classList.toggle("told", n === 13 || (calm && !touched));
  }
  var touched = false, raf = 0, last = 0, rest = 0, slow = 0, frames = 0;
  function label() { play.textContent = auto ? "Pause" : (y >= H - 1 || !played ? "Scan again" : "Continue"); }
  function wake() { rest = 0; if (!raf && visible()) { last = 0; raf = requestAnimationFrame(tick); } }
  function visible() { return seen && !document.hidden; }
  function tick(t) {
    raf = 0; if (!visible()) return;
    var dt = last ? Math.min(.05, (t - last) / 1000) : 1 / 60; last = t;
    if (auto) { place(y + H / 8.2 * dt); if (y >= H) { auto = false; label(); } }
    else if (goal !== null) { var d = goal - y; place(Math.abs(d) < .4 ? goal : y + d * (1 - Math.exp(-dt * 9))); if (y === goal) goal = null; }
    var on = auto || goal !== null || held; light += ((on ? 1 : 0) - light) * (1 - Math.exp(-dt * (on ? 7 : 2.2))); exam.classList.toggle("lit", light > .3);
    rest = on ? 0 : rest + dt;
    if (ink) {
      var n = dt > .024 ? 2 : 1; for (var i = 0; i < n; i++) ink.step(dt / n); ink.draw();
      /* keep it smooth: if this device cannot hold the frame rate, draw at a lower resolution */
      frames++; if (frames > 20 && dt > .026) slow++; if (frames > 80) { if (slow > 34 && ink.dpr() > 1) ink.size(Math.max(1, ink.dpr() - .5)); frames = slow = 0; }
    }
    if (rest < 5) raf = requestAnimationFrame(tick); else { light = 0; if (ink) ink.draw(); }
  }
  var held = false;
  function grab() { touched = true; played = true; auto = false; goal = null; label(); }
  var off = 0, y0 = 0;
  grip.addEventListener("pointerdown", function (e) { grab(); held = true; off = e.clientY - y; y0 = window.scrollY; grip.setPointerCapture(e.pointerId); place(y); wake(); });
  grip.addEventListener("pointermove", function (e) { if (held) { goal = Math.max(0, Math.min(H, e.clientY - off + window.scrollY - y0)); wake(); } });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (k) { grip.addEventListener(k, function () { held = false; label(); }); });
  grip.addEventListener("keydown", function (e) {
    var k = e.key, n = shown, stop = function (i) { return i <= 0 ? 0 : i >= 13 ? H : ends[i - 1] + 1; };
    n = k === "ArrowDown" || k === "ArrowRight" ? n + 1 : k === "ArrowUp" || k === "ArrowLeft" ? n - 1 : k === "PageDown" ? n + 4 : k === "PageUp" ? n - 4 : k === "Home" ? 0 : k === "End" ? 13 : null;
    if (n === null) return; e.preventDefault(); grab(); goal = stop(n); if (calm) { place(goal); goal = null; } label(); wake();
  });
  play.addEventListener("click", function () {
    if (auto) { auto = false; played = true; label(); wake(); return; }
    touched = true; if (y >= H - 1) place(0); goal = null; auto = true; played = true; label(); wake();
  });
  document.addEventListener("visibilitychange", wake);

  function start() {
    measure(); bar.hidden = false; exam.classList.add("cut");
    if (!calm) { try { ink = new Ink(); if (ink && (!ink.ok || !ink.size() || !ink.ok())) ink = null; } catch (e) { ink = null; } }
    if (ink) { exam.classList.remove("cut"); place(0); ink.draw(); exam.classList.add("inked"); }
    if (calm) { place((ends[6] + ends[7]) / 2 - 10); } else { place(0); ctl.hidden = false; }
    var w = W, late = 0;
    new ResizeObserver(function () { clearTimeout(late); late = setTimeout(function () { var k = y / H; measure(); if (Math.abs(W - w) < .5) return; w = W; y = k * H; if (ink) ink.size(); shown = -1; place(k * H); if (ink) { ink.draw(); } wake(); }, 120); }).observe(sheet);
    new IntersectionObserver(function (es) {
      seen = es[es.length - 1].isIntersecting; if (seen) wake();
      if (seen && !played && !calm && es[es.length - 1].intersectionRatio > .45) { played = true; setTimeout(function () { if (!touched) { auto = true; label(); wake(); } }, 1300); }
    }, { threshold: [0, .25, .46, .6] }).observe(sheet);
  }
  var fonts = document.fonts ? Promise.all([document.fonts.load("16px 'LM Roman'"), document.fonts.load("700 16px 'LM Roman'")]).then(function () { return document.fonts.ready; }) : Promise.resolve();
  Promise.race([fonts, new Promise(function (r) { setTimeout(r, 2500); })]).then(start, start);
  window.__exam = { set: function (v) { grab(); place(v * H); wake(); }, state: function () { return { y: y, H: H, ink: !!ink, dpr: ink && ink.dpr(), running: !!raf, light: light }; } };
})();
