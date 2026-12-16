/* Export draw.io (bêta) : la carte telle qu'elle est à l'écran, en fichier .drawio modifiable.
   Fonction pure, sans DOM : build(nodes, edges) renvoie le XML. Les noms viennent du réseau (DNS, SNMP, NetBIOS…) :
   tout est échappé, et les étiquettes restent du texte brut (html=0), jamais du HTML interprété par draw.io. */
"use strict";
const DrawIO = (() => {
  const xml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[c]))
    .replace(/\r?\n/g, "&#xa;");
  // couleur venue de l'interface : seulement un #rrggbb, sinon gris (rien d'autre n'entre dans l'attribut style)
  const hex = (c, dflt) => (/^#[0-9a-f]{6}$/i.test(c || "") ? c : dflt);

  const SHAPES = {
    internet: "ellipse;shape=cloud;", isp: "ellipse;shape=cloud;",
    site: "rounded=1;arcSize=20;", subnet: "rounded=1;arcSize=50;dashed=1;", group: "rounded=1;dashed=1;",
  };

  /* nodes : [{ id, label, x, y, role, color }] (x, y : centre, coordonnées de la carte)
     edges : [{ source, target, label, kind }] (kind « lan » : rattachement, en pointillés comme à l'écran) */
  function build(nodes, edges, name) {
    const ids = new Map();
    nodes.forEach((n, i) => ids.set(n.id, `n${i + 2}`));
    const W = 150, H = 56;
    // La carte place ses icônes plus serrées que des boîtes de 150 px : on écarte horizontalement juste assez pour que
    // deux voisins d'une même rangée ne se chevauchent pas (les rangées, elles, sont déjà assez espacées).
    const rows = new Map();
    nodes.forEach((n) => { const r = Math.round((Number(n.y) || 0) / 20); (rows.get(r) || rows.set(r, []).get(r)).push(Number(n.x) || 0); });
    let gap = Infinity;
    rows.forEach((xs) => { xs.sort((a, b) => a - b); for (let i = 1; i < xs.length; i++) if (xs[i] - xs[i - 1] > 1) gap = Math.min(gap, xs[i] - xs[i - 1]); });
    const sx = gap === Infinity ? 1 : Math.max(1, (W + 24) / gap);
    const cells = nodes.map((n) => {
      const shape = SHAPES[n.role] || "rounded=1;";
      const style = `${shape}whiteSpace=wrap;html=0;fillColor=#ffffff;strokeColor=${hex(n.color, "#9aa0b4")};strokeWidth=2;fontColor=#1f2333;fontSize=11;`;
      const x = Math.round((Number(n.x) || 0) * sx - W / 2), y = Math.round((Number(n.y) || 0) - H / 2);
      return `<mxCell id="${ids.get(n.id)}" value="${xml(n.label)}" style="${style}" vertex="1" parent="1">` +
        `<mxGeometry x="${x}" y="${y}" width="${W}" height="${H}" as="geometry"/></mxCell>`;
    });
    let k = 0;
    edges.forEach((e) => {
      const s = ids.get(e.source), t = ids.get(e.target);
      if (!s || !t) return;
      const dash = e.kind === "lan" || e.kind === "wifi" ? "dashed=1;" : "";
      cells.push(`<mxCell id="e${k++}" value="${xml(e.label)}" style="endArrow=none;html=0;${dash}strokeColor=#6b7088;fontSize=10;" edge="1" parent="1" source="${s}" target="${t}">` +
        `<mxGeometry relative="1" as="geometry"/></mxCell>`);
    });
    return `<mxfile host="NetCockpit"><diagram id="netcockpit" name="${xml(name || "NetCockpit")}">` +
      `<mxGraphModel grid="1" gridSize="10" guides="1" page="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>` +
      cells.join("") + `</root></mxGraphModel></diagram></mxfile>`;
  }

  return { build };
})();
if (typeof module !== "undefined") module.exports = DrawIO;
