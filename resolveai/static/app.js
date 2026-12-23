const $ = (id) => document.getElementById(id);
const esc = (x) =>
  String(x)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const json = (x) => "<pre>" + esc(JSON.stringify(x, null, 2)) + "</pre>";
const tag = (x) => `<span class="tag ${esc(x)}">${esc(x)}</span>`;
const path = "/api/incidents";
let lab,
  selected,
  tab = "Timeline",
  timer,
  epoch = 0;
async function api(url, body) {
  const res = await fetch(
    url,
    body
      ? {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Resolve": "operator",
          },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (res.status === 429) throw Error("The lab is busy. Try again in a few seconds.");
  if (!res.ok)
    throw Error(
      "Request failed (" +
        res.status +
        "). Refresh to see the latest incident.",
    );
  return res.json();
}
function error(e) {
  $("error").textContent = e.message;
}
function trigger() {
  $("case").onchange = () => {
    $("report").value = lab.cases.find((c) => c.id === $("case").value).title;
  };
  $("case").onchange();
  $("dialog").showModal();
}
$("new").onclick = trigger;
$("close").onclick = () => $("dialog").close();
$("dismiss").onclick = () => $("evaluation").close();
$("bench").onclick = () => $("evaluation").showModal();
$("home").onclick = () => refresh();
$("form").onsubmit = async (e) => {
  e.preventDefault();
  e.submitter.disabled = true;
  try {
    selected = (
      await api(path, { case: $("case").value, report: $("report").value })
    ).id;
    tab = "Timeline";
    $("dialog").close();
    refresh();
  } catch (err) {
    $("dialog").close();
    error(err);
  } finally {
    e.submitter.disabled = false;
  }
};
function panel(r) {
  if (tab === "Timeline")
    return (
      r.timeline
        .map(
          (x) =>
            `<div class="event ${esc(x.step)}"><time>${x.time.slice(11, 19)}</time><i></i><div><b>${esc(x.step)}</b><p>${esc(x.detail)}</p></div></div>`,
        )
        .join("") || "Collecting telemetry…"
    );
  if (tab === "Tools")
    return (
      r.tools
        .map(
          (x) =>
            `<article><div class="row"><b>${esc(x.name)}</b><span>${x.ms} ms &nbsp; ${tag(x.status)}</span></div>${json(x.result)}</article>`,
        )
        .join("") || "No calls yet"
    );
  if (tab === "Evidence")
    return (
      r.docs
        .map(
          (d) =>
            `<article><b class="mono">${d.id} · ${d.score} similarity</b><p>${esc(d.text)}</p></article>`,
        )
        .join("") || "No matches"
    );
  if (tab === "Plan")
    return (
      "<ol>" + r.plan.map((x) => "<li>" + esc(x) + "</li>").join("") + "</ol>"
    );
  return `<a download="${r.id}.json" href="${path}/${r.id}">Download JSON report ↓</a>${json(r)}`;
}
function render(r) {
  let health = r.verification?.passed
    ? r.verification.after.health
    : r.observations.metrics?.health;
  let pending = r.status === "Awaiting approval";
  let hyps = r.hypotheses
    .filter((h) => h.confidence || h.state !== "pending")
    .slice(0, 4);
  $("detail").innerHTML =
    `<div class="card summary"><div class="pad"><div class="row"><b class="mono">${r.id}</b>${tag(r.severity)}${tag(r.status)}</div>
 <h2>${esc(r.report)}</h2><p>${r.category} &nbsp; / &nbsp; ${r.case} &nbsp; · &nbsp; ${r.created.slice(0, 19).replace("T", " ")} UTC</p></div>
 <div class="health"><small>SERVICE HEALTH</small>${["checkout", "database", "inventory"].map((k) => `<b><i class="dot ${health?.[k] === 200 ? "green" : health?.[k] ? "red" : ""}"></i>${k} &nbsp;<span class="mono">${health?.[k] || "—"}</span></b>`).join("")}</div></div>
 <div class="grid"><div class="card"><div class="tabs">${["Timeline", "Tools", "Evidence", "Plan", "Report"].map((t) => `<button class="${t === tab ? "on" : ""}">${t}</button>`).join("")}</div><div class="pad">${panel(r)}</div></div>
 <div class="side"><div class="card pad"><div class="row"><h3>Root cause analysis</h3><span class="mono">${r.tools.length} calls</span></div>
 ${hyps.map((h) => `<div class="row hyp"><b>${h.cause}</b><span class="mono">${h.state === "pending" ? "" : h.state + " · "}${Math.round(h.confidence * 100)}%</span></div><div class="bar ${h.state}"><div style="width:${100 * h.confidence}%"></div></div>`).join("") || "<p>Waiting for evidence</p>"}
 <p>${hyps.length ? "Heuristic confidence · " + hyps[0].refs.join(" / ") : "No supported hypotheses"}</p></div>
 <div class="card pad action"><h3>${r.status === "Resolved" ? "Verified recovery" : "Remediation"}</h3>
 <ol>${(r.recommendation || ["Assessing available evidence…"]).map((x) => "<li>" + esc(x) + "</li>").join("")}</ol>
 ${pending ? '<p>Approval applies only to this lab replica.</p><div class="row"><button id="approve" class="primary">Approve & verify</button><button id="reject">Reject</button></div>' : tag(r.status)}
 </div></div></div>`;
  document.querySelectorAll(".tabs button").forEach(
    (b) =>
      (b.onclick = () => {
        tab = b.textContent;
        render(r);
      }),
  );
  if (pending)
    for (const d of ["approve", "reject"])
      $(d).onclick = async () => {
        $("approve").disabled = $("reject").disabled = true;
        try {
          await api(path + "/" + r.id + "/decision", { decision: d });
          refresh();
        } catch (e) {
          error(e);
        }
      };
}
async function refresh() {
  clearTimeout(timer);
  const n = ++epoch;
  try {
    const list = await api(path);
    if (n !== epoch) return;
    $("error").textContent = "";
    selected = selected || list[0]?.id;
    $("count").textContent =
      list.filter((i) =>
        ["Investigating", "Awaiting approval", "Verifying"].includes(i.status),
      ).length + " active";
    $("queue").innerHTML =
      list
        .map(
          (i) =>
            `<button data-id="${i.id}" class="${i.id === selected ? "on" : ""}"><div class="row"><span class="mono">${i.id}</span>${tag(i.severity)}</div><strong>${esc(i.report.slice(0, 72))}</strong>${tag(i.status)}</button>`,
        )
        .join("") || '<p class="pad">No incidents yet</p>';
    document.querySelectorAll("#queue button").forEach(
      (b) =>
        (b.onclick = () => {
          selected = b.dataset.id;
          tab = "Timeline";
          refresh();
        }),
    );
    if (!selected) {
      $("detail").innerHTML =
        '<div class="card empty"><h2>Investigate a simulated outage</h2><p>Follow the evidence from the first alert to a verified checkout.</p><button class="primary" id="sample">Try a misleading alert →</button></div>';
      $("sample").onclick = () => {
        $("case").value = "LAB-103";
        trigger();
      };
      return;
    }
    const r = await api(path + "/" + selected);
    if (n !== epoch) return;
    render(r);
    if (list.some((x) => ["Investigating", "Verifying"].includes(x.status)))
      timer = setTimeout(refresh, 260);
  } catch (e) {
    error(e);
  }
}
async function init() {
  lab = await api("/api/lab");
  $("mode").textContent =
    "●  " + lab.mode + " lab   /   " + (lab.model || "Offline");
  $("privacy").textContent = lab.model
    ? "Report and lab evidence will be sent to the configured model. Use synthetic data only."
    : "Offline simulation. Use synthetic data only.";
  if (lab.public) {
    $("report").readOnly = true;
    $("privacy").textContent = "Interactive demo · Sample reports only. Your temporary queue is private to this browser. No API key required.";
  }
  $("case").innerHTML = lab.cases
    .map(
      (c) =>
        `<option value="${c.id}">${c.id} · ${esc(c.title)} (${c.variant})</option>`,
    )
    .join("");
  const b = lab.benchmark;
  $("results").innerHTML = b.agent
    ? `<table><tr><th>${b.agent.n} scenarios</th><th>Agent</th><th>Baseline</th></tr>${Object.entries(
        {
          accuracy: "Root cause",
          remediation: "Correct action",
          completion: "Completion",
          hallucination: "Unsupported outputs",
          latency_ms: "Mean ms",
          tools: "Mean calls",
          cost_usd: "Total USD",
        },
      )
        .map(
          ([k, v], i) =>
            `<tr><td>${v}</td>${[b.agent, b.baseline].map((x) => `<td>${i < 4 ? (x[k] * 100).toFixed(1) + "%" : x[k]}</td>`).join("")}</tr>`,
        )
        .join(
          "",
        )}</table><p>Saved synthetic benchmark · first matching log baseline. Unsupported outputs are a proxy for hallucinations.</p>`
    : "Run the evaluation suite to populate metrics.";
  refresh();
}
init().catch(error);
