/* Gráficas de columnas (una sola serie) en SVG, con eje Y redondeado y tooltip al pasar o tocar. */
(function () {
  "use strict";
  var source = document.getElementById("chart-data");
  if (!source) return;
  var data = JSON.parse(source.textContent);
  var NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, parent) {
    var n = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }

  // Máximo del eje = 4 pasos enteros y redondos (1, 2, 5, 10, 20, 25, 50…)
  function niceMax(v) {
    if (v <= 0) return 4;
    var raw = v / 4;
    var p = Math.pow(10, Math.floor(Math.log10(raw)));
    var steps = [1, 2, 2.5, 5, 10];
    for (var i = 0; i < steps.length; i++) {
      var step = steps[i] * p;
      if (step >= raw && step === Math.round(step)) return step * 4;
    }
    return 10 * p * 4;
  }
  function compact(n) { return n >= 1000 ? (n / 1000).toFixed(n % 1000 ? 1 : 0).replace(".", ",") + "K" : String(n); }

  // Columna con extremo de datos redondeado (4px) y base recta
  function columnPath(x, y, w, h) {
    var r = Math.min(4, w / 2, h);
    return "M" + x + "," + (y + h) + "V" + (y + r) + "Q" + x + "," + y + " " + (x + r) + "," + y +
      "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) + "V" + (y + h) + "Z";
  }

  function draw(box) {
    var rows = box.dataset.chart === "hours"
      ? data.hours.map(function (r) { return { label: String(r.hour).padStart(2, "0") + "h", value: r.count }; })
      : data.days.map(function (r) { return { label: r.label, value: r[box.dataset.key] }; });
    var unit = box.dataset.unit || "";
    box.innerHTML = "";
    var W = Math.max(280, box.clientWidth), H = 200;
    var m = { t: 16, r: 8, b: 26, l: 36 };
    var iw = W - m.l - m.r, ih = H - m.t - m.b;
    var max = niceMax(Math.max.apply(null, rows.map(function (r) { return r.value; }).concat([0])));
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img",
      "aria-label": "Gráfica de columnas: " + rows.length + " valores" }, box);
    var slot = iw / rows.length;
    var bw = Math.max(2, Math.min(24, slot - 2));

    // rejilla y eje Y
    for (var i = 0; i <= 4; i++) {
      var v = max * i / 4, y = m.t + ih - ih * i / 4;
      el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, class: i ? "grid" : "axis" }, svg);
      var t = el("text", { x: m.l - 6, y: y + 4, "text-anchor": "end", class: "tick" }, svg);
      t.textContent = compact(Math.round(v * 10) / 10);
    }
    // etiquetas X espaciadas
    var every = Math.ceil(rows.length / Math.max(1, Math.floor(iw / 44)));
    var maxIdx = 0;
    rows.forEach(function (r, i) { if (r.value > rows[maxIdx].value) maxIdx = i; });

    var tip = document.createElement("div");
    tip.className = "tooltip"; tip.hidden = true;
    box.appendChild(tip);

    rows.forEach(function (r, i) {
      var cx = m.l + slot * i + slot / 2;
      if (i % every === 0) {
        var lx = el("text", { x: cx, y: H - 8, "text-anchor": "middle", class: "tick" }, svg);
        lx.textContent = r.label;
      }
      var h = max ? ih * r.value / max : 0;
      if (r.value > 0) {
        el("path", { d: columnPath(cx - bw / 2, m.t + ih - h, bw, Math.max(h, 1)), class: "bar s" + box.dataset.series }, svg);
      }
      if (i === maxIdx && r.value > 0) {
        var vl = el("text", { x: cx, y: m.t + ih - h - 4, "text-anchor": "middle", class: "value" }, svg);
        vl.textContent = r.value;
      }
      // zona de toque más grande que la columna
      var hit = el("rect", { x: m.l + slot * i, y: m.t, width: slot, height: ih, class: "hit" }, svg);
      function show() {
        tip.innerHTML = "<strong></strong><span></span>";
        tip.firstChild.textContent = r.label;
        tip.lastChild.textContent = r.value + " " + unit;
        tip.hidden = false;
        var left = Math.min(Math.max(cx - tip.offsetWidth / 2, 0), W - tip.offsetWidth);
        tip.style.left = left + "px";
        tip.style.top = Math.max(0, m.t + ih - h - tip.offsetHeight - 8) + "px";
        hit.classList.add("on");
      }
      function hide() { tip.hidden = true; hit.classList.remove("on"); }
      hit.addEventListener("mouseenter", show);
      hit.addEventListener("mouseleave", hide);
      hit.addEventListener("touchstart", show, { passive: true });
    });
  }

  var boxes = document.querySelectorAll("[data-chart]");
  function all() { boxes.forEach(draw); }
  all();
  var t;
  window.addEventListener("resize", function () { clearTimeout(t); t = setTimeout(all, 150); });
})();
