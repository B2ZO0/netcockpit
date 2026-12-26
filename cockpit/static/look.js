/* NetCockpit : personnalisation (style Nouveau ou Classique, effets, couleur, thème, densité, organisation, cartes affichées).
   Tout est gardé dans ce navigateur (localStorage) : rien à régler côté serveur, chaque collègue garde ses réglages.
   theme.js applique déjà ces réglages avant le premier affichage ; ce fichier les change et dessine le panneau. */
"use strict";
const Look = (() => {
  const { $, $$, esc, icon, store } = App;
  const ACCENTS = { violet: ["#8a6cff", "#6a4cf0"], blue: ["#4f8cff", "#2563eb"], teal: ["#2fbfa0", "#0b7561"], green: ["#4fc26b", "#2b7a3d"], orange: ["#f08a3c", "#a8500f"], red: ["#d4627c", "#8c2740"], rose: ["#e0569b", "#c2306f"], graphite: ["#9aa0b4", "#4b5064"] };
  const CARDS = ["route", "mini", "gauges", "problems", "upcoming", "busiest", "sites", "new", "web"];
  const CARD_LABEL = { route: "ov.route", mini: "ov.mini", gauges: "lk.card.gauges", problems: "ov.problemsTitle", upcoming: "up.title", busiest: "ov.busiest", sites: "lk.card.sites", new: "ov.new", web: "ov.web" };
  const DEF = { style: "new", fx: true, tvfx: true, accent: "violet", density: "comfy", org: "", logo: "", me: "", hidden: [], order: [], tvOff: [], tvEvery: 20, tvScale: 1, names: {} };
  const TV_PAGES = ["overview", "servers", "network", "alerts", "map", "building"], TV_EVERY = [10, 20, 30, 60], TV_SCALE = [1, 1.15, 1.3];
  // réglages tout prêts : ils ne touchent ni au nom, ni au logo, ni au prénom, ni aux cartes
  const PRESETS = {
    wall: { look: { style: "new", fx: true, tvfx: false, density: "comfy", tvEvery: 30, tvScale: 1.15 }, theme: "night" },
    laptop: { look: { style: "new", fx: true, density: "compact" }, theme: "auto" },
    classic: { look: { style: "classic", fx: false, density: "comfy" }, theme: "auto" },
  };
  const LOGO_MAX = 200 * 1024;

  function get() {
    const v = Object.assign({}, DEF, store.get("look", {}) || {});
    if (!ACCENTS[v.accent]) v.accent = "violet";
    if (!Array.isArray(v.hidden)) v.hidden = [];
    v.order = Array.isArray(v.order) ? [...new Set(v.order)].filter((k) => CARDS.includes(k)) : [];
    if (v.order.length) v.order.push(...CARDS.filter((k) => !v.order.includes(k)));        // carte ajoutée par une mise à jour : à la fin
    v.tvOff = Array.isArray(v.tvOff) ? v.tvOff.filter((k) => TV_PAGES.includes(k)) : [];
    if (!TV_EVERY.includes(v.tvEvery)) v.tvEvery = 20;
    if (!TV_SCALE.includes(v.tvScale)) v.tvScale = 1;
    v.names = v.names && typeof v.names === "object" && !Array.isArray(v.names)
      ? Object.fromEntries(Object.entries(v.names).filter(([, n]) => typeof n === "string" && n.trim()).map(([k, n]) => [k, n.trim().slice(0, 40)]).slice(0, 100)) : {};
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
    r.style.setProperty("--tvz", v.tvScale);
    I18n.setAlias(v.names);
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

  /* la version installée : l'étiquette publiée (v1.3.0), sinon le commit et sa date (18b6e67_2026-12-23) */
  function build() {
    const [v, day] = String((App.state.features && App.state.features.build) || "").split("_");
    if (!v) return "";
    return `<span class="muted lk-build">NetCockpit <b class="mono">${esc(v)}</b>${day ? ` · ${esc(new Date(`${day}T12:00`).toLocaleDateString(I18n.locale, { day: "numeric", month: "long", year: "numeric" }))}` : ""}</span>`;
  }

  function panel() {
    const v = get(), th = themeMode();
    const styles = [["new", "lk.new", "lk.newSub"], ["classic", "lk.classic", "lk.classicSub"]].map(([k, a, b]) =>
      `<button type="button" class="lk-style lk-${k} ${v.style === k ? "on" : ""}" data-lk-style="${k}" aria-pressed="${v.style === k}"><span class="lk-prev"><span></span></span><b>${t(a)}</b><small>${t(b)}</small></button>`).join("");
    const swatches = Object.keys(ACCENTS).map((k) => {
      const c = ACCENTS[k][document.documentElement.dataset.theme === "day" ? 1 : 0];
      return `<button type="button" class="lk-sw ${v.accent === k ? "on" : ""}" data-lk-accent="${k}" style="--sw:${c}" aria-label="${esc(t(`lk.c.${k}`))}" aria-pressed="${v.accent === k}" title="${esc(t(`lk.c.${k}`))}"></button>`;
    }).join("");
    const light = App.state.features && App.state.features.light;      // sans agents ni contrôles web, ces deux cartes n'existent pas
    const order = v.order.length ? v.order : CARDS;
    const cards = order.filter((k) => !light || !["busiest", "web"].includes(k)).map((k) => {
      const n = esc(t(CARD_LABEL[k]));
      return `<div class="lk-card" draggable="true" data-lk-row="${k}"><span class="lk-grip" aria-hidden="true">⠿</span><label><input type="checkbox" data-card="${k}" ${v.hidden.includes(k) ? "" : "checked"}><span>${n}</span></label>
        <button type="button" class="sm" data-lk-up="${k}" aria-label="${esc(t("lk.up", { n }))}">↑</button><button type="button" class="sm" data-lk-down="${k}" aria-label="${esc(t("lk.down", { n }))}">↓</button></div>`;
    }).join("");
    const presets = Object.keys(PRESETS).map((k) => `<button type="button" data-lk-preset="${k}"><b>${t(`lk.p.${k}`)}</b><small>${t(`lk.p.${k}Sub`)}</small></button>`).join("");
    const sites = (App.state.features && App.state.features.sites) || [];
    const tvPages = TV_PAGES.filter((k) => !light || k !== "servers").map((k) => `<label class="lk-card"><input type="checkbox" data-lk-tvpage="${k}" ${v.tvOff.includes(k) ? "" : "checked"}><span>${esc(t(`tv.p.${k}`))}</span></label>`).join("");
    const more = `<details class="lk-sec lk-more" ${panel.more ? "open" : ""}><summary>${t("lk.more")}</summary>
      <div class="lk-sec"><h3>${t("lk.tv")} · ${t("lk.tvPages")}</h3><div class="lk-cards">${tvPages}</div></div>
      <div class="lk-sec lk-two"><div><h3>${t("lk.tv")} · ${t("lk.tvEvery")}</h3>${seg("every", TV_EVERY.map((n) => [String(n), t("lk.sec", { n })]), String(v.tvEvery))}</div>
        <div><h3>${t("lk.tv")} · ${t("lk.tvScale")}</h3>${seg("scale", TV_SCALE.map((n) => [String(n), t(`lk.z.${String(n).replace(".", "")}`)]), String(v.tvScale))}</div></div>
      ${sites.length ? `<div class="lk-sec"><h3>${t("lk.names")}</h3><div class="lk-names">${sites.map((s) => `<label><span class="muted">${esc(s)}</span><input data-lk-name="${esc(s)}" maxlength="40" value="${esc(v.names[s] || "")}" placeholder="${esc(s)}"></label>`).join("")}</div><div class="muted lk-note">${t("lk.namesSub")}</div></div>` : ""}</details>`;
    return `<h2>${t("lk.title")}</h2><p class="muted" style="margin:0 0 18px">${t("lk.sub")}</p>
      <div class="lk-sec"><h3>${t("lk.presets")}</h3><div class="lk-presets">${presets}</div></div>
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
      <div class="lk-sec"><h3>${t("lk.cards")}</h3><div class="muted lk-note">${t("lk.cardsSub")}</div><div class="lk-cards lk-order">${cards}</div>
        ${v.order.length ? `<button type="button" class="sm" id="lk-order-x">${t("lk.orderReset")}</button>` : ""}</div>${more}
      <div class="lk-foot"><button type="button" id="lk-tour" class="sm">${t("tour.again")}</button><button type="button" id="lk-reset" class="sm">${t("lk.reset")}</button>${build()}</div>`;
  }

  function wire(box) {
    const redraw = () => { box.innerHTML = panel(); wire(box); };
    $$("[data-lk-style]", box).forEach((b) => b.addEventListener("click", () => { set({ style: b.dataset.lkStyle, fx: b.dataset.lkStyle === "new" }); redraw(); }));
    $$("[data-lk-accent]", box).forEach((b) => b.addEventListener("click", () => { set({ accent: b.dataset.lkAccent }); redraw(); }));
    $$("[data-lk-preset]", box).forEach((b) => b.addEventListener("click", () => { const p = PRESETS[b.dataset.lkPreset]; set(p.look); setThemeMode(p.theme); redraw(); }));
    const det = $(".lk-more", box);
    det.addEventListener("toggle", () => { panel.more = det.open; });
    $$("[data-lk-tvpage]", box).forEach((c) => c.addEventListener("change", () => {
      const off = get().tvOff.filter((k) => k !== c.dataset.lkTvpage);
      if (!c.checked) off.push(c.dataset.lkTvpage);
      set({ tvOff: off });
    }));
    $$("[data-lk-every]", box).forEach((b) => b.addEventListener("click", () => { set({ tvEvery: +b.dataset.lkEvery }); redraw(); }));
    $$("[data-lk-scale]", box).forEach((b) => b.addEventListener("click", () => { set({ tvScale: +b.dataset.lkScale }); redraw(); }));
    $$("[data-lk-name]", box).forEach((i) => i.addEventListener("change", () => { set({ names: Object.assign({}, get().names, { [i.dataset.lkName]: i.value }) }); App.setFeatures(App.state.features, true); }));
    // ordre des cartes : glisser, ou flèches (téléphone, clavier)
    const move = (k, to) => {
      const o = get().order.length ? get().order : [...CARDS], from = o.indexOf(k);
      if (from < 0 || to < 0 || to >= o.length || from === to) return;
      o.splice(to, 0, o.splice(from, 1)[0]);
      set({ order: o.join() === CARDS.join() ? [] : o }); redraw();
    };
    const cur = () => (get().order.length ? get().order : CARDS), shown = $$("[data-lk-row]", box).map((x) => x.dataset.lkRow);
    const beside = (k, d) => { const n = shown[shown.indexOf(k) + d]; if (n) move(k, cur().indexOf(n)); };
    $$("[data-lk-up]", box).forEach((b) => b.addEventListener("click", () => { beside(b.dataset.lkUp, -1); const n = $(`[data-lk-up="${b.dataset.lkUp}"]`); if (n) n.focus(); }));
    $$("[data-lk-down]", box).forEach((b) => b.addEventListener("click", () => { beside(b.dataset.lkDown, 1); const n = $(`[data-lk-down="${b.dataset.lkDown}"]`); if (n) n.focus(); }));
    let drag = null;
    $$("[data-lk-row]", box).forEach((r) => {
      r.addEventListener("dragstart", (e) => { drag = r.dataset.lkRow; r.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", drag); });
      r.addEventListener("dragend", () => { drag = null; $$(".lk-card", box).forEach((x) => x.classList.remove("dragging", "over")); });
      r.addEventListener("dragover", (e) => { if (drag && drag !== r.dataset.lkRow) { e.preventDefault(); r.classList.add("over"); } });
      r.addEventListener("dragleave", () => r.classList.remove("over"));
      r.addEventListener("drop", (e) => { e.preventDefault(); if (drag) move(drag, cur().indexOf(r.dataset.lkRow)); });
    });
    const ox = $("#lk-order-x", box); if (ox) ox.addEventListener("click", () => { set({ order: [] }); redraw(); });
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
    if (enter.done) return;                                 // à l'ouverture de NetCockpit, pas à chaque retour sur la vue d'ensemble
    enter.done = true;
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
    I18n.setAlias(v.names);
    document.documentElement.style.setProperty("--tvz", v.tvScale);
    if (org && (v.org || v.logo)) { org.classList.remove("hidden"); org.innerHTML = (v.logo ? `<img src="${esc(v.logo)}" alt="">` : "") + (v.org ? `<b>${esc(v.org)}</b>` : ""); }
  }

  // ordre choisi : les cartes se suivent, deux par rangée, les chiffres clés sur toute la largeur. Ordre d'origine : rien ne change.
  function arrange(root) {
    const o = get().order;
    if (!o.length) return;
    const hero = $(".hero", root), main = $(".g-main", root), box = document.createElement("div");
    const cards = o.map((k) => $(`[data-card="${k}"]`, root)).filter(Boolean);
    let grid = null, side = 0;
    cards.forEach((c, i) => {
      c.style.order = i;
      if (c.dataset.card === "gauges") { grid = null; c.classList.add("mt"); box.appendChild(c); return; }
      if (!grid) {
        grid = document.createElement("div"); grid.className = "grid g-own mt"; grid.innerHTML = '<div class="stack"></div><div class="stack"></div>';
        box.appendChild(grid); side = 0;
      }
      grid.children[side].appendChild(c);
      if (!c.classList.contains("off")) side = 1 - side;
    });
    hero.before(...box.childNodes); hero.remove();
    $$(":scope > .gauges", root).filter((g) => !cards.includes(g)).forEach((g) => g.remove());
    main.remove();
  }

  return { get, set, hidden, arrange, fx, open, enter, init, ACCENTS, CARDS };
})();
