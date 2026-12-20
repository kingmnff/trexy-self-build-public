/* ابرهای متحرک — دو بعدیِ لایه‌ای با عمق واقعی (parallax)
 * بدون هیچ کتابخانه‌ای: بافت ابر یک‌بار ساخته می‌شود و در ۴ لایه با
 * سرعت، مقیاس، رنگ و شفافیت متفاوت حرکت می‌کند؛ همان چیزی که چشم
 * به‌عنوان «ابر سه‌بعدی در حال حرکت» می‌خواند. */
(function () {
  "use strict";

  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // یک «تودهٔ ابر» روی بوم جداگانه نقاشی می‌شود: چند حباب هم‌پوشان
  // که لبهٔ بالایی روشن و پایینِ آن سایه دارد.
  function puffSprite(size, tint) {
    var c = document.createElement("canvas");
    c.width = c.height = size;
    var g = c.getContext("2d");
    if (!g) return null;
    var rand = mulberry32(tint.seed);
    var puffs = 9 + Math.floor(rand() * 5);
    for (var i = 0; i < puffs; i++) {
      var a = (i / puffs) * Math.PI * 2 + rand() * 0.6;
      var rx = size * (0.16 + rand() * 0.13);
      var dist = size * (0.13 + rand() * 0.13);
      var cx = size / 2 + Math.cos(a) * dist;
      var cy = size * 0.54 + Math.sin(a) * dist * 0.55;
      var grad = g.createRadialGradient(cx, cy - rx * 0.3, rx * 0.1, cx, cy, rx);
      grad.addColorStop(0, "rgba(" + tint.core + "," + (0.5 + rand() * 0.25).toFixed(3) + ")");
      grad.addColorStop(0.55, "rgba(" + tint.mid + ",0.34)");
      grad.addColorStop(1, "rgba(" + tint.edge + ",0)");
      g.fillStyle = grad;
      g.beginPath();
      g.arc(cx, cy, rx, 0, Math.PI * 2);
      g.fill();
    }
    // سایهٔ کف ابر تا حجم پیدا کند
    var shade = g.createLinearGradient(0, size * 0.45, 0, size);
    shade.addColorStop(0, "rgba(0,0,0,0)");
    shade.addColorStop(1, "rgba(4,6,14,0.30)");
    g.globalCompositeOperation = "source-atop";
    g.fillStyle = shade;
    g.fillRect(0, 0, size, size);
    return c;
  }

  var LAYERS = [
    { count: 7, scale: 1.55, speed:  4.5, alpha: 0.34, blur: 2.4, depth: 0.16, tint: { core: "150,168,214", mid: "108,124,178", edge: "84,96,146", seed: 11 } },
    { count: 6, scale: 1.15, speed:  9.0, alpha: 0.42, blur: 1.2, depth: 0.30, tint: { core: "176,188,232", mid: "120,132,192", edge: "96,104,160", seed: 27 } },
    { count: 5, scale: 0.85, speed: 16.0, alpha: 0.50, blur: 0.4, depth: 0.52, tint: { core: "214,206,236", mid: "150,138,196", edge: "120,110,168", seed: 43 } },
    { count: 4, scale: 0.60, speed: 26.0, alpha: 0.32, blur: 0.0, depth: 0.82, tint: { core: "255,214,180", mid: "222,158,124", edge: "180,116,96",  seed: 59 } }
  ];

  function start(canvas) {
    var ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;

    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = 0, h = 0, sprites = [], clouds = [], px = 0, py = 0, tx = 0, ty = 0;
    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // یک رقمیِ تکرارشدنی برای جابه‌جایی دوبارهٔ ابرها (بدون Math.random تا ظاهر ثابت بماند)
    var reRand = mulberry32(4242);

    function resize() {
      w = canvas.clientWidth || window.innerWidth;
      h = canvas.clientHeight || window.innerHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      build();
    }

    function build() {
      sprites = LAYERS.map(function (l) { return puffSprite(320, l.tint); });
      clouds = [];
      LAYERS.forEach(function (layer, li) {
        var rand = mulberry32(97 + li * 131);
        var base = Math.max(w, h);
        for (var i = 0; i < layer.count; i++) {
          var r = base * (0.16 + rand() * 0.2) * layer.scale;
          clouds.push({
            layer: li,
            x: rand() * (w + r * 2) - r,
            y: rand() * (h * 0.92) - h * 0.08,
            r: r,
            drift: (0.55 + rand() * 0.65),
            bob: rand() * Math.PI * 2,
            bobAmp: 3 + rand() * 7
          });
        }
      });
    }

    var last = 0;
    function frame(now) {
      var dt = last ? Math.min((now - last) / 1000, 0.05) : 0.016;
      last = now;

      px += (tx - px) * 0.05;
      py += (ty - py) * 0.05;

      ctx.clearRect(0, 0, w, h);
      ctx.globalCompositeOperation = "lighter";

      for (var i = 0; i < clouds.length; i++) {
        var c = clouds[i];
        var layer = LAYERS[c.layer];
        var sprite = sprites[c.layer];
        if (!sprite) continue;

        if (!reduced) {
          c.x -= layer.speed * c.drift * dt;
          if (c.x + c.r < -40) c.x = w + c.r + reRand() * 80;
          c.bob += dt * 0.25;
        }

        var ox = -px * layer.depth * 26;
        var oy = Math.sin(c.bob) * (reduced ? 0 : c.bobAmp) - py * layer.depth * 16;

        ctx.globalAlpha = layer.alpha;
        ctx.drawImage(sprite, c.x + ox - c.r, c.y + oy - c.r * 0.62, c.r * 2, c.r * 1.24);
      }

      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
      requestAnimationFrame(frame);
    }

    function onPointer(e) {
      if (!e || e.clientX == null) return;
      tx = ((e.clientX / (w || 1)) - 0.5) * 2;
      ty = ((e.clientY / (h || 1)) - 0.5) * 2;
    }

    window.addEventListener("resize", resize, { passive: true });
    window.addEventListener("pointermove", onPointer, { passive: true });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { last = 0; }
    });

    resize();
    requestAnimationFrame(frame);
  }

  var el = document.getElementById("clouds");
  if (el) {
    if (window.innerWidth < 420) { LAYERS[0].count = 5; LAYERS[1].count = 4; }
    start(el);
  }
})();
