/* Vue Bâtiment (bêta) : chaque bâtiment en 3D isométrique (SVG pur, sans bibliothèque 3D), étage par étage, pièce
   par pièce. Les équipements sont de vrais petits objets : bureau avec écran, tour et chaise, baie de switch, armoire
   de serveurs, imprimante, borne Wi-Fi... Une pièce rassemble les équipements de son étage qui sont dans ses réseaux
   (« le VLAN 50, c'est l'administratif ») ; le local technique accueille switchs, pare-feu et serveurs.
   Ici : la vue 3D, et ce qu'elle partage avec le plan vu de dessus (plan.js). Rien n'est jamais modifié sur le réseau. */
"use strict";
const Building = (() => {
  const { esc, $, $$, fmt, store, roleIcon } = App;
  const C30 = Math.cos(Math.PI / 6), S30 = 0.5;
  const EDGE = new Set(["firewall", "router", "gateway"]), SWITCHY = new Set(["switch", "network"]);
  const GEAR = new Set([...EDGE, ...SWITCHY]);
  const USERS = new Set(["workstations", "phones", "printers", "cameras", "mobile", "other"]);
  const ROOM_KINDS = ["office", "open", "meeting", "tech"];
  const UNIT = 40;                                  // unités du dessin par mètre
  const WALL = 78, PART = 30, CURB = 5, PAD = 20;   // murs du bâtiment, cloisons des pièces, plinthes côté vue, marge
  const fxOn = () => (typeof Look === "undefined" || Look.fx()) && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const natural = (a, b) => String(a.name || a.id).localeCompare(String(b.name || b.id), I18n.locale, { numeric: true });
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const up = (v, s = UNIT) => Math.ceil(v / s - 1e-6) * s;

  let root = null, D = null, P = null, WH = null, G = null, sig = "", site = "", risen = false;
  let phi = store.get("bld.angle", null), anim = 0, VB = null, FIT = null, sel = null, cardFor = null, focus = null, zt = 0, zoomed = false;

  // ------------------------------------------------------------ textes
  function levelName(f) {
    if (f.name) return f.name;
    if (f.level === 0) return t("bd.ground");
    return f.level < 0 ? t(f.level === -1 ? "bd.basement" : "bd.basementN", { n: -f.level }) : t("bd.floorN", { n: f.level });
  }
  const useText = (f) => f.use || (f.kind === "servers" ? t("bd.servers") : f.kind === "offices" ? t("bd.offices") : "");
  function countText(c) {
    c = c || {};
    return c.postes ? t("bd.postes", { n: c.postes }) : t("bd.devices", { n: c.total || 0 });
  }
  const subText = (f) => [useText(f), countText(f.count)].filter(Boolean).join(" · ");
  const portTxt = (p) => (p ? t("bd.port", { p: String(p).split("/").pop() }) : "");
  const roomName = (r) => r.name || t(`bd.k.${r.kind || "office"}`);
  const LABEL = (d) => (d.alarm === "down" ? t("status.down") : d.alarm === "warning" ? t("status.warning") : App.LABELS[d.status] || "");

  // ------------------------------------------------------------ ce que chaque équipement devient en 3D
  function kindOf(d) {
    if (SWITCHY.has(d.role)) return "switch";
    if (EDGE.has(d.role)) return "edge";
    if (d.role === "nas") return "nas";
    if (d.cat === "servers") return "rack";
    if (d.cat === "workstations") return "desk";
    if (d.role === "printer") return "printer";
    if (d.role === "wifi") return "ap";
    if (d.role === "phone") return "phone";
    if (d.role === "camera") return "camera";
    if (d.role === "mobile") return "mobile";
    return "box";
  }
  const isUser = (d) => USERS.has(d.cat) && !SWITCHY.has(d.role);
  const isInfra = (d) => d.cat === "servers" || EDGE.has(d.role);
  // la place de chaque objet au sol, allée comprise
  const SLOT = { switch: [72, 60], edge: [72, 60], rack: [60, 76], nas: [48, 56], desk: [76, 84], printer: [64, 76],
    ap: [44, 44], phone: [36, 36], camera: [40, 40], mobile: [36, 36], box: [44, 44] };
  const ORDER = [["switch", "edge"], ["rack", "nas"], ["desk"], ["printer"], ["ap", "phone", "camera", "mobile", "box"]];
  const stClass = (d) => (d.alarm === "down" ? "st-down" : d.alarm === "warning" ? "st-warn" : ["absent", "off"].includes(d.status) ? "st-off" : "");

  // ------------------------------------------------------------ adresses : réseaux (10.10.50.0/24) et plages (10.10.0.10-10.10.0.40)
  function ip4(s) {
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(String(s || "").trim());
    if (!m) return null;
    const o = m.slice(1).map(Number);
    return o.some((x) => x > 255) ? null : o[0] * 16777216 + o[1] * 65536 + o[2] * 256 + o[3];
  }
  const str4 = (n) => [Math.floor(n / 16777216) % 256, Math.floor(n / 65536) % 256, Math.floor(n / 256) % 256, n % 256].join(".");
  function rule(s) {
    const v = String(s || "").replace(/\s+/g, "").replace(/[–—]/g, "-");
    let m = /^([\d.]+)\/(\d{1,2})$/.exec(v);
    if (m) {
      const a = ip4(m[1]), n = +m[2];
      if (a == null || n > 32) return null;
      const size = 2 ** (32 - n), lo = Math.floor(a / size) * size;
      return { text: `${str4(lo)}/${n}`, lo, hi: lo + size - 1, range: false };
    }
    m = /^([\d.]+)-([\d.]+)$/.exec(v);
    if (!m) return null;
    const a = ip4(m[1]), b = ip4(m[2]);
    return a == null || b == null || a > b ? null : { text: `${str4(a)}-${str4(b)}`, lo: a, hi: b, range: true };
  }

  // ------------------------------------------------------------ où va chaque équipement : même règle que building.py
  function locate(data, plan) {
    const floors = plan.floors || [], fids = new Set(floors.map((f) => f.id));
    const swIds = new Set(data.devices.filter((d) => SWITCHY.has(d.role)).map((d) => d.id)), ofSw = {}, ofNet = {};
    floors.forEach((f) => {
      (f.switches || []).forEach((s) => { if (swIds.has(s) && !(s in ofSw)) ofSw[s] = f.id; });
      (f.nets || []).forEach((n) => { if (!(n in ofNet)) ofNet[n] = f.id; });
    });
    const infraF = (floors.find((f) => f.infra) || {}).id || null, single = floors.length === 1 ? floors[0].id : null;
    const place = plan.place || {}, manual = plan.room || {};
    const rooms = (plan.rooms || []).filter((r) => fids.has(r.floor)), rf = new Map(rooms.map((r) => [r.id, r.floor]));
    const rules = [], tech = {};
    rooms.forEach((r) => {
      if (r.kind === "tech" && !(r.floor in tech)) tech[r.floor] = r.id;
      (r.nets || []).forEach((x) => { const p = rule(x); if (p) rules.push([p.hi - p.lo, p.range, p.lo, p.hi, r]); });
    });
    const byId = new Map(data.devices.map((d) => [d.id, d])), users = {};
    data.devices.forEach((d) => { if (d.sw && isUser(d)) users[d.sw] = (users[d.sw] || 0) + 1; });
    const serves = (id) => (users[id] || 0) >= 4;
    const walk = (d) => {
      if (ofSw[d.id]) return ofSw[d.id];
      if (SWITCHY.has(d.role) && serves(d.id)) return false;
      for (let p = d.sw, hops = 0; p && hops < 64; p = (byId.get(p) || {}).sw, hops++) {
        if (ofSw[p]) return ofSw[p];
        if (serves(p)) return false;
      }
      return null;
    };
    const match = (d, fid, ranges) => {
      const ip = ip4(d.ip);
      if (ip == null) return null;
      const only = ranges || GEAR.has(d.role);
      let best = null;
      for (const [size, range, lo, hi, r] of rules) {
        if ((fid && r.floor !== fid) || ip < lo || ip > hi || (only && !range)) continue;
        if (!best || size < best[0]) best = [size, r];
      }
      return best ? best[1] : null;
    };
    // switchs, pare-feu et serveurs : au local technique de l'étage, sauf si une plage d'adresses les envoie ailleurs
    const roomIn = (d, fid) => {
      if (GEAR.has(d.role) || isInfra(d)) { const r = match(d, fid, true); if (r) return r.id; if (tech[fid]) return tech[fid]; }
      const r = match(d, fid);
      return r ? r.id : null;
    };
    const out = new Map();
    for (const d of data.devices) {
      if (rf.has(manual[d.id])) { out.set(d.id, { floor: rf.get(manual[d.id]), room: manual[d.id] }); continue; }
      let fid = fids.has(place[d.id]) ? place[d.id] : walk(d);
      if (fid === false) { out.set(d.id, { floor: null, room: null }); continue; }
      if (manual[d.id] === "") { out.set(d.id, { floor: fid || (isInfra(d) && infraF ? infraF : ofNet[d.net] || single) || null, room: null }); continue; }   // sorti des pièces à la main
      if (fid) { out.set(d.id, { floor: fid, room: roomIn(d, fid) }); continue; }
      const r = match(d, null);
      if (r) { out.set(d.id, { floor: r.floor, room: r.id }); continue; }
      fid = isInfra(d) && infraF ? infraF : ofNet[d.net] || single;
      out.set(d.id, { floor: fid || null, room: fid ? roomIn(d, fid) : null });
    }
    return out;
  }
  function counts(data, where, floorId, roomId) {
    const c = { total: 0, postes: 0, down: 0, warning: 0 };
    data.devices.forEach((d) => {
      const w = where.get(d.id);
      if (!w || w.floor !== floorId || (roomId !== undefined && w.room !== roomId)) return;
      c.total++;
      if (d.cat === "workstations") c.postes++;
      if (["down", "critical"].includes(d.status)) c.down++;
      if (d.status === "warning") c.warning++;
    });
    return c;
  }

  // ------------------------------------------------------------ rangement : des rangées de bureaux, les baies ensemble
  function rows(devs) {
    const g = ORDER.map(() => []);
    devs.forEach((d) => { const k = kindOf(d); g[ORDER.findIndex((o) => o.includes(k))].push(d); });
    g.forEach((a) => a.sort(natural));
    return g;
  }
  function flow(devs, innerW, x0, y0, pos) {
    let x = 0, y = 0, rowH = 0, maxW = 0;
    for (const g of rows(devs)) {
      if (!g.length) continue;
      if (x > 0) { y += rowH; x = 0; rowH = 0; }            // chaque sorte d'objet commence sa rangée
      for (const d of g) {
        const [w, h] = SLOT[kindOf(d)];
        if (x > 0 && x + w > innerW + 0.5) { y += rowH; x = 0; rowH = 0; }
        if (pos) pos.set(d.id, { x: x0 + x + w / 2, y: y0 + y + h / 2 });
        x += w; rowH = Math.max(rowH, h); maxW = Math.max(maxW, x);
      }
    }
    return { w: maxW, h: y + rowH };
  }
  // la place qu'il faut à un groupe d'équipements (les téléphones posés sur les bureaux n'en prennent pas)
  function fit(devs, aspect = 1.6) {
    const desks = devs.filter((d) => kindOf(d) === "desk").length;
    let phones = 0;
    const need = devs.filter((d) => !(kindOf(d) === "phone" && phones++ < desks));
    if (!need.length) return [160, 120];
    const area = need.reduce((a, d) => { const [w, h] = SLOT[kindOf(d)]; return a + w * h; }, 0);
    const widest = Math.max(...need.map((d) => SLOT[kindOf(d)][0]));
    const f = flow(need, Math.max(widest, Math.sqrt(area * aspect)), 0, 0, null);
    return [Math.max(160, up(f.w + 2 * PAD)), Math.max(120, up(f.h + 2 * PAD))];
  }
  function arrange(devs, rect, ctx, origin, spots, pos, desks) {
    const dk = devs.filter((d) => kindOf(d) === "desk").sort(natural), ph = devs.filter((d) => kindOf(d) === "phone").sort(natural);
    const onDesk = new Map();
    ph.slice(0, dk.length).forEach((p, i) => onDesk.set(p.id, dk[i].id));
    const fixed = (d) => spots[d.id] && spots[d.id][2] === ctx;
    flow(devs.filter((d) => !onDesk.has(d.id) && !fixed(d)), rect.w - 2 * PAD, rect.x + PAD, rect.y + PAD, pos);
    devs.forEach((d) => {
      if (!fixed(d) || onDesk.has(d.id)) return;
      const s = spots[d.id];
      pos.set(d.id, { x: origin.x + clamp(s[0], 0, origin.w), y: origin.y + clamp(s[1], 0, origin.d), manual: true });
    });
    onDesk.forEach((deskId, pid) => { pos.set(pid, { desk: deskId }); });
    const taken = new Set(onDesk.values());
    dk.forEach((d) => desks.push({ id: d.id, phone: taken.has(d.id) }));
    return ph.filter((p) => !onDesk.has(p.id));
  }
  // le plus grand rectangle libre d'un étage, hors des pièces
  function freeRect(W, Dp, rooms) {
    if (!rooms.length) return { x: 0, y: 0, w: W, d: Dp };
    const c = 20, cols = Math.max(1, Math.floor(W / c)), nrows = Math.max(1, Math.floor(Dp / c));
    const busy = new Uint8Array(cols * nrows);
    rooms.forEach((r) => {
      const x0 = Math.max(0, Math.floor(r.x / c) - 1), x1 = Math.min(cols, Math.ceil((r.x + r.w) / c) + 1);
      const y0 = Math.max(0, Math.floor(r.y / c) - 1), y1 = Math.min(nrows, Math.ceil((r.y + r.d) / c) + 1);
      for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) busy[y * cols + x] = 1;
    });
    const hgt = new Int32Array(cols);
    let best = { a: 0 };
    for (let y = 0; y < nrows; y++) {
      for (let x = 0; x < cols; x++) hgt[x] = busy[y * cols + x] ? 0 : hgt[x] + 1;
      const st = [];
      for (let x = 0; x <= cols; x++) {
        const h = x < cols ? hgt[x] : 0;
        let start = x;
        while (st.length && st[st.length - 1][1] >= h) {
          const [sx, sh] = st.pop(), a = sh * (x - sx);
          if (a > best.a) best = { a, x: sx, y: y - sh + 1, w: x - sx, h: sh };
          start = sx;
        }
        st.push([start, h]);
      }
    }
    return best.a >= 16 ? { x: best.x * c, y: best.y * c, w: best.w * c, d: best.h * c } : { x: 0, y: 0, w: W, d: Dp };
  }
  // le dessin d'un bâtiment : sa taille, ses pièces, la place de chaque équipement
  function layout(data, plan, where) {
    const floors = [...plan.floors].sort((a, b) => a.level - b.level);
    const fl = new Map(floors.map((f) => [f.id, { f, rooms: [], byRoom: new Map(), devs: [], free: [] }]));
    (plan.rooms || []).forEach((r) => { const x = fl.get(r.floor); if (x) { x.rooms.push(r); x.byRoom.set(r.id, []); } });
    data.devices.forEach((d) => {
      const w = where.get(d.id), x = w && w.floor && fl.get(w.floor);
      if (!x) return;
      x.devs.push(d);
      if (w.room && x.byRoom.has(w.room)) x.byRoom.get(w.room).push(d); else x.free.push(d);
    });
    let W = 0, Dp = 0;
    for (const x of fl.values()) {
      const [fw, fd] = x.free.length ? fit(x.free) : [0, 0];
      if (x.rooms.length) {
        W = Math.max(W, ...x.rooms.map((r) => r.x + r.w + 40), fw + 80);
        Dp = Math.max(Dp, ...x.rooms.map((r) => r.y + r.d + 40 + (x.free.length ? fd + 40 : 0)));
      } else { W = Math.max(W, fw + 80); Dp = Math.max(Dp, fd + 80); }
    }
    W = Math.max(480, W); Dp = Math.max(320, Dp);
    if (W > 2.4 * Dp) Dp = W / 2.4;
    if (Dp > 1.3 * W) W = Dp / 1.3;
    W = up(W); Dp = up(Dp);
    if (plan.size) [W, Dp] = plan.size;
    const pos = new Map(), spots = plan.spot || {};
    for (const x of fl.values()) {
      const desks = [];
      let loose = [];
      x.rooms.forEach((r) => { loose = loose.concat(arrange(x.byRoom.get(r.id), r, r.id, r, spots, pos, desks)); });
      x.freeRect = freeRect(W, Dp, x.rooms);
      loose = loose.concat(arrange(x.free, x.freeRect, x.f.id, { x: 0, y: 0, w: W, d: Dp }, spots, pos, desks));
      // un téléphone sans bureau dans sa pièce : sur un bureau de l'étage qui n'en a pas
      const empty = desks.filter((k) => !k.phone);
      loose.forEach((p, i) => { if (empty[i] && !(spots[p.id] && pos.get(p.id) && pos.get(p.id).manual)) pos.set(p.id, { desk: empty[i].id }); });
    }
    pos.forEach((p) => { if (p.desk) { const q = pos.get(p.desk); if (q) Object.assign(p, { x: q.x - 28, y: q.y - 6 }); } });
    const n = floors.length;
    const gapZ = Math.max(WALL + 110, Math.min(460, (W + Dp) * (n <= 2 ? 0.36 : n === 3 ? 0.31 : n <= 6 ? 0.26 : 0.21)));
    return { floors, fl, W, D: Dp, gapZ, pos, detail: data.devices.length <= 500, fs: 1 };
  }

  // ------------------------------------------------------------ pièces proposées : une par réseau et par étage, le local technique
  function suggestions(data, plan) {
    const where = locate(data, Object.assign({}, plan, { rooms: [], room: {} }));
    const out = [], byFloor = new Map(plan.floors.map((f) => [f.id, []]));
    data.devices.forEach((d) => { const w = where.get(d.id); if (w && w.floor && byFloor.has(w.floor)) byFloor.get(w.floor).push(d); });
    const floors = [...plan.floors].sort((a, b) => a.level - b.level);
    for (const f of floors) {
      const devs = byFloor.get(f.id), tech = devs.filter((d) => GEAR.has(d.role) || isInfra(d));
      if (tech.length) out.push({ floor: f.id, kind: "tech", nets: [], devs: tech, main: !!f.infra || tech.some(isInfra), on: true });
      const nets = new Map();
      devs.filter((d) => !tech.includes(d)).forEach((d) => { if (d.net) { if (!nets.has(d.net)) nets.set(d.net, []); nets.get(d.net).push(d); } });
      [...nets.keys()].sort((a, b) => a.localeCompare(b, "en", { numeric: true })).forEach((net) => {
        const list = nets.get(net), phones = list.filter((d) => kindOf(d) === "phone").length;
        const people = list.filter((d) => ["desk", "printer", "phone", "mobile"].includes(kindOf(d))).length;   // une borne seule ne fait pas un bureau
        out.push({ floor: f.id, kind: "office", nets: [net], devs: list, on: people >= 2 && phones < list.length * 0.8, phones: phones >= list.length * 0.8 });
      });
    }
    // vus sans étage (pas de switch connu) : par réseau, sur le plus bas étage de bureaux
    const floorless = new Map();
    data.devices.forEach((d) => { const w = where.get(d.id); if ((!w || !w.floor) && d.net && !GEAR.has(d.role)) { if (!floorless.has(d.net)) floorless.set(d.net, []); floorless.get(d.net).push(d); } });
    const office = floors.find((f) => !f.infra) || floors[0];
    floorless.forEach((list, net) => {
      if (!office) return;
      const same = out.find((r) => r.floor === office.id && r.kind === "office" && r.nets[0] === net);
      if (same) same.devs = same.devs.concat(list);
      else out.push({ floor: office.id, kind: list.every(isInfra) ? "tech" : "office", nets: [net], devs: list, on: true });
    });
    // le nom d'un réseau nomme sa pièce quand il y a plusieurs réseaux de bureaux ; un seul réseau : « Bureaux »
    const many = new Set(out.filter((r) => r.kind === "office" && r.on).map((r) => r.nets[0])).size > 1;
    out.forEach((r) => { r.name = r.kind === "tech" ? t(r.main ? "bd.r.server" : "bd.r.closet") : (many && (data.netnames || {})[r.nets[0]]) || null; });
    const offices = new Map();
    out.forEach((r) => { if (r.kind === "office" && !r.name) offices.set(r.floor, (offices.get(r.floor) || 0) + 1); });
    out.forEach((r) => { if (r.kind === "office" && !r.name) r.name = offices.get(r.floor) > 1 ? `${t("bd.r.offices")} ${r.nets[0]}` : t("bd.r.offices"); });
    return out;
  }
  // créer les pièces demandées, à la taille de ce qu'elles contiennent, rangées étage par étage
  function makeRooms(data, plan, list, replace) {
    if (replace) { plan.rooms = []; plan.room = {}; plan.spot = {}; }
    plan.rooms = plan.rooms || [];
    let n = 0;
    const id = () => { while (plan.rooms.some((r) => r.id === `r${n}`) || plan.floors.some((f) => f.id === `r${n}`)) n++; return `r${n++}`; };
    const made = list.map((r) => ({ id: id(), floor: r.floor, name: String(r.name || "").slice(0, 40) || null, kind: r.kind, x: 0, y: 0, w: 160, d: 120, nets: r.nets.slice() }));
    plan.rooms.push(...made);
    const where = locate(data, plan);
    made.forEach((r) => { [r.w, r.d] = fit(data.devices.filter((d) => (where.get(d.id) || {}).room === r.id)); });
    pack(plan, made);
    plan.size = null;
    return made;
  }
  // pièces les unes à côté des autres, en rangées, couloir entre elles ; le local technique d'abord
  function pack(plan, made) {
    const gap = 40, margin = 40;
    const area = new Map();
    plan.rooms.forEach((r) => area.set(r.floor, (area.get(r.floor) || 0) + (r.w + gap) * (r.d + gap)));
    const widest = Math.max(0, ...plan.rooms.map((r) => r.w));
    const TW = up(Math.max(480, widest + 2 * margin, ...[...area.values()].map((a) => Math.sqrt(a * 2.2))));
    plan.floors.forEach((f) => {
      const old = plan.rooms.filter((r) => r.floor === f.id && !made.includes(r));
      const mine = made.filter((r) => r.floor === f.id).sort((a, b) => (a.kind === "tech" ? 0 : 1) - (b.kind === "tech" ? 0 : 1) || b.d - a.d);
      let x = margin, y = old.length ? Math.max(...old.map((r) => r.y + r.d)) + gap : margin, shelf = 0;
      mine.forEach((r) => {
        if (x > margin && x + r.w > TW - margin) { x = margin; y += shelf + gap; shelf = 0; }
        r.x = x; r.y = y; x += r.w + gap; shelf = Math.max(shelf, r.d);
      });
    });
  }

  // ------------------------------------------------------------ projection isométrique, quatre angles fixes
  let COS = 1, SIN = 0, CX = 0, CY = 0;
  function setAngle(deg) { const a = (deg * Math.PI) / 180; COS = Math.cos(a); SIN = Math.sin(a); }
  function proj(x, y, z) {
    const dx = x - CX, dy = y - CY, xr = dx * COS - dy * SIN, yr = dx * SIN + dy * COS;
    return [(xr - yr) * C30, (xr + yr) * S30 - z];
  }
  const P2 = (x, y, z) => { const p = proj(x, y, z); return `${p[0].toFixed(1)},${p[1].toFixed(1)}`; };
  const key = (x, y) => { const dx = x - CX, dy = y - CY; return dx * (COS + SIN) + dy * (COS - SIN); };
  const NORM = { n: [0, -1], s: [0, 1], w: [-1, 0], e: [1, 0] };
  const facing = (side) => { const [a, b] = NORM[side]; return a * (COS + SIN) + b * (COS - SIN) > 0.01; };   // tournée vers nous

  // une boîte : le dessus et les côtés tournés vers nous, ombrés selon leur orientation à l'écran
  function box(x, y, z, w, d, h, cls = "") {
    const out = [];
    const sides = [[1, 0, x + w, y, x + w, y + d], [-1, 0, x, y + d, x, y], [0, 1, x + w, y + d, x, y + d], [0, -1, x, y, x + w, y]];
    for (const [a, b, x1, y1, x2, y2] of sides) {
      const nx = a * COS - b * SIN, ny = a * SIN + b * COS;
      if (nx + ny <= 0.01) continue;
      out.push(`<polygon class="${nx - ny < 0 ? "fl" : "fr"}" points="${P2(x1, y1, z)} ${P2(x2, y2, z)} ${P2(x2, y2, z + h)} ${P2(x1, y1, z + h)}"/>`);
    }
    out.push(`<polygon class="ft" points="${P2(x, y, z + h)} ${P2(x + w, y, z + h)} ${P2(x + w, y + d, z + h)} ${P2(x, y + d, z + h)}"/>`);
    return `<g class="bx ${cls}">${out.join("")}</g>`;
  }
  // un morceau rectangulaire d'une face verticale (u le long de la face, v vers le haut, de 0 à 1)
  function onFace(b, side, u0, u1, v0, v1, cls) {
    const pt = (u, v) => {
      const { x, y, z, w, d, h } = b;
      const X = side === "s" ? x + u * w : side === "n" ? x + w - u * w : side === "e" ? x + w : x;
      const Y = side === "s" ? y + d : side === "n" ? y : side === "e" ? y + d - u * d : y + u * d;
      return P2(X, Y, z + v * h);
    };
    return `<polygon class="${cls}" points="${pt(u0, v0)} ${pt(u1, v0)} ${pt(u1, v1)} ${pt(u0, v1)}"/>`;
  }
  function dotsOn(b, side, v, n, cls = "led", u0 = 0.12, u1 = 0.88) {
    let s = "";
    for (let i = 0; i < n; i++) {
      const u = n === 1 ? (u0 + u1) / 2 : u0 + (i * (u1 - u0)) / (n - 1);
      const { x, y, z, w, d, h } = b;
      const X = side === "s" ? x + u * w : side === "n" ? x + w - u * w : side === "e" ? x + w : x;
      const Y = side === "s" ? y + d : side === "n" ? y : side === "e" ? y + d - u * d : y + u * d;
      const [px, py] = proj(X, Y, z + v * h);
      s += `<circle class="${cls}" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="1.4"/>`;
    }
    return s;
  }
  function ellipse(x, y, z, r, cls) {
    const [px, py] = proj(x, y, z);
    return `<ellipse class="${cls}" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" rx="${(r * 1.2247).toFixed(1)}" ry="${(r * 0.7071).toFixed(1)}"/>`;
  }
  // l'ordre des morceaux d'un objet : ce qui est derrière d'abord (axes du repère tourné)
  function rbox(b) {
    const xs = [], ys = [];
    for (const [x, y] of [[b.x, b.y], [b.x + b.w, b.y], [b.x, b.y + b.d], [b.x + b.w, b.y + b.d]]) {
      const dx = x - CX, dy = y - CY;
      xs.push(dx * COS - dy * SIN); ys.push(dx * SIN + dy * COS);
    }
    return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys), z0: b.z, z1: b.z + b.h };
  }
  function before(a, b) {
    const A = a.r, B = b.r, e = 0.01;
    if (A.z1 <= B.z0 + e) return true; if (B.z1 <= A.z0 + e) return false;
    if (A.x1 <= B.x0 + e) return true; if (B.x1 <= A.x0 + e) return false;
    if (A.y1 <= B.y0 + e) return true; if (B.y1 <= A.y0 + e) return false;
    return (A.x0 + A.x1 + A.y0 + A.y1) <= (B.x0 + B.x1 + B.y0 + B.y1);
  }
  function solid(parts) {
    parts.forEach((p) => { p.r = rbox(p); });
    const left = parts.slice(), out = [];
    while (left.length) {
      let i = left.findIndex((p) => left.every((q) => q === p || !before(q, p) || before(p, q)));
      if (i < 0) i = 0;
      out.push(left.splice(i, 1)[0]);
    }
    return out.map((p) => box(p.x, p.y, p.z, p.w, p.d, p.h, p.c) + (p.deco ? p.deco(p) : "")).join("");
  }
  const flowDur = (bps) => { const v = bps > 0 ? 12 + Math.min(100, Math.max(0, Math.log10(bps) - 3) * 17) : 18; return (17 / v).toFixed(2); };

  // ------------------------------------------------------------ les objets
  const DESK = { w: 56, d: 30, h: 22 };
  function deskAt(p) { return { x0: p.x - 34, y0: p.y - 28 }; }
  function model(d, p, z, lite, detail) {
    const k = kindOf(d), parts = [], front = facing("s");
    const P = (x, y, zz, w, dd, h, c, deco) => parts.push({ x, y, z: zz, w, d: dd, h, c, deco });
    if (k === "desk") {
      const { x0, y0 } = deskAt(p), cx = x0 + DESK.w / 2;
      if (detail && !lite) {
        P(x0, y0 + 2, z, 3, DESK.d - 4, DESK.h - 3, "m-wood"); P(x0 + DESK.w - 3, y0 + 2, z, 3, DESK.d - 4, DESK.h - 3, "m-wood");
        P(x0 + DESK.w + 3, y0 + 3, z, 11, 24, 27, "m-metal", (b) => (front ? dotsOn(b, "s", 0.8, 1, "led") : ""));
        P(cx - 2, y0 + DESK.d + 13, z, 4, 4, 11, "m-chair"); P(cx - 9, y0 + DESK.d + 6, z + 11, 18, 16, 3, "m-chair"); P(cx - 9, y0 + DESK.d + 21, z + 11, 18, 3, 16, "m-chair");
        P(cx - 12, y0 + 17, z + DESK.h, 24, 7, 1.2, "m-metal");
        P(cx - 3, y0 + 5, z + DESK.h, 6, 5, 7, "m-dark");
      }
      P(x0, y0, z + DESK.h - 3, DESK.w, DESK.d, 3, "m-wood");
      P(cx - 16, y0 + 4, z + DESK.h + 6, 32, 3, 19, "m-dark scr", (b) => (front ? onFace(b, "s", 0.07, 0.93, 0.12, 0.9, "glass") : ""));
      return { parts, hull: [x0, y0, z, DESK.w + 14, DESK.d + 24, DESK.h + 26], top: z + DESK.h + 26 };
    }
    if (k === "phone" && p.desk) {
      const q = G.pos.get(p.desk), { x0, y0 } = deskAt(q);
      P(x0 + 1, y0 + 17, z + DESK.h, 10, 10, 3, "m-dark", (b) => (front ? dotsOn(b, "s", 0.6, 1, "led") : ""));
      P(x0 + 1, y0 + 17, z + DESK.h + 3, 3, 10, 2, "m-dark");
      return { parts, hull: [x0 + 1, y0 + 17, z + DESK.h, 10, 10, 5], top: z + DESK.h + 5 };
    }
    const c = { x: p.x, y: p.y };
    if (k === "switch" || k === "edge") {
      const h = k === "switch" ? 56 : 44;
      P(c.x - 24, c.y - 20, z, 48, 40, h, `m-cab${k === "edge" ? " fw" : ""}`, (b) => {
        if (!front || lite) return "";
        if (k === "edge") return onFace(b, "s", 0.08, 0.92, 0.62, 0.8, "unit-fw") + dotsOn(b, "s", 0.71, 6, "led edge-led", 0.2, 0.8);
        return onFace(b, "s", 0.08, 0.92, 0.7, 0.82, "unit-sw") + dotsOn(b, "s", 0.76, 12, "led", 0.14, 0.86) + onFace(b, "s", 0.08, 0.92, 0.54, 0.64, "unit-pp");
      });
      return { parts, hull: [c.x - 24, c.y - 20, z, 48, 40, h], top: z + h, tag: true };
    }
    if (k === "rack") {
      const h = ["esxi", "hypervisor"].includes(d.role) ? 84 : 70;
      P(c.x - 22, c.y - 26, z, 44, 52, h, "m-cab", (b) => {
        if (!front || lite) return "";
        let s = "";
        for (let v = 0.86; v > 0.12; v -= 12 / h) s += onFace(b, "s", 0.1, 0.9, v - 7 / h, v, "unit-srv") + dotsOn(b, "s", v - 3.5 / h, 2, "led", 0.16, 0.24);
        return s;
      });
      return { parts, hull: [c.x - 22, c.y - 26, z, 44, 52, h], top: z + h, tag: true };
    }
    if (k === "nas") {
      P(c.x - 15, c.y - 18, z, 30, 36, 30, "m-metal", (b) => (front && !lite ? [0, 1, 2, 3].map((i) => onFace(b, "s", 0.1 + i * 0.205, 0.27 + i * 0.205, 0.15, 0.8, "unit-bay")).join("") + dotsOn(b, "s", 0.9, 1) : ""));
      return { parts, hull: [c.x - 15, c.y - 18, z, 30, 36, 30], top: z + 30, tag: true };
    }
    if (k === "printer") {
      P(c.x - 23, c.y - 19, z, 46, 38, 20, "m-white", (b) => (front ? onFace(b, "s", 0.2, 0.8, 0.45, 0.62, "slot") : ""));
      P(c.x - 21, c.y - 17, z + 20, 42, 32, 5, "m-white2");
      P(c.x - 15, c.y + 19, z + 5, 30, 9, 3, "m-white2");
      P(c.x + 8, c.y + 9, z + 25, 12, 6, 2, "m-dark", (b) => dotsOn(b, "s", 1, 1, "led"));
      return { parts, hull: [c.x - 23, c.y - 19, z, 46, 47, 27], top: z + 27 };
    }
    if (k === "ap") {
      P(c.x - 1.5, c.y - 1.5, z, 3, 3, 50, "m-metal");
      const deco = ellipse(c.x, c.y, z + 50, 13, "ap-base") + ellipse(c.x, c.y, z + 53, 13, "ap-top") +
        (() => { const [px, py] = proj(c.x, c.y, z + 53); return `<circle class="led" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="2"/>`; })() +
        (lite ? "" : ellipse(c.x, c.y, z + 53, 13, "wave"));
      return { parts, deco, hull: [c.x - 13, c.y - 13, z, 26, 26, 54], top: z + 54 };
    }
    if (k === "camera") {
      P(c.x - 1.5, c.y - 1.5, z, 3, 3, 40, "m-metal");
      P(c.x - 5, c.y - 8, z + 40, 10, 16, 8, "m-white", (b) => (front ? onFace(b, "s", 0.25, 0.75, 0.2, 0.8, "lens") : ""));
      return { parts, hull: [c.x - 5, c.y - 8, z, 10, 16, 48], top: z + 48 };
    }
    if (k === "phone") {
      P(c.x - 8, c.y - 7, z, 16, 14, 20, "m-metal");
      P(c.x - 7, c.y - 6, z + 20, 14, 12, 3, "m-dark", (b) => (front ? dotsOn(b, "s", 0.6, 1, "led") : ""));
      P(c.x - 7, c.y - 6, z + 23, 4, 12, 2, "m-dark");
      return { parts, hull: [c.x - 8, c.y - 7, z, 16, 14, 25], top: z + 25 };
    }
    if (k === "mobile") {
      P(c.x - 6, c.y - 6, z, 12, 12, 18, "m-metal");
      P(c.x - 8, c.y - 10, z + 18, 16, 20, 2, "m-dark scr");
      return { parts, hull: [c.x - 8, c.y - 10, z, 16, 20, 20], top: z + 20 };
    }
    P(c.x - 12, c.y - 10, z, 24, 20, 16, "m-metal", (b) => (front ? dotsOn(b, "s", 0.7, 1, "led") : ""));
    return { parts, hull: [c.x - 12, c.y - 10, z, 24, 20, 16], top: z + 16 };
  }
  // la silhouette d'un objet : la cible du clic, exactement là où il est dessiné
  function hullPoly(x, y, z, w, d, h) {
    const pts = [];
    for (const [a, b] of [[x, y], [x + w, y], [x + w, y + d], [x, y + d]]) { pts.push(proj(a, b, z)); pts.push(proj(a, b, z + h)); }
    pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const lo = [], hi = [];
    for (const p of pts) { while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); }
    for (const p of pts.slice().reverse()) { while (hi.length >= 2 && cross(hi[hi.length - 2], hi[hi.length - 1], p) <= 0) hi.pop(); hi.push(p); }
    return lo.slice(0, -1).concat(hi.slice(0, -1)).map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  }
  function device(d, p, z, lite, labels) {
    const m = model(d, p, z, lite, G.detail), st = stClass(d), k = kindOf(d);
    const [hx, hy, hz, hw, hd, hh] = m.hull;
    let s = G.detail || k !== "desk" ? `<polygon class="hit" points="${hullPoly(hx - 3, hy - 3, hz, hw + 6, hd + 6, hh + 3)}"/>` : "";
    if (d.alarm) s += ellipse(hx + hw / 2, hy + hd / 2, z, Math.max(26, Math.max(hw, hd) * 0.75), `halo ${d.alarm === "down" ? "h-down" : "h-warn"}`);
    if (d.id === sel) s += ellipse(hx + hw / 2, hy + hd / 2, z + 0.5, Math.max(24, Math.max(hw, hd) * 0.7), "selring");
    s += solid(m.parts) + (m.deco || "");
    if (labels && !lite) {
      const [lx, ly] = proj(hx + hw / 2, hy + hd / 2, m.top);
      const nm = String(App.nm(d.name) || d.ip || "");
      const show = d.alarm === "down" || m.tag || d.id === sel;
      if (show && nm) labels.push({ x: lx, y: ly, text: (nm.length > 18 ? `${nm.slice(0, 17)}…` : nm) + (d.vms ? ` · ${t("bd.vms", { n: d.vms })}` : ""), pri: d.id === sel ? 200 : d.alarm === "down" ? 100 : k === "edge" ? 80 : k === "switch" ? 70 : 50, cls: d.alarm === "down" ? "tag bad" : "tag" });
    }
    const title = [App.nm(d.name), d.ip, LABEL(d)].filter(Boolean).join(" · ");
    return `<g class="dev k-${k} ${st}${d.id === sel ? " sel" : ""}" data-id="${esc(d.id)}"><title>${esc(title)}</title>${s}</g>`;
  }

  // ------------------------------------------------------------ étages, murs et pièces
  function slab(f, z, lite) {
    const { W, D: Dp } = G, th = 6;
    let s = `<g class="slab">${box(0, 0, z - th, W, Dp, th)}`;
    if (lite) return `${s}</g>`;
    for (let x = 80; x < W - 1; x += 80) s += `<line class="grid" x1="${proj(x, 0, z)[0].toFixed(1)}" y1="${proj(x, 0, z)[1].toFixed(1)}" x2="${proj(x, Dp, z)[0].toFixed(1)}" y2="${proj(x, Dp, z)[1].toFixed(1)}"/>`;
    for (let y = 80; y < Dp - 1; y += 80) s += `<line class="grid" x1="${proj(0, y, z)[0].toFixed(1)}" y1="${proj(0, y, z)[1].toFixed(1)}" x2="${proj(W, y, z)[0].toFixed(1)}" y2="${proj(W, y, z)[1].toFixed(1)}"/>`;
    return `${s}</g>`;
  }
  // les deux murs du fond : on regarde dans le bâtiment comme dans une maison de poupée
  function shell(z, lite) {
    const { W, D: Dp } = G, th = 6;
    let s = "";
    for (const [side, x, y, w, d] of [["n", 0, -th, W, th], ["s", 0, Dp, W, th], ["w", -th, 0, th, Dp], ["e", W, 0, th, Dp]]) {
      if (facing(side)) continue;
      if (lite) { s += box(x, y, z, w, d, WALL, "wall shell"); continue; }
      const b = { x, y, z, w, d, h: WALL }, inner = { n: "s", s: "n", w: "e", e: "w" }[side], len = side === "n" || side === "s" ? W : Dp;
      s += box(x, y, z, w, d, WALL, "wall shell");
      const n = Math.max(1, Math.floor(len / 130));
      for (let i = 0; i < n; i++) s += onFace(b, inner, (i + 0.22) / n, (i + 0.78) / n, 0.36, 0.84, "win");
    }
    return s;
  }
  function img(vx, vy) { return [(vx * (COS - SIN) - vy * (SIN + COS)) * C30, (vx * (COS + SIN) + vy * (COS - SIN)) * S30]; }
  // le nom d'une pièce, peint au sol le long de son bord le plus proche de nous
  function floorText(r, z, text, sub) {
    const edges = [{ m: [r.x + r.w / 2, r.y], u: [1, 0], n: [0, 1], len: r.w }, { m: [r.x + r.w / 2, r.y + r.d], u: [1, 0], n: [0, -1], len: r.w },
      { m: [r.x, r.y + r.d / 2], u: [0, 1], n: [1, 0], len: r.d }, { m: [r.x + r.w, r.y + r.d / 2], u: [0, 1], n: [-1, 0], len: r.d }];
    const e = edges.reduce((a, b) => (proj(b.m[0], b.m[1], z)[1] > proj(a.m[0], a.m[1], z)[1] + 0.5 ? b : a));
    let U = e.u;
    if (img(U[0], U[1])[0] < 0) U = [-U[0], -U[1]];
    const V = [-U[1], U[0]];
    const fs = clamp((e.len - 24) / Math.max(4, text.length * 0.64), 7, 15), inward = V[0] * e.n[0] + V[1] * e.n[1] > 0;
    const [a, b] = img(U[0], U[1]), [c, d] = img(V[0], V[1]);
    const at = (off) => { const [ex, ey] = proj(e.m[0] + e.n[0] * off, e.m[1] + e.n[1] * off, z + 0.6); return `matrix(${a.toFixed(4)} ${b.toFixed(4)} ${c.toFixed(4)} ${d.toFixed(4)} ${ex.toFixed(1)} ${ey.toFixed(1)})`; };
    const off = inward ? fs + 7 : 8, off2 = inward ? off + fs * 0.95 : off + fs * 0.2 + 12;
    return `<text class="rm-name" transform="${at(off)}" text-anchor="middle" font-size="${fs.toFixed(1)}">${esc(text)}</text>` +
      (sub ? `<text class="rm-sub" transform="${at(inward ? off2 : off2 + 2)}" text-anchor="middle" font-size="${(fs * 0.62).toFixed(1)}">${esc(sub)}</text>` : "");
  }
  function roomFloor(r, z, n, lite) {
    const pts = [[r.x, r.y], [r.x + r.w, r.y], [r.x + r.w, r.y + r.d], [r.x, r.y + r.d]].map(([x, y]) => P2(x, y, z + 0.3)).join(" ");
    return `<polygon class="rm-floor rk-${esc(r.kind || "office")}" data-room="${esc(r.id)}" points="${pts}"/>${lite ? "" : floorText(r, z, roomName(r), n ? countText(n) : "")}`;
  }
  // les cloisons d'une pièce, en morceaux pour se ranger avec les objets ; basses du côté où l'on regarde
  function walls(r, z, items, lite) {
    if (lite) return;                                 // pendant un quart de tour : le sol des pièces suffit
    const th = 4, big = !G.detail;
    for (const [side, x, y, len, along] of [["n", r.x, r.y, r.w, "x"], ["s", r.x, r.y + r.d - th, r.w, "x"], ["w", r.x, r.y, r.d, "y"], ["e", r.x + r.w - th, r.y, r.d, "y"]]) {
      const h = facing(side) ? CURB : PART, seg = big ? Math.max(40, len / 4) : 40;
      for (let o = 0; o < len - 0.5; o += seg) {
        const l = Math.min(seg, len - o), bx = along === "x" ? [x + o, y, l, th] : [x, y + o, th, l];
        items.push({ k: key(bx[0] + bx[2] / 2, bx[1] + bx[3] / 2) - 0.5, s: box(bx[0], bx[1], z, bx[2], bx[3], h, `wall part rk-${esc(r.kind || "office")}`) });
      }
    }
  }
  function flabel(f, z) {
    const { W, D: Dp } = G, k = G.fs;
    const [lx, ly] = [[0, 0], [W, 0], [W, Dp], [0, Dp]].map(([x, y]) => proj(x, y, z)).reduce((a, b) => (b[0] < a[0] ? b : a));
    const bad = (f.count || {}).down;
    return `<g class="flabel" data-floor="${esc(f.id)}"><line x1="${(lx - 8).toFixed(1)}" y1="${ly.toFixed(1)}" x2="${(lx - 66 * k).toFixed(1)}" y2="${ly.toFixed(1)}"/>
      <text class="flr" x="${(lx - 74 * k).toFixed(1)}" y="${(ly - 5 * k).toFixed(1)}" text-anchor="end">${esc(levelName(f))}${bad ? ` <tspan class="flr-bad">● ${bad}</tspan>` : ""}</text>
      ${G.narrow ? "" : `<text class="flr-s" x="${(lx - 74 * k).toFixed(1)}" y="${(ly + 13 * k).toFixed(1)}" text-anchor="end">${esc(subText(f))}</text>`}</g>`;
  }
  // câbles au sol : du switch vers chaque rangée, le trafic y circule
  function trays(x, z) {
    const pos = G.pos, here = new Set(x.devs.map((d) => d.id)), groups = new Map();
    x.devs.forEach((d) => {
      const a = d.sw && here.has(d.sw) && pos.get(d.sw), b = pos.get(d.id);
      if (!a || !b || b.desk || kindOf(d) === "switch") return;
      const k2 = `${d.sw}|${Math.round(b.y)}`;
      if (!groups.has(k2)) groups.set(k2, { a, y: b.y, xs: [], bps: 0, down: true });
      const g = groups.get(k2); g.xs.push(b.x); g.bps += d.bps || 0; g.down = g.down && d.alarm === "down";
    });
    let s = "";
    for (const g of groups.values()) {
      const xs = g.xs.sort((p, q) => p - q), near = Math.abs(xs[0] - g.a.x) < Math.abs(xs[xs.length - 1] - g.a.x) ? xs[0] : xs[xs.length - 1];
      const far = near === xs[0] ? xs[xs.length - 1] : xs[0];
      const pts = [proj(g.a.x, g.a.y, z + 0.8), proj(near, g.a.y, z + 0.8), proj(near, g.y, z + 0.8), proj(far, g.y, z + 0.8)];
      const dp = "M" + pts.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" L");
      s += `<path class="tray-bg" d="${dp}"/><path class="tray flow${g.down ? " down" : ""}" style="--sp:${flowDur(g.bps)}s" d="${dp}"/>`;
    }
    return s;
  }
  function riser(a, b, cls, bps) {
    const dp = `M${a[0].toFixed(1)},${a[1].toFixed(1)} L${b[0].toFixed(1)},${b[1].toFixed(1)}`;
    return `<path class="riser-bg ${cls}" d="${dp}"/><path class="riser flow ${cls}" style="--sp:${flowDur(bps)}s" d="${dp}"/>`;
  }
  // étiquettes : les plus importantes d'abord, jamais l'une sur l'autre
  function labelsOut(list) {
    const k = G.fs, placed = [];
    let s = "";
    list.sort((a, b) => b.pri - a.pri).forEach((l) => {
      const w = l.text.length * 6.4 * k + 8 * k, h = 15 * k, bx = [l.x - w / 2, l.y - 9 * k - h, w, h];
      if (placed.some((p) => bx[0] < p[0] + p[2] && p[0] < bx[0] + bx[2] && bx[1] < p[1] + p[3] && p[1] < bx[1] + bx[3])) return;
      placed.push(bx);
      s += `<text class="${l.cls}" x="${l.x.toFixed(1)}" y="${(l.y - 9 * k).toFixed(1)}" text-anchor="middle">${esc(l.text)}</text>`;
    });
    return s;
  }

  function scene(lite) {
    const { floors, fl, W, D: Dp, gapZ, pos } = G;
    CX = W / 2; CY = Dp / 2;
    const zOf = new Map(floors.map((f, i) => [f.id, i * gapZ])), byId = new Map(D.devices.map((d) => [d.id, d])), labels = [];
    const [gx, gy] = proj(W / 2, Dp / 2, -20);
    let s = `<ellipse class="glow" cx="${gx.toFixed(1)}" cy="${gy.toFixed(1)}" rx="${((W + Dp) * 0.75).toFixed(0)}" ry="${((W + Dp) * 0.3).toFixed(0)}"/>`;
    floors.forEach((f, i) => {
      const z = zOf.get(f.id), x = fl.get(f.id);
      s += `<g class="floor" data-floor="${esc(f.id)}" style="--i:${i}">${slab(f, z, lite)}${shell(z, lite)}`;
      x.rooms.forEach((r) => { const l = x.byRoom.get(r.id); s += roomFloor(r, z, l.length ? { total: l.length, postes: l.filter((d) => d.cat === "workstations").length } : null, lite); });
      if (!lite) s += trays(x, z);
      const items = [];
      x.rooms.forEach((r) => walls(r, z, items, lite));
      x.devs.forEach((d) => {
        const p = pos.get(d.id);
        if (!p || p.x == null) return;
        if (lite && !["switch", "edge", "rack"].includes(kindOf(d))) return;
        const at = p.desk ? pos.get(p.desk) : p;
        items.push({ k: key(at.x, at.y) + (p.desk ? 0.02 : 0), d, p });
      });
      items.sort((a, b) => a.k - b.k).forEach((it) => { s += it.d ? device(it.d, it.p, z, lite, labels) : it.s; });
      s += `${flabel(f, z)}</g>`;
    });
    // liaisons entre étages : du switch du dessous au switch de l'étage (colonne montante)
    D.devices.forEach((d) => {
      const upd = d.sw && byId.get(d.sw), a = upd && pos.get(upd.id), b = pos.get(d.id), wd = WH.get(d.id), wu = upd && WH.get(upd.id);
      if (!a || !b || b.x == null || !wd || !wu || wu.floor === wd.floor || !zOf.has(wd.floor) || !zOf.has(wu.floor)) return;
      const k = kindOf(d);
      s += riser(proj(a.x, a.y, zOf.get(wu.floor) + 57), proj(b.x, b.y, zOf.get(wd.floor) + 2), d.alarm === "down" ? "down" : k === "switch" ? "" : "thin", d.bps);
    });
    // Internet, par le pare-feu ; ou l'autre bâtiment par lequel on y passe
    const edge = D.edge && pos.get(D.edge.id) && pos.get(D.edge.id).x != null ? D.edge : null, out = (D.outside || [])[0];
    if (edge || out) {
      const from = edge ? pos.get(edge.id) : pos.get(out.switch), fz = zOf.get((WH.get(edge ? edge.id : out.switch) || {}).floor);
      const g = globeAt();
      if (from && from.x != null && fz != null) s += riser(proj(from.x, from.y, fz + 46), g, (edge ? D.internet.status === "down" : out.status === "down") ? "down" : "fast", edge ? null : out.bps);
      if (edge) {
        s += `<g class="globe${D.internet.status === "down" ? " down" : ""}"><circle class="g-ball" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" r="32"/>
          <ellipse class="g-line" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" rx="13" ry="32"/><line class="g-line" x1="${(g[0] - 32).toFixed(1)}" y1="${g[1].toFixed(1)}" x2="${(g[0] + 32).toFixed(1)}" y2="${g[1].toFixed(1)}"/>
          ${lite ? "" : `<circle class="ping" cx="${g[0].toFixed(1)}" cy="${g[1].toFixed(1)}" r="32"/>`}
          <text class="tag" x="${g[0].toFixed(1)}" y="${(g[1] + 44 + 10 * G.fs).toFixed(1)}" text-anchor="middle">${esc(D.internet.latency_ms != null ? t("bd.internetMs", { ms: fmt.ms(D.internet.latency_ms) }) : "Internet")}</text></g>`;
      } else {
        const [x, y] = g, q = (dx, dy) => `${(x + dx).toFixed(1)},${(y + dy).toFixed(1)}`;
        s += `<g class="other-bld"><polygon class="fl" points="${q(-24, -6)} ${q(0, 6)} ${q(0, 40)} ${q(-24, 28)}"/><polygon class="fr" points="${q(0, 6)} ${q(24, -6)} ${q(24, 28)} ${q(0, 40)}"/>
          <polygon class="ft" points="${q(-24, -6)} ${q(0, -18)} ${q(24, -6)} ${q(0, 6)}"/></g>
          <text class="tag" x="${x.toFixed(1)}" y="${(y + 62).toFixed(1)}" text-anchor="middle">${esc(`${App.nm(out.to)} · ${I18n.name(out.site || "")}`)}</text>`;
      }
    }
    if (!lite) s += labelsOut(labels);
    return s;
  }
  // Internet (ou l'autre bâtiment) : en haut à droite du bâtiment à l'écran, jamais posé sur un étage
  function globeAt() {
    const top = (G.floors.length - 1) * G.gapZ + WALL, pts = [[0, 0], [G.W, 0], [G.W, G.D], [0, G.D]].map(([x, y]) => proj(x, y, top));
    return [Math.max(...pts.map((p) => p[0])) + 30, Math.min(...pts.map((p) => p[1])) - 40];
  }
  // cadre de l'angle donné (animé quand on tourne) ; un minimum, pour qu'un petit bâtiment reste petit à l'écran
  function frame(deg) {
    const { W, D: Dp, gapZ, floors } = G;
    CX = W / 2; CY = Dp / 2;
    setAngle(deg);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const top = Math.max(0, floors.length - 1) * gapZ + WALL;
    for (const [a, b] of [[0, 0], [W, 0], [W, Dp], [0, Dp]]) for (const z of [-20, top]) {
      const [x, y] = proj(a, b, z); x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    if (D.edge || (D.outside || []).length) { const [gx, gy] = globeAt(); x1 = Math.max(x1, gx + 40, gx + 58 * (G.fsFit || G.fs)); y0 = Math.min(y0, gy - 40); }
    let lx = Infinity;
    floors.forEach((f, i) => { lx = Math.min(lx, ...[[0, 0], [W, 0], [W, Dp], [0, Dp]].map(([x, y]) => proj(x, y, i * gapZ)[0])); });
    x0 = Math.min(x0, lx - (90 + 9 * Math.max(...floors.map((f) => (G.narrow ? levelName(f).length : Math.max(levelName(f).length, subText(f).length * 0.82))))) * (G.fsFit || G.fs));
    x0 -= 30; x1 += 50; y0 -= 50; y1 += 40;
    const w = Math.max(x1 - x0, 760), h = Math.max(y1 - y0, 480);
    return [(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h / 2, w, h];
  }
  function setVB(vb) {
    VB = vb;
    const el = $("#bld-svg");
    if (!el) return;
    el.setAttribute("viewBox", vb.map((v) => v.toFixed(1)).join(" "));
    const r = el.getBoundingClientRect(), sc = Math.min(r.width / vb[2], r.height / vb[3]) || 1;
    const fs = Math.max(0.3, Math.min(10, (r.width < 600 ? 1 : 0.95) / sc));      // des textes de taille constante à l'écran
    el.style.setProperty("--fs", fs.toFixed(2));
    if (G) G.fs = fs;
    const z = $("#bld-fit");
    if (z) z.classList.toggle("hidden", !FIT || (Math.abs(vb[2] - FIT[2]) < 1 && Math.abs(vb[0] - FIT[0]) < 1 && Math.abs(vb[1] - FIT[1]) < 1));
  }

  // ------------------------------------------------------------ ce qui est montré : le plan enregistré, sinon la proposition
  function planOf(d) {
    return { floors: d.floors.map((f) => ({ id: f.id, name: f.name, use: f.use, kind: f.kind, level: f.level, switches: [...(f.switches || [])], nets: [...(f.nets || [])], infra: !!f.infra })),
      rooms: JSON.parse(JSON.stringify(d.rooms || [])), size: d.size || null, place: Object.assign({}, d.place || {}), room: Object.assign({}, d.room || {}),
      spot: JSON.parse(JSON.stringify(d.spot || {})), angle: d.angle || 0 };
  }
  function suggest(d) {
    const plan = planOf(d);
    if (!d.saved && !plan.rooms.length) makeRooms(d, plan, suggestions(d, plan).filter((r) => r.on), true);
    return plan;
  }
  function show(d) {
    D = d; P = suggest(d);
    WH = d.saved ? new Map(d.devices.map((x) => [x.id, { floor: x.floor || null, room: x.room || null }])) : locate(d, P);
    P.floors.forEach((f) => { f.count = counts(d, WH, f.id); });
  }

  // ------------------------------------------------------------ dessin, angle, zoom
  function paint(lite) {
    const el = $("#bld-svg");
    if (!el || !G) return;
    setAngle(phi);
    el.innerHTML = `<defs><radialGradient id="bld-glow"><stop offset="0" class="glow-in"/><stop offset="1" class="glow-out"/></radialGradient>
      <radialGradient id="bld-red"><stop offset="0" class="hr-in"/><stop offset="1" class="hr-out"/></radialGradient>
      <radialGradient id="bld-amber"><stop offset="0" class="ha-in"/><stop offset="1" class="ha-out"/></radialGradient>
      <radialGradient id="bld-globe" cx=".35" cy=".3"><stop offset="0" class="gl-in"/><stop offset="1" class="gl-out"/></radialGradient></defs>${scene(lite)}`;
    if (!lite) placeCard();
  }
  function draw(first) {
    if (!root || !D) return;
    G = layout(D, P, WH);
    G.floors = G.floors.map((f) => P.floors.find((x) => x.id === f.id) || f);
    const el = $("#bld-svg");
    const r = el.getBoundingClientRect();
    G.narrow = r.width < 600;                         // téléphone : le nom de l'étage seul, à gauche
    for (let i = 0; i < 3; i++) {                     // les étiquettes ont une taille fixe à l'écran : la place qu'elles prennent en dépend
      FIT = frame(phi);
      G.fsFit = G.fs = Math.max(0.6, Math.min(10, (G.narrow ? 1 : 0.95) / (Math.min(r.width / FIT[2], r.height / FIT[3]) || 1)));
    }
    FIT = frame(phi);
    if (first || !VB || !zoomed) { zoomed = false; setVB(FIT); } else setVB(VB);
    if (first && !risen && fxOn()) { risen = true; el.classList.add("rise"); setTimeout(() => el.classList.remove("rise"), 1700); }
    pickCard();
    paint(false);
    stats();
  }
  function turn(by) {
    const from = phi, to = phi + by;
    cancelAnimationFrame(anim);
    const done = () => { phi = ((to % 360) + 360) % 360; store.set("bld.angle", phi); FIT = frame(phi); zoomed = false; setVB(FIT); paint(false); angleButtons(); };
    if (!fxOn()) { done(); return; }
    const t0 = performance.now(), dur = 650, big = D.devices.length > 250, v0 = VB, v1 = frame(to);
    $("#bld-card").classList.add("hidden"); $("#bld-lead").innerHTML = "";
    const step = (now) => {
      const k = Math.min(1, (now - t0) / dur), e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      phi = from + (to - from) * e;
      setVB(v0.map((v, i) => v + (v1[i] - v) * e));
      if (k < 1) { paint(big); anim = requestAnimationFrame(step); } else done();
    };
    anim = requestAnimationFrame(step);
  }
  // molette : zoom vers le pointeur ; glisser : déplacer la vue
  function zoomAt(f, cx, cy) {
    if (!VB || !FIT) return;
    const w = clamp(VB[2] / f, FIT[2] / 8, FIT[2] * 1.2), k = w / VB[2], h = VB[3] * k;
    zoomed = true;
    setVB([cx - (cx - VB[0]) * k, cy - (cy - VB[1]) * k, w, h]);
    clearTimeout(zt); zt = setTimeout(() => paint(false), 160);       // étiquettes à la bonne taille une fois le zoom fini
  }
  function svgPoint(e) {
    const el = $("#bld-svg"), m = el.getScreenCTM();
    if (!m) return [0, 0];
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return [p.x, p.y];
  }
  function wheel(e) {
    e.preventDefault();
    const [x, y] = svgPoint(e);
    zoomAt(Math.exp(-clamp(e.deltaY, -60, 60) * (e.ctrlKey ? 0.012 : 0.004)), x, y);
  }
  let drag = null;
  const pointers = new Map();
  function down(e) {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    if (!VB) return;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    if (pointers.size === 2) { const [a, b] = [...pointers.values()]; drag = { pinch: Math.hypot(a[0] - b[0], a[1] - b[1]), moved: true }; return; }
    drag = { x: e.clientX, y: e.clientY, vb: VB.slice(), moved: false, target: e.target };
  }
  function move(e) {
    if (!drag || !pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    if (drag.pinch) {
      const [a, b] = [...pointers.values()], dnow = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (dnow > 0) { const [x, y] = svgPoint({ clientX: (a[0] + b[0]) / 2, clientY: (a[1] + b[1]) / 2 }); zoomAt(dnow / drag.pinch, x, y); drag.pinch = dnow; }
      return;
    }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 6) return;
    if (!drag.moved) { drag.moved = true; zoomed = true; $("#bld-svg").setPointerCapture(e.pointerId); root.classList.add("panning"); }
    const el = $("#bld-svg"), r = el.getBoundingClientRect(), s = Math.max(drag.vb[2] / r.width, drag.vb[3] / r.height);
    setVB([drag.vb[0] - dx * s, drag.vb[1] - dy * s, drag.vb[2], drag.vb[3]]);
    placeCard();
  }
  function upp(e) {
    pointers.delete(e.pointerId);
    if (!drag) return;
    const d = drag;
    if (pointers.size) return;
    drag = null; root.classList.remove("panning");
    if (!d.moved && d.target) click(d.target, e.clientX, e.clientY);
  }

  // ------------------------------------------------------------ un clic : l'équipement (sa fiche), un étage (vue de dessus)
  // Le sol d'un étage est transparent : un équipement de l'étage du dessous, vu au travers, se clique aussi.
  function under(target, x, y) {
    if (x == null || !document.elementsFromPoint) return target;
    let floorHit = null;
    for (const e of document.elementsFromPoint(x, y)) {
      if (!e.closest || !e.closest("#bld-svg")) continue;
      if (e.closest(".dev[data-id], .pill[data-id], .flabel")) return e;
      if (!floorHit && e.closest("[data-floor]")) floorHit = e;
    }
    return floorHit || target;
  }
  function click(target, x, y) {
    target = under(target, x, y);
    const g = target.closest(".dev[data-id], .pill[data-id]"), fl = target.closest("[data-floor]");
    if (g) {
      const d = D.devices.find((x) => x.id === g.dataset.id);
      if (!d) return;
      select(d.id);
      if (kindOf(d) === "switch") openSwitch(d.id); else { closeSide(); App.openNode(d.id); }
      return;
    }
    if (fl && typeof Plan !== "undefined") { Plan.open({ floor: fl.dataset.floor, edit: false }); return; }
    select(null); closeSide();
  }
  function select(id) {
    if (sel === id) return;
    sel = id;
    if (D && D.devices.length > 400) {             // un grand bâtiment : on marque l'objet sans tout redessiner
      $$("#bld-svg .dev.sel").forEach((g) => g.classList.remove("sel"));
      const g = id && $(`#bld-svg .dev[data-id="${CSS.escape(id)}"]`);
      if (g) g.classList.add("sel");
    } else paint(false);
  }

  // ------------------------------------------------------------ la carte du problème principal (comme dans le film)
  function pickCard() {
    const bad = D.devices.filter((d) => d.alarm && G.pos.get(d.id) && G.pos.get(d.id).x != null)
      .sort((a, b) => (a.alarm === "down" ? 0 : 1) - (b.alarm === "down" ? 0 : 1) || (b.since || 0) - (a.since || 0));
    cardFor = bad.length ? bad[0].id : null;
  }
  function placeCard() {
    const card = $("#bld-card");
    if (!card) return;
    const d = cardFor && D.devices.find((x) => x.id === cardFor);
    const el = d && $(`#bld-svg .dev[data-id="${CSS.escape(d.id)}"] .hit`);
    if (!d || !el || focus || (typeof Plan !== "undefined" && Plan.isOpen())) { card.classList.add("hidden"); $("#bld-lead").innerHTML = ""; return; }
    const w = WH.get(d.id) || {}, f = P.floors.find((x) => x.id === w.floor) || {}, room = (P.rooms || []).find((r) => r.id === w.room), sw = D.devices.find((x) => x.id === d.sw);
    const down = d.alarm === "down", vm = (d.vms_bad || []).find((v) => ["down", "critical"].includes(v.status));
    const head = ["down", "critical"].includes(d.status) ? (d.since ? t("bd.downSince", { t: fmt.time(d.since) }) : t("bd.downNow"))
      : vm ? t(d.since ? "bd.vmDownSince" : "bd.vmDown", { vm: App.nm(vm.name), t: fmt.time(d.since) }) : (d.summary || LABEL(d));
    const where = [levelName(f), room ? roomName(room) : useText(f), sw ? `${App.nm(sw.name)}${d.port ? ` ${portTxt(d.port)}` : ""}` : ""].filter(Boolean).join(" · ");
    card.className = `bld-card ${down ? "down" : "warn"}`;
    card.dataset.id = d.id;
    card.innerHTML = `<div class="bc-h"><span class="dot"></span>${esc(head)}</div><b>${esc(App.nm(d.name))}</b><div class="bc-w">${esc(where)}</div>`;
    const bx = root.getBoundingClientRect(), r = el.getBoundingClientRect(), lead = $("#bld-lead");
    if (!r.width || r.right < bx.left || r.left > bx.right || r.bottom < bx.top + 60 || r.top > bx.bottom) { card.classList.add("hidden"); lead.innerHTML = ""; return; }
    card.classList.remove("hidden");
    const cw = card.offsetWidth, ch = card.offsetHeight, dx = r.left - bx.left + r.width / 2, dy = r.top - bx.top + Math.min(r.height / 2, 30);
    const narrow = bx.width < 760;
    let x = narrow ? 12 : Math.max(dx + 90, bx.width - cw - 28), y = narrow ? bx.height - ch - 14 : dy - ch / 2 - 40;
    if (!narrow && x + cw > bx.width - 12) x = Math.max(12, dx - cw - 90);
    y = Math.max(124, Math.min(bx.height - ch - 70, y));
    card.style.left = `${x}px`; card.style.top = `${y}px`;
    const ex = narrow ? dx : x > dx ? x : x + cw, ey = narrow ? y : y + ch / 2;
    lead.setAttribute("viewBox", `0 0 ${bx.width} ${bx.height}`);
    lead.innerHTML = `<path d="M${dx.toFixed(1)},${dy.toFixed(1)} L${(narrow ? dx : (dx + ex) / 2).toFixed(1)},${(narrow ? (dy + ey) / 2 : ey).toFixed(1)} L${ex.toFixed(1)},${ey.toFixed(1)}"/><circle cx="${dx.toFixed(1)}" cy="${dy.toFixed(1)}" r="3.5"/>`;
    lead.setAttribute("class", `bld-lead ${down ? "" : "warn"}`);
  }

  // ------------------------------------------------------------ un switch : sa face avant, comme l'écran Switchs
  async function openSwitch(id) {
    focus = id;
    placeCard();
    const side = $("#bld-side");
    side.classList.remove("hidden"); side.innerHTML = '<span class="spinner"></span>';
    let n;
    try { n = await App.api(`api/node?id=${encodeURIComponent(id)}`); } catch (e) { side.innerHTML = esc(t("d.notFound")); return; }
    if (focus !== id) return;
    const sw = n.switch, ports = (sw && sw.ports) || [];
    const named = ports.length >= 4 && ports.every((p) => /\d/.test(p.name));
    const grid = named ? `<div class="ports">${ports.map((p) => {
      const dev = p.devices[0], bad = p.devices.some((x) => ["down", "critical"].includes(x.status));
      const upl = p.mac_count > 6 || p.devices.some((x) => ["switch", "network", "firewall", "router"].includes(x.role));
      const cls = dev || p.vms ? `dev${bad ? " bad" : ""}${upl ? " uplink" : ""}` : p.up ? "up" : "";
      const tip = `${p.name} : ${p.devices.map((x) => x.name).join(", ") || (p.others || []).join(", ") || (p.off ? t("sw.off") : p.up ? t("sw.active") : t("sw.free"))}${p.vms ? ` + ${p.vms} VM` : ""}${p.poe_w ? `, PoE ${fmt.watts(p.poe_w)}` : ""}`;
      return `<div class="port ${cls}" title="${esc(tip)}" ${dev ? `data-node="${esc(dev.id)}"` : ""}>${esc((p.name.match(/(\d+)\D*$/) || [, p.name])[1])}</div>`;
    }).join("")}</div>` : `<div class="muted">${esc(t("bd.noPorts"))}</div>`;
    const used = ports.filter((p) => p.devices.length).length;
    side.innerHTML = `<div class="bs-h"><div class="tile-ic" style="--c:var(--${esc(n.status)})">${roleIcon(n.role)}</div>
        <div><h3>${esc(App.nm(n.name))}</h3><div class="muted"><span class="mono">${esc(n.ip || "")}</span>${n.brand ? ` · ${esc(n.brand)}` : ""}</div></div>
        <button class="sm bs-x" data-act="close" aria-label="${esc(t("close"))}">✕</button></div>
      <h4>${esc(t("bd.faceplate"))}${ports.length ? ` · ${esc(t("bd.usedPorts", { u: used, n: ports.length }))}` : ""}</h4>${grid}
      <div class="legend"><span><i class="sq" style="--c:var(--info)"></i>${t("sw.legDev")}</span><span><i class="sq" style="--c:var(--magenta)"></i>${t("sw.legUp")}</span><span><i class="sq" style="--c:var(--up)"></i>${t("sw.legActive")}</span></div>
      <div class="d-actions"><button data-act="sheet">${esc(t("bd.openSheet"))}</button></div>`;
    $$("[data-node]", side).forEach((el) => el.addEventListener("click", () => { select(el.dataset.node); App.openNode(el.dataset.node); }));
    $("[data-act=close]", side).addEventListener("click", () => { closeSide(); select(null); });
    $("[data-act=sheet]", side).addEventListener("click", () => App.openNode(id));
  }
  function closeSide() { focus = null; const s = $("#bld-side"); if (s) { s.classList.add("hidden"); s.innerHTML = ""; } placeCard(); }

  // ------------------------------------------------------------ cadre de la vue
  function stats() {
    const devs = D.devices.length, postes = D.devices.filter((d) => d.cat === "workstations").length;
    const down = D.devices.filter((d) => d.alarm === "down").length, warn = D.devices.filter((d) => d.alarm === "warning").length;
    const waiting = D.devices.filter((d) => !(WH.get(d.id) || {}).floor).length;
    const el = $("#bld-stats");
    el.innerHTML = `<span><b>${P.floors.length}</b> <span class="muted">${esc(t("bd.floorsWord", { n: P.floors.length }))}</span></span>
      <span><b>${devs}</b> <span class="muted">${esc(t("tp.devices"))}</span></span><span><b>${postes}</b> <span class="muted">${esc(t("bd.postesWord", { n: postes }))}</span></span>
      ${down ? `<span style="color:var(--down)"><b>${down}</b> ${esc(t("tp.down"))}</span>` : ""}${warn ? `<span style="color:var(--warning)"><b>${warn}</b> ${esc(t("bd.warnWord", { n: warn }))}</span>` : ""}
      ${waiting ? `<button class="sm warnb" data-act="unplaced">${esc(t("bd.unplaced", { n: waiting }))}</button>` : ""}`;
    const u = $("[data-act=unplaced]", el);
    if (u) u.addEventListener("click", () => edit());
    const picker = $("#bld-sites"), bl = D.buildings || [];
    picker.classList.toggle("hidden", bl.length < 2);
    picker.innerHTML = bl.map((b) => `<button class="sm ${b.name === D.site ? "on" : ""}" data-site="${esc(b.name)}" title="${esc(t("bd.siteTip", { d: b.devices, p: b.postes }))}">${esc(I18n.name(b.name))}<span class="muted"> · ${esc(t("bd.postes", { n: b.postes }))}</span></button>`).join("");
    $$("[data-site]", picker).forEach((b) => b.addEventListener("click", () => {
      const seg = $(`#site-seg button[data-site="${CSS.escape(b.dataset.site)}"]`);
      site = b.dataset.site; sel = null;
      if (App.state.site && seg) seg.click(); else App.refresh(true);
    }));
    angleButtons();
  }
  function angleButtons() { const b = $("#bld-angle"); if (b) b.textContent = `${((Math.round(phi) % 360) + 360) % 360}°`; }
  function edit(floor) { if (typeof Plan !== "undefined" && D && P) Plan.open({ floor: floor || null, edit: true }); }

  function build(container) {
    container.innerHTML = `
      <div class="bld" id="bld">
        <svg id="bld-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(t("bd.aria"))}"></svg>
        <svg class="bld-lead" id="bld-lead" aria-hidden="true"></svg>
        <div class="bld-card hidden" id="bld-card" role="button" tabindex="0"></div>
        <div class="topo-bar">
          <div class="floating">${Topo.switcher("building")}</div>
          <div class="floating bld-sites hidden" id="bld-sites"></div>
          <div class="floating"><button class="sm" id="bld-left" aria-label="${esc(t("bd.rotL"))}" title="${esc(t("bd.rotL"))}">⟲</button><span class="mono muted" id="bld-angle">0°</span><button class="sm" id="bld-right" aria-label="${esc(t("bd.rotR"))}" title="${esc(t("bd.rotR"))}">⟳</button>
            <button class="sm" id="bld-zin" aria-label="${esc(t("bd.zoomIn"))}" title="${esc(t("bd.zoomIn"))}">+</button><button class="sm" id="bld-zout" aria-label="${esc(t("bd.zoomOut"))}" title="${esc(t("bd.zoomOut"))}">−</button>
            <button class="sm hidden" id="bld-fit">${esc(t("bd.fit"))}</button>
            <button class="sm" id="bld-edit">${App.svg("hand")}<span>${esc(t("bd.editPlan"))}</span></button></div>
          <div class="floating topo-stats" id="bld-stats"></div>
        </div>
        <aside class="bld-side hidden" id="bld-side" aria-live="polite"></aside>
        <div class="floating topo-legend">
          <span>${App.lamp("down")}${esc(t("status.down"))}</span><span>${App.lamp("warning")}${esc(t("status.warning"))}</span><span>${App.lamp("absent")}${esc(t("tp.legAbsent"))}</span>
          <span><i class="ln"></i>${esc(t("bd.legFlow"))}</span><span class="dim">${esc(t("bd.hint"))}</span>
        </div>
      </div>`;
    root = $("#bld");
    $("#bld-left").addEventListener("click", () => turn(-90));
    $("#bld-right").addEventListener("click", () => turn(90));
    $("#bld-zin").addEventListener("click", () => VB && zoomAt(1.4, VB[0] + VB[2] / 2, VB[1] + VB[3] / 2));
    $("#bld-zout").addEventListener("click", () => VB && zoomAt(1 / 1.4, VB[0] + VB[2] / 2, VB[1] + VB[3] / 2));
    $("#bld-fit").addEventListener("click", () => { zoomed = false; setVB(FIT); paint(false); });
    $("#bld-edit").addEventListener("click", () => edit());
    $("#bld-card").addEventListener("click", () => { if (cardFor) { select(cardFor); App.openNode(cardFor); } });
    $("#bld-card").addEventListener("keydown", (e) => { if (e.key === "Enter" && cardFor) App.openNode(cardFor); });
    const el = $("#bld-svg");
    el.addEventListener("wheel", wheel, { passive: false });
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", upp);
    el.addEventListener("pointercancel", (e) => { pointers.delete(e.pointerId); drag = null; root.classList.remove("panning"); });
    ro.disconnect(); ro.observe(root);
  }
  const ro = new ResizeObserver(() => { if (root && G && VB) { setVB(VB); placeCard(); } });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && root && focus && !(typeof Plan !== "undefined" && Plan.isOpen())) { closeSide(); select(null); } });

  const path = () => { const want = App.state.site || site; return `api/building${want ? `?site=${encodeURIComponent(want)}` : ""}`; };
  async function render(container, first) {
    if (first || !root || !document.getElementById("bld")) { build(container); sig = ""; sel = null; focus = null; VB = null; if (typeof Plan !== "undefined") Plan.close(true); }
    if (typeof Plan !== "undefined" && Plan.editing()) return;          // en cours de modification : le brouillon reste à l'écran
    const d = await App.api(path());
    if (typeof Plan !== "undefined" && Plan.editing()) return;
    site = d.site || "";
    $("#page-sub").textContent = d.site ? `${App.words().one}${I18n.lang === "fr" ? " : " : ": "}${I18n.name(d.site)} · ${t("bd.beta")}` : t("bd.beta");
    if (!d.floors.length) {
      D = d; G = null; P = null;
      $("#bld-svg").innerHTML = ""; $("#bld-stats").innerHTML = "";
      $("#bld-side").classList.remove("hidden");
      $("#bld-side").innerHTML = `<div class="bs-h"><div class="tile-ic" style="--c:var(--violet)">${App.icon("building")}</div><div><h3>${esc(t("bd.emptyT"))}</h3><div class="muted">${esc(t("bd.empty"))}</div></div></div>`;
      App.hydrateIcons($("#bld-side"));
      return;
    }
    const load = {};
    d.devices.forEach((x) => { load[x.floor] = (load[x.floor] || 0) + (x.bps || 0); });
    const s = JSON.stringify([d.site, d.floors, d.rooms, d.size, d.spot, d.room, d.devices.map((x) => [x.id, x.floor, x.room, x.status, x.alarm, (x.vms_bad || []).length]), d.angle, d.saved,
      Object.values(load).map((v) => Math.round(Math.log10(v + 1))), I18n.lang, document.documentElement.dataset.theme]);
    if (s === sig && !first) return;
    const firstDraw = !G || first || (D && D.site !== d.site);
    sig = s;
    show(d);
    if (phi == null || (d.saved && store.get("bld.angle", null) == null)) phi = d.angle || 0;
    if (focus && !d.devices.some((x) => x.id === focus)) closeSide();
    if (sel && !d.devices.some((x) => x.id === sel)) sel = null;
    draw(firstDraw);
    if (typeof Plan !== "undefined" && Plan.isOpen()) Plan.refresh();
  }
  function leave() { cancelAnimationFrame(anim); ro.disconnect(); if (typeof Plan !== "undefined") Plan.close(true); root = null; D = null; G = null; P = null; WH = null; sel = null; focus = null; sig = ""; VB = null; }

  // écran mural (mode télé) : le bâtiment seul, à l'angle choisi par l'équipe, sans boutons ni édition
  function wall(container, d) {
    if (!container) return;
    if (!root || root.parentNode !== container) {
      container.innerHTML = `<div class="bld bld-tv" id="bld"><svg id="bld-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(t("bd.aria"))}"></svg>
        <svg class="bld-lead" id="bld-lead" aria-hidden="true"></svg><div class="bld-card hidden" id="bld-card"></div>
        <div class="hidden"><div id="bld-side"></div><div id="bld-stats"></div><div id="bld-sites"></div><span id="bld-angle"></span><span id="bld-fit"></span></div></div>`;
      root = $("#bld"); sig = ""; sel = null; focus = null; VB = null;
      ro.disconnect(); ro.observe(root);
    }
    if (!d || !d.floors.length) return;
    const first = !G;
    show(d); phi = d.angle || 0;
    draw(first);
  }
  // après un enregistrement depuis le plan : le bâtiment tel que l'équipe l'a rangé
  function saved(d) { sig = ""; show(d); phi = d.angle || 0; store.set("bld.angle", null); zoomed = false; draw(false); }

  App.onRestyle(() => { sig = ""; });
  const lib = { kindOf, isInfra, GEAR, SLOT, UNIT, PAD, ROOM_KINDS, rule, ip4, locate, counts, layout, fit, suggestions, makeRooms, pack, planOf, roomName, levelName, useText, countText, LABEL, stClass, natural,
    get data() { return D; }, get plan() { return P; }, get where() { return WH; }, get angle() { return ((Math.round(phi || 0) % 360) + 360) % 360; },
    saved, select, root: () => root };
  return { render, leave, path, levelName, roomName, wall, lib };
})();
