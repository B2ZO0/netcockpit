// Online demo (GitHub Pages): answers the interface's API calls from recorded files.
// Recorded from demo/demo.py: a simulated network with fictitious names and addresses.
(function () {
  window.NETCOCKPIT_DEMO = true;
  const realFetch = window.fetch.bind(window);
  let meta = null;
  const metaReady = realFetch("data/meta.json").then((r) => r.json()).then((m) => { meta = m; }).catch(() => { meta = { snapshot: 0 }; });

  function fnv(s) {
    let h = 0x811c9dc5;
    for (const b of new TextEncoder().encode(s)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
    return h.toString(16).padStart(8, "0");
  }
  // shifts recorded dates so the demo always looks "live"
  function shift(v, off, lo, hi) {
    if (typeof v === "number") return v > lo && v < hi ? v + off : v;
    if (Array.isArray(v)) return v.map((x) => shift(x, off, lo, hi));
    if (v && typeof v === "object") { const o = {}; for (const k in v) o[k] = shift(v[k], off, lo, hi); return o; }
    return v;
  }
  const ACKS = {}, MUTES = {};
  const json = (obj, status) => new Response(JSON.stringify(obj), { status: status || 200, headers: { "content-type": "application/json" } });

  window.fetch = async function (input, opts) {
    const raw = typeof input === "string" ? input : input.url;
    const u = new URL(raw, location.href);
    const i = u.pathname.indexOf("/api/");
    if (i < 0 || u.origin !== location.origin || u.pathname.endsWith(".csv")) return realFetch(input, opts);
    const name = u.pathname.slice(i + 5);
    if (name === "rescan") return json({ ok: true }, 202);
    if (name === "briefing/send") return json({ ok: true });   // nothing is sent from the online demo
    if (name === "ack") {   // "I'm on it": kept in this tab only
      let b = {}; try { b = JSON.parse((opts && opts.body) || "{}"); } catch (e) { /* ignore */ }
      if (b.release) delete ACKS[b.id]; else if (b.id && b.by) ACKS[b.id] = { by: String(b.by).slice(0, 30), at: Math.floor(Date.now() / 1000) };
      return json({ ok: true });
    }
    if (name === "mute") {   // "Mute": kept in this tab only
      let b = {}; try { b = JSON.parse((opts && opts.body) || "{}"); } catch (e) { /* ignore */ }
      if (b.unmute) delete MUTES[b.id];
      else if (b.id && b.by) MUTES[b.id] = { by: String(b.by).slice(0, 30), at: Math.floor(Date.now() / 1000), until: b.for === "never" ? null : Math.floor(Date.now() / 1000) + (b.for === "1h" ? 3600 : b.for === "24h" ? 86400 : (parseInt(b.for, 10) || 60) * 60) };
      return json({ ok: true });
    }
    let lang = "", bodyId = "";
    if (opts && opts.body) { try { const b = JSON.parse(opts.body); lang = b.lang || ""; bodyId = b.id || ""; } catch (e) { /* ignore */ } }
    const site = name.startsWith("ai/") ? "" : (u.searchParams.get("site") || "");
    const id = u.searchParams.get("id") || bodyId;
    await metaReady;
    const r = await realFetch(`data/${fnv(`${name}|${site}|${id}|${name.startsWith("ai/") ? lang : ""}`)}.json`);
    if (!r.ok) return json({ error: "not in the online demo" }, 404);
    const snap = meta.snapshot || 0;
    const off = snap ? Date.now() / 1000 - snap : 0;
    const out = shift(await r.json(), off, snap - 40 * 86400, snap + 2 * 86400);
    if (out && Array.isArray(out.alerts)) {
      const now = Date.now() / 1000, isMuted = (a) => MUTES[a.id] && (MUTES[a.id].until == null || MUTES[a.id].until > now);
      const hidden = out.alerts.filter(isMuted).map((a) => Object.assign({}, a, { muted: MUTES[a.id] }));
      out.alerts = out.alerts.filter((a) => !isMuted(a)).map((a) => (ACKS[a.id] ? Object.assign({}, a, { ack: ACKS[a.id] }) : a));
      if (name === "alerts") out.muted = hidden;
      if (name === "overview") {
        out.muted_count = hidden.length;
        if (out.alerts_count) hidden.forEach((a) => { if (out.alerts_count[a.severity] > 0) out.alerts_count[a.severity] -= 1; });
      }
    }
    return json(out);
  };

  // banner: this is a demo, here is how to install it
  document.addEventListener("DOMContentLoaded", () => {
    // I18n (i18n.js) is a global constant, not a property of window: read it by name, as the interface does
    const lang = typeof I18n !== "undefined" && I18n.lang ? I18n.lang : navigator.language || "";
    const fr = String(lang).startsWith("fr");
    const b = document.createElement("a");
    b.href = "https://github.com/B2ZO0/netcockpit";
    b.target = "_blank"; b.rel = "noopener";
    b.textContent = fr ? "Démo en ligne · réseau simulé  —  Installer NetCockpit ★ GitHub"
                       : "Live demo · simulated network  —  Get NetCockpit ★ GitHub";
    b.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:9999;padding:8px 14px;border-radius:999px;" +
      "background:linear-gradient(90deg,#7c3aed,#c026d3);color:#fff;font:600 13px/1.2 system-ui,sans-serif;" +
      "text-decoration:none;box-shadow:0 6px 20px rgba(124,58,237,.35)";
    // on a phone the navigation bar (56 px) runs along the bottom: the banner sits above it, never over it
    const phone = window.matchMedia ? window.matchMedia("(max-width: 760px)") : null;
    const place = () => {
      const small = !!(phone && phone.matches);
      b.style.bottom = small ? "68px" : "16px";
      const view = document.getElementById("view");
      if (view) view.style.paddingBottom = small ? "72px" : "";
    };
    place();
    if (phone && phone.addEventListener) phone.addEventListener("change", place);
    document.body.appendChild(b);
  });
})();
