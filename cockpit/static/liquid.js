/* NetCockpit : effets « liquide et verre » du style Nouveau.
   Tout est coupé avec Effets désactivés, sur un ordinateur qui demande moins d'animations,
   en style Classique et en mode télé. Rien ne bloque l'écran : les calques ignorent la souris
   et disparaissent d'eux-mêmes. */
const Liquid = (() => {
  const root = document.documentElement;
  const on = () => typeof Look !== "undefined" && Look.fx() && root.dataset.style === "new" && !document.body.classList.contains("tv-mode");
  const ss = { get: (k) => { try { return sessionStorage.getItem(k); } catch (e) { return "1"; } }, set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (e) { /* ignoré */ } } };
  const NS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------ ouverture : des gouttes se rejoignent et forment le logo, une fois par session
  const GOO = `<filter id="lq-goo" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur in="SourceGraphic" stdDeviation="9" result="b"/>
    <feColorMatrix in="b" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 22 -9"/></filter>`;
  function opening() {
    if (!on() || ss.get("cockpit.opened") || location.hash.startsWith("#/tv")) return;
    ss.set("cockpit.opened", "1");
    const el = document.createElement("div");
    el.id = "lq-open"; el.setAttribute("aria-hidden", "true");
    const drops = [[-150, -70, 26], [140, -110, 20], [170, 90, 24], [-120, 120, 18], [10, -170, 16], [-30, 160, 14]]
      .map(([x, y, r], i) => `<circle class="lq-drop" cx="200" cy="200" r="${r}" style="--dx:${x}px;--dy:${y}px;animation-delay:${i * 45}ms"/>`).join("");
    el.innerHTML = `<svg viewBox="0 0 400 400"><defs>${GOO}</defs>
      <g filter="url(#lq-goo)" class="lq-blob">${drops}<circle class="lq-core" cx="200" cy="200" r="46"/></g>
      <g class="lq-mark" fill="none" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="200" cy="200" r="52" stroke-width="9" pathLength="1"/>
        <path d="M157 208 243 189" stroke-width="9" pathLength="1"/>
        <path class="lq-chev" d="m177 224 23-19 23 19" stroke-width="10" pathLength="1"/></g></svg>`;
    document.body.appendChild(el);
    setTimeout(() => el.classList.add("out"), 1150);
    setTimeout(() => el.remove(), 1900);
  }

  // ------------------------------------------------------------ une goutte part du doigt ou de la souris à chaque clic sur un bouton
  function ripple(e) {
    if (!on()) return;
    const b = e.target.closest("#nav a, .rail-btn, button, .seg a, .gauge.click, .cat");
    if (!b || b.closest("#lq-open")) return;
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2.2;
    const s = document.createElement("span");
    s.className = "lq-ripple";
    s.style.cssText = `left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px;width:${d}px;height:${d}px`;
    if (getComputedStyle(b).position === "static") b.style.position = "relative";
    b.appendChild(s);
    setTimeout(() => s.remove(), 650);
  }

  // ------------------------------------------------------------ la pastille de verre glisse jusqu'à l'onglet choisi, en s'étirant
  let pill, lastRect;
  function movePill() {
    const nav = document.getElementById("nav");
    const a = nav && nav.querySelector("a.active");
    if (!nav) return;
    if (!pill) { pill = document.createElement("span"); pill.className = "lq-pill"; pill.setAttribute("aria-hidden", "true"); nav.prepend(pill); }
    if (!a) { pill.style.opacity = "0"; return; }
    const n = nav.getBoundingClientRect(), r = a.getBoundingClientRect();
    const x = r.left - n.left + nav.scrollLeft, y = r.top - n.top + nav.scrollTop;
    const anim = on() && lastRect && pill.style.opacity === "1";
    pill.style.transition = anim ? "" : "none";
    pill.style.width = `${r.width}px`; pill.style.height = `${r.height}px`;
    if (anim) {                                      // s'étire dans le sens du mouvement, puis reprend sa forme
      const dy = Math.abs(y - lastRect.y), dx = Math.abs(x - lastRect.x);
      pill.animate([{ scale: "1 1" }, { scale: dx > dy ? "1.35 .82" : ".82 1.35", offset: 0.35 }, { scale: "1 1" }], { duration: 520, easing: "cubic-bezier(.3,.7,.2,1)" });
    }
    pill.style.transform = `translate(${x}px, ${y}px)`;
    pill.style.opacity = "1";
    lastRect = { x, y };
    if (!anim) requestAnimationFrame(() => { pill.style.transition = ""; });
  }

  // ------------------------------------------------------------ changement d'écran : le contenu arrive comme à travers du verre dépoli
  function page(view) {
    if (!on() || view.classList.contains("enter")) return;
    view.classList.remove("lq-page"); void view.offsetWidth; view.classList.add("lq-page");
    clearTimeout(page.tm); page.tm = setTimeout(() => view.classList.remove("lq-page"), 700);
  }

  // ------------------------------------------------------------ la lumière suit le pointeur sur les cartes
  let lit = null, raf = 0, px = 0, py = 0;
  function light() {
    raf = 0;
    const el = on() && document.elementFromPoint(px, py);
    const card = el && el.closest(".panel, .gauge, .verdict, .tv-srv");
    if (lit && lit !== card) lit.classList.remove("lq-lit");
    lit = card || null;
    if (!card) return;
    const r = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${px - r.left}px`); card.style.setProperty("--my", `${py - r.top}px`);
    card.classList.add("lq-lit");
  }
  function pointer(e) { if (e.pointerType === "touch") return; px = e.clientX; py = e.clientY; if (!raf) raf = requestAnimationFrame(light); }

  // ------------------------------------------------------------ une nouvelle alerte tombe comme une goutte (pas au premier affichage)
  const seen = new Set();
  let primed = false;
  function drops(rootEl) {
    const items = [...(rootEl || document).querySelectorAll(".aitem[data-aid]")];
    const fresh = items.filter((x) => !seen.has(x.dataset.aid));
    fresh.forEach((x) => seen.add(x.dataset.aid));
    if (!primed) { primed = true; return; }
    if (!on()) return;
    fresh.forEach((x, i) => { x.style.animationDelay = `${i * 70}ms`; x.classList.add("lq-fall"); });
  }

  function init() {
    opening();
    document.addEventListener("pointerdown", ripple, { passive: true });
    document.addEventListener("pointermove", pointer, { passive: true });
    document.addEventListener("pointerleave", () => { if (lit) lit.classList.remove("lq-lit"); lit = null; });
    window.addEventListener("resize", () => { lastRect = null; movePill(); });
    if (typeof App !== "undefined") App.onRestyle(() => { lastRect = null; movePill(); });
  }

  return { init, opening, ripple, movePill, page, drops, on };
})();
