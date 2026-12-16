/* NetCockpit : personnalisation (style Nouveau ou Classique, effets, couleur, thème, densité, organisation, cartes affichées).
   Tout est gardé dans ce navigateur (localStorage) : rien à régler côté serveur, chaque collègue garde ses réglages.
   theme.js applique déjà ces réglages avant le premier affichage ; ce fichier les change et dessine le panneau. */
"use strict";
const Look = (() => {
  const { $, $$, esc, icon, store } = App;
  const ACCENTS = { violet: ["#8a6cff", "#6a4cf0"], blue: ["#4f8cff", "#2563eb"], teal: ["#2fbfa0", "#0f8a73"], rose: ["#e0569b", "#c2306f"], graphite: ["#9aa0b4", "#4b5064"] };
  const CARDS = ["route", "mini", "gauges", "problems", "upcoming", "busiest", "sites", "new", "web"];
  const CARD_LABEL = { route: "ov.route", mini: "ov.mini", gauges: "lk.card.gauges", problems: "ov.problemsTitle", upcoming: "up.title", busiest: "ov.busiest", sites: "lk.card.sites", new: "ov.new", web: "ov.web" };
  const DEF = { style: "new", fx: true, tvfx: true, accent: "violet", density: "comfy", org: "", logo: "", me: "", hidden: [] };
  const LOGO_MAX = 200 * 1024;

  function get() {
    const v = Object.assign({}, DEF, store.get("look", {}) || {});
    if (!ACCENTS[v.accent]) v.accent = "violet";
    if (!Array.isArray(v.hidden)) v.hidden = [];
    v.org = String(v.org || "").slice(0, 60); v.me = String(v.me || "").slice(0, 30);
    if (typeof v.logo !== "string" || !/^data:image\/(png|jpeg|gif|webp|svg\+xml);base64,/.test(v.logo)) v.logo = "";
    return v;
  }
  function set(patch) { const v = Object.assign(get(), patch); store.set("look", v); apply(); return v; }
  const hidden = (card) => get().hidden.includes(card);
  const fx = () => get().fx && !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  function themeMode() { const th = store.get("theme", "auto"); return th === "day" || th === "night" ? th : "auto"; }
  function systemTheme() { return window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "day" : "night"; }

  function apply() {
    const v = get(), r = document.documentElement;
    r.dataset.style = v.style === "classic" ? "classic" : "new";
    r.dataset.fx = v.fx ? "on" : "off";
    r.dataset.tvfx = v.tvfx ? "on" : "off";
    r.dataset.accent = v.accent;
    r.dataset.density = v.density === "compact" ? "compact" : "comfy";
    const org = $("#org");
    if (org) {
      org.classList.toggle("hidden", !v.org && !v.logo);
      org.innerHTML = (v.logo ? `<img src="${esc(v.logo)}" alt="">` : "") + (v.org ? `<b>${esc(v.org)}</b>` : "");
    }
    App.restyle();
  }

  // ------------------------------------------------------------ panneau
  const seg = (name, opts, cur) => `<div class="lk-seg" role="radiogroup">${opts.map(([val, lab]) =>
    `<button type="button" role="radio" aria-checked="${val === cur}" data-lk-${name}="${esc(val)}" class="${val === cur ? "on" : ""}">${lab}</button>`).join("")}</div>`;
  const toggle = (id, on, lab, sub) => `<div class="lk-row"><div><b>${lab}</b><div class="muted">${sub}</div></div>
    <button type="button" class="lk-switch ${on ? "on" : ""}" id="${id}" role="switch" aria-checked="${on}" aria-label="${esc(lab)}"><span></span></button></div>`;

  function panel() {
    const v = get(), th = themeMode();
    const styles = [["new", "lk.new", "lk.newSub"], ["classic", "lk.classic", "lk.classicSub"]].map(([k, a, b]) =>
      `<button type="button" class="lk-style lk-${k} ${v.style === k ? "on" : ""}" data-lk-style="${k}" aria-pressed="${v.style === k}"><span class="lk-prev"><span></span></span><b>${t(a)}</b><small>${t(b)}</small></button>`).join("");
    const swatches = Object.keys(ACCENTS).map((k) => {
      const c = ACCENTS[k][document.documentElement.dataset.theme === "day" ? 1 : 0];
      return `<button type="button" class="lk-sw ${v.accent === k ? "on" : ""}" data-lk-accent="${k}" style="--sw:${c}" aria-label="${esc(t(`lk.c.${k}`))}" aria-pressed="${v.accent === k}" title="${esc(t(`lk.c.${k}`))}"></button>`;
    }).join("");
    const light = App.state.features && App.state.features.light;      // sans agents ni contrôles web, ces deux cartes n'existent pas
    const cards = CARDS.filter((k) => !light || !["busiest", "web"].includes(k)).map((k) => `<label class="lk-card"><input type="checkbox" data-card="${k}" ${v.hidden.includes(k) ? "" : "checked"}><span>${esc(t(CARD_LABEL[k]))}</span></label>`).join("");
    return `<h2>${t("lk.title")}</h2><p class="muted" style="margin:0 0 18px">${t("lk.sub")}</p>
      <div class="lk-sec"><h3>${t("lk.style")}</h3><div class="lk-styles">${styles}</div></div>
      <div class="lk-sec lk-box">${toggle("lk-fx", v.fx, t("lk.fx"), t("lk.fxSub"))}${toggle("lk-tvfx", v.tvfx, t("lk.tvfx"), t("lk.tvfxSub"))}</div>
      <div class="lk-sec lk-two">
        <div><h3>${t("lk.accent")}</h3><div class="lk-sws">${swatches}</div></div>
        <div><h3>${t("lk.theme")}</h3>${seg("theme", [["night", t("lk.th.night")], ["day", t("lk.th.day")], ["auto", t("lk.th.auto")]], th)}
          <h3 style="margin-top:14px">${t("lk.density")}</h3>${seg("density", [["comfy", t("lk.d.comfy")], ["compact", t("lk.d.compact")]], v.density)}
          <h3 style="margin-top:14px">${t("lk.lang")}</h3>${seg("lang", [["fr", "Français"], ["en", "English"]], I18n.lang)}</div>
      </div>
      <div class="lk-sec"><h3>${t("lk.org")}</h3><div class="lk-org">
        <div class="lk-logo">${v.logo ? `<img src="${esc(v.logo)}" alt="">` : `<span class="muted">${t("lk.orgLogo")}</span>`}</div>
        <div class="lk-org-f">
          <label><span class="muted">${t("lk.orgName")}</span><input id="lk-org" maxlength="60" value="${esc(v.org)}" autocomplete="organization"></label>
          <div class="lk-org-b"><label class="lk-file"><input id="lk-logo" type="file" accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml"><span>${t("lk.logoPick")}</span></label>
          ${v.logo ? `<button type="button" class="sm" id="lk-logo-x">${t("lk.logoDrop")}</button>` : ""}<span class="muted" id="lk-logo-msg"></span></div>
        </div></div></div>
      <div class="lk-sec"><h3>${t("lk.me")}</h3><input id="lk-me" class="lk-me" maxlength="30" value="${esc(v.me)}" autocomplete="given-name"><div class="muted" style="margin-top:4px">${t("lk.meSub")}</div></div>
      <div class="lk-sec"><h3>${t("lk.cards")}</h3><div class="lk-cards">${cards}</div></div>
      <div class="lk-foot"><button type="button" id="lk-tour" class="sm">${t("tour.again")}</button><button type="button" id="lk-reset" class="sm">${t("lk.reset")}</button></div>`;
  }

  function wire(box) {
    const redraw = () => { box.innerHTML = panel(); wire(box); };
    $$("[data-lk-style]", box).forEach((b) => b.addEventListener("click", () => { set({ style: b.dataset.lkStyle, fx: b.dataset.lkStyle === "new" }); redraw(); }));
    $$("[data-lk-accent]", box).forEach((b) => b.addEventListener("click", () => { set({ accent: b.dataset.lkAccent }); redraw(); }));
    $$("[data-lk-density]", box).forEach((b) => b.addEventListener("click", () => { set({ density: b.dataset.lkDensity }); redraw(); }));
    $$("[data-lk-theme]", box).forEach((b) => b.addEventListener("click", () => { setThemeMode(b.dataset.lkTheme); redraw(); }));
    $$("[data-lk-lang]", box).forEach((b) => b.addEventListener("click", () => { I18n.set(b.dataset.lkLang); App.restyle(); window.dispatchEvent(new HashChangeEvent("hashchange")); redraw(); }));
    $("#lk-fx", box).addEventListener("click", () => { set({ fx: !get().fx }); redraw(); });
    $("#lk-tvfx", box).addEventListener("click", () => { set({ tvfx: !get().tvfx }); redraw(); });
    $("#lk-org", box).addEventListener("change", (e) => set({ org: e.target.value.trim() }));
    $("#lk-me", box).addEventListener("change", (e) => set({ me: e.target.value.trim() }));
    $$("[data-card]", box).forEach((c) => c.addEventListener("change", () => {
      const h = get().hidden.filter((k) => k !== c.dataset.card);
      if (!c.checked) h.push(c.dataset.card);
      set({ hidden: h });
    }));
    $("#lk-logo", box).addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0]; if (!f) return;
      if (f.size > LOGO_MAX) { $("#lk-logo-msg", box).textContent = t("lk.logoBig"); return; }
      const rd = new FileReader();
      rd.onload = () => { if (/^data:image\/(png|jpeg|gif|webp|svg\+xml);base64,/.test(rd.result)) { set({ logo: rd.result }); redraw(); } };
      rd.readAsDataURL(f);
    });
    const x = $("#lk-logo-x", box); if (x) x.addEventListener("click", () => { set({ logo: "" }); redraw(); });
    $("#lk-tour", box).addEventListener("click", () => { $("#modal").classList.add("hidden"); if (typeof Tour !== "undefined") Tour.open(); });
    $("#lk-reset", box).addEventListener("click", () => {
      const keep = get(); store.set("look", Object.assign({}, DEF, { org: keep.org, logo: keep.logo, me: keep.me })); store.set("theme", "auto");
      document.documentElement.dataset.theme = systemTheme(); apply(); redraw();
    });
  }

  // Téléphone : le rail de gauche n'y a pas la place de ses boutons ; un seul bouton en haut ouvre bâtiment, langue, thème et le reste
  function menu() {
    const body = $("#modal-body"), f = App.state.features || {}, sites = f.sites || [];
    const act = (id, ic, lab) => `<button type="button" id="${id}" class="pm-act">${icon(ic)}<span>${esc(lab)}</span></button>`;
    const out = !$("#btn-logout").classList.contains("hidden");
    body.innerHTML = `<div class="lk pm"><h2>${t("menu.title")}</h2>
      ${sites.length > 1 || App.state.site ? `<div class="lk-sec"><h3>${esc(App.words().one)}</h3><div class="pm-sites" role="radiogroup">${["", ...sites].map((s) =>
        `<button type="button" role="radio" aria-checked="${(App.state.site || "") === s}" class="${(App.state.site || "") === s ? "on" : ""}" data-pm-site="${esc(s)}">${esc(s ? I18n.name(s) : App.allSites())}</button>`).join("")}</div></div>` : ""}
      <div class="lk-sec"><h3>${t("lk.lang")}</h3>${seg("lang", [["fr", "Français"], ["en", "English"]], I18n.lang)}</div>
      <div class="lk-sec"><h3>${t("lk.theme")}</h3>${seg("theme", [["night", t("lk.th.night")], ["day", t("lk.th.day")], ["auto", t("lk.th.auto")]], themeMode())}</div>
      <div class="lk-sec pm-acts">${act("pm-look", "palette", t("rail.look"))}${act("pm-scan", "refresh", t("rail.rescan"))}${act("pm-tv", "monitor", t("nav.tv"))}${out ? act("pm-out", "logout", t("rail.logout")) : ""}</div></div>`;
    App.hydrateIcons(body);
    const close = () => $("#modal").classList.add("hidden");
    $$("[data-pm-site]", body).forEach((b) => b.addEventListener("click", () => { close(); App.setSite(b.dataset.pmSite); }));
    $$("[data-lk-lang]", body).forEach((b) => b.addEventListener("click", () => { I18n.set(b.dataset.lkLang); App.restyle(); window.dispatchEvent(new HashChangeEvent("hashchange")); menu(); }));
    $$("[data-lk-theme]", body).forEach((b) => b.addEventListener("click", () => { setThemeMode(b.dataset.lkTheme); menu(); }));
    $("#pm-look", body).addEventListener("click", open);
    $("#pm-scan", body).addEventListener("click", () => { close(); $("#btn-rescan").click(); });
    $("#pm-tv", body).addEventListener("click", () => { close(); location.hash = "#/tv"; });
    if (out) $("#pm-out", body).addEventListener("click", () => $("#btn-logout").click());
    $("#modal").classList.remove("hidden");
  }
  function setThemeMode(m) {
    store.set("theme", m);
    document.documentElement.dataset.theme = m === "auto" ? systemTheme() : m;
    apply();
  }

  function open() {
    const body = $("#modal-body");
    body.innerHTML = `<div class="lk">${panel()}</div>`;
    wire($(".lk", body));
    $("#modal").classList.remove("hidden");
  }

  // ------------------------------------------------------------ chiffres qui défilent et apparition, au premier affichage seulement
  function countUp(root) {
    if (!fx() || document.documentElement.dataset.style !== "new") return;
    $$(".gauge .val, .tv-tile .val", root).forEach((el) => {
      const node = [...el.childNodes].find((n) => n.nodeType === 3 && /^\s*\d+\s*$/.test(n.nodeValue));
      if (!node) return;
      const end = parseInt(node.nodeValue, 10); if (!(end > 1)) return;
      const t0 = performance.now(), dur = 700;
      const step = (now) => { const p = Math.min(1, (now - t0) / dur); node.nodeValue = String(Math.round(end * (1 - Math.pow(1 - p, 3)))); if (p < 1) requestAnimationFrame(step); };
      node.nodeValue = "0"; requestAnimationFrame(step);
    });
  }
  function enter(root) {
    if (!fx() || document.documentElement.dataset.style !== "new") return;
    const go = () => {
      root.classList.remove("enter"); void root.offsetWidth; root.classList.add("enter"); countUp(root);
      clearTimeout(enter.tm); enter.tm = setTimeout(() => root.classList.remove("enter"), 1300);
    };
    const opening = document.getElementById("lq-open");      // the liquid opening first, then the cards rise
    if (opening) { root.classList.add("enter-wait"); setTimeout(() => { root.classList.remove("enter-wait"); go(); }, 1050); } else go();
  }

  function init() {
    const bl = $("#btn-look"), bm = $("#btn-look-top");
    if (bl) bl.addEventListener("click", open);
    if (bm) bm.addEventListener("click", menu);
    if (window.matchMedia) matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
      if (themeMode() === "auto") { document.documentElement.dataset.theme = systemTheme(); apply(); }
    });
    const v = get(), org = $("#org");
    if (org && (v.org || v.logo)) { org.classList.remove("hidden"); org.innerHTML = (v.logo ? `<img src="${esc(v.logo)}" alt="">` : "") + (v.org ? `<b>${esc(v.org)}</b>` : ""); }
  }

  return { get, set, hidden, fx, open, enter, init, ACCENTS, CARDS };
})();
