/* Admin charts: gradient area for revenue, doughnuts with the total in the centre. */
(function () {
  "use strict";
  var el = document.getElementById("chart-data");
  if (!el || !window.Chart) return;
  var data = JSON.parse(el.textContent);
  var css = getComputedStyle(document.documentElement);
  var primary = css.getPropertyValue("--primary").trim() || "#8A4B08";
  var palette = [primary, "#D97706", "#2F6F4E", "#3B6EA8", "#B4432F", "#8C8577", "#E9B872"];
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var inr = function (v) { return "₹" + Math.round(v).toLocaleString("en-IN"); };
  Chart.defaults.font.family = "Inter, system-ui, sans-serif";
  Chart.defaults.color = "#6B6258";
  if (reduce) Chart.defaults.animation = false;

  var rev = document.getElementById("ch-revenue");
  if (rev) {
    var ctx = rev.getContext("2d");
    new Chart(ctx, {
      type: "line",
      data: { labels: data.revenue.labels, datasets: [{
        data: data.revenue.values, borderColor: primary, borderWidth: 2.5, tension: 0.35, fill: true, pointRadius: 0,
        pointHoverRadius: 5, pointBackgroundColor: primary,
        backgroundColor: function (c) {
          var a = c.chart.chartArea; if (!a) return "transparent";
          var g = c.chart.ctx.createLinearGradient(0, a.top, 0, a.bottom);
          g.addColorStop(0, "rgba(138,75,8,.28)"); g.addColorStop(1, "rgba(138,75,8,0)"); return g;
        } }] },
      options: { maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) { return " " + inr(c.parsed.y); } } } },
        scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 8 } },
                  y: { beginAtZero: true, border: { display: false }, grid: { color: "#EFE9E1" }, ticks: { callback: function (v) { return inr(v); }, maxTicksLimit: 5 } } } }
    });
  }

  ["status", "category", "method"].forEach(function (key) {
    var c = document.getElementById("ch-" + key), d = data[key];
    if (!c || !d) return;
    var total = d.values.reduce(function (a, b) { return a + b; }, 0);
    var money = key === "category";
    var t = document.querySelector("[data-total=" + key + "]");
    if (t) t.textContent = money ? inr(total) : total.toLocaleString("en-IN");
    if (!total) { c.parentNode.insertAdjacentHTML("beforeend", '<p class="small muted center">No data yet</p>'); return; }
    var center = c.parentNode.querySelector(".doughnut-center");
    var place = { id: "place", afterLayout: function (ch) {
      var a = ch.chartArea; if (!center || !a) return;
      center.style.inset = "auto"; center.style.left = a.left + "px"; center.style.top = a.top + "px";
      center.style.width = (a.right - a.left) + "px"; center.style.height = (a.bottom - a.top) + "px";
    } };
    new Chart(c, {
      type: "doughnut", plugins: [place],
      data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: palette, borderColor: "#fff", borderWidth: 3, hoverOffset: 6 }] },
      options: { maintainAspectRatio: false, cutout: "72%", layout: { padding: { bottom: 4 } },
        plugins: { legend: { position: "bottom", labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, padding: 14, font: { size: 12 } } },
          tooltip: { callbacks: { label: function (x) {
            var pct = Math.round(x.parsed / total * 1000) / 10;
            return " " + x.label + ": " + (money ? inr(x.parsed) : x.parsed) + " (" + pct + "%)";
          } } } } }
    });
  });
})();
