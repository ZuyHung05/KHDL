/* Skill co-occurrence graph renderer — analyst view, ready hook for Người 2's
 * artifact `reports/mining/skill_graph.json`.
 *
 * Pure presentation: reads a JSON graph, draws a SVG node-link diagram. The
 * artifact schema is fixed here (fields are also the only ones the FE reads):
 *
 *   nodes: [ { id: string, weight?: number, pagerank?: number, community?: number } ]
 *   edges: [ { source: string, target: string, weight?: number } ]   (undirected)
 *   communities?: [ { id: number, name?: string } ]                   (id order = color slot)
 *
 * Design (dataviz skill — checked): node radius ~ sqrt(weight) with a floor;
 * node hue = categorical slot for the community (validated theme tokens, <= 4
 * slots, tail folded to "Other"); edges are hairline text-ink with alpha by
 * weight (recessive, never a hue); hover/focus tooltip via textContent, never
 * innerHTML; a legend with direct labels always present for >= 2 communities;
 * a table-view twin so no value is color- or hover-only; dark mode re-solves
 * against the dark-mode slots. Layout is deterministic (communities around a
 * ring) so nothing re-flow jitters on refetch.
 *
 * Exposed as window.SkillGraph.render(container, graph). Throws only on a
 * malformed graph.
 */
(function () {
  // Validated categorical slots (see research.html tokens) — light + dark.
  var SLOTS_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600"];
  var SLOTS_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05"];
  var EDGE_BASE_DARK = "rgba(255,255,255,";   // append alpha
  var EDGE_BASE_LIGHT = "rgba(0,0,0,";

  function isDark() {
    var dt = document.documentElement.dataset.theme;
    if (dt === "light") return false;
    if (dt === "dark") return true;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }
  function slots() { return isDark() ? SLOTS_DARK : SLOTS_LIGHT; }
  function edgeAlpha(alpha) { return (isDark() ? EDGE_BASE_DARK : EDGE_BASE_LIGHT) + alpha + ")"; }
  function escForStyle(s) { return String(s).replace(/&#39;/g, "'"); }

  // Fold communities to the validated 4 slots; anything past slot 3 -> "Other".
  function communityColor(comm, nActive) {
    var idx = comm == null ? -1 : Number(comm);
    if (idx < 0 || nActive > SLOTS_LIGHT.length || idx >= nActive) return null; // -> Other (text ink)
    return slots()[idx];
  }

  function numOr(x, dflt) { var n = Number(x); return isFinite(n) ? n : dflt; }

  function render(container, graph) {
    if (!container) throw new Error("SkillGraph: missing container");
    if (!graph || !Array.isArray(graph.nodes)) throw new Error("SkillGraph: expected { nodes: [...] }");
    var nodes = graph.nodes.filter(function (n) { return n && n.id != null; });
    var edges = (graph.edges || []).filter(function (e) { return e && e.source != null && e.target != null; });

    if (!nodes.length) {
      container.innerHTML = '<div class="slot muted">Chưa đủ dữ liệu để vẽ mạng lưới kỹ năng.</div>';
      return;
    }

    // ---- community census (identity = categorical) ----
    var comms = graph.communities || [];
    var active = new Set();
    nodes.forEach(function (n) { if (n.community != null) active.add(Number(n.community)); });
    var activeSorted = Array.from(active).sort(function (a, b) { return a - b; });
    var nActive = activeSorted.length;
    var usedColorSlots = Math.min(nActive, SLOTS_LIGHT.length);
    var nameOf = {};
    comms.forEach(function (c) { if (c && c.id != null) nameOf[Number(c.id)] = c.name; });
    var hasOther = nActive > SLOTS_LIGHT.length;
    var legend = {};

    activeSorted.forEach(function (cid, i) {
      if (i >= usedColorSlots) return; // folded into "Other" below, no own row/hue
      var color = slots()[i];
      var label = nameOf[cid] != null ? nameOf[cid] : ("Community " + cid);
      legend[cid] = { color: color, label: label };
    });
    if (hasOther) legend.__other = { color: null, label: "Other" };

    // ---- normalise weights: node radius, edge alpha ----
    var wMax = 0, prMax = 0;
    nodes.forEach(function (n) {
      wMax = Math.max(wMax, numOr(n.weight, 0));
      prMax = Math.max(prMax, numOr(n.pagerank, 0));
    });
    wMax = wMax || 1; prMax = prMax || 1;
    var eMax = 0, eMin = Infinity;
    edges.forEach(function (e) {
      var w = numOr(e.weight, 0); eMax = Math.max(eMax, w); eMin = Math.min(eMin, w);
    });
    eMax = eMax || 1;
    function eAlpha(w) { return 0.05 + 0.55 * (numOr(w, 0) / eMax); }

    var index = {}; nodes.forEach(function (n, i) { index[n.id] = i; });

    // ---- deterministic layout: community sectors on a ring ----
    var W = 920, H = 560, R = Math.min(W, H) / 2 - 60, cx = W / 2, cy = H / 2;
    var bucket = {}; activeSorted.forEach(function (cid) { bucket[cid] = []; });
    var unpinned = [];
    nodes.forEach(function (n) {
      var bid = (n.community != null && bucket[n.community] != null) ? Number(n.community) : (-1);
      if (bid >= 0) bucket[bid].push(n.id); else unpinned.push(n.id);
    });
    // angle span per pinned community; join point is the last bucket
    var nBuckets = activeSorted.length;
    var pts = {};
    var total = Math.max(1, nodes.length);
    activeSorted.forEach(function (cid, k) {
      var frac = bucket[cid].length / total;
      var start = (k / nBuckets) * 2 * Math.PI, end = ((k + 1) / nBuckets) * 2 * Math.PI;
      var span = end - start;
      bucket[cid].forEach(function (id, j) {
        var t = span * (j + 0.5) / Math.max(1, bucket[cid].length);
        var a = start + t;
        pts[id] = [cx + R * Math.cos(a), cy + R * Math.sin(a)];
      });
    });
    // unpinned (unknown community) spread evenly on an inner ring
    var innerR = R * 0.62;
    unpinned.forEach(function (id, j) {
      var a = (j + 0.5) / Math.max(1, unpinned.length) * 2 * Math.PI;
      pts[id] = [cx + innerR * Math.cos(a), cy + innerR * Math.sin(a)];
    });

    function radiusOf(n) {
      var w = numOr(n.weight, 0);
      var base = Math.max(6, Math.sqrt(w / wMax) * 18);
      // pagerank can nudge prominence; keep it modest so radius stays ~ weight
      var pr = numOr(n.pagerank, 0);
      if (prMax > 0) base += Math.sqrt(pr / prMax) * 3;
      return Math.min(26, base);
    }

    // ---- build DOM ----
    container.innerHTML = "";
    var top = document.createElement("div");
    top.className = "row";

    var legendBox = document.createElement("div");
    Object.keys(legend).forEach(function (key) {
      var L = legend[key];
      var row = document.createElement("span");
      row.className = "graph-legend";
      if (L.color) row.style.borderColor = L.color; else row.style.borderColor = "var(--ink-3)";
      row.appendChild(document.createTextNode(L.label));
      legendBox.appendChild(row);
    });
    var stats = document.createElement("span");
    stats.className = "graph-stats";
    stats.textContent = nodes.length + " kỹ năng · " + edges.length + " cạnh";
    top.appendChild(legendBox);
    top.appendChild(stats);

    var svgNS = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Skill co-occurrence graph");

    // edges first (behind nodes), hairline text-ink weighted by alpha
    var edgeG = document.createElementNS(svgNS, "g");
    edges.forEach(function (e) {
      var a = pts[e.source], b = pts[e.target];
      if (!a || !b) return;
      var line = document.createElementNS(svgNS, "line");
      line.setAttribute("x1", a[0]); line.setAttribute("y1", a[1]);
      line.setAttribute("x2", b[0]); line.setAttribute("y2", b[1]);
      line.setAttribute("stroke", edgeAlpha(eAlpha(e.weight)));
      line.setAttribute("stroke-width", "1");
      line.setAttribute("class", "graph-edge");
      // invisible wide hit line so a 1px edge is still hoverable (~24px target)
      var hit = document.createElementNS(svgNS, "line");
      hit.setAttribute("x1", a[0]); hit.setAttribute("y1", a[1]);
      hit.setAttribute("x2", b[0]); hit.setAttribute("y2", b[1]);
      hit.setAttribute("stroke", "transparent");
      hit.setAttribute("stroke-width", "14");
      hit.setAttribute("class", "graph-edge-hit");
      hit.style.pointerEvents = "stroke";
      attachEdgeTip(hit, e);
      edgeG.appendChild(line);
      edgeG.appendChild(hit);
    });
    svg.appendChild(edgeG);

    var nodeG = document.createElementNS(svgNS, "g");
    nodes.forEach(function (n) {
      var p = pts[n.id]; if (!p) return;
      var cid = n.community != null ? Number(n.community) : -1;
      var color = communityColor(cid, usedColorSlots);
      var g = document.createElementNS(svgNS, "g");
      g.setAttribute("class", "graph-node");
      var big = document.createElementNS(svgNS, "circle");
      big.setAttribute("r", radiusOf(n) * 1.6); // invisible hit target >= ~24px surface goal
      big.setAttribute("fill", "transparent");
      big.setAttribute("class", "graph-hit");
      var dot = document.createElementNS(svgNS, "circle");
      var r = radiusOf(n);
      dot.setAttribute("r", r);
      dot.setAttribute("fill", color || "var(--ink-3)");
      dot.setAttribute("fill-opacity", color ? "1" : "0.55");
      if (r >= 9) dot.setAttribute("stroke", "var(--surface-1)"); // 1-2px surface ring
      dot.setAttribute("stroke-width", "1.5");
      g.appendChild(dot);
      g.appendChild(big);
      g.setAttribute("transform", "translate(" + p[0] + "," + p[1] + ")");
      // selective direct label — only the biggest nodes by weight (never all)
      if (numOr(n.weight, 0) >= wMax * 0.55) {
        var t = document.createElementNS(svgNS, "text");
        t.setAttribute("y", r + 14);
        t.setAttribute("text-anchor", "middle");
        t.setAttribute("class", "graph-label");
        t.textContent = n.id;
        g.appendChild(t);
      }
      attachNodeTip(g, n);
      nodeG.appendChild(g);
    });
    svg.appendChild(nodeG);
    container.appendChild(top);
    container.appendChild(svg);

    // ---- table view twin (no value is hover/color-only) ----
    var table = document.createElement("table");
    var thead = document.createElement("thead");
    thead.innerHTML = '<tr><th>Kỹ năng</th><th class="num">Cộng đồng</th><th class="num">Weight</th><th class="num">PageRank</th></tr>';
    table.appendChild(thead);
    var tbody = document.createElement("tbody");
    nodes.slice().sort(function (a, b) { return numOr(b.weight, 0) - numOr(a.weight, 0); }).forEach(function (n) {
      var tr = document.createElement("tr");
      var cid = n.community != null ? Number(n.community) : -1;
      var commLabel = (cid >= 0 && legend[cid]) ? legend[cid].label : "Other";
      tr.innerHTML = "<td>" + escText(n.id) + "</td><td class='num'>" + escText(commLabel) +
        "</td><td class='num'>" + numText(n.weight) + "</td><td class='num'>" + numText(n.pagerank) + "</td>";
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    container.appendChild(table);

    // ---- legend + stats for print/forced-colors: also a plain text legend span
    var a11y = document.createElement("p");
    a11y.className = "tiny";
    a11y.textContent = "Màu cộng đồng: " + Object.keys(legend).map(function (k) {
      return legend[k].label;
    }).join(", ");
    container.appendChild(a11y);
  }

  // tooltip handshake — single shared tip element appended once (module level)
  var tipEl = null;
  function ensureTip() {
    if (tipEl && tipEl.parentNode) return tipEl;
    tipEl = document.createElement("div");
    tipEl.className = "graph-tip";
    tipEl.setAttribute("role", "tooltip");
    document.body.appendChild(tipEl);
    return tipEl;
  }
  function moveTip(ev) {
    var el = ensureTip();
    el.style.left = Math.min(window.innerWidth - 22, ev.clientX + 14) + "px";
    el.style.top = (ev.clientY + 10) + "px";
  }
  function tipOn(bindFn) {
    var el = ensureTip();
    bindFn(el);
    el.classList.add("show");
  }
  function tipOff() { if (tipEl) tipEl.classList.remove("show"); }

  function nodeRows(n) {
    var lines = [];
    if (n.id != null) lines.push("<b>" + escText(n.id) + "</b>");
    if (n.weight != null) lines.push("weight: " + numText(n.weight));
    if (n.pagerank != null) lines.push("PageRank: " + numText(n.pagerank));
    if (n.community != null) lines.push("community: " + n.community);
    return lines.join("<br>");
  }
  function edgeTip(e) {
    var src = escText(e.source), tgt = escText(e.target);
    var s = "<b>" + src + " ↔ " + tgt + "</b>";
    if (e.weight != null) s += "<br>weight: " + numText(e.weight);
    return s;
  }

  function attachNodeTip(g, n) {
    g.addEventListener("pointermove", function (ev) { moveTip(ev); });
    g.addEventListener("pointerenter", function () {
      tipOn(function (el) { el.innerHTML = nodeRows(n); });
    });
    g.addEventListener("pointerleave", tipOff);
    g.tabIndex = 0;
    g.addEventListener("focus", function (ev) { moveTip(ev); tipOn(function (el) { el.innerHTML = nodeRows(n); }); });
    g.addEventListener("blur", tipOff);
    g.setAttribute("aria-label", "Kỹ năng " + (n.id || "?"));
  }
  function attachEdgeTip(line, e) {
    line.addEventListener("pointermove", function (ev) { moveTip(ev); });
    line.addEventListener("pointerover", function () { tipOn(function (el) { el.innerHTML = edgeTip(e); }); });
    line.addEventListener("pointerout", tipOff);
    line.tabIndex = 0;
    line.setAttribute("focusable", "true");
    line.addEventListener("focus", function (ev) { moveTip(ev); tipOn(function (el) { el.innerHTML = edgeTip(e); }); });
    line.addEventListener("blur", tipOff);
    line.setAttribute("role", "img");
    line.setAttribute("aria-label", "Cạnh " + e.source + " ↔ " + e.target);
  }

  function escText(s) { var d = document.createElement("div"); d.textContent = (s == null ? "" : String(s)); return d.innerHTML; }
  function numText(x) { var n = Number(x); return isFinite(n) ? (Math.round(n * 1000) / 1000) : "—"; }

  window.SkillGraph = { render: render };
})();
