/* Vue de dessus d'un étage, et le plan du bâtiment (vue Bâtiment, bêta).
   En lecture : l'étage vu d'en haut, ses pièces et ses équipements ; un clic ouvre la fiche.
   En modification : agrandir l'étage, tracer des pièces, y glisser les équipements un par un ou en groupe, sur une
   grille plus ou moins fine ; « Ranger par réseau » crée une pièce par réseau (VLAN) et met serveurs, switchs et
   pare-feu au local technique. Gardé pour toute l'équipe dans data/building.json ; rien n'est modifié sur le réseau. */
"use strict";
const Plan = (() => {
  const { esc, $, $$, store } = App;
  const L = () => Building.lib;
  const GRIDS = { fine: 20, mid: 40, large: 80 };
  const ICON = { switch: "switch", edge: "shield", rack: "server", nas: "database", desk: "monitor", printer: "printer", ap: "wifi", phone: "phone", camera: "camera", mobile: "mobile", box: "monitor" };
  const FOOT = { switch: [-24, -20, 48, 40], edge: [-24, -20, 48, 40], rack: [-22, -26, 44, 52], nas: [-15, -18, 30, 36], printer: [-23, -19, 46, 47],
    ap: [-13, -13, 26, 26], phone: [-8, -7, 16, 14], camera: [-5, -8, 10, 16], mobile: [-8, -10, 16, 20], box: [-12, -10, 24, 20] };
  const SORT = { desk: "desk", printer: "printer", rack: "server", nas: "server", phone: "phone", ap: "ap", switch: "switch", edge: "switch", camera: "other", mobile: "other", box: "other" };

  let el = null, floor = null, edit = false, draft = null, start = "", hist = [], redo = [], busy = false;
  let where = null, geo = null, sel = new Set(), room = null, vb = null, act = null, wiz = null, sure = false, drop = null, space = false, K = 1;
  let grid = GRIDS[store.get("bld.grid", "mid")] ? store.get("bld.grid", "mid") : "mid";

  const data = () => L().data;
  const plan = () => (edit ? draft : L().plan);
  const stepU = () => GRIDS[grid];
  const snap = (v, s = stepU()) => Math.round(v / s) * s;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const kind = (d) => L().kindOf(d);
  const floorOf = (id) => plan().floors.find((f) => f.id === id);
  const sorted = () => [...plan().floors].sort((a, b) => b.level - a.level);
  const roomsHere = () => (plan().rooms || []).filter((r) => r.floor === floor);
  const devById = (id) => data().devices.find((d) => d.id === id);
  function netColor(net) {
    let h = 7;
    for (const c of String(net || "")) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return `hsl(${h % 360} 72% 62%)`;
  }
  const netName = (net) => ((data().netnames || {})[net] ? `${data().netnames[net]} · ${net}` : net);
  function summary(devs) {
    const c = {};
    devs.forEach((d) => { const k = SORT[kind(d)]; c[k] = (c[k] || 0) + 1; });
    return ["desk", "printer", "server", "phone", "ap", "switch", "other"].filter((k) => c[k]).map((k) => t(`ed.n.${k}`, { n: c[k] })).join(" · ");
  }
  function clone(p) {
    return { floors: p.floors.map((f) => ({ id: f.id, name: f.name || null, use: f.use || null, kind: f.kind, level: f.level, switches: [...(f.switches || [])], nets: [...(f.nets || [])], infra: !!f.infra })),
      rooms: JSON.parse(JSON.stringify(p.rooms || [])), size: p.size ? [...p.size] : null, place: Object.assign({}, p.place || {}),
      room: Object.assign({}, p.room || {}), spot: JSON.parse(JSON.stringify(p.spot || {})), angle: L().angle };
  }
  const body = () => { const c = clone(draft); c.angle = draft.angle; return c; };

  // ------------------------------------------------------------ ouvrir, fermer
  function open(o) {
    const root = L().root();
    if (!root || !data() || !L().plan) return;
    if (!el || !root.contains(el)) { el = document.createElement("div"); el.className = "pl"; el.id = "pl"; root.appendChild(el); bind(); }
    if (o.edit && !draft) { draft = clone(L().plan); start = JSON.stringify(body()); hist = []; redo = []; }
    edit = !!o.edit && !!draft;
    const fl = plan().floors;
    floor = o.floor && fl.some((f) => f.id === o.floor) ? o.floor : floor && fl.some((f) => f.id === floor) ? floor : busiest();
    sel = new Set(); room = null; vb = null; wiz = null; sure = false;
    el.classList.remove("hidden"); root.classList.add("planning");
    compute(); render();
  }
  function busiest() {
    const n = new Map();
    const wh = where || L().where;                     // l'étage qui a le plus d'équipements
    data().devices.forEach((d) => { const w = (wh && wh.get(d.id)) || {}; if (w.floor) n.set(w.floor, (n.get(w.floor) || 0) + 1); });
    const fl = sorted();
    return (fl.find((f) => f.id === [...n.entries()].sort((a, b) => b[1] - a[1]).map((x) => x[0])[0]) || fl[fl.length - 1] || {}).id;
  }
  function close(force) {
    if (!force && edit && dirty()) { sure = true; renderTools(); return; }
    edit = false; draft = null; act = null; wiz = null;
    if (el) { el.classList.add("hidden"); el.innerHTML = ""; }
    const root = L().root();
    if (root) root.classList.remove("planning");
  }
  const isOpen = () => !!el && !el.classList.contains("hidden") && document.body.contains(el);
  const editing = () => isOpen() && edit && !!draft;
  const dirty = () => !!draft && JSON.stringify(body()) !== start;
  function refresh() { if (isOpen() && !edit) { compute(); render(); } }

  // ------------------------------------------------------------ calcul : où va chaque équipement, et le dessin
  function compute() {
    const D = data(), p = plan();
    where = edit ? L().locate(D, p) : L().where;
    geo = L().layout(D, p, where);
    if (edit) p.floors.forEach((f) => { f.count = L().counts(D, where, f.id); });
    if (!p.floors.some((f) => f.id === floor)) floor = busiest();
  }
  function snapshot() { hist.push(JSON.stringify(draft)); if (hist.length > 80) hist.shift(); redo = []; }
  function changed() { sure = false; compute(); render(); }
  function undo(back = true) {
    const from = back ? hist : redo, to = back ? redo : hist;
    if (!from.length) return;
    to.push(JSON.stringify(draft));
    draft = JSON.parse(from.pop());
    sel = new Set([...sel].filter((id) => devById(id)));
    if (room && !draft.rooms.some((r) => r.id === room)) room = null;
    changed();
  }

  // ------------------------------------------------------------ l'écran
  function render() {
    if (!el) return;
    el.classList.toggle("editing", edit);
    el.innerHTML = `${head()}<div class="pl-tools floating" id="pl-tools"></div>${edit ? `<aside class="pl-pal" id="pl-pal"></aside>` : ""}
      <svg class="pl-svg" id="pl-svg" preserveAspectRatio="xMidYMid meet"></svg>
      ${edit ? `<aside class="pl-insp" id="pl-insp"></aside>` : ""}<div id="pl-wiz"></div>`;
    renderTools(); drawCanvas(); drawSide(); drawWizard();
  }
  function head() {
    const fl = sorted(), D = data();
    return `<div class="pl-head floating">
      ${edit ? "" : `<button class="sm" data-act="back">${App.svg("arrow")}<span>${esc(t("bd.whole"))}</span></button>`}
      <div class="pl-tabs" role="tablist">${fl.map((f) => `<button class="sm ${f.id === floor ? "on" : ""}" role="tab" data-floor="${esc(f.id)}" title="${esc(L().useText(f) || "")}">${esc(L().levelName(f))}<small>${esc(L().countText(f.count || L().counts(D, where, f.id)))}</small></button>`).join("")}
        ${edit ? `<button class="sm" data-act="f-add" title="${esc(t("bd.add"))}">+ ${esc(t("ed.floor"))}</button>` : ""}</div>
      ${edit ? "" : `<button class="sm primary" data-act="edit">${App.svg("hand")}<span>${esc(t("bd.editPlan"))}</span></button>`}</div>`;
  }
  function renderTools() {
    const box = $("#pl-tools", el);
    if (!box) return;
    if (!edit) { box.className = "pl-tools floating pl-legend"; box.innerHTML = `<span class="muted">${esc(t("ed.viewHint"))}</span>`; return; }
    box.className = "pl-tools floating";
    const W = Math.round(geo.W / L().UNIT), Dm = Math.round(geo.D / L().UNIT);
    box.innerHTML = `<button class="sm" data-act="undo" ${hist.length ? "" : "disabled"} title="${esc(t("ed.undo"))}" aria-label="${esc(t("ed.undo"))}">↶</button><button class="sm" data-act="redo" ${redo.length ? "" : "disabled"} title="${esc(t("ed.redo"))}" aria-label="${esc(t("ed.redo"))}">↷</button>
      <span class="sep"></span><button class="sm" data-act="addroom">+ ${esc(t("ed.room"))}</button><button class="sm accent" data-act="wizard">${esc(t("ed.byNet"))}</button>
      <span class="sep"></span><span class="lbl">${esc(t("ed.grid"))}</span><span class="seg">${Object.keys(GRIDS).map((g) => `<button class="sm ${g === grid ? "on" : ""}" data-grid="${g}">${esc(t(`ed.g.${g}`))}</button>`).join("")}</span>
      <span class="sep"></span><label class="lbl pl-size-in">${esc(t("ed.size"))} <input type="number" min="5" max="100" step="1" data-k="sizeW" value="${W}" aria-label="${esc(t("ed.width"))}"> × <input type="number" min="5" max="100" step="1" data-k="sizeD" value="${Dm}" aria-label="${esc(t("ed.depth"))}"> m</label>
      <span class="grow"></span>
      ${sure ? `<span class="pl-sure">${esc(t("ed.sure"))}</span><button class="sm" data-act="keep">${esc(t("ed.keep"))}</button><button class="sm danger" data-act="discard">${esc(t("ed.discard"))}</button>`
        : `<button class="sm" data-act="cancel">${esc(t("bd.cancel"))}</button><button class="primary" data-act="save" ${busy ? "disabled" : ""}>${esc(t("bd.save"))}</button>`}`;
  }

  // ------------------------------------------------------------ le plan dessiné
  function fitBox() { return [-40, -50, geo.W + 80, geo.D + 90]; }
  function scale() {
    const s = $("#pl-svg", el);
    if (!s) return 1;
    const r = s.getBoundingClientRect(), v = vb || fitBox();
    return Math.min(r.width / v[2], r.height / v[3]) || 1;
  }
  function drawCanvas() {
    const s = $("#pl-svg", el);
    if (!s || !geo) return;
    const v = vb || fitBox();
    s.setAttribute("viewBox", v.map((x) => x.toFixed(1)).join(" "));
    const x = geo.fl.get(floor);
    if (!x) { s.innerHTML = ""; return; }
    const W = geo.W, Dp = geo.D, sc = scale();
    K = clamp(1 / sc, 1, 3);                         // textes et poignées : une taille lisible à l'écran, quel que soit le zoom
    s.style.setProperty("--k", K.toFixed(3));
    s.classList.toggle("dense", sc < 0.5 || x.devs.length > 160);
    let o = `<rect class="pl-floor" x="0" y="0" width="${W}" height="${Dp}" rx="6"/>`;
    const st = edit ? stepU() : 80;
    if (st * sc >= 5) {
      for (let g = st; g < W - 1; g += st) o += `<line class="pl-grid${g % 200 === 0 ? " major" : ""}" x1="${g}" y1="0" x2="${g}" y2="${Dp}"/>`;
      for (let g = st; g < Dp - 1; g += st) o += `<line class="pl-grid${g % 200 === 0 ? " major" : ""}" x1="0" y1="${g}" x2="${W}" y2="${g}"/>`;
    }
    x.rooms.forEach((r) => { o += roomSvg(r, x.byRoom.get(r.id) || []); });
    const devs = x.devs.filter((d) => geo.pos.get(d.id) && geo.pos.get(d.id).x != null);
    devs.sort((a, b) => (geo.pos.get(a.id).desk ? 1 : 0) - (geo.pos.get(b.id).desk ? 1 : 0));
    devs.forEach((d) => { o += devSvg(d, geo.pos.get(d.id)); });
    if (edit) o += `<g class="pl-sizer" data-h="size" transform="translate(${W},${Dp}) scale(${K.toFixed(3)})"><title>${esc(t("ed.sizeTip"))}</title><rect x="-16" y="-16" width="32" height="32" rx="8"/><path d="M-7 3 3 -7M-2 8 8 -2"/></g>`;
    if (act && act.type === "band" && act.moved) {
      const [a, b] = [act.p0, act.p1];
      o += `<rect class="pl-band" x="${Math.min(a.x, b.x)}" y="${Math.min(a.y, b.y)}" width="${Math.abs(a.x - b.x)}" height="${Math.abs(a.y - b.y)}"/>`;
    }
    s.innerHTML = o;
  }
  function roomSvg(r, devs) {
    const name = L().roomName(r), n = devs.length, label = n ? `${name} · ${n}` : name, k = K, cw = 6.6 * k;
    const fits = Math.max(3, Math.floor((Math.max(r.w, 90 * k) - 22 * k) / cw)), txt = label.length > fits ? `${label.slice(0, fits - 1)}…` : label;
    const tw = 20 * k + txt.length * cw, on = room === r.id, th = 20 * k;
    let o = `<g class="pl-room rk-${esc(r.kind || "office")}${on ? " sel" : ""}${drop === r.id ? " drop" : ""}" data-room="${esc(r.id)}">
      <rect class="pl-rbg" x="${r.x}" y="${r.y}" width="${r.w}" height="${r.d}" rx="5"/>
      <g class="pl-tab" data-room-head="${esc(r.id)}"><rect x="${r.x}" y="${(r.y - th - 2).toFixed(1)}" width="${tw.toFixed(1)}" height="${th.toFixed(1)}" rx="${(6 * k).toFixed(1)}"/>
        <text x="${(r.x + 9 * k).toFixed(1)}" y="${(r.y - 8 * k).toFixed(1)}">${esc(txt)}</text></g>`;
    (r.nets || []).slice(0, 6).forEach((net, i) => { o += `<circle class="pl-rnet" cx="${r.x + r.w - 10 - i * 12}" cy="${r.y + 10}" r="4" style="fill:${netColor(L().rule(net) && !L().rule(net).range ? L().rule(net).text : net)}"><title>${esc(net)}</title></circle>`; });
    if (on && edit) for (const [h, hx, hy] of [["nw", r.x, r.y], ["ne", r.x + r.w, r.y], ["sw", r.x, r.y + r.d], ["se", r.x + r.w, r.y + r.d]]) o += `<rect class="pl-hd" data-h="${h}" x="${(hx - 7 * k).toFixed(1)}" y="${(hy - 7 * k).toFixed(1)}" width="${(14 * k).toFixed(1)}" height="${(14 * k).toFixed(1)}" rx="${(3 * k).toFixed(1)}"/>`;
    return `${o}</g>`;
  }
  function devSvg(d, q) {
    const k = kind(d), cls = `pl-dev k-${k} ${L().stClass(d)}${sel.has(d.id) ? " sel" : ""}${q.manual ? " manual" : ""}`, col = netColor(d.net);
    const tip = [App.nm(d.name), d.ip, d.net, L().LABEL(d)].filter(Boolean).join(" · ");
    let o, by = 0;
    if (k === "desk") {
      o = `<rect class="pl-hit" x="-36" y="-30" width="74" height="58"/><rect class="pl-desk" x="-34" y="-28" width="56" height="30" rx="3"/><rect class="pl-scr" x="-16" y="-24" width="32" height="4" rx="1"/>
        <rect class="pl-tower" x="25" y="-25" width="11" height="24" rx="2"/><circle class="pl-chair" cx="-6" cy="14" r="8"/><rect class="pl-net" x="-34" y="-28" width="4" height="30" rx="2" style="fill:${col}"/>`;
      by = 30;
    } else if (k === "phone" && q.desk) {
      o = `<rect class="pl-hit" x="-8" y="-8" width="16" height="16"/><rect class="pl-ph" x="-5.5" y="-5" width="11" height="10" rx="2"/>`;
      by = -99;
    } else {
      const [x, y, w, h] = FOOT[k], big = Math.min(w, h) >= 24;
      o = `<rect class="pl-hit" x="${Math.min(x, -13)}" y="${Math.min(y, -13)}" width="${Math.max(w, 26)}" height="${Math.max(h, 26)}"/>` +
        (k === "ap" ? `<circle class="pl-obj" r="13"/>` : `<rect class="pl-obj" x="${x}" y="${y}" width="${w}" height="${h}" rx="${k === "rack" || k === "switch" || k === "edge" ? 3 : 4}"/>`) +
        (big ? `<svg x="-8" y="-8" width="16" height="16" viewBox="0 0 24 24" class="pl-ic">${App.ICONS[ICON[k]]}</svg>` : "") +
        `<circle class="pl-dot" cx="${x + 5}" cy="${y + 5}" r="3" style="fill:${col}"/>`;
      by = y + h + 1;
    }
    const nm = String(App.nm(d.name) || d.ip || "");
    const label = by > -99 ? `<text class="pl-n" y="${by + 10}" text-anchor="middle">${esc(nm.length > 16 ? `${nm.slice(0, 15)}…` : nm)}</text>` : "";
    return `<g class="${cls}" data-id="${esc(d.id)}" transform="translate(${q.x.toFixed(1)},${q.y.toFixed(1)})"><title>${esc(tip)}</title>${d.alarm ? `<circle class="pl-halo ${d.alarm === "down" ? "h-down" : "h-warn"}" r="${k === "desk" ? 46 : 30}"/>` : ""}${o}${label}</g>`;
  }

  // ------------------------------------------------------------ les panneaux : ce qui est à ranger, ce qui est choisi
  function drawSide() { if (edit) { palette(); inspector(); } }
  function palette() {
    const box = $("#pl-pal", el);
    if (!box) return;
    const D = data(), here = (d) => (where.get(d.id) || {}).floor === floor;
    const byNet = new Map();
    D.devices.forEach((d) => { if (d.net) { if (!byNet.has(d.net)) byNet.set(d.net, []); byNet.get(d.net).push(d); } });
    const nets = [...byNet.keys()].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
    const claims = (net) => roomsHere().filter((r) => (r.nets || []).includes(net)).map((r) => L().roomName(r));
    const free = D.devices.filter((d) => here(d) && !(where.get(d.id) || {}).room).sort(L().natural);
    const waiting = D.devices.filter((d) => !(where.get(d.id) || {}).floor).sort(L().natural);
    const item = (d) => `<div class="pal-item dev" data-dev="${esc(d.id)}" data-label="${esc(App.nm(d.name) || d.ip || "")}">${App.svg(ICON[kind(d)])}<span>${esc(App.nm(d.name) || d.ip || "")}</span><small class="muted mono">${esc(d.ip || "")}</small></div>`;
    box.innerHTML = `<h4>${esc(t("ed.nets"))}</h4><p class="muted">${esc(t("ed.netsHint"))}</p>
      <div class="pal-list">${nets.map((net) => {
        const list = byNet.get(net), on = list.filter(here), c = claims(net);
        return `<div class="pal-item net" data-net="${esc(net)}" data-label="${esc(netName(net))}" title="${esc(t("ed.netTip"))}"><i class="pal-dot" style="background:${netColor(net)}"></i>
          <span><b>${esc((D.netnames || {})[net] || net)}</b>${(D.netnames || {})[net] ? `<small class="mono muted">${esc(net)}</small>` : ""}
          <small class="muted">${esc(on.length ? summary(on) : t("ed.notHere"))}</small>${c.length ? `<small class="pal-to">→ ${esc(c.join(", "))}</small>` : ""}</span></div>`;
      }).join("") || `<p class="muted">${esc(t("ed.noNets"))}</p>`}</div>
      <h4>${esc(t("ed.free", { n: free.length }))}</h4><div class="pal-list">${free.slice(0, 150).map(item).join("") || `<p class="muted">${esc(t("ed.allPlaced"))}</p>`}</div>
      ${waiting.length ? `<h4 class="warnh">${esc(t("ed.waiting", { n: waiting.length }))}</h4><p class="muted">${esc(t("ed.waitingHint"))}</p><div class="pal-list">${waiting.slice(0, 150).map(item).join("")}</div>` : ""}`;
  }
  function inspector() {
    const box = $("#pl-insp", el);
    if (!box) return;
    const D = data();
    const r = room && draft.rooms.find((x) => x.id === room);
    if (r) { box.innerHTML = roomPanel(r); return; }
    const ids = [...sel].filter((id) => devById(id));
    if (ids.length) { box.innerHTML = devPanel(ids); return; }
    box.innerHTML = floorPanel(floorOf(floor));
    App.hydrateIcons(box);
    void D;
  }
  const opts = (list, cur) => list.map(([v, label]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(label)}</option>`).join("");
  function roomPanel(r) {
    const devs = data().devices.filter((d) => (where.get(d.id) || {}).room === r.id);
    const nets = [...new Set(data().devices.map((d) => d.net).filter(Boolean))].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
    return `<div class="pi-h"><i class="pi-k rk-${esc(r.kind)}"></i><div><h3>${esc(L().roomName(r))}</h3><div class="muted">${esc(devs.length ? summary(devs) : t("ed.emptyRoom"))} · ${(r.w / L().UNIT).toFixed(1).replace(".0", "")} × ${(r.d / L().UNIT).toFixed(1).replace(".0", "")} m</div></div>
        <button class="sm pi-x" data-act="desel" aria-label="${esc(t("close"))}">✕</button></div>
      <label class="pi-f">${esc(t("ed.roomName"))}<input data-k="rname" maxlength="40" value="${esc(r.name || "")}" placeholder="${esc(t(`bd.k.${r.kind}`))}"></label>
      <div class="pi-f">${esc(t("ed.kind"))}<span class="seg wrap">${L().ROOM_KINDS.map((k) => `<button class="sm ${r.kind === k ? "on" : ""}" data-kind="${k}">${esc(t(`bd.k.${k}`))}</button>`).join("")}</span></div>
      <h4>${esc(t("ed.rules"))}</h4><p class="muted">${esc(t(r.kind === "tech" ? "ed.rulesTech" : "ed.rulesHint"))}</p>
      <div class="pi-chips">${(r.nets || []).map((n) => `<span class="chip"><i class="pal-dot" style="background:${netColor(L().rule(n) && !L().rule(n).range ? L().rule(n).text : n)}"></i><span class="mono">${esc(n)}</span>${(data().netnames || {})[n] ? `<small>${esc(data().netnames[n])}</small>` : ""}<button data-rule="${esc(n)}" aria-label="${esc(t("ed.ruleDel"))}" title="${esc(t("ed.ruleDel"))}">✕</button></span>`).join("") || `<span class="muted">${esc(t("ed.noRules"))}</span>`}</div>
      <div class="pi-row"><select data-k="addnet"><option value="">+ ${esc(t("ed.addNet"))}</option>${opts(nets.filter((n) => !(r.nets || []).includes(n)).map((n) => [n, netName(n)]), "")}</select></div>
      <div class="pi-row pi-range"><input data-k="from" placeholder="10.10.0.10" aria-label="${esc(t("ed.from"))}"><span>→</span><input data-k="to" placeholder="10.10.0.40" aria-label="${esc(t("ed.to"))}"><button class="sm" data-act="addrange">${esc(t("ed.addRange"))}</button></div>
      <label class="pi-f">${esc(t("ed.floor"))}<select data-k="rfloor">${opts(sorted().map((f) => [f.id, L().levelName(f)]), r.floor)}</select></label>
      <div class="pi-acts"><button class="sm" data-act="rm-tidy">${esc(t("ed.tidy"))}</button><button class="sm" data-act="rm-fit">${esc(t("ed.fit"))}</button>
        <button class="sm" data-act="rm-sel" ${devs.length ? "" : "disabled"}>${esc(t("ed.selectIn"))}</button><button class="sm danger" data-act="rm-del">${esc(t("ed.delRoom"))}</button></div>`;
  }
  function devPanel(ids) {
    const devs = ids.map(devById), one = devs.length === 1 ? devs[0] : null;
    const rooms = roomsHere();
    const wr = new Set(devs.map((d) => (where.get(d.id) || {}).room || "")), cur = wr.size === 1 ? [...wr][0] : null;
    const manual = devs.some((d) => d.id in draft.room || d.id in draft.place || d.id in draft.spot);
    return `<div class="pi-h">${one ? `<div class="tile-ic" style="--c:var(--${esc(one.status)})">${App.roleIcon(one.role)}</div>` : `<div class="tile-ic" style="--c:var(--violet)">${App.svg("group")}</div>`}
        <div><h3>${esc(one ? App.nm(one.name) || one.ip : t("ed.selN", { n: devs.length }))}</h3><div class="muted">${esc(one ? [one.ip, one.net, App.roleLabel(one)].filter(Boolean).join(" · ") : summary(devs))}</div></div>
        <button class="sm pi-x" data-act="desel" aria-label="${esc(t("close"))}">✕</button></div>
      ${one ? "" : `<div class="pi-names muted">${esc(devs.slice(0, 12).map((d) => App.nm(d.name) || d.ip).join(", "))}${devs.length > 12 ? " …" : ""}</div>`}
      <label class="pi-f">${esc(t("ed.room"))}<select data-k="droom">${cur === null ? `<option value="" selected>—</option>` : ""}${opts([["__out", t("ed.noRoom")], ...rooms.map((r) => [r.id, L().roomName(r)])], cur === null ? null : cur || "__out")}</select></label>
      <label class="pi-f">${esc(t("ed.floor"))}<select data-k="dfloor">${opts(sorted().map((f) => [f.id, L().levelName(f)]), floor)}</select></label>
      <p class="muted pi-tip">${esc(t("ed.dragTip"))}</p>
      <div class="pi-acts">${manual ? `<button class="sm" data-act="dev-auto">${esc(t("ed.auto"))}</button>` : ""}${one ? `<button class="sm" data-act="dev-sheet">${esc(t("bd.openSheet"))}</button>` : ""}</div>`;
  }
  function floorPanel(f) {
    if (!f) return "";
    const D = data(), sw = D.devices.filter((d) => kind(d) === "switch").sort(L().natural);
    const swFloor = (id) => (draft.floors.find((x) => (x.switches || []).includes(id)) || {}).id || "";
    const served = (id) => D.devices.filter((d) => d.sw === id && kind(d) !== "switch").length;
    const pend = (D.pending || []).filter((id) => !swFloor(id)).map(devById).filter(Boolean);
    const fl = sorted(), i = fl.indexOf(f);
    const swOpts = [["", t("bd.noFloor")], ...fl.map((x) => [x.id, L().levelName(x)])];
    return `<div class="pi-h"><div class="tile-ic" style="--c:var(--violet)">${App.icon("building")}</div><div><h3>${esc(L().levelName(f))}</h3><div class="muted">${esc(t("ed.floorHint"))}</div></div></div>
      ${roomsHere().length ? "" : `<div class="pi-call"><b>${esc(t("ed.startT"))}</b><span>${esc(t("ed.start"))}</span><button class="sm accent" data-act="wizard">${esc(t("ed.byNet"))}</button></div>`}
      ${pend.length ? `<div class="bs-pending">${pend.map((d) => `<label>${esc(t("bd.pending", { name: App.nm(d.name), n: served(d.id) }))}<select data-sw="${esc(d.id)}">${opts(swOpts, "")}</select></label>`).join("")}</div>` : ""}
      <label class="pi-f">${esc(t("bd.name"))}<input data-k="fname" maxlength="40" value="${esc(f.name || "")}" placeholder="${esc(L().levelName(Object.assign({}, f, { name: null })))}"></label>
      <label class="pi-f">${esc(t("bd.use"))}<input data-k="fuse" maxlength="40" value="${esc(f.use || "")}" placeholder="${esc(t("bd.usePh"))}"></label>
      <div class="pi-acts"><button class="sm" data-act="f-up" ${i === 0 ? "disabled" : ""}>▲ ${esc(t("bd.moveUp"))}</button><button class="sm" data-act="f-down" ${i === fl.length - 1 ? "disabled" : ""}>▼ ${esc(t("bd.moveDown"))}</button>
        <button class="sm danger" data-act="f-del" ${fl.length < 2 ? "disabled" : ""}>${esc(t("ed.delFloor"))}</button></div>
      ${sw.length ? `<h4>${esc(t("bd.switches"))}</h4><div class="bs-list">${sw.map((d) => `<label><span>${App.lamp(d.status)}<span class="bs-nm"><b>${esc(App.nm(d.name))}</b><small class="muted">${esc(t("bd.devices", { n: served(d.id) }))}</small></span></span><select data-sw="${esc(d.id)}">${opts(swOpts, swFloor(d.id))}</select></label>`).join("")}</div>` : ""}
      <h4>${esc(t("bd.angle"))}</h4><div class="bs-angle">${[0, 90, 180, 270].map((a) => `<button class="sm ${draft.angle === a ? "on" : ""}" data-angle="${a}">${a}°</button>`).join("")}<span class="muted">${esc(t("bd.angleHint"))}</span></div>
      <div class="pi-acts"><button class="sm" data-act="auto-floors">${esc(t("bd.auto"))}</button>${data().saved ? `<button class="link" data-act="reset">${esc(t("bd.reset"))}</button>` : ""}</div>
      <p class="muted pi-tip">${esc(t("ed.keys"))}</p>`;
  }

  // ------------------------------------------------------------ l'assistant : une pièce par réseau
  function drawWizard() {
    const box = $("#pl-wiz", el);
    if (!box) return;
    if (!wiz) { box.innerHTML = ""; return; }
    const fl = sorted(), D = data();
    box.innerHTML = `<div class="pl-wiz-bg"></div><div class="pl-wiz" role="dialog" aria-label="${esc(t("ed.byNet"))}">
      <div class="pi-h"><div class="tile-ic" style="--c:var(--violet)">${App.svg("layers")}</div><div><h3>${esc(t("ed.byNet"))}</h3><div class="muted">${esc(t("ed.wizHint"))}</div></div>
        <button class="sm pi-x" data-act="w-close" aria-label="${esc(t("close"))}">✕</button></div>
      <div class="wz-rows">${wiz.rows.map((r, i) => `<div class="wz-row${r.on ? "" : " off"}">
          <label class="wz-on"><input type="checkbox" data-w="on" data-i="${i}" ${r.on ? "checked" : ""}></label>
          <div class="wz-what">${r.nets.length ? `<i class="pal-dot" style="background:${netColor(L().rule(r.nets[0]) && !L().rule(r.nets[0]).range ? L().rule(r.nets[0]).text : r.nets[0])}"></i><span class="mono">${esc(r.nets[0])}</span>` : `<span>${esc(t("ed.wizTech"))}</span>`}
            <small class="muted">${esc(r.devs.length ? summary(r.devs) : t("ed.wizNone"))}${r.phones ? ` · ${esc(t("ed.wizPhones"))}` : ""}</small></div>
          <input class="wz-name" data-w="name" data-i="${i}" maxlength="40" value="${esc(r.name || "")}" placeholder="${esc(t("ed.roomName"))}">
          <select data-w="kind" data-i="${i}">${opts(L().ROOM_KINDS.map((k) => [k, t(`bd.k.${k}`)]), r.kind)}</select>
          <select data-w="floor" data-i="${i}">${opts(fl.map((f) => [f.id, L().levelName(f)]), r.floor)}</select></div>`).join("") || `<p class="muted">${esc(t("ed.noNets"))}</p>`}</div>
      <div class="wz-add"><span>${esc(t("ed.wizRange"))}</span><input data-k="wfrom" placeholder="10.10.0.10"><span>→</span><input data-k="wto" placeholder="10.10.0.40"><button class="sm" data-act="w-range">${esc(t("ed.add"))}</button></div>
      <div class="wz-foot">${(draft.rooms || []).length ? `<label><input type="checkbox" data-k="wreplace" ${wiz.replace ? "checked" : ""}> ${esc(t("ed.wizReplace"))}</label>` : ""}<span class="grow"></span>
        <button class="sm" data-act="w-close">${esc(t("bd.cancel"))}</button><button class="primary" data-act="w-make" ${wiz.rows.some((r) => r.on) ? "" : "disabled"}>${esc(t("ed.wizMake", { n: wiz.rows.filter((r) => r.on).length }))}</button></div></div>`;
    void D;
  }
  function openWizard() {
    const rows = L().suggestions(data(), draft);
    wiz = { rows, replace: true };
    drawWizard();
    const first = $(".wz-name", el);
    if (first) first.focus();
  }

  // ------------------------------------------------------------ actions
  function newRoomId() { let n = 0; while (draft.rooms.some((r) => r.id === `r${n}`) || draft.floors.some((f) => f.id === `r${n}`)) n++; return `r${n}`; }
  function newFloorId() { let n = 0; while (draft.floors.some((f) => f.id === `f${n}`) || draft.rooms.some((r) => r.id === `f${n}`)) n++; return `f${n}`; }
  function roomAt(p) {
    return roomsHere().filter((r) => p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.d).sort((a, b) => a.w * a.d - b.w * b.d)[0] || null;
  }
  function grow(r) {                                   // une pièce qui dépasse : l'étage s'agrandit
    if (!draft.size) return;
    draft.size = [Math.min(4000, Math.max(draft.size[0], r.x + r.w + 40)), Math.min(4000, Math.max(draft.size[1], r.y + r.d + 40))];
  }
  function addRoom(at, extra) {
    const fr = (geo.fl.get(floor) || {}).freeRect || { x: 40, y: 40, w: 400, d: 300 };
    const w = (extra && extra.w) || 240, d = (extra && extra.d) || 160;
    const p = at || { x: fr.x + Math.min(fr.w, w + 40) / 2, y: fr.y + Math.min(fr.d, d + 40) / 2 };
    const r = Object.assign({ id: newRoomId(), floor, name: null, kind: "office", nets: [] }, extra || {}, { w, d,
      x: clamp(Math.round((p.x - w / 2) / 40) * 40, 0, Math.max(0, geo.W - w)), y: clamp(Math.round((p.y - d / 2) / 40) * 40, 20, Math.max(20, geo.D - d)) });
    draft.rooms.push(r); grow(r);
    room = r.id; sel = new Set();
    return r;
  }
  function dropDevices(ids, dxy, p) {
    const target = roomAt(p);
    ids.forEach((id) => {
      const q = geo.pos.get(id);
      if (!q || q.x == null) return;
      const nx = q.x + dxy[0], ny = q.y + dxy[1], w = where.get(id) || {};
      if (target) {
        if (w.room !== target.id) draft.room[id] = target.id;
        draft.spot[id] = [Math.round(clamp(nx - target.x, 12, target.w - 12)), Math.round(clamp(ny - target.y, 12, target.d - 12)), target.id];
      } else {
        draft.room[id] = ""; draft.place[id] = floor;
        draft.spot[id] = [Math.round(clamp(nx, 12, geo.W - 12)), Math.round(clamp(ny, 12, geo.D - 12)), floor];
      }
    });
  }
  function toRoom(ids, rid) {                          // choisi dans la liste : rangé automatiquement dans la pièce
    ids.forEach((id) => {
      delete draft.spot[id];
      if (rid === "__out") { draft.room[id] = ""; draft.place[id] = floor; return; }
      draft.room[id] = rid;
    });
  }
  function toAuto(ids) { ids.forEach((id) => { delete draft.room[id]; delete draft.place[id]; delete draft.spot[id]; }); }
  function deleteRoom(rid) {
    draft.rooms = draft.rooms.filter((r) => r.id !== rid);
    Object.keys(draft.room).forEach((k) => { if (draft.room[k] === rid) delete draft.room[k]; });
    Object.keys(draft.spot).forEach((k) => { if (draft.spot[k][2] === rid) delete draft.spot[k]; });
    if (room === rid) room = null;
  }
  function relevel(list) { const base = Math.min(...draft.floors.map((f) => f.level)); list.forEach((f, i) => { f.level = base + (list.length - 1 - i); }); }

  function onClick(e) {
    const b = e.target.closest("[data-act], [data-floor], [data-grid], [data-kind], [data-rule], [data-angle]");
    if (!b || !el.contains(b) || b.closest(".pl-svg")) return;
    if (b.dataset.floor && b.closest(".pl-tabs")) { floor = b.dataset.floor; sel = new Set(); room = null; vb = null; render(); return; }
    if (b.dataset.grid) { grid = b.dataset.grid; store.set("bld.grid", grid); renderTools(); drawCanvas(); return; }
    if (!edit) {
      if (b.dataset.act === "back") close(true);
      if (b.dataset.act === "edit") open({ floor, edit: true });
      return;
    }
    const a = b.dataset.act, r = room && draft.rooms.find((x) => x.id === room);
    if (b.dataset.kind && r) { snapshot(); r.kind = b.dataset.kind; changed(); return; }
    if (b.dataset.rule && r) { snapshot(); r.nets = r.nets.filter((n) => n !== b.dataset.rule); changed(); return; }
    if (b.dataset.angle) { snapshot(); draft.angle = +b.dataset.angle; inspector(); return; }
    switch (a) {
      case "undo": undo(true); break;
      case "redo": undo(false); break;
      case "save": save(); break;
      case "cancel": close(false); break;
      case "keep": sure = false; renderTools(); break;
      case "discard": close(true); break;
      case "wizard": openWizard(); break;
      case "addroom": snapshot(); addRoom(null); changed(); { const i = $("[data-k=rname]", el); if (i) i.focus(); } break;
      case "desel": sel = new Set(); room = null; drawCanvas(); drawSide(); break;
      case "rm-del": if (r) { snapshot(); deleteRoom(r.id); changed(); } break;
      case "rm-tidy": if (r) { snapshot(); Object.keys(draft.spot).forEach((k) => { if (draft.spot[k][2] === r.id) delete draft.spot[k]; }); changed(); } break;
      case "rm-fit": if (r) { snapshot(); [r.w, r.d] = L().fit(data().devices.filter((d) => (where.get(d.id) || {}).room === r.id)); grow(r); changed(); } break;
      case "rm-sel": if (r) { sel = new Set(data().devices.filter((d) => (where.get(d.id) || {}).room === r.id).map((d) => d.id)); room = null; drawCanvas(); drawSide(); } break;
      case "addrange": if (r) {
        const p = L().rule(`${$("[data-k=from]", el).value}-${$("[data-k=to]", el).value}`);
        if (!p) { App.toast(t("ed.badRange")); return; }
        snapshot(); if (!r.nets.includes(p.text)) r.nets.push(p.text); changed();
      } break;
      case "dev-auto": snapshot(); toAuto([...sel]); changed(); break;
      case "dev-sheet": App.openNode([...sel][0]); break;
      case "f-add": {
        snapshot();
        const top = Math.max(...draft.floors.map((f) => f.level));
        const f = { id: newFloorId(), name: null, use: null, kind: "offices", level: Math.min(60, top + 1), switches: [], nets: [], infra: false };
        draft.floors.push(f); floor = f.id; room = null; sel = new Set(); changed();
      } break;
      case "f-up": case "f-down": {
        snapshot();
        const list = sorted(), f = floorOf(floor), i = list.indexOf(f), j = a === "f-up" ? i - 1 : i + 1;
        if (j >= 0 && j < list.length) { [list[i], list[j]] = [list[j], list[i]]; relevel(list); }
        changed();
      } break;
      case "f-del": {
        const list = sorted(), f = floorOf(floor), i = list.indexOf(f), near = list[i + 1] || list[i - 1];
        if (!near) return;
        snapshot();
        near.switches.push(...f.switches); near.nets.push(...f.nets); near.infra = near.infra || f.infra;
        draft.rooms.forEach((x) => { if (x.floor === f.id) x.floor = near.id; });
        Object.keys(draft.place).forEach((k) => { if (draft.place[k] === f.id) draft.place[k] = near.id; });
        Object.keys(draft.spot).forEach((k) => { if (draft.spot[k][2] === f.id) delete draft.spot[k]; });
        draft.floors = draft.floors.filter((x) => x !== f); relevel(sorted());
        floor = near.id; changed();
      } break;
      case "auto-floors": snapshot(); draft.floors = (data().proposal || []).map((f) => Object.assign({}, f, { switches: [...f.switches], nets: [...f.nets] }));
        if (!draft.floors.length) return; draft.rooms = draft.rooms.filter((x) => draft.floors.some((f) => f.id === x.floor)); draft.place = {}; changed(); break;
      case "reset": reset(); break;
      case "w-close": wiz = null; drawWizard(); break;
      case "w-range": {
        const p = L().rule(`${$("[data-k=wfrom]", el).value}-${$("[data-k=wto]", el).value}`);
        if (!p) { App.toast(t("ed.badRange")); return; }
        const devs = data().devices.filter((d) => { const ip = L().ip4(d.ip); return ip != null && ip >= p.lo && ip <= p.hi; });
        const votes = new Map();
        devs.forEach((d) => { const f = (where.get(d.id) || {}).floor; if (f) votes.set(f, (votes.get(f) || 0) + 1); });
        const best = [...votes.entries()].sort((a, b2) => b2[1] - a[1])[0];
        wiz.rows.unshift({ floor: best ? best[0] : (floorOf(floor) || {}).id, kind: devs.length && devs.every(L().isInfra) ? "tech" : "office", nets: [p.text], devs, on: true, name: devs.length && devs.every(L().isInfra) ? t("bd.r.server") : "" });
        drawWizard();
      } break;
      case "w-make": {
        const list = wiz.rows.filter((x) => x.on);
        if (!list.length) return;
        snapshot();
        L().makeRooms(data(), draft, list, wiz.replace || !(draft.rooms || []).length);
        wiz = null; room = null; sel = new Set(); vb = null;
        changed();
        App.toast(t("ed.made", { n: list.length }));
      } break;
      default:
    }
  }
  function onChange(e) {
    if (!edit) return;
    const x = e.target, k = x.dataset.k, r = room && draft.rooms.find((y) => y.id === room);
    if (x.dataset.w) {
      const row = wiz && wiz.rows[+x.dataset.i];
      if (!row) return;
      if (x.dataset.w === "on") row.on = x.checked; else if (x.dataset.w === "name") row.name = x.value.trim(); else row[x.dataset.w] = x.value;
      if (x.dataset.w === "on") drawWizard();
      else { const b = $("[data-act=w-make]", el); if (b) b.disabled = !wiz.rows.some((y) => y.on); }
      return;
    }
    if (k === "wreplace") { wiz.replace = x.checked; return; }
    if (x.dataset.sw) {
      snapshot();
      draft.floors.forEach((f) => { f.switches = (f.switches || []).filter((s) => s !== x.dataset.sw); });
      const f = draft.floors.find((y) => y.id === x.value);
      if (f) f.switches.push(x.dataset.sw);
      changed(); return;
    }
    if (k === "sizeW" || k === "sizeD") {
      const mW = Math.max(200, ...draft.rooms.map((y) => y.x + y.w)), mD = Math.max(200, ...draft.rooms.map((y) => y.y + y.d));
      const W = clamp(Math.round(+$("[data-k=sizeW]", el).value || 0) * L().UNIT, mW, 4000), Dp = clamp(Math.round(+$("[data-k=sizeD]", el).value || 0) * L().UNIT, mD, 4000);
      snapshot(); draft.size = [W, Dp]; vb = null; changed(); return;
    }
    if (k === "rname" && r) { snapshot(); r.name = x.value.trim().slice(0, 40) || null; changed(); return; }
    if (k === "rfloor" && r) {
      snapshot(); r.floor = x.value;
      Object.keys(draft.place).forEach((id) => { if (draft.room[id] === r.id) delete draft.place[id]; });
      floor = r.floor; changed(); return;
    }
    if (k === "addnet" && r && x.value) { snapshot(); if (!r.nets.includes(x.value)) r.nets.push(x.value); changed(); return; }
    if (k === "droom" && x.value) { snapshot(); toRoom([...sel], x.value); changed(); return; }
    if (k === "dfloor") {
      snapshot();
      [...sel].forEach((id) => { draft.place[id] = x.value; delete draft.spot[id]; if (draft.room[id] && (draft.rooms.find((y) => y.id === draft.room[id]) || {}).floor !== x.value) delete draft.room[id]; });
      floor = x.value; changed(); return;
    }
    const f = floorOf(floor);
    if (k === "fname" && f) { snapshot(); f.name = x.value.trim().slice(0, 40) || null; changed(); return; }
    if (k === "fuse" && f) { snapshot(); f.use = x.value.trim().slice(0, 40) || null; changed(); }
  }

  // ------------------------------------------------------------ souris et doigt sur le plan
  function pt(e) {
    const s = $("#pl-svg", el), m = s && s.getScreenCTM();
    if (!m) return { x: 0, y: 0 };
    const q = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return { x: q.x, y: q.y };
  }
  function overCanvas(e) {
    const s = $("#pl-svg", el);
    if (!s) return false;
    const r = s.getBoundingClientRect(), top = document.elementFromPoint(e.clientX, e.clientY);
    return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom && (!top || !top.closest(".pl-pal, .pl-insp, .pl-tools, .pl-head, .pl-wiz"));
  }
  function onDown(e) {
    if (!isOpen() || wiz) return;
    const item = e.target.closest(".pal-item");
    if (item && edit) { e.preventDefault(); act = { type: "pal", net: item.dataset.net || null, dev: item.dataset.dev || null, label: item.dataset.label, x0: e.clientX, y0: e.clientY, moved: false }; return; }
    const s = e.target.closest("#pl-svg");
    if (!s || (e.pointerType === "mouse" && e.button !== 0 && e.button !== 1)) return;
    const p = pt(e);
    s.setPointerCapture(e.pointerId);
    if (!edit || e.button === 1 || space) { act = { type: "pan", x0: e.clientX, y0: e.clientY, vb: (vb || fitBox()).slice(), target: e.target, moved: false }; return; }
    const h = e.target.closest("[data-h]"), dev = e.target.closest(".pl-dev"), tab = e.target.closest("[data-room-head]"), rm = e.target.closest(".pl-room");
    if (h) {
      const r = draft.rooms.find((x) => x.id === room);
      snapshot();
      act = h.dataset.h === "size" ? { type: "size", p0: p, s0: [geo.W, geo.D], moved: false } : { type: "resize", h: h.dataset.h, p0: p, r0: Object.assign({}, r), id: r.id, moved: false };
      return;
    }
    if (dev) {
      const id = dev.dataset.id;
      if (e.shiftKey || e.ctrlKey || e.metaKey) { if (sel.has(id)) sel.delete(id); else sel.add(id); room = null; drawCanvas(); drawSide(); return; }
      if (!sel.has(id)) { sel = new Set([id]); room = null; }
      act = { type: "move", p0: p, ids: [...sel], moved: false, d: [0, 0] };
      return;
    }
    if (tab) {
      const r = draft.rooms.find((x) => x.id === tab.dataset.roomHead);
      room = r.id; sel = new Set();
      snapshot();
      act = { type: "room", p0: p, r0: { x: r.x, y: r.y }, id: r.id, moved: false };
      drawCanvas(); drawSide();
      return;
    }
    act = { type: "band", p0: p, p1: p, room: rm ? rm.dataset.room : null, add: e.shiftKey, moved: false };
  }
  function onMove(e) {
    if (!act) return;
    if (act.type === "pal") {
      if (!act.moved && Math.hypot(e.clientX - act.x0, e.clientY - act.y0) < 5) return;
      if (!act.moved) { act.moved = true; act.ghost = document.createElement("div"); act.ghost.className = "pl-ghost"; act.ghost.textContent = act.label || ""; document.body.appendChild(act.ghost); }
      act.ghost.style.left = `${e.clientX + 14}px`; act.ghost.style.top = `${e.clientY + 10}px`;
      const over = overCanvas(e), r = over ? roomAt(pt(e)) : null;
      act.ghost.classList.toggle("off", !over);
      hilite(r ? r.id : null);
      return;
    }
    if (act.type === "pan") {
      const dx = e.clientX - act.x0, dy = e.clientY - act.y0;
      if (!act.moved && Math.hypot(dx, dy) < 6) return;
      act.moved = true;
      const s = $("#pl-svg", el), r = s.getBoundingClientRect(), k = Math.max(act.vb[2] / r.width, act.vb[3] / r.height);
      vb = [act.vb[0] - dx * k, act.vb[1] - dy * k, act.vb[2], act.vb[3]];
      s.setAttribute("viewBox", vb.map((x) => x.toFixed(1)).join(" "));
      return;
    }
    const p = pt(e), dx = p.x - act.p0.x, dy = p.y - act.p0.y;
    if (!act.moved && Math.hypot(dx, dy) * scale() < 4) return;
    act.moved = true;
    if (act.type === "move") {
      act.d = [snap(dx), snap(dy)];
      act.ids.forEach((id) => {
        const g = $(`#pl-svg .pl-dev[data-id="${CSS.escape(id)}"]`, el), q = geo.pos.get(id);
        if (g && q && q.x != null) { g.setAttribute("transform", `translate(${(q.x + act.d[0]).toFixed(1)},${(q.y + act.d[1]).toFixed(1)})`); g.classList.add("ghost"); }
      });
      const r = roomAt(p);
      hilite(r ? r.id : "__floor");
      return;
    }
    if (act.type === "room") {
      const r = draft.rooms.find((x) => x.id === act.id);
      r.x = clamp(snap(act.r0.x + dx), 0, Math.max(0, geo.W - r.w)); r.y = clamp(snap(act.r0.y + dy), 20, Math.max(20, geo.D - r.d));
      live();
      return;
    }
    if (act.type === "resize") {
      const r = draft.rooms.find((x) => x.id === act.id), o = act.r0, min = 80;
      let x0 = o.x, y0 = o.y, x1 = o.x + o.w, y1 = o.y + o.d;
      if (act.h.includes("w")) x0 = clamp(snap(o.x + dx), 0, x1 - min); else x1 = clamp(snap(x1 + dx), x0 + min, 4000);
      if (act.h.includes("n")) y0 = clamp(snap(o.y + dy), 0, y1 - min); else y1 = clamp(snap(y1 + dy), y0 + min, 4000);
      Object.assign(r, { x: x0, y: y0, w: x1 - x0, d: y1 - y0 });
      grow(r); live();
      return;
    }
    if (act.type === "size") {
      const mW = Math.max(200, ...draft.rooms.map((y) => y.x + y.w)), mD = Math.max(200, ...draft.rooms.map((y) => y.y + y.d));
      draft.size = [clamp(snap(act.s0[0] + dx, 40), mW, 4000), clamp(snap(act.s0[1] + dy, 40), mD, 4000)];
      live();
      return;
    }
    if (act.type === "band") { act.p1 = p; drawCanvas(); }
  }
  let liveT = 0;
  function live() { if (liveT) return; liveT = requestAnimationFrame(() => { liveT = 0; compute(); drawCanvas(); }); }
  function hilite(rid) {
    if (drop === rid) return;
    drop = rid;
    $$("#pl-svg .pl-room", el).forEach((g) => g.classList.toggle("drop", g.dataset.room === rid));
    const s = $("#pl-svg", el);
    if (s) s.classList.toggle("drop-floor", rid === "__floor");
  }
  function onUp(e) {
    if (!act) return;
    const a = act;
    act = null;
    hilite(null);
    if (a.type === "pal") {
      if (a.ghost) a.ghost.remove();
      if (!a.moved) {                                // un clic : on sélectionne ce réseau (ou cet équipement) sur l'étage
        const ids = a.net ? data().devices.filter((d) => d.net === a.net && (where.get(d.id) || {}).floor === floor).map((d) => d.id) : [a.dev].filter((id) => (where.get(id) || {}).floor === floor);
        if (ids.length) { sel = new Set(ids); room = null; drawCanvas(); drawSide(); }
        return;
      }
      if (!overCanvas(e)) return;
      const p = pt(e), target = roomAt(p);
      snapshot();
      if (a.net) {
        if (target) { if (!target.nets.includes(a.net)) target.nets.push(a.net); room = target.id; sel = new Set(); }
        else {
          const devs = data().devices.filter((d) => d.net === a.net && !L().GEAR.has(d.role) && [floor, null].includes((where.get(d.id) || {}).floor));
          const [w, d] = L().fit(devs), infra = devs.length && devs.every(L().isInfra);
          addRoom(p, { name: ((data().netnames || {})[a.net] || "").slice(0, 40) || null, kind: infra ? "tech" : "office", nets: [a.net], w, d });
        }
      } else if (a.dev) {
        const q = geo.pos.get(a.dev);
        if (target) { draft.room[a.dev] = target.id; draft.spot[a.dev] = [Math.round(clamp(p.x - target.x, 12, target.w - 12)), Math.round(clamp(p.y - target.y, 12, target.d - 12)), target.id]; }
        else { draft.room[a.dev] = ""; draft.place[a.dev] = floor; draft.spot[a.dev] = [Math.round(clamp(p.x, 12, geo.W - 12)), Math.round(clamp(p.y, 12, geo.D - 12)), floor]; }
        sel = new Set([a.dev]); room = null;
        void q;
      }
      changed();
      return;
    }
    if (a.type === "pan") {
      if (a.moved) return;
      const g = a.target.closest(".pl-dev");
      if (g) App.openNode(g.dataset.id);
      return;
    }
    if (a.type === "move") {
      if (!a.moved) { drawCanvas(); drawSide(); return; }
      snapshot();
      dropDevices(a.ids, a.d, pt(e));
      changed();
      return;
    }
    if (a.type === "room" || a.type === "resize" || a.type === "size") {
      if (!a.moved) { hist.pop(); drawCanvas(); drawSide(); return; }
      changed();
      return;
    }
    if (a.type === "band") {
      if (!a.moved) { sel = new Set(); room = a.room || null; drawCanvas(); drawSide(); return; }
      const x0 = Math.min(a.p0.x, a.p1.x), x1 = Math.max(a.p0.x, a.p1.x), y0 = Math.min(a.p0.y, a.p1.y), y1 = Math.max(a.p0.y, a.p1.y);
      const ids = ((geo.fl.get(floor) || {}).devs || []).filter((d) => { const q = geo.pos.get(d.id); return q && q.x >= x0 && q.x <= x1 && q.y >= y0 && q.y <= y1; }).map((d) => d.id);
      sel = a.add ? new Set([...sel, ...ids]) : new Set(ids);
      room = null; drawCanvas(); drawSide();
    }
  }
  function onDbl(e) {
    const g = e.target.closest("#pl-svg .pl-dev");
    if (g) App.openNode(g.dataset.id);
  }
  function onWheel(e) {
    const s = e.target.closest("#pl-svg");
    if (!s) return;
    e.preventDefault();
    const v = (vb || fitBox()).slice(), p = pt(e), f = Math.exp(clamp(e.deltaY, -60, 60) * (e.ctrlKey ? 0.012 : 0.004)), fb = fitBox();
    const w = clamp(v[2] * f, fb[2] / 8, fb[2] * 1.5), k = w / v[2];
    vb = [p.x - (p.x - v[0]) * k, p.y - (p.y - v[1]) * k, w, v[3] * k];
    drawCanvas();
  }
  let drawerOpen = false;                     // Échap ferme d'abord la fiche ouverte par-dessus, pas le plan
  function onKey(e) {
    if (!isOpen()) return;
    if (e.key === " " && edit && !/INPUT|SELECT|TEXTAREA/.test((document.activeElement || {}).tagName || "")) { space = e.type === "keydown"; if (space) e.preventDefault(); return; }
    if (e.type !== "keydown") return;
    if (e.key === "Escape") {
      if (drawerOpen) return;
      if (wiz) { wiz = null; drawWizard(); return; }
      if (sel.size || room) { sel = new Set(); room = null; drawCanvas(); drawSide(); return; }
      if (!edit) close(true);
      return;
    }
    if (!edit || /INPUT|SELECT|TEXTAREA/.test((document.activeElement || {}).tagName || "") || wiz) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); undo(!e.shiftKey); return; }
    if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); undo(false); return; }
    if (mod && e.key.toLowerCase() === "a") { e.preventDefault(); sel = new Set(((geo.fl.get(floor) || {}).devs || []).map((d) => d.id)); room = null; drawCanvas(); drawSide(); return; }
    if (e.key === "Delete" || e.key === "Backspace") {
      if (room) { snapshot(); deleteRoom(room); changed(); } else if (sel.size) { snapshot(); toAuto([...sel]); changed(); }
      e.preventDefault(); return;
    }
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (arrows) {
      e.preventDefault();
      const s = stepU() * (e.shiftKey ? 4 : 1);
      snapshot();
      if (room) {
        const r = draft.rooms.find((x) => x.id === room);
        r.x = clamp(r.x + arrows[0] * s, 0, Math.max(0, geo.W - r.w)); r.y = clamp(r.y + arrows[1] * s, 20, Math.max(20, geo.D - r.d));
      } else if (sel.size) {
        const ids = [...sel], q = geo.pos.get(ids[0]);
        if (q && q.x != null) dropDevices(ids, [arrows[0] * s, arrows[1] * s], { x: q.x + arrows[0] * s, y: q.y + arrows[1] * s });
      } else { hist.pop(); return; }
      changed();
    }
  }

  // ------------------------------------------------------------ enregistrer, revenir à la proposition
  async function save() {
    if (busy || !draft) return;
    busy = true; renderTools();
    try {
      const v = await App.post("api/building", Object.assign({ site: data().site }, body()));
      busy = false; close(true);
      L().saved(v);
      App.toast(t("bd.saved"));
    } catch (e) { busy = false; renderTools(); App.toast(`${t("bd.saveErr")}${e && e.message ? ` (${e.message})` : ""}`); }
  }
  async function reset() {
    try {
      const v = await App.post("api/building", { site: data().site, reset: true });
      close(true); L().saved(v); App.toast(t("bd.resetDone"));
    } catch (e) { App.toast(t("bd.saveErr")); }
  }

  let bound = false;
  function bind() {
    el.addEventListener("click", onClick);
    el.addEventListener("change", onChange);
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("dblclick", onDbl);
    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("input[data-k=from], input[data-k=to]")) { const b = $("[data-act=addrange]", el); if (b) b.click(); } });
    if (bound) return;
    bound = true;
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", () => { if (act && act.ghost) act.ghost.remove(); act = null; hilite(null); if (isOpen()) drawCanvas(); });
    document.addEventListener("keydown", (e) => { const d = document.getElementById("drawer"); drawerOpen = !!d && !d.classList.contains("hidden"); }, true);
    document.addEventListener("keydown", onKey);
    document.addEventListener("keyup", onKey);
    window.addEventListener("resize", () => { if (isOpen()) drawCanvas(); });
  }

  return { open, close, isOpen, editing, refresh };
})();
