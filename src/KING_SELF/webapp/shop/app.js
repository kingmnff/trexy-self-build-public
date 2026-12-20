/* کانتر شاپ — منطق فروشگاه (وانیلا JS، بدون وابستگی) */
(function () {
  "use strict";

  var API = "/api/shop/";
  var CART_KEY = "cf_cart_v1";
  var state = { settings: {}, categories: [], items: [], cart: [], tg: null, user: null, boot: false };
  var view = document.getElementById("view");
  var toastEl = document.getElementById("toast");
  var toastTimer = 0;

  /* ------------------------------------------------------- helpers */
  function nf(n) {
    try { return new Intl.NumberFormat("fa-IR").format(n || 0); }
    catch (e) { return String(n || 0); }
  }
  function money(n) { return nf(n) + " " + (state.settings.currency || "تومان"); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function el(html) {
    var t = document.createElement("template");
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  }
  function toast(msg, kind) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.className = "toast " + (kind || "");
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, 3200);
  }
  function post(path, body) {
    return fetch(API + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "bad_json" }; });
    }).catch(function () { return { ok: false, error: "network" }; });
  }
  function authBody(extra) {
    var body = extra || {};
    var tg = state.tg;
    if (tg && tg.initData) body.initData = tg.initData;
    if (tg && tg.initDataUnsafe && tg.initDataUnsafe.user) {
      body.unsafeUserId = tg.initDataUnsafe.user.id;
      body.unsafeUser = {
        first_name: tg.initDataUnsafe.user.first_name || "",
        username: tg.initDataUnsafe.user.username || ""
      };
    }
    return body;
  }
  function errorText(code) {
    return ({
      auth: "برای ثبت سفارش باید از داخل ربات تلگرام وارد شوی.",
      item_not_found: "این محصول دیگر موجود نیست.",
      tier_not_found: "این بسته دیگر موجود نیست.",
      combination: "برای این تعداد ترکیب قیمتی پیدا نشد. تعداد را تغییر بده.",
      stock: "موجودی کافی نیست.",
      min_order: "مبلغ سفارش از حداقل مجاز کمتر است.",
      network: "ارتباط با سرور برقرار نشد. دوباره تلاش کن.",
      bad_json: "پاسخ سرور خوانده نشد."
    })[code] || "خطایی رخ داد. دوباره تلاش کن.";
  }

  /* ------------------------------------------------------- cart */
  function loadCart() {
    try {
      var raw = localStorage.getItem(CART_KEY);
      state.cart = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(state.cart)) state.cart = [];
    } catch (e) { state.cart = []; }
  }
  function saveCart() {
    try { localStorage.setItem(CART_KEY, JSON.stringify(state.cart)); } catch (e) {}
    paintCartCount();
  }
  function cartTotal() {
    return state.cart.reduce(function (s, l) { return s + (l.unit_price || 0) * (l.qty || 1); }, 0);
  }
  function cartCount() {
    return state.cart.reduce(function (s, l) { return s + (l.qty || 1); }, 0);
  }
  function paintCartCount() {
    var b = document.getElementById("cartCount");
    if (!b) return;
    var n = cartCount();
    b.textContent = nf(n);
    b.hidden = n === 0;
  }
  function addToCart(line) {
    var key = line.item_id + ":" + (line.tier_id || 0) + ":" + (line.amount || 0);
    var found = state.cart.filter(function (l) {
      return (l.item_id + ":" + (l.tier_id || 0) + ":" + (l.amount || 0)) === key;
    })[0];
    if (found) found.qty = Math.min(99, (found.qty || 1) + (line.qty || 1));
    else state.cart.push(line);
    saveCart();
  }

  /* ------------------------------------------------------- icons */
  var ICONS = {
    coin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="8.5"/><path d="M9.5 9.5h3.2a2.1 2.1 0 0 1 0 4.2H9.5m0 0h3.6a2.1 2.1 0 0 1 0 4.2H9.5M12 7v1.6m0 9.6V20"/></svg>',
    skin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M21 4.5c-6.5.5-11.5 3.5-13.5 7L4 15l2 1 .8 2.2L9 20l2.4-4C14 13 16.5 9.5 21 4.5z"/><path d="M14.5 9.5 19 14"/></svg>',
    pass: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18"/><path d="M7.5 14.5h3"/></svg>',
    box: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7.8 12 3.5l8.5 4.3v8.4L12 20.5 3.5 16.2z"/><path d="M3.5 7.8 12 12l8.5-4.2M12 12v8.5"/></svg>'
  };
  function icon(name) { return ICONS[name] || ICONS.box; }

  /* ------------------------------------------------------- chrome */
  function paintChrome() {
    var s = state.settings;
    document.getElementById("brandTitle").textContent = s.shop_title || "کانتر شاپ";
    document.getElementById("brandTag").textContent = s.shop_tagline || "کوین · اسکین · پاس";
    document.title = (s.shop_title || "کانتر شاپ") + " — فروشگاه";

    var nav = document.getElementById("nav");
    nav.innerHTML = "";
    nav.appendChild(chip("/shop/", "خانه"));
    state.categories.forEach(function (c) {
      nav.appendChild(chip("/shop/c/" + c.slug, c.title));
    });
    nav.appendChild(chip("/shop/orders", "سفارش‌ها"));

    var ann = document.getElementById("announce");
    if (s.announce) { ann.textContent = s.announce; ann.hidden = false; }

    var chipEl = document.getElementById("userChip");
    if (state.user) {
      chipEl.hidden = false;
      chipEl.innerHTML = (state.user.photo_url ? '<img src="' + esc(state.user.photo_url) + '" alt="">' : "") +
        "<span>" + esc(state.user.first_name || state.user.username || "کاربر") + "</span>";
    } else {
      chipEl.hidden = true;
    }

    var foot = document.getElementById("foot");
    foot.innerHTML =
      "<span>" + esc(s.shop_title || "کانتر شاپ") + " — پشتیبانی و تحویل در تلگرام</span>" +
      "<span><a href='/shop/rules' data-link>قوانین</a> · <a href='/shop/track' data-link>پیگیری سفارش</a></span>";

    paintNav();
  }

  function chip(href, text) {
    var a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    a.setAttribute("data-link", "");
    if (location.pathname === href) a.className = "on";
    return a;
  }

  function paintNav() {
    var links = document.querySelectorAll(".nav a");
    for (var i = 0; i < links.length; i++) {
      if (links[i].getAttribute("href") === location.pathname) links[i].className = "on";
    }
  }

  /* ------------------------------------------------------- views */
  function heroHTML() {
    var s = state.settings;
    var cheapest = null;
    state.items.forEach(function (it) {
      if (it.tiers && it.tiers.length) {
        var p = Math.min.apply(null, it.tiers.map(function (t) { return t.price; }));
        if (p && (cheapest === null || p < cheapest)) cheapest = p;
      } else if (it.price && (cheapest === null || it.price < cheapest)) {
        cheapest = it.price;
      }
    });
    return '' +
      '<section class="hero">' +
        '<div>' +
          (s.hero_badge ? '<span class="hero-badge">' + esc(s.hero_badge) + '</span>' : '') +
          '<h1>کوین، اسکین و پاس — <em>تحویل آنی</em></h1>' +
          '<p>' + esc(s.delivery_note || "با آیدی بازی سفارش بده؛ بعد از تأیید پرداخت، سفارش خودکار تحویل داده می‌شود.") + '</p>' +
          '<div class="hero-cta">' +
            '<a class="btn btn-primary" href="/shop/c/' + esc((state.categories[0] || {}).slug || "coins") + '" data-link>شروع خرید</a>' +
            '<a class="btn" href="/shop/track" data-link>پیگیری سفارش</a>' +
          '</div>' +
          '<div class="hero-stats">' +
            '<div><b>' + nf(state.items.length) + '</b><span>محصول فعال</span></div>' +
            '<div><b>' + nf(state.categories.length) + '</b><span>دسته‌بندی</span></div>' +
            (cheapest ? '<div><b>' + nf(cheapest) + '</b><span>شروع قیمت (تومان)</span></div>' : '') +
          '</div>' +
        '</div>' +
        '<div class="hero-art">' +
          '<div class="coin3d">' +
            '<div class="face">' + icon("coin") + '<span class="coin-ring"></span><span class="coin-glare"></span></div>' +
            '<div class="face back">' + ICONS.skin + '<span class="coin-ring"></span></div>' +
          '</div>' +
          '<div class="coin-shadow"></div>' +
          '<i class="spark"></i><i class="spark"></i><i class="spark"></i><i class="spark"></i>' +
        '</div>' +
      '</section>';
  }

  function catsHTML() {
    if (!state.categories.length) return "";
    var out = '<div class="sec-head"><h2>دسته‌بندی‌ها</h2></div><div class="cats">';
    state.categories.forEach(function (c) {
      var n = state.items.filter(function (i) { return i.category_id === c.id; }).length;
      out += '<a class="cat" href="/shop/c/' + esc(c.slug) + '" data-link>' +
        '<span class="ico">' + icon(c.icon) + '</span>' +
        '<b>' + esc(c.title) + '</b>' +
        '<span>' + esc(c.subtitle || "") + '</span>' +
        '<i>' + nf(n) + ' محصول ←</i></a>';
    });
    return out + '</div>';
  }

  function itemCard(it) {
    var min = it.price;
    if (it.tiers && it.tiers.length) {
      min = Math.min.apply(null, it.tiers.map(function (t) { return t.price; }));
    }
    var img = it.image
      ? '<img src="' + esc(it.image) + '" alt="' + esc(it.title) + '" loading="lazy">'
      : '<span class="ph">' + icon("box") + '</span>';
    return '<article class="card" data-tilt>' +
      '<a class="card-thumb" href="/shop/p/' + esc(it.slug) + '" data-link>' + img +
        (it.badge ? '<span class="badge">' + esc(it.badge) + '</span>' : "") +
      '</a>' +
      '<div class="card-body">' +
        '<b>' + esc(it.title) + '</b>' +
        '<span>' + esc(it.subtitle || it.unit) + '</span>' +
        '<div class="price-row">' +
          '<span class="price mono">' + nf(min) + '<small>تومان</small></span>' +
          (it.old_price > min ? '<span class="old mono">' + nf(it.old_price) + '</span>' : "") +
        '</div>' +
        '<button class="card-add" type="button" data-add="' + esc(it.slug) + '">' +
          (it.tiers && it.tiers.length ? "انتخاب بسته" : "افزودن به سبد") +
        '</button>' +
      '</div></article>';
  }

  function itemsHTML(list) {
    if (!list.length) return '<div class="empty"><b>هنوز محصولی نیست</b>به‌زودی اضافه می‌شود.</div>';
    return '<div class="grid">' + list.map(itemCard).join("") + '</div>';
  }

  function renderHome() {
    var featured = state.items.filter(function (i) { return i.badge; });
    if (featured.length < 3) {
      featured = state.items.slice(0, 8);
    }
    view.innerHTML = heroHTML() + '<div class="wrap">' + catsHTML() +
      '<div class="sec-head"><h2>پیشنهاد ویژه</h2><a href="/shop/c/' +
      esc((state.categories[0] || {}).slug || "coins") + '" data-link>همه</a></div>' +
      itemsHTML(featured.slice(0, 8)) + '</div>';
    bindTilt();
    bindReveal();
  }

  function renderCategory(slug) {
    var cat = state.categories.filter(function (c) { return c.slug === slug; })[0];
    var list = state.items.filter(function (i) { return cat ? i.category_id === cat.id : false; });
    if (!cat) { renderNotFound(); return; }
    view.innerHTML = '<div class="wrap">' +
      '<div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>' + esc(cat.title) + '</span></div>' +
      '<div class="sec-head"><h2>' + esc(cat.title) + '</h2><span style="font-size:12px;color:var(--muted)">' +
      nf(list.length) + ' محصول</span></div>' +
      (cat.subtitle ? '<p class="note" style="margin-top:-8px">' + esc(cat.subtitle) + '</p>' : "") +
      itemsHTML(list) + '</div>';
    bindTilt();
    bindReveal();
  }

  function renderProduct(slug) {
    var it = state.items.filter(function (i) { return i.slug === slug; })[0];
    if (!it) { renderNotFound(); return; }
    var cat = state.categories.filter(function (c) { return c.id === it.category_id; })[0];
    var tiers = it.tiers || [];
    var sel = tiers.length ? tiers[0] : null;
    var fields = it.fields || [];

    var tierHTML = tiers.length ? (
      '<div class="panel"><div style="font-size:13px;font-weight:700;margin-bottom:10px">بسته را انتخاب کن</div>' +
      '<div class="tiers" id="tiers">' +
      tiers.map(function (t, i) {
        return '<button type="button" class="tier' + (i === 0 ? " on" : "") + '" data-tier="' + t.id +
          '" data-price="' + t.price + '" data-amount="' + t.amount + '">' +
          '<b>' + esc(t.label || nf(t.amount)) + '</b>' +
          '<span class="mono">' + nf(t.price) + ' تومان</span></button>';
      }).join("") + '</div>' +
      (tiers.length > 1 ? (
        '<div style="margin-top:14px">' +
          '<div class="field" style="margin:0">' +
            '<label for="customAmt">تعداد دلخواه</label>' +
            '<input id="customAmt" type="number" inputmode="numeric" min="0" step="' +
              (tiers[0].amount || 1) + '" placeholder="مثلاً ' + nf(tiers[tiers.length - 1].amount || 0) + '">' +
            '<span class="hint">سایت خودش ارزان‌ترین ترکیب بسته‌ها را حساب می‌کند.</span>' +
          '</div>' +
          '<div class="quote-note" id="quoteBox" hidden></div>' +
        '</div>'
      ) : "") + '</div>'
    ) : "";

    var fieldsHTML = fields.length ? '<div class="panel"><div style="font-size:13px;font-weight:700;margin-bottom:10px">مشخصات تحویل</div>' +
      fields.map(function (f) {
        return '<div class="field"><label for="f_' + esc(f.key) + '">' + esc(f.label) +
          (f.required ? ' <span style="color:var(--flame)">*</span>' : "") + '</label>' +
          '<input id="f_' + esc(f.key) + '" name="' + esc(f.key) + '" type="' + (f.type === "number" ? "number" : "text") + '"' +
          ' data-field="' + esc(f.key) + '"' + (f.required ? " data-required=\"1\"" : "") + '>' +
          (f.hint ? '<span class="hint">' + esc(f.hint) + '</span>' : "") + '</div>';
      }).join("") + '</div>' : "";

    var img = it.image ? '<img src="' + esc(it.image) + '" alt="" style="width:100%;border-radius:var(--r);border:1px solid var(--line)">' : "";

    view.innerHTML = '<div class="wrap">' +
      '<div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span>' +
        (cat ? '<a href="/shop/c/' + esc(cat.slug) + '" data-link>' + esc(cat.title) + '</a><span>/</span>' : "") +
        '<span>' + esc(it.title) + '</span></div>' +
      '<div class="pdp">' +
        '<div class="pdp-main">' +
          '<h1 class="pdp-title">' + esc(it.title) + '</h1>' +
          '<p class="pdp-sub">' + esc(it.subtitle || "") + '</p>' + img +
          (it.description ? '<p class="pdp-desc">' + esc(it.description) + '</p>' : "") +
          tierHTML + fieldsHTML +
        '</div>' +
        '<aside class="pdp-buy">' +
          '<div class="panel">' +
            '<div class="total-row" style="margin-bottom:12px"><span>تعداد</span></div>' +
            '<div class="qty" style="margin-bottom:14px">' +
              '<button type="button" id="qMinus">−</button>' +
              '<input id="qty" type="number" value="1" min="1" max="99" inputmode="numeric">' +
              '<button type="button" id="qPlus">+</button>' +
            '</div>' +
            '<div class="total-row"><span>جمع</span><b id="lineTotal" class="mono">' + nf(sel ? sel.price : it.price) + ' <small>تومان</small></b></div>' +
            '<button class="btn btn-primary" id="addBtn" type="button" style="width:100%;margin-top:14px">افزودن به سبد خرید</button>' +
            '<div class="quote-note" style="margin-top:12px">' +
              (it.delivery === "auto" ? "تحویل خودکار پس از تأیید پرداخت." : "تحویل با هماهنگی پشتیبانی در تلگرام.") +
            '</div>' +
          '</div>' +
        '</aside>' +
      '</div></div>';

    var qtyInput = document.getElementById("qty");
    var totalEl = document.getElementById("lineTotal");
    var chosen = { tier: sel, amount: 0, price: sel ? sel.price : it.price, quote: null };

    function paintTotal() {
      var q = Math.max(1, Math.min(99, parseInt(qtyInput.value || "1", 10) || 1));
      totalEl.innerHTML = nf((chosen.price || 0) * q) + ' <small>تومان</small>';
      if (!reduceMotion()) {
        totalEl.classList.remove("bump");
        void totalEl.offsetWidth;
        totalEl.classList.add("bump");
      }
    }

    if (tiers.length) {
      document.getElementById("tiers").addEventListener("click", function (e) {
        var btn = e.target.closest("[data-tier]");
        if (!btn) return;
        var all = this.querySelectorAll(".tier");
        for (var i = 0; i < all.length; i++) all[i].classList.remove("on");
        btn.classList.add("on");
        if (!reduceMotion()) {
          btn.classList.remove("pop");
          void btn.offsetWidth;
          btn.classList.add("pop");
        }
        chosen.tier = { id: +btn.getAttribute("data-tier"), price: +btn.getAttribute("data-price"), amount: +btn.getAttribute("data-amount") };
        chosen.amount = 0;
        chosen.price = chosen.tier.price;
        var custom = document.getElementById("customAmt");
        if (custom) custom.value = "";
        var qb = document.getElementById("quoteBox");
        if (qb) qb.hidden = true;
        paintTotal();
      });
    }

    var customInput = document.getElementById("customAmt");
    if (customInput) {
      var timer = 0;
      customInput.addEventListener("input", function () {
        clearTimeout(timer);
        var raw = parseInt(customInput.value || "0", 10) || 0;
        var qb = document.getElementById("quoteBox");
        if (raw <= 0) {
          chosen.amount = 0;
          if (qb) qb.hidden = true;
          var allOff = document.querySelectorAll(".tier");
          for (var i = 0; i < allOff.length; i++) allOff[i].classList.remove("on");
          if (tiers[0]) {
            chosen.tier = tiers[0];
            chosen.price = tiers[0].price;
            var first = document.querySelector(".tier");
            if (first) first.classList.add("on");
          }
          paintTotal();
          return;
        }
        timer = setTimeout(function () {
          post("quote", { item_id: it.id, amount: raw }).then(function (res) {
            if (!res || !res.ok) {
              if (qb) { qb.hidden = false; qb.textContent = "ترکیبی برای این تعداد نیست؛ چند بستهٔ جدا سفارش بده."; }
              chosen.amount = 0;
              return;
            }
            chosen.amount = raw;
            chosen.tier = null;
            chosen.price = res.price;
            var all = document.querySelectorAll(".tier");
            for (var i = 0; i < all.length; i++) all[i].classList.remove("on");
            if (qb) {
              qb.hidden = false;
              qb.innerHTML = "ارزان‌ترین ترکیب برای " + nf(raw) + " : " + nf(res.price) + " تومان<br>" +
                (res.parts || []).map(function (p) { return nf(p.qty) + " × " + nf(p.size); }).join(" + ");
            }
            paintTotal();
          });
        }, 260);
      });
    }

    document.getElementById("qMinus").addEventListener("click", function () {
      qtyInput.value = Math.max(1, (parseInt(qtyInput.value || "1", 10) || 1) - 1); paintTotal();
    });
    document.getElementById("qPlus").addEventListener("click", function () {
      qtyInput.value = Math.min(99, (parseInt(qtyInput.value || "1", 10) || 1) + 1); paintTotal();
    });
    qtyInput.addEventListener("input", paintTotal);

    document.getElementById("addBtn").addEventListener("click", function () {
      var q = Math.max(1, Math.min(99, parseInt(qtyInput.value || "1", 10) || 1));
      var values = {};
      var missing = null;
      var inputs = view.querySelectorAll("[data-field]");
      for (var i = 0; i < inputs.length; i++) {
        var f = inputs[i];
        var val = (f.value || "").trim();
        if (f.getAttribute("data-required") && !val) missing = f.previousElementSibling ? f.previousElementSibling.textContent : "فیلد";
        values[f.getAttribute("data-field")] = val;
      }
      if (missing) { toast("مقدار «" + missing.replace("*", "").trim() + "» را وارد کن.", "bad"); return; }

      addToCart({
        item_id: it.id,
        slug: it.slug,
        title: it.title,
        tier_id: chosen.tier ? chosen.tier.id : 0,
        tier_label: chosen.tier ? (chosen.tier.label || nf(chosen.tier.amount)) : (chosen.amount ? nf(chosen.amount) : ""),
        amount: chosen.amount || (chosen.tier ? chosen.tier.amount : 0),
        qty: q,
        unit_price: chosen.price,
        fields: values
      });
      toast("به سبد اضافه شد.", "good");
      go("/shop/cart");
    });

    bindTilt();
    bindReveal();
  }

  function renderCart() {
    var tg = state.tg;
    if (!state.cart.length) {
      view.innerHTML = '<div class="wrap"><div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>سبد خرید</span></div>' +
        '<div class="empty" style="margin-top:16px"><b>سبد خرید خالی است</b>یک دسته را انتخاب کن و محصول اضافه کن.' +
        '<div style="margin-top:16px"><a class="btn btn-primary" href="/shop/" data-link>رفتن به فروشگاه</a></div></div></div>';
      return;
    }

    var fieldsNeeded = {};
    state.cart.forEach(function (l) {
      var it = state.items.filter(function (i) { return i.id === l.item_id; })[0];
      if (!it) return;
      (it.fields || []).forEach(function (f) { if (f.required) fieldsNeeded[f.key] = f.label; });
    });

    var html = '<div class="wrap"><div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>سبد خرید</span></div>' +
      '<div class="pdp"><div class="pdp-main"><div class="cart-list">';

    state.cart.forEach(function (l, idx) {
      html += '<div class="line">' +
        '<div class="l-body"><b>' + esc(l.title) + '</b><span>' +
          (l.tier_label ? esc(l.tier_label) + " · " : "") + "تعداد " + nf(l.qty) + '</span></div>' +
        '<span class="l-price mono">' + nf(l.unit_price * l.qty) + '</span>' +
        '<button class="l-del" type="button" data-del="' + idx + '" aria-label="حذف">✕</button>' +
      '</div>';
    });

    html += '</div>';

    var needed = Object.keys(fieldsNeeded);
    if (needed.length) {
      html += '<div class="panel" style="margin-top:14px"><div style="font-size:13px;font-weight:700;margin-bottom:10px">مشخصات تحویل</div>';
      needed.forEach(function (k) {
        html += '<div class="field"><label for="c_' + esc(k) + '">' + esc(fieldsNeeded[k]) + ' <span style="color:var(--flame)">*</span></label>' +
          '<input id="c_' + esc(k) + '" data-cfield="' + esc(k) + '"></div>';
      });
      html += '</div>';
    }

    html += '</div><aside class="pdp-buy"><div class="panel summary">' +
      '<div class="row"><span>جمع کالاها</span><span class="mono" id="subtotal">' + nf(cartTotal()) + '</span></div>' +
      '<div class="field" style="margin:12px 0 0"><label for="coupon">کد تخفیف</label>' +
        '<input id="coupon" placeholder="اختیاری" autocomplete="off"></div>' +
      '<div class="row" id="discRow" style="color:var(--ok)" hidden><span>تخفیف</span><span class="mono" id="discVal">0</span></div>' +
      '<div class="row total"><span>قابل پرداخت</span><b class="mono" id="grand">' + nf(cartTotal()) + ' <small>تومان</small></b></div>' +
      '<button class="btn btn-primary" id="checkout" type="button" style="margin-top:12px">' +
        (tg && (tg.initData || (tg.initDataUnsafe && tg.initDataUnsafe.user)) ? "ثبت سفارش" : "ثبت سفارش (نیاز به تلگرام)") +
      '</button>' +
      '<div class="quote-note" style="margin-top:10px">' + esc(state.settings.delivery_note || "") + '</div>' +
    '</div></aside></div></div>';

    view.innerHTML = html;

    view.querySelectorAll("[data-del]").forEach(function (b) {
      b.addEventListener("click", function () {
        state.cart.splice(+b.getAttribute("data-del"), 1);
        saveCart();
        renderCart();
      });
    });

    var couponPercent = 0;
    function paintGrand() {
      var sub = cartTotal();
      var disc = Math.floor(sub * couponPercent / 100);
      var grand = Math.max(0, sub - disc);
      document.getElementById("subtotal").textContent = nf(sub);
      document.getElementById("grand").innerHTML = nf(grand) + ' <small>تومان</small>';
      var dr = document.getElementById("discRow");
      var dv = document.getElementById("discVal");
      if (disc > 0) { dr.hidden = false; dv.textContent = "− " + nf(disc); }
      else dr.hidden = true;
    }

    var couponInput = document.getElementById("coupon");
    couponInput.addEventListener("change", function () {
      var code = (couponInput.value || "").trim().toUpperCase();
      if (!code) { couponPercent = 0; paintGrand(); return; }
      post("coupon", { code: code }).then(function (res) {
        if (res && res.ok) {
          couponPercent = res.percent || 0;
          toast("کد تخفیف اعمال شد: " + nf(couponPercent) + "٪", "good");
        } else {
          couponPercent = 0;
          toast("این کد تخفیف معتبر نیست.", "bad");
        }
        paintGrand();
      });
    });

    document.getElementById("checkout").addEventListener("click", function () {
      var btn = this;
      var fields = {};
      view.querySelectorAll("[data-cfield]").forEach(function (inp) {
        fields[inp.getAttribute("data-cfield")] = (inp.value || "").trim();
      });
      state.cart.forEach(function (l) {
        if (l.fields) Object.keys(l.fields).forEach(function (k) {
          if (l.fields[k]) fields[k] = l.fields[k];
        });
      });
      var missing = needed.filter(function (k) { return !fields[k]; });
      if (missing.length) { toast("مشخصات تحویل را کامل کن.", "bad"); return; }

      var items = state.cart.map(function (l) {
        var payload = { item_id: l.item_id, qty: l.qty };
        if (l.tier_id) payload.tier_id = l.tier_id;
        if (l.amount) payload.amount = l.amount;
        return payload;
      });

      btn.setAttribute("disabled", "1");
      btn.textContent = "در حال ثبت…";
      post("order", authBody({
        items: items,
        fields: fields,
        game_id: fields.game_id || "",
        coupon: (couponInput.value || "").trim()
      })).then(function (res) {
        btn.removeAttribute("disabled");
        btn.textContent = "ثبت سفارش";
        if (!res || !res.ok) {
          toast(errorText(res && res.error), "bad");
          return;
        }
        state.cart = [];
        saveCart();
        showOrderDone(res.code, res.total);
      });
    });
  }

  function showOrderDone(code, total) {
    var sheet = document.getElementById("sheet");
    var card = document.getElementById("sheetCard");
    var support = (state.settings.support_username || "").replace(/^@/, "");
    card.innerHTML =
      '<div style="font-size:38px">✓</div>' +
      '<h3>سفارش ثبت شد</h3>' +
      '<p>کد سفارش را نگه دار. پرداخت و تحویل در تلگرام هماهنگ می‌شود.</p>' +
      '<div class="sheet-code">' + esc(code) + '</div>' +
      '<div class="row" style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:16px">' +
        '<span style="color:var(--muted)">مبلغ</span><b>' + money(total) + '</b></div>' +
      '<div style="display:flex;gap:8px;flex-direction:column">' +
        '<a class="btn btn-primary" href="/shop/orders" data-link>سفارش‌های من</a>' +
        (support ? '<a class="btn" target="_blank" rel="noopener" href="https://t.me/' + esc(support) + '">پشتیبانی در تلگرام</a>' : "") +
        '<button class="btn btn-ghost" type="button" id="closeSheet">بستن</button>' +
      '</div>';
    sheet.hidden = false;
    document.getElementById("closeSheet").addEventListener("click", function () { sheet.hidden = true; });
    sheet.addEventListener("click", function (e) { if (e.target === sheet) sheet.hidden = true; });
  }

  function renderOrders() {
    var ready = state.tg && (state.tg.initData || (state.tg.initDataUnsafe && state.tg.initDataUnsafe.user));
    view.innerHTML = '<div class="wrap"><div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>سفارش‌های من</span></div>' +
      '<div class="sec-head"><h2>سفارش‌های من</h2></div>' +
      '<div id="ordersBox"><div class="skeleton" style="height:120px"></div></div></div>';
    if (!ready) {
      document.getElementById("ordersBox").innerHTML =
        '<div class="empty"><b>برای دیدن سفارش‌ها از داخل ربات تلگرام باز کن</b>' +
        'شناسایی کاربر با تلگرام انجام می‌شود.<div style="margin-top:16px">' +
        '<a class="btn" href="/shop/track" data-link>پیگیری با کد سفارش</a></div></div>';
      return;
    }
    post("orders", authBody({})).then(function (res) {
      var box = document.getElementById("ordersBox");
      if (!res || !res.ok) {
        box.innerHTML = '<div class="empty"><b>سفارشی پیدا نشد</b>' + esc(errorText(res && res.error)) + '</div>';
        return;
      }
      if (!res.orders.length) {
        box.innerHTML = '<div class="empty"><b>هنوز سفارشی نداری</b>' +
          '<a class="btn btn-primary" style="margin-top:14px" href="/shop/" data-link>شروع خرید</a></div>';
        return;
      }
      box.innerHTML = res.orders.map(orderHTML).join("");
    });
  }

  function statusText(s) {
    return ({ pending: "در انتظار پرداخت", confirmed: "پرداخت شده", delivered: "تحویل شد", canceled: "لغو شد" })[s] || s;
  }

  function orderHTML(o) {
    var lines = (o.items || []).map(function (l) {
      return '<li><span>' + esc(l.title) + (l.tier_label ? " · " + esc(l.tier_label) : "") + " ×" + nf(l.qty) +
        '</span><span class="mono">' + nf(l.total) + '</span></li>';
    }).join("");
    return '<div class="order">' +
      '<div class="order-top"><b>' + esc(o.code) + '</b>' +
        '<span class="pill ' + esc(o.status) + '">' + statusText(o.status) + '</span></div>' +
      '<ul class="order-items">' + lines + '</ul>' +
      '<div class="order-top" style="margin-top:10px;font-size:12px;color:var(--muted)">' +
        '<span>' + esc((o.created_at || "").replace("T", " ")) + '</span>' +
        '<b style="color:#ffd9bd">' + nf(o.total) + ' تومان</b></div>' +
    '</div>';
  }

  function renderTrack(code) {
    view.innerHTML = '<div class="wrap" style="max-width:620px">' +
      '<div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>پیگیری سفارش</span></div>' +
      '<div class="sec-head"><h2>پیگیری سفارش</h2></div>' +
      '<div class="panel"><div class="field"><label for="code">کد سفارش</label>' +
        '<input id="code" placeholder="CF-XXXXXX" value="' + esc(code || "") + '" autocapitalize="characters"></div>' +
        '<button class="btn btn-primary" id="trackBtn" type="button" style="width:100%">بررسی</button></div>' +
      '<div id="trackBox" style="margin-top:14px"></div></div>';
    var input = document.getElementById("code");
    document.getElementById("trackBtn").addEventListener("click", function () {
      var c = (input.value || "").trim().toUpperCase();
      if (!c) { toast("کد سفارش را وارد کن.", "bad"); return; }
      post("track", { code: c }).then(function (res) {
        var box = document.getElementById("trackBox");
        if (!res || !res.ok) { box.innerHTML = '<div class="empty"><b>سفارشی با این کد نیست</b></div>'; return; }
        box.innerHTML = orderHTML(res.order);
      });
    });
    if (code) document.getElementById("trackBtn").click();
  }

  function renderRules() {
    view.innerHTML = '<div class="wrap" style="max-width:720px">' +
      '<div class="crumb"><a href="/shop/" data-link>خانه</a><span>/</span><span>قوانین</span></div>' +
      '<div class="sec-head"><h2>قوانین و شرایط</h2></div>' +
      '<div class="panel note">' + esc(state.settings.rules_text || "") + '</div></div>';
  }

  function renderNotFound() {
    view.innerHTML = '<div class="wrap"><div class="empty" style="margin-top:30px"><b>صفحه پیدا نشد</b>' +
      '<a class="btn btn-primary" style="margin-top:14px" href="/shop/" data-link>بازگشت به فروشگاه</a></div></div>';
  }

  /* ------------------------------------------------------- 3D tilt */
  function bindTilt() {
    if (window.matchMedia && window.matchMedia("(hover: none)").matches) return;
    var cards = view.querySelectorAll("[data-tilt]");
    for (var i = 0; i < cards.length; i++) {
      (function (c) {
        c.addEventListener("pointermove", function (e) {
          var r = c.getBoundingClientRect();
          var dx = (e.clientX - r.left) / r.width - 0.5;
          var dy = (e.clientY - r.top) / r.height - 0.5;
          c.style.transform = "perspective(700px) rotateY(" + (dx * 7).toFixed(2) +
            "deg) rotateX(" + (-dy * 7).toFixed(2) + "deg) translateY(-4px)";
        });
        c.addEventListener("pointerleave", function () { c.style.transform = ""; });
      })(cards[i]);
    }
  }

  /* ------------------------------------------------------- motion */
  function reduceMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // ظهور کششی هنگام اسکرول با تأخیر پله‌ای
  var revealObs = null;
  function bindReveal() {
    if (reduceMotion()) return;
    var targets = view.querySelectorAll(".card, .cat, .panel, .sec-head, .hero-stats, .empty, .order");
    if (!targets.length) return;

    if (!("IntersectionObserver" in window)) {
      for (var i = 0; i < targets.length; i++) targets[i].classList.add("reveal", "in");
      return;
    }
    if (!revealObs) {
      revealObs = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          if (!en.isIntersecting) return;
          en.target.classList.add("in");
          revealObs.unobserve(en.target);
        });
      }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    }
    for (var j = 0; j < targets.length; j++) {
      var el = targets[j];
      if (el.classList.contains("reveal")) continue;
      el.classList.add("reveal");
      el.style.setProperty("--d", Math.min(j * 45, 360) + "ms");
      revealObs.observe(el);
    }
  }

  // نوار پیشرفت اسکرول
  function bindTopline() {
    if (document.querySelector(".topline")) return;
    var bar = document.createElement("div");
    bar.className = "topline";
    document.body.appendChild(bar);
    var raf = 0;
    function paint() {
      raf = 0;
      var h = document.documentElement.scrollHeight - window.innerHeight;
      bar.style.width = (h > 0 ? Math.min(100, (window.scrollY / h) * 100) : 0) + "%";
    }
    window.addEventListener("scroll", function () {
      if (!raf) raf = requestAnimationFrame(paint);
    }, { passive: true });
    paint();
  }

  /* ------------------------------------------------------- router */
  function go(path) {
    if (path === location.pathname) { route(); return; }
    history.pushState({}, "", path);
    route();
  }

  function route() {
    var p = location.pathname.replace(/\/+$/, "");
    if (p.indexOf("/shop") !== 0) p = "/shop" + (p === "" ? "" : p);
    var rest = p.slice("/shop".length) || "";
    window.scrollTo(0, 0);
    if (!rest || rest === "/") renderHome();
    else if (rest.indexOf("/c/") === 0) renderCategory(decodeURIComponent(rest.slice(3)));
    else if (rest.indexOf("/p/") === 0) renderProduct(decodeURIComponent(rest.slice(3)));
    else if (rest === "/cart") renderCart();
    else if (rest === "/orders") renderOrders();
    else if (rest === "/rules") renderRules();
    else if (rest.indexOf("/track") === 0) {
      var m = rest.split("?")[0];
      renderTrack(m.length > 7 ? m.slice(7).replace("/", "") : "");
    } else renderNotFound();
    bindReveal();
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest("a[data-link]");
    if (a && a.getAttribute("href") && a.getAttribute("href").indexOf("/shop") === 0) {
      e.preventDefault();
      document.getElementById("sheet").hidden = true;
      go(a.getAttribute("href"));
      return;
    }
    var add = e.target.closest("[data-add]");
    if (add) {
      var slug = add.getAttribute("data-add");
      var it = state.items.filter(function (i) { return i.slug === slug; })[0];
      if (!it) return;
      if (it.tiers && it.tiers.length) { go("/shop/p/" + slug); return; }
      addToCart({
        item_id: it.id, slug: it.slug, title: it.title, tier_id: 0, tier_label: "",
        amount: 0, qty: 1, unit_price: it.price, fields: {}
      });
      toast("به سبد اضافه شد.", "good");
    }
  });

  window.addEventListener("popstate", route);

  document.getElementById("cartBtn").addEventListener("click", function () { go("/shop/cart"); });

  /* ------------------------------------------------------- boot */
  function boot() {
    loadCart();
    paintCartCount();
    bindTopline();
    if (window.Telegram && window.Telegram.WebApp) {
      state.tg = window.Telegram.WebApp;
      try { state.tg.ready(); state.tg.expand(); } catch (e) {}
      var u = state.tg.initDataUnsafe && state.tg.initDataUnsafe.user;
      if (u) state.user = { first_name: u.first_name, username: u.username, photo_url: u.photo_url || "" };
    }
    post("bootstrap", {}).then(function (res) {
      if (!res || !res.ok) {
        view.innerHTML = '<div class="empty" style="margin:40px auto;max-width:420px"><b>فروشگاه بالا نیامد</b>' +
          'ارتباط با سرور برقرار نشد. چند لحظه بعد صفحه را تازه کن.</div>';
        return;
      }
      state.settings = res.settings || {};
      state.categories = res.categories || [];
      state.items = res.items || [];
      state.boot = true;
      paintChrome();
      route();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
