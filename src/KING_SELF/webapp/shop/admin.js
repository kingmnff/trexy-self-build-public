/* پنل مدیریت کانتر شاپ */
(function () {
  "use strict";

  var API = "/api/admin/";
  var TKEY = "cf_admin_token";
  var state = { token: "", data: null, tab: "dash", stats: null, recent: [], tg: null };

  var main = document.getElementById("aMain");
  var toastEl = document.getElementById("toast");

  function nf(n) {
    try { return new Intl.NumberFormat("fa-IR").format(n || 0); }
    catch (e) { return String(n || 0); }
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function toast(msg, kind) {
    toastEl.textContent = msg;
    toastEl.className = "toast " + (kind || "");
    toastEl.hidden = false;
    setTimeout(function () { toastEl.hidden = true; }, 3000);
  }
  function post(path, body) {
    var payload = body || {};
    payload.token = state.token;
    return fetch(API + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (r) { return r.json().catch(function () { return { ok: false, error: "bad_json" }; }); })
      .catch(function () { return { ok: false, error: "network" }; });
  }
  function statusText(s) {
    return ({ pending: "در انتظار", confirmed: "پرداخت شده", delivered: "تحویل شد", canceled: "لغو" })[s] || s;
  }

  /* ------------------------------------------------------- login */
  function tgInit() {
    if (!window.Telegram || !window.Telegram.WebApp) return {};
    state.tg = window.Telegram.WebApp;
    var b = {};
    if (state.tg.initData) b.initData = state.tg.initData;
    var u = state.tg.initDataUnsafe && state.tg.initDataUnsafe.user;
    if (u) { b.unsafeUserId = u.id; b.unsafeUser = { first_name: u.first_name, username: u.username }; }
    return b;
  }

  function login(password) {
    var body = tgInit();
    body.password = password || "";
    fetch(API + "login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .then(function (res) {
        if (!res || !res.ok) {
          document.getElementById("loginHint").textContent =
            res && res.reason === "denied" ? "این حساب ادمین نیست و رمز هم درست نبود." :
            "ورود نشد. رمز پنل را در فایل .env تنظیم کن (SHOP_ADMIN_PASSWORD).";
          return;
        }
        state.token = res.token;
        try { localStorage.setItem(TKEY, res.token); } catch (e) {}
        showPanel();
      })
      .catch(function () {
        document.getElementById("loginHint").textContent = "ارتباط با سرور برقرار نشد.";
      });
  }

  document.getElementById("loginBtn").addEventListener("click", function () {
    login(document.getElementById("pwd").value);
  });
  document.getElementById("pwd").addEventListener("keydown", function (e) {
    if (e.key === "Enter") login(this.value);
  });

  document.getElementById("logoutBtn").addEventListener("click", function () {
    state.token = "";
    try { localStorage.removeItem(TKEY); } catch (e) {}
    location.reload();
  });

  document.getElementById("tabs").addEventListener("click", function (e) {
    var b = e.target.closest("[data-tab]");
    if (!b) return;
    state.tab = b.getAttribute("data-tab");
    var all = this.querySelectorAll("button");
    for (var i = 0; i < all.length; i++) all[i].classList.remove("on");
    b.classList.add("on");
    render();
  });

  /* ------------------------------------------------------- load */
  function showPanel() {
    document.getElementById("loginView").hidden = true;
    document.getElementById("panelView").hidden = false;
    refresh();
  }

  function refresh() {
    Promise.all([post("overview", {}), post("data", {})]).then(function (r) {
      var ov = r[0], data = r[1];
      if (!ov || !ov.ok || !data || !data.ok) {
        if (ov && ov.error === "token") {
          state.token = "";
          try { localStorage.removeItem(TKEY); } catch (e) {}
          document.getElementById("panelView").hidden = true;
          document.getElementById("loginView").hidden = false;
          return;
        }
        toast("دریافت اطلاعات نشد.", "bad");
        return;
      }
      state.stats = ov.stats;
      state.recent = ov.recent || [];
      state.data = data;
      render();
    });
  }

  /* ------------------------------------------------------- views */
  function render() {
    if (!state.data) { main.innerHTML = '<div class="a-empty">در حال بارگذاری…</div>'; return; }
    if (state.tab === "dash") return renderDash();
    if (state.tab === "items") return renderItems();
    if (state.tab === "cats") return renderCats();
    if (state.tab === "orders") return renderOrders();
    if (state.tab === "coupons") return renderCoupons();
    if (state.tab === "settings") return renderSettings();
  }

  function renderDash() {
    var s = state.stats || {};
    main.innerHTML =
      '<div class="stats">' +
        '<div class="stat"><span>در انتظار پرداخت</span><b>' + nf(s.pending) + '</b></div>' +
        '<div class="stat"><span>تحویل‌شده</span><b>' + nf(s.delivered) + '</b></div>' +
        '<div class="stat"><span>درآمد (تومان)</span><b>' + nf(s.revenue) + '</b></div>' +
        '<div class="stat"><span>همهٔ سفارش‌ها</span><b>' + nf(s.orders) + '</b></div>' +
        '<div class="stat"><span>محصولات</span><b>' + nf(s.items) + '</b></div>' +
        '<div class="stat"><span>مشتریان</span><b>' + nf(s.customers) + '</b></div>' +
      '</div>' +
      '<div class="a-sec"><div class="a-sec-head"><h2>آخرین سفارش‌ها</h2>' +
        '<button class="mini" data-tab-jump="orders" type="button">همه</button></div>' +
        ordersTable(state.recent) + '</div>';

    var jump = main.querySelector("[data-tab-jump]");
    if (jump) jump.addEventListener("click", function () { switchTab("orders"); });
    bindOrderButtons();
  }

  function switchTab(name) {
    var b = document.querySelector('[data-tab="' + name + '"]');
    if (b) b.click();
  }

  function ordersTable(orders) {
    if (!orders || !orders.length) return '<div class="a-empty">سفارشی ثبت نشده.</div>';
    var rows = orders.map(function (o) {
      return '<tr>' +
        '<td class="num">' + esc(o.code) + '</td>' +
        '<td>' + esc(o.game_id || "—") + '</td>' +
        '<td class="num">' + nf(o.total) + '</td>' +
        '<td><span class="pill ' + esc(o.status) + '">' + statusText(o.status) + '</span></td>' +
        '<td class="num">' + esc((o.created_at || "").replace("T", " ").slice(5, 16)) + '</td>' +
        '<td><div class="mini-row">' +
          (o.status === "pending" ? '<button class="mini go" data-ostatus="confirmed" data-oid="' + o.id + '" type="button">تأیید پرداخت</button>' : "") +
          (o.status !== "delivered" && o.status !== "canceled" ? '<button class="mini go" data-ostatus="delivered" data-oid="' + o.id + '" type="button">تحویل</button>' : "") +
          (o.status !== "canceled" ? '<button class="mini danger" data-ostatus="canceled" data-oid="' + o.id + '" type="button">لغو</button>' : "") +
        '</div></td></tr>';
    }).join("");
    return '<div class="a-scroll"><table class="a-table"><thead><tr>' +
      '<th>کد</th><th>آیدی بازی</th><th>مبلغ</th><th>وضعیت</th><th>تاریخ</th><th></th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  function bindOrderButtons() {
    main.querySelectorAll("[data-ostatus]").forEach(function (b) {
      b.addEventListener("click", function () {
        var id = +b.getAttribute("data-oid");
        var st = b.getAttribute("data-ostatus");
        if (st === "canceled" && !confirm("این سفارش لغو شود؟")) return;
        post("order_status", { id: id, status: st }).then(function (res) {
          if (res && res.ok) {
            toast(res.auto_delivered ? "سفارش تأیید و خودکار تحویل شد." : "وضعیت ذخیره شد.", "good");
            refresh();
          } else toast("ذخیره نشد.", "bad");
        });
      });
    });
  }

  function renderOrders() {
    var orders = state.data.orders || [];
    main.innerHTML = '<div class="a-sec"><div class="a-sec-head"><h2>سفارش‌ها</h2>' +
      '<span style="font-size:11.5px;color:var(--muted)">' + nf(orders.length) + ' مورد</span></div>' +
      ordersTable(orders) + '</div>';
    bindOrderButtons();
  }

  function renderItems() {
    var items = state.data.items || [];
    main.innerHTML = '<div class="a-sec"><div class="a-sec-head"><h2>محصولات</h2>' +
      '<button class="mini go" id="newItem" type="button">+ محصول جدید</button></div>' +
      (items.length ? '<div class="a-scroll"><table class="a-table"><thead><tr>' +
        '<th>محصول</th><th>دسته</th><th>قیمت</th><th>بسته</th><th>تحویل</th><th>وضعیت</th><th></th>' +
        '</tr></thead><tbody>' +
        items.map(function (it) {
          var cat = (state.data.categories || []).filter(function (c) { return c.id === it.category_id; })[0];
          return '<tr>' +
            '<td><b>' + esc(it.title) + '</b><br><span style="font-size:10.5px;color:var(--muted)">' + esc(it.slug) + '</span></td>' +
            '<td>' + esc(cat ? cat.title : "—") + '</td>' +
            '<td class="num">' + nf(it.price) + '</td>' +
            '<td class="num">' + nf((it.tiers || []).length) + '</td>' +
            '<td><span class="tag ' + (it.delivery === "auto" ? "auto" : "manual") + '">' +
              (it.delivery === "auto" ? "خودکار" : "دستی") + '</span></td>' +
            '<td><span class="tag ' + (it.is_active ? "on" : "off") + '">' +
              (it.is_active ? "فعال" : "خاموش") + '</span></td>' +
            '<td><div class="mini-row">' +
              '<button class="mini" data-edit-item="' + it.id + '" type="button">ویرایش</button>' +
              '<button class="mini danger" data-del-item="' + it.id + '" type="button">حذف</button>' +
            '</div></td></tr>';
        }).join("") + '</tbody></table></div>'
        : '<div class="a-empty">محصولی نیست. یکی اضافه کن.</div>') + '</div>';

    document.getElementById("newItem").addEventListener("click", function () { itemModal(null); });
    main.querySelectorAll("[data-edit-item]").forEach(function (b) {
      b.addEventListener("click", function () {
        var it = items.filter(function (x) { return x.id === +b.getAttribute("data-edit-item"); })[0];
        itemModal(it);
      });
    });
    main.querySelectorAll("[data-del-item]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (!confirm("این محصول و بسته‌هایش حذف شود؟")) return;
        post("item_delete", { id: +b.getAttribute("data-del-item") }).then(function (res) {
          if (res && res.ok) { toast("حذف شد.", "good"); refresh(); } else toast("حذف نشد.", "bad");
        });
      });
    });
  }

  function itemModal(it) {
    var cats = state.data.categories || [];
    var isNew = !it;
    it = it || { title: "", slug: "", subtitle: "", description: "", price: 0, old_price: 0, unit: "عدد", image: "", badge: "", stock: -1, delivery: "auto", is_active: true, sort: 0, fields: [], tiers: [], category_id: cats[0] ? cats[0].id : 0 };
    var sheet = document.getElementById("sheet");
    var card = document.getElementById("sheetCard");
    card.className = "sheet-card wide";
    card.innerHTML =
      '<h3 style="font-size:16px">' + (isNew ? "محصول جدید" : "ویرایش محصول") + '</h3>' +
      '<div class="a-modal-body">' +
        '<div class="field"><label>نام</label><input id="i_title" value="' + esc(it.title) + '"></div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>اسلاگ (انگلیسی)</label><input id="i_slug" value="' + esc(it.slug) + '" placeholder="ak-neon"></div>' +
          '<div class="field"><label>دسته</label><select id="i_cat">' +
            cats.map(function (c) {
              return '<option value="' + c.id + '"' + (c.id === it.category_id ? " selected" : "") + '>' + esc(c.title) + '</option>';
            }).join("") + '</select></div>' +
        '</div>' +
        '<div class="field"><label>زیرنویس</label><input id="i_sub" value="' + esc(it.subtitle) + '"></div>' +
        '<div class="field"><label>توضیح</label><textarea id="i_desc">' + esc(it.description) + '</textarea></div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>قیمت (تومان)</label><input id="i_price" type="number" value="' + (it.price || 0) + '"></div>' +
          '<div class="field"><label>قیمت قبل از تخفیف</label><input id="i_old" type="number" value="' + (it.old_price || 0) + '"></div>' +
        '</div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>واحد</label><input id="i_unit" value="' + esc(it.unit) + '"></div>' +
          '<div class="field"><label>برچسب</label><input id="i_badge" value="' + esc(it.badge) + '" placeholder="پرفروش"></div>' +
        '</div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>موجودی (-۱ = نامحدود)</label><input id="i_stock" type="number" value="' + (it.stock == null ? -1 : it.stock) + '"></div>' +
          '<div class="field"><label>نوع تحویل</label><select id="i_delivery">' +
            '<option value="auto"' + (it.delivery === "auto" ? " selected" : "") + '>خودکار</option>' +
            '<option value="manual"' + (it.delivery === "manual" ? " selected" : "") + '>دستی</option>' +
          '</select></div>' +
        '</div>' +
        '<div class="field"><label>آدرس تصویر (اختیاری)</label><input id="i_img" value="' + esc(it.image) + '" placeholder="https://…"></div>' +
        '<label class="check"><input type="checkbox" id="i_active"' + (it.is_active ? " checked" : "") + '> فعال باشد</label>' +
        '<div style="border-top:1px solid var(--line);padding-top:12px">' +
          '<div style="font-size:12.5px;font-weight:700;margin-bottom:8px">بسته‌ها و قیمت‌ها</div>' +
          '<div id="tierList"></div>' +
          '<button class="mini" id="tierAdd" type="button" style="margin-top:6px">+ بسته</button>' +
        '</div>' +
        '<div style="border-top:1px solid var(--line);padding-top:12px">' +
          '<div style="font-size:12.5px;font-weight:700;margin-bottom:8px">فیلدهای فرم سفارش</div>' +
          '<div id="fieldList"></div>' +
          '<button class="mini" id="fieldAdd" type="button" style="margin-top:6px">+ فیلد</button>' +
        '</div>' +
      '</div>' +
      '<div class="a-modal-foot">' +
        '<button class="btn" id="cancelModal" type="button">انصراف</button>' +
        '<button class="btn btn-primary" id="saveItem" type="button">ذخیره</button>' +
      '</div>';

    var tiers = (it.tiers || []).map(function (t) {
      return { label: t.label, amount: t.amount, price: t.price, is_active: 1 };
    });
    var fields = (it.fields || []).map(function (f) {
      return { key: f.key, label: f.label, required: !!f.required, hint: f.hint || "" };
    });

    function paintTiers() {
      var box = document.getElementById("tierList");
      box.innerHTML = tiers.map(function (t, i) {
        return '<div class="tier-edit">' +
          '<input data-tl="' + i + '" placeholder="عنوان" value="' + esc(t.label) + '">' +
          '<input data-ta="' + i + '" type="number" placeholder="تعداد" value="' + (t.amount || 0) + '">' +
          '<input data-tp="' + i + '" type="number" placeholder="قیمت" value="' + (t.price || 0) + '">' +
          '<button class="x" data-td="' + i + '" type="button">✕</button></div>';
      }).join("") || '<div style="font-size:11.5px;color:var(--muted);margin-bottom:6px">بدون بسته — قیمت پایه استفاده می‌شود.</div>';
      box.querySelectorAll("[data-tl]").forEach(function (inp) {
        inp.addEventListener("input", function () { tiers[+inp.getAttribute("data-tl")].label = inp.value; });
      });
      box.querySelectorAll("[data-ta]").forEach(function (inp) {
        inp.addEventListener("input", function () { tiers[+inp.getAttribute("data-ta")].amount = +inp.value || 0; });
      });
      box.querySelectorAll("[data-tp]").forEach(function (inp) {
        inp.addEventListener("input", function () { tiers[+inp.getAttribute("data-tp")].price = +inp.value || 0; });
      });
      box.querySelectorAll("[data-td]").forEach(function (b) {
        b.addEventListener("click", function () { tiers.splice(+b.getAttribute("data-td"), 1); paintTiers(); });
      });
    }

    function paintFields() {
      var box = document.getElementById("fieldList");
      box.innerHTML = fields.map(function (f, i) {
        return '<div class="tier-edit" style="grid-template-columns:1fr 1fr 60px 34px">' +
          '<input data-fk="' + i + '" placeholder="کلید (game_id)" value="' + esc(f.key) + '">' +
          '<input data-fl="' + i + '" placeholder="برچسب" value="' + esc(f.label) + '">' +
          '<label class="check" style="justify-content:center"><input type="checkbox" data-fr="' + i + '"' + (f.required ? " checked" : "") + '>لازم</label>' +
          '<button class="x" data-fd="' + i + '" type="button">✕</button></div>';
      }).join("") || '<div style="font-size:11.5px;color:var(--muted);margin-bottom:6px">بدون فیلد اضافه.</div>';
      box.querySelectorAll("[data-fk]").forEach(function (inp) {
        inp.addEventListener("input", function () { fields[+inp.getAttribute("data-fk")].key = inp.value; });
      });
      box.querySelectorAll("[data-fl]").forEach(function (inp) {
        inp.addEventListener("input", function () { fields[+inp.getAttribute("data-fl")].label = inp.value; });
      });
      box.querySelectorAll("[data-fr]").forEach(function (inp) {
        inp.addEventListener("change", function () { fields[+inp.getAttribute("data-fr")].required = inp.checked; });
      });
      box.querySelectorAll("[data-fd]").forEach(function (b) {
        b.addEventListener("click", function () { fields.splice(+b.getAttribute("data-fd"), 1); paintFields(); });
      });
    }

    paintTiers();
    paintFields();

    document.getElementById("tierAdd").addEventListener("click", function () {
      tiers.push({ id: 0, label: "", amount: 0, price: 0 });
      paintTiers();
    });
    document.getElementById("fieldAdd").addEventListener("click", function () {
      fields.push({ key: "game_id", label: "آیدی بازی", required: true, hint: "" });
      paintFields();
    });
    document.getElementById("cancelModal").addEventListener("click", function () { sheet.hidden = true; });

    document.getElementById("saveItem").addEventListener("click", function () {
      var payload = {
        id: it.id || 0,
        title: document.getElementById("i_title").value,
        slug: document.getElementById("i_slug").value,
        category_id: +document.getElementById("i_cat").value,
        subtitle: document.getElementById("i_sub").value,
        description: document.getElementById("i_desc").value,
        price: +document.getElementById("i_price").value || 0,
        old_price: +document.getElementById("i_old").value || 0,
        unit: document.getElementById("i_unit").value,
        badge: document.getElementById("i_badge").value,
        stock: +document.getElementById("i_stock").value,
        delivery: document.getElementById("i_delivery").value,
        image: document.getElementById("i_img").value,
        is_active: document.getElementById("i_active").checked,
        sort: it.sort || 0,
        fields: fields,
        tiers: tiers
      };
      if (!payload.title.trim()) { toast("نام محصول را وارد کن.", "bad"); return; }
      post("item_save", { item: payload }).then(function (res) {
        if (!res || !res.ok) { toast("ذخیره نشد: " + (res && res.error), "bad"); return; }
        sheet.hidden = true;
        toast("ذخیره شد.", "good");
        refresh();
      });
    });

    sheet.hidden = false;
  }

  function renderCats() {
    var cats = state.data.categories || [];
    main.innerHTML = '<div class="a-sec"><div class="a-sec-head"><h2>دسته‌بندی‌ها</h2>' +
      '<button class="mini go" id="newCat" type="button">+ دستهٔ جدید</button></div>' +
      (cats.length ? '<div class="a-scroll"><table class="a-table"><thead><tr>' +
        '<th>نام</th><th>اسلاگ</th><th>آیکون</th><th>وضعیت</th><th></th></tr></thead><tbody>' +
        cats.map(function (c) {
          return '<tr><td><b>' + esc(c.title) + '</b><br><span style="font-size:10.5px;color:var(--muted)">' +
            esc(c.subtitle || "") + '</span></td><td class="num">' + esc(c.slug) + '</td>' +
            '<td>' + esc(c.icon || "box") + '</td>' +
            '<td><span class="tag ' + (c.is_active ? "on" : "off") + '">' + (c.is_active ? "فعال" : "خاموش") + '</span></td>' +
            '<td><div class="mini-row"><button class="mini" data-edit-cat="' + c.id + '" type="button">ویرایش</button>' +
            '<button class="mini danger" data-del-cat="' + c.id + '" type="button">حذف</button></div></td></tr>';
        }).join("") + '</tbody></table></div>'
        : '<div class="a-empty">دسته‌ای نیست.</div>') + '</div>';

    document.getElementById("newCat").addEventListener("click", function () { catModal(null); });
    main.querySelectorAll("[data-edit-cat]").forEach(function (b) {
      b.addEventListener("click", function () {
        catModal(cats.filter(function (c) { return c.id === +b.getAttribute("data-edit-cat"); })[0]);
      });
    });
    main.querySelectorAll("[data-del-cat]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (!confirm("دسته حذف شود؟ محصولاتش بدون دسته می‌مانند.")) return;
        post("category_delete", { id: +b.getAttribute("data-del-cat") }).then(function (res) {
          if (res && res.ok) { toast("حذف شد.", "good"); refresh(); } else toast("حذف نشد.", "bad");
        });
      });
    });
  }

  function catModal(c) {
    c = c || { title: "", slug: "", subtitle: "", icon: "box", sort: 0, is_active: true };
    var card = document.getElementById("sheetCard");
    card.className = "sheet-card wide";
    card.innerHTML =
      '<h3 style="font-size:16px">' + (c.id ? "ویرایش دسته" : "دستهٔ جدید") + '</h3>' +
      '<div class="a-modal-body">' +
        '<div class="field"><label>نام</label><input id="c_title" value="' + esc(c.title) + '"></div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>اسلاگ</label><input id="c_slug" value="' + esc(c.slug) + '" placeholder="coins"></div>' +
          '<div class="field"><label>آیکون</label><select id="c_icon">' +
            ["coin", "skin", "pass", "box"].map(function (n) {
              return '<option value="' + n + '"' + (c.icon === n ? " selected" : "") + '>' + n + '</option>';
            }).join("") + '</select></div>' +
        '</div>' +
        '<div class="field"><label>زیرنویس</label><input id="c_sub" value="' + esc(c.subtitle) + '"></div>' +
        '<label class="check"><input type="checkbox" id="c_active"' + (c.is_active ? " checked" : "") + '> فعال باشد</label>' +
      '</div>' +
      '<div class="a-modal-foot"><button class="btn" id="c_cancel" type="button">انصراف</button>' +
      '<button class="btn btn-primary" id="c_save" type="button">ذخیره</button></div>';

    document.getElementById("c_cancel").addEventListener("click", function () { document.getElementById("sheet").hidden = true; });
    document.getElementById("c_save").addEventListener("click", function () {
      post("category_save", {
        category: {
          id: c.id || 0,
          title: document.getElementById("c_title").value,
          slug: document.getElementById("c_slug").value,
          icon: document.getElementById("c_icon").value,
          subtitle: document.getElementById("c_sub").value,
          is_active: document.getElementById("c_active").checked,
          sort: c.sort || 0
        }
      }).then(function (res) {
        if (res && res.ok) {
          document.getElementById("sheet").hidden = true;
          toast("ذخیره شد.", "good");
          refresh();
        } else toast("ذخیره نشد.", "bad");
      });
    });
    document.getElementById("sheet").hidden = false;
  }

  function renderCoupons() {
    var list = state.data.coupons || [];
    main.innerHTML = '<div class="a-sec"><div class="a-sec-head"><h2>کدهای تخفیف</h2>' +
      '<button class="mini go" id="newCoupon" type="button">+ کد جدید</button></div>' +
      (list.length ? '<div class="a-scroll"><table class="a-table"><thead><tr>' +
        '<th>کد</th><th>درصد</th><th>استفاده</th><th>وضعیت</th><th></th></tr></thead><tbody>' +
        list.map(function (c) {
          return '<tr><td class="num"><b>' + esc(c.code) + '</b></td>' +
            '<td class="num">' + nf(c.percent) + '٪</td>' +
            '<td class="num">' + nf(c.used) + (c.max_uses ? " / " + nf(c.max_uses) : "") + '</td>' +
            '<td><span class="tag ' + (c.is_active ? "on" : "off") + '">' + (c.is_active ? "فعال" : "خاموش") + '</span></td>' +
            '<td><div class="mini-row"><button class="mini" data-edit-coup="' + c.id + '" type="button">ویرایش</button>' +
            '<button class="mini danger" data-del-coup="' + c.id + '" type="button">حذف</button></div></td></tr>';
        }).join("") + '</tbody></table></div>'
        : '<div class="a-empty">کدی ساخته نشده.</div>') + '</div>';

    document.getElementById("newCoupon").addEventListener("click", function () { couponModal(null); });
    main.querySelectorAll("[data-edit-coup]").forEach(function (b) {
      b.addEventListener("click", function () {
        couponModal(list.filter(function (c) { return c.id === +b.getAttribute("data-edit-coup"); })[0]);
      });
    });
    main.querySelectorAll("[data-del-coup]").forEach(function (b) {
      b.addEventListener("click", function () {
        post("coupon_delete", { id: +b.getAttribute("data-del-coup") }).then(function (res) {
          if (res && res.ok) { toast("حذف شد.", "good"); refresh(); }
        });
      });
    });
  }

  function couponModal(c) {
    c = c || { code: "", percent: 10, max_uses: 0, is_active: true, expires_at: "" };
    var card = document.getElementById("sheetCard");
    card.className = "sheet-card wide";
    card.innerHTML =
      '<h3 style="font-size:16px">' + (c.id ? "ویرایش کد" : "کد تخفیف جدید") + '</h3>' +
      '<div class="a-modal-body">' +
        '<div class="field"><label>کد</label><input id="k_code" value="' + esc(c.code) + '" placeholder="NOWRUZ20" autocapitalize="characters"></div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>درصد</label><input id="k_pct" type="number" min="0" max="90" value="' + (c.percent || 0) + '"></div>' +
          '<div class="field"><label>حداکثر استفاده (۰ = نامحدود)</label><input id="k_max" type="number" min="0" value="' + (c.max_uses || 0) + '"></div>' +
        '</div>' +
        '<label class="check"><input type="checkbox" id="k_active"' + (c.is_active ? " checked" : "") + '> فعال باشد</label>' +
      '</div>' +
      '<div class="a-modal-foot"><button class="btn" id="k_cancel" type="button">انصراف</button>' +
      '<button class="btn btn-primary" id="k_save" type="button">ذخیره</button></div>';

    document.getElementById("k_cancel").addEventListener("click", function () { document.getElementById("sheet").hidden = true; });
    document.getElementById("k_save").addEventListener("click", function () {
      post("coupon_save", {
        coupon: {
          id: c.id || 0,
          code: document.getElementById("k_code").value,
          percent: +document.getElementById("k_pct").value || 0,
          max_uses: +document.getElementById("k_max").value || 0,
          is_active: document.getElementById("k_active").checked
        }
      }).then(function (res) {
        if (res && res.ok) { document.getElementById("sheet").hidden = true; toast("ذخیره شد.", "good"); refresh(); }
        else toast("ذخیره نشد: " + (res && res.error), "bad");
      });
    });
    document.getElementById("sheet").hidden = false;
  }

  function renderSettings() {
    var s = state.data.settings || {};
    main.innerHTML = '<div class="a-sec"><div class="a-sec-head"><h2>تنظیمات فروشگاه</h2></div>' +
      '<div class="panel" style="max-width:640px">' +
        '<div class="field"><label>نام فروشگاه</label><input id="s_title" value="' + esc(s.shop_title || "") + '"></div>' +
        '<div class="field"><label>شعار کوتاه</label><input id="s_tag" value="' + esc(s.shop_tagline || "") + '"></div>' +
        '<div class="field-row2">' +
          '<div class="field"><label>برچسب بالای هیرو</label><input id="s_badge" value="' + esc(s.hero_badge || "") + '"></div>' +
          '<div class="field"><label>یوزرنیم پشتیبانی</label><input id="s_support" value="' + esc(s.support_username || "") + '" placeholder="CounterFlameSupport"></div>' +
        '</div>' +
        '<div class="field"><label>نوار اعلان (خالی = مخفی)</label><input id="s_ann" value="' + esc(s.announce || "") + '"></div>' +
        '<div class="field"><label>متن تحویل</label><input id="s_delivery" value="' + esc(s.delivery_note || "") + '"></div>' +
        '<div class="field"><label>قوانین</label><textarea id="s_rules" style="min-height:130px">' + esc(s.rules_text || "") + '</textarea></div>' +
        '<div class="field"><label>حداقل مبلغ سفارش (۰ = بدون حد)</label><input id="s_min" type="number" value="' + (s.min_order || 0) + '"></div>' +
        '<button class="btn btn-primary" id="s_save" type="button" style="width:100%">ذخیرهٔ تنظیمات</button>' +
      '</div></div>';

    document.getElementById("s_save").addEventListener("click", function () {
      post("settings_save", {
        settings: {
          shop_title: document.getElementById("s_title").value,
          shop_tagline: document.getElementById("s_tag").value,
          hero_badge: document.getElementById("s_badge").value,
          support_username: document.getElementById("s_support").value,
          announce: document.getElementById("s_ann").value,
          delivery_note: document.getElementById("s_delivery").value,
          rules_text: document.getElementById("s_rules").value,
          min_order: document.getElementById("s_min").value
        }
      }).then(function (res) {
        if (res && res.ok) { toast("ذخیره شد.", "good"); refresh(); } else toast("ذخیره نشد.", "bad");
      });
    });
  }

  /* ------------------------------------------------------- boot */
  function boot() {
    var saved = "";
    try { saved = localStorage.getItem(TKEY) || ""; } catch (e) {}
    if (window.Telegram && window.Telegram.WebApp) {
      state.tg = window.Telegram.WebApp;
      try { state.tg.ready(); state.tg.expand(); } catch (e) {}
    }
    if (saved) {
      state.token = saved;
      showPanel();
    } else {
      state.token = "";
      document.getElementById("loginView").hidden = false;
      // داخل تلگرام، اگر همین حساب ادمین باشد بدون رمز وارد می‌شود
      if (state.tg && (state.tg.initData || (state.tg.initDataUnsafe && state.tg.initDataUnsafe.user))) {
        document.getElementById("loginHint").textContent = "در حال شناسایی حساب تلگرام…";
        login("");
      }
    }
  }

  boot();
})();
