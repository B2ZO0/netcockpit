(function () { // look before the first paint, to avoid a flash: theme, style, effects, accent color, density
    var root = document.documentElement;
    function get(k) { try { return JSON.parse(localStorage.getItem("cockpit." + k)); } catch (e) { return null; } }
    var th = get("theme");
    if (th !== "day" && th !== "night") th = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "day" : "night";
    root.dataset.theme = th;
    var look = get("look") || {};
    root.dataset.style = look.style === "classic" ? "classic" : "new";
    root.dataset.fx = look.fx === false ? "off" : "on";
    root.dataset.tvfx = look.tvfx === false ? "off" : "on";
    root.dataset.accent = /^(violet|blue|teal|green|orange|red|rose|graphite)$/.test(look.accent || "") ? look.accent : "violet";
    root.dataset.density = look.density === "compact" ? "compact" : "comfy";
  })();
