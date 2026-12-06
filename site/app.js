const COLORS = ["#14f195", "#9945ff", "#f5a524", "#4cc9f0", "#ff5d73"];
const pct = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);

function fmtHours(h) {
  if (h == null) return "not yet reached";
  if (h < 1) return `${Math.round(h * 60)} minutes`;
  if (h < 48) { const v = +h.toFixed(1); return `${v} hour${v === 1 ? "" : "s"}`; }
  return `${+(h / 24).toFixed(1)} days`;
}

function curveDatasets(c, color, band = true) {
  const pts = (arr) => c.pt.map((t, i) => ({ x: t, y: arr[i] * 100 }));
  const ds = [{ label: `${c.label} (n=${c.n})`, data: pts(c.ps), borderColor: color, backgroundColor: color,
    stepped: true, pointRadius: 0, borderWidth: 2.5 }];
  if (band) {
    ds.push({ label: "_lo", data: pts(c.plo), borderWidth: 0, pointRadius: 0, stepped: true, fill: false });
    ds.push({ label: "_hi", data: pts(c.phi), borderWidth: 0, pointRadius: 0, stepped: true,
      fill: "-1", backgroundColor: color + "22" });
  }
  return ds;
}

function kmChart(el, curves, band = true) {
  const datasets = curves.flatMap((c, i) => curveDatasets(c, COLORS[i % COLORS.length], band));
  return new Chart(el, {
    type: "line",
    data: { datasets },
    options: {
      maintainAspectRatio: false, parsing: false, animation: false,
      interaction: { mode: "nearest", intersect: false },
      scales: {
        x: { type: "logarithmic", min: 0.25, max: 240,
          afterBuildTicks: (ax) => { ax.ticks = [0.25, 1, 3, 6, 12, 24, 72, 168].map((value) => ({ value })); }, title: { display: true, text: "Time since launch (hours, log scale)", color: "#9aa3b2" },
          ticks: { color: "#9aa3b2", callback: (v) => (v >= 24 ? `${v / 24}d` : v < 1 ? `${v * 60}m` : `${v}h`) },
          grid: { color: "#262c38" } },
        y: { min: 0, max: 100, title: { display: true, text: "% still trading", color: "#9aa3b2" },
          ticks: { color: "#9aa3b2", callback: (v) => `${v}%` }, grid: { color: "#262c38" } },
      },
      plugins: {
        legend: { labels: { color: "#eef1f6", filter: (l) => !l.text.startsWith("_") } },
        tooltip: { filter: (i) => !i.dataset.label.startsWith("_"),
          callbacks: { label: (i) => `${i.dataset.label}: ${i.parsed.y.toFixed(1)}% at ${fmtHours(i.parsed.x)}` } },
      },
    },
  });
}

function coxChart(el, cox) {
  const rows = [...cox.rows].sort((a, b) => b.hr - a.hr);
  new Chart(el, {
    type: "bar",
    data: {
      labels: rows.map((r) => r.label),
      datasets: [{ data: rows.map((r) => [r.lo, r.hi]), backgroundColor: rows.map((r) => (r.hr > 1 ? "#ff5d73aa" : "#14f195aa")),
        borderRadius: 4, barThickness: 14 }],
    },
    options: {
      indexAxis: "y", maintainAspectRatio: false, animation: false,
      scales: {
        x: { type: "logarithmic", min: 0.1, max: 10,
          afterBuildTicks: (ax) => { ax.ticks = [0.1, 0.25, 0.5, 1, 2, 4, 10].map((value) => ({ value })); }, title: { display: true, text: "Hazard ratio (log scale). Right of 1 = dies faster", color: "#9aa3b2" },
          ticks: { color: "#9aa3b2", callback: (v) => `${v}×` }, grid: { color: "#262c38" } },
        y: { ticks: { color: "#eef1f6" }, grid: { display: false } },
      },
      plugins: { legend: { display: false },
        tooltip: { callbacks: { label: (i) => { const r = rows[i.dataIndex];
          return `HR ${r.hr}× (95% CI ${r.lo}–${r.hi}), p=${r.p < 0.001 ? "<0.001" : r.p.toFixed(3)}`; } } } },
    },
  });
}

async function main() {
  const d = await (await fetch(`data.json?v=${Date.now()}`)).json();
  const h = d.headline, c = d.cohort;
  if (!d.overall) {
    document.getElementById("halflife").textContent = "being measured";
    document.getElementById("lede").textContent =
      `${(c.launches_recorded || 0).toLocaleString()} launchpad tokens recorded so far, and ${(c.sampled || 0).toLocaleString()} randomly sampled ones are being followed. ` +
      `The first survival estimates appear once tokens have been watched for ${d.gap_h} hours.`;
    document.querySelectorAll("main section").forEach((s) => (s.style.display = "none"));
    return;
  }
  document.getElementById("halflife").textContent = fmtHours(h.median_h);
  document.getElementById("lede").textContent =
    `Half of all new launchpad tokens stop trading within ${fmtHours(h.median_h)}. ` +
    (h.s168 != null ? `Only ${pct(h.s24)} are still trading a day after launch, and ${pct(h.s168)} after a week.`
      : h.s24 != null ? `Only ${pct(h.s24)} are still trading a day after launch.`
      : `Only ${pct(h.s1)} are still trading an hour after launch. Longer-range figures appear as the cohort ages.`);
  document.querySelectorAll(".thr").forEach((e) => (e.textContent = `$${d.threshold_usd}`));
  document.querySelectorAll(".gap").forEach((e) => (e.textContent = d.gap_h));
  const stats = [
    [c.est_launches.toLocaleString(), "launches covered (weighted)"],
    [c.tokens_followed.toLocaleString(), "tokens followed one by one"],
    [pct(c.stillborn_share), `never reach $${d.threshold_usd} in an hour`],
    [pct(h.s1), "still trading after 1 hour"],
    [h.s24 == null ? null : pct(h.s24), "still trading after 24 hours"],
  ].filter(([b]) => b != null);
  document.getElementById("stats").innerHTML = stats.map(([b, s]) => `<div class="stat"><b>${b}</b><span>${s}</span></div>`).join("");
  const ts = (s) => (s ? s.slice(0, 16).replace("T", " ") : "–");
  document.getElementById("updated").textContent =
    `Cohort: launches from ${ts(c.from)} to ${ts(c.to)} UTC. Updated ${ts(d.updated_at)} UTC. ` +
    (c.false_death_share != null ? `Check: ${pct(c.false_death_share)} of tokens went quiet for ${d.gap_h}h and later traded again.` : "");

  kmChart(document.getElementById("km"), [d.overall, ...d.by_launchpad]);

  document.getElementById("flags").innerHTML = d.flags.map((f, i) =>
    `<div class="mini"><h4>${f.curves[0].label} vs ${f.curves[1].label.toLowerCase()}</h4><div class="chart"><canvas id="flag${i}"></canvas></div></div>`).join("");
  d.flags.forEach((f, i) => kmChart(document.getElementById(`flag${i}`), f.curves, false));

  if (d.cox) {
    coxChart(document.getElementById("cox"), d.cox);
    document.getElementById("coxnote").textContent =
      `${d.cox.n.toLocaleString()} tokens, ${d.cox.events.toLocaleString()} deaths. Concordance ${d.cox.concordance} (0.5 = coin flip, 1 = perfect ranking).`;
  } else {
    document.getElementById("coxsec").style.display = "none";
  }

  document.querySelector("#recent tbody").innerHTML = d.recent.map((r) =>
    `<tr><td><a href="https://www.geckoterminal.com/solana/tokens/${r.token}" target="_blank" rel="noopener">${escapeHtml(r.symbol)}</a></td>
     <td>${r.launchpad}</td><td>${r.born.slice(0, 16).replace("T", " ")}</td>
     <td><span class="pill ${r.status === "alive" ? "alive" : "dead"}">${r.status}</span></td><td>${r.lived_h == null ? `never $${d.threshold_usd} in an hour` : fmtHours(r.lived_h)}</td><td>${pct(r.p)}</td></tr>`).join("");
  const ph = d.recent_pred_h || 24;
  document.getElementById("predh").textContent = `Model: chance alive at ${ph}h`;
  document.getElementById("prednote").textContent = `${ph} hour${ph === 1 ? "" : "s"}`;

  document.querySelector("#sens tbody").innerHTML = d.sensitivity.map((s) =>
    `<tr><td>$${s.threshold.toLocaleString()} per hour</td><td>${fmtHours(s.median_h)}</td><td>${pct(s.s1)}</td><td>${pct(s.s24)}</td><td>${pct(s.s168)}</td></tr>`).join("");
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

main().catch((e) => {
  document.getElementById("lede").textContent = "Could not load the latest data.";
  console.error(e);
});
