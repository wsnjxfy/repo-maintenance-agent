"use strict";

const $ = (id) => document.getElementById(id);
let CATALOG = null;
let CURRENT = null;      // active run id
let SOURCE = null;       // EventSource
let BATCH = null;        // active batch: {kind, items, total, completed, perTask, cancelled}
let TOOL_SELECTIONS = {}; // toolset name -> Set of enabled tools

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}

async function postJSON(url, body) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}

function taskEntry(id) {
  return CATALOG.tasks.find((t) => t.task_id === id);
}

function showTab(name) {
  for (const btn of document.querySelectorAll(".tabs .tab")) {
    btn.classList.toggle("active", btn.dataset.tab === name);
  }
  for (const panel of document.querySelectorAll(".tab-panel")) {
    panel.classList.toggle("active", panel.id === "tab-" + name);
  }
  if (name === "history") loadHistory();
}

function toolsetEntry(name) {
  return (CATALOG.toolsets || []).find((entry) => entry.name === name);
}

function renderTools(toolsetName) {
  const box = $("tools");
  box.innerHTML = "";
  const entry = toolsetEntry(toolsetName);
  const names = entry ? entry.tools : [];
  if (!TOOL_SELECTIONS[toolsetName]) {
    TOOL_SELECTIONS[toolsetName] = new Set(names);
  }
  const enabled = TOOL_SELECTIONS[toolsetName];
  const byName = new Map(CATALOG.tools.map((tool) => [tool.name, tool]));
  for (const name of names) {
    const tool = byName.get(name);
    if (!tool) continue;
    const row = document.createElement("label");
    row.className = "tool-row";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = tool.name;
    cb.checked = enabled.has(tool.name) || tool.required;
    if (tool.required) {
      cb.checked = true;
      cb.disabled = true;
      row.classList.add("disabled");
    }
    cb.addEventListener("change", () => {
      if (cb.checked) enabled.add(tool.name);
      else enabled.delete(tool.name);
      validateSelection();
    });

    const nameSpan = document.createElement("span");
    nameSpan.className = "name";
    nameSpan.textContent = tool.name;
    row.append(cb, nameSpan);

    const tags = [];
    if (tool.is_edit) tags.push("编辑");
    if (tool.executes_code) tags.push("执行代码");
    if (tool.required) tags.push("必选");
    for (const t of tags) {
      const s = document.createElement("span");
      s.className = "tag"; s.textContent = t; row.append(s);
    }

    if (tool.doc) {
      const tip = document.createElement("span");
      tip.className = "tip";
      tip.textContent = tool.doc;         // styled hover box
      row.append(tip);
    }
    box.append(row);
  }
  validateSelection();
}

function selectedTools() {
  return [...document.querySelectorAll("#tools input:checked")].map((c) => c.value);
}

const RUN_ALL_BUTTONS = ["run-all-dev", "run-all-test"];
const PHASED_REQUIRED_TOOLS = ["read_lines", "run_visible_tests", "finish"];

function validateSelection() {
  const tools = selectedTools();
  const hasEdit = CATALOG.edit_tools.some((t) => tools.includes(t));
  const err = $("error");
  let problem = "";
  if (!hasEdit) {
    problem = `至少勾选一个编辑工具（${CATALOG.edit_tools.join("、")}）。`;
  } else if ($("workflow-phased").checked) {
    if ($("policy").value !== "llm") {
      problem = "phased workflow 需要 policy=llm。";
    } else if (!["repo-v2", "repo-v3"].includes($("toolset").value)) {
      problem = "phased workflow 需要 toolset=repo-v2 或 repo-v3。";
    } else {
      const missing = PHASED_REQUIRED_TOOLS.filter((name) => !tools.includes(name));
      if (missing.length) {
        problem = `phased workflow 缺少工具：${missing.join("、")}。`;
      }
    }
  }
  err.textContent = problem;
  const valid = !problem;
  const busy = CURRENT !== null || BATCH !== null;
  $("start").disabled = busy || !valid;
  for (const id of RUN_ALL_BUTTONS) $(id).disabled = busy || !valid;
  $("cancel").disabled = !busy;
}

function applyPhasedWorkflowDefaults() {
  if ($("workflow-phased").checked) {
    const policy = $("policy");
    if ([...policy.options].some((option) => option.value === "llm")) policy.value = "llm";
    const toolset = $("toolset");
    const preferred = [...toolset.options].find((option) => option.value === "repo-v3")
      || [...toolset.options].find((option) => option.value === "repo-v2");
    if (preferred) {
      toolset.value = preferred.value;
      renderTools(preferred.value);
    }
  }
  $("preflight-list").innerHTML = "";
  validateSelection();
}

function fillPolicies(entry) {
  const sel = $("policy");
  sel.innerHTML = "";
  for (const p of entry.policies) {
    const o = document.createElement("option");
    o.value = p; o.textContent = p; sel.append(o);
  }
  if (entry.policies.includes("llm")) sel.value = "llm";
}

function onTaskChange() {
  const entry = taskEntry($("task").value);
  $("task-notes").textContent = entry.notes || "";
  fillPolicies(entry);
  const toolset = $("toolset");
  toolset.disabled = Boolean(entry.locked_toolset);
  const hasTaskToolset = (CATALOG.toolsets || []).some((t) => t.name === entry.toolset);
  if (hasTaskToolset) toolset.value = entry.toolset;
  else if (!toolset.value && (CATALOG.toolsets || []).length) {
    toolset.value = CATALOG.toolsets[0].name;
  }
  renderTools(toolset.value);
  $("preflight-list").innerHTML = "";
}

async function runPreflight() {
  const task = $("task").value;
  const policy = $("policy").value;
  const budget = $("budget").value;
  const q = new URLSearchParams({ policy });
  if (budget) q.set("budget_usd", budget);
  const list = $("preflight-list");
  list.innerHTML = "<li>检查中…</li>";
  try {
    const { checks } = await getJSON(`/api/tasks/${task}/preflight?${q}`);
    list.innerHTML = "";
    for (const c of checks) {
      const li = document.createElement("li");
      li.innerHTML = `<span class="dot ${c.ok ? "ok" : "bad"}">${c.ok ? "●" : "●"}</span>` +
        `<span>${c.name}</span> <span class="muted">${c.detail || ""}</span>`;
      list.append(li);
    }
  } catch (e) {
    list.innerHTML = `<li class="bad">${e.message}</li>`;
  }
}

function resetResults() {
  $("steps").innerHTML = "";
  $("log").textContent = "";
  $("status-bar").innerHTML = "";
  $("result-summary").innerHTML = "";
  const f = $("report"); f.hidden = true; f.removeAttribute("src");
}

function addStep(step) {
  const li = document.createElement("li");
  li.className = step.ok === false ? "bad" : "ok";
  li.textContent = `${step.tool} → ${step.ok === false ? "error" : "ok"}` +
    (step.phase ? `  (${step.phase})` : "");
  $("steps").append(li);
}

function renderStatus(summary) {
  if (!summary) return;
  const bar = $("status-bar");
  const t = summary.tokens ? `${summary.tokens.prompt}+${summary.tokens.completion}` : "—";
  bar.innerHTML =
    `<span>步数 <b>${summary.steps ?? "—"}</b></span>` +
    `<span>actions <b>${summary.actions ?? "—"}${summary.max_actions != null ? " / " + summary.max_actions : ""}</b></span>` +
    `<span>wall <b>${summary.elapsed_seconds ?? "—"} / ${summary.wall_time_seconds ?? "—"}s</b></span>` +
    `<span>tokens <b>${t}</b></span>` +
    `<span>花费 <b>$${summary.cost_usd ?? 0}</b></span>` +
    `<span>status <b>${summary.status ?? "—"}</b></span>`;
}

function renderResult(runId, summary) {
  if (!summary) return;
  renderStatus(summary);
  const div = $("result-summary");
  const resolved = summary.resolved;
  const ev = summary.evaluation || {};
  const metrics = ev.metrics && typeof ev.metrics === "object" ? ev.metrics : {};
  let metricText = Object.entries(metrics)
    .filter(([, m]) => m && m.total != null)
    .map(([key, m]) => `${m.label || key} ${m.passed ?? "?"}/${m.total}`)
    .join(" · ");
  if (!metricText) {
    const reqs = ev.requirements, regs = ev.regressions;
    metricText = [reqs && reqs.total != null ? `F2P ${reqs.passed}/${reqs.total}` : "",
                  regs && regs.total != null ? `P2P ${regs.passed}/${regs.total}` : ""]
      .filter(Boolean).join(" ");
  }
  const art = (name) => `/api/runs/${runId}/artifacts/${name}`;
  div.innerHTML =
    `<p class="resolved-${resolved}">resolved: ${resolved}</p>` +
    (metricText ? `<p>${metricText}</p>` : "") +
    (ev.status ? `<p class="muted">evaluation: ${ev.status}</p>` : "") +
    `<p>` +
    `<a href="${art("report.html")}" target="_blank">report.html</a> · ` +
    `<a href="${art("summary.json")}" target="_blank">summary.json</a>` +
    (summary.final_patch ? ` · <a href="${art(summary.final_patch)}" target="_blank">final.patch</a>` : "") +
    (summary.llm_log ? ` · <a href="${art(summary.llm_log)}" target="_blank">llm_calls.jsonl</a>` : "") +
    `</p>`;
  const f = $("report");
  f.src = art("report.html");
  f.hidden = false;
}

function startStream(runId, onDone) {
  if (SOURCE) { SOURCE.close(); SOURCE = null; }
  SOURCE = new EventSource(`/api/runs/${runId}/stream`);
  SOURCE.addEventListener("log", (e) => {
    const log = $("log");
    log.textContent += JSON.parse(e.data).line + "\n";
    log.scrollTop = log.scrollHeight;
  });
  SOURCE.addEventListener("step", (e) => addStep(JSON.parse(e.data)));
  SOURCE.addEventListener("done", (e) => {
    const d = JSON.parse(e.data);
    renderResult(runId, d.summary);
    finishRun();
    loadHistory();
    if (onDone) onDone();
  });
  SOURCE.onerror = () => { /* server closes the stream after done */ };
}

function finishRun() {
  if (SOURCE) { SOURCE.close(); SOURCE = null; }
  CURRENT = null;
  $("cancel").disabled = true;
  validateSelection();
}

function buildRunBody(taskId = $("task").value) {
  return {
    task: taskId,
    toolset: $("toolset").value,
    policy: $("policy").value,
    workflow: $("workflow-phased").checked ? "phased" : "baseline",
    tools: selectedTools(),
    model: $("model").value || null,
    max_steps: parseInt($("max-steps").value, 10) || null,
    max_actions: parseInt($("max-actions").value, 10) || 60,
    max_tokens: parseInt($("max-tokens").value, 10) || 16384,
    wall_time_seconds: parseInt($("wall-time").value, 10) || 600,
    observation_limit: parseInt($("observation-limit").value, 10) || null,
    budget_usd: parseFloat($("budget").value) || null,
  };
}

function batchSize() {
  const count = parseInt($("batch-count").value, 10);
  if (!Number.isFinite(count) || count < 1) return 1;
  return Math.min(20, count);
}

async function start() {
  if (!CATALOG || CURRENT !== null || BATCH !== null) return;
  const count = batchSize();
  const body = buildRunBody();
  const items = Array.from({ length: count }, (_, index) => ({
    body, taskId: body.task, run: index + 1,
  }));
  $("error").textContent = "";
  BATCH = count > 1
    ? { kind: "task", items, total: count, completed: 0, perTask: count, cancelled: false }
    : null;
  updateBatchStatus();
  showTab("run");
  try {
    await startOne(items[0].body);
  } catch (e) {
    $("error").textContent = e.message;
    if (BATCH) stopBatch("批量未开始");
  }
}

async function startAll(group) {
  if (!CATALOG || CURRENT !== null || BATCH !== null) return;
  const tasks = CATALOG.tasks.filter((task) => task.group === group);
  if (!tasks.length) {
    $("error").textContent = `没有 ${group} 任务。`;
    return;
  }
  const policy = $("policy").value;
  const unsupported = tasks.filter((task) => !(task.policies || []).includes(policy));
  if (unsupported.length) {
    $("error").textContent =
      `策略 ${policy} 不适用于：${unsupported.map((task) => task.task_id).join("、")}`;
    return;
  }
  const count = batchSize();
  const total = tasks.length * count;
  if (total > 40 && !window.confirm(
      `将依次运行 ${tasks.length} 个 ${group} 任务 × ${count} 次，共 ${total} 个 run。继续？`)) {
    return;
  }
  const items = [];
  for (const task of tasks) {
    for (let run = 1; run <= count; run += 1) {
      items.push({ body: buildRunBody(task.task_id), taskId: task.task_id, run });
    }
  }
  $("error").textContent = "";
  BATCH = { kind: group, items, total: items.length, completed: 0,
            perTask: count, cancelled: false };
  updateBatchStatus();
  showTab("run");
  try {
    await startOne(items[0].body);
  } catch (e) {
    $("error").textContent = e.message;
    stopBatch("批量未开始");
  }
}

async function startOne(body) {
  resetResults();
  const { id } = await postJSON("/api/runs", body);
  CURRENT = id;
  validateSelection();
  startStream(id, onRunFinished);
}

function updateBatchStatus() {
  const status = $("batch-status");
  if (!BATCH) {
    status.textContent = "";
    return;
  }
  if (BATCH.completed >= BATCH.total) {
    status.textContent = `批量完成：${BATCH.total}/${BATCH.total}`;
    return;
  }
  if (BATCH.kind === "task") {
    status.textContent = `批量运行中：${BATCH.completed}/${BATCH.total}`;
    return;
  }
  const item = BATCH.items[BATCH.completed];
  const taskIds = [...new Set(BATCH.items.map((entry) => entry.taskId))];
  const taskIndex = taskIds.indexOf(item.taskId) + 1;
  status.textContent =
    `批量 ${BATCH.kind}：${BATCH.completed}/${BATCH.total}` +
    `（task ${taskIndex}/${taskIds.length}：${item.taskId}，第 ${item.run}/${BATCH.perTask} 次）`;
}

function onRunFinished() {
  if (!BATCH) return;
  if (BATCH.cancelled) { stopBatch("批量已取消"); return; }
  BATCH.completed += 1;
  if (BATCH.completed >= BATCH.total) {
    stopBatch(`批量完成：${BATCH.completed}/${BATCH.total}`);
    return;
  }
  updateBatchStatus();
  startOne(BATCH.items[BATCH.completed].body).catch((e) => {
    $("error").textContent = e.message;
    const completed = BATCH ? BATCH.completed : 0;
    const total = BATCH ? BATCH.total : 0;
    stopBatch(`批量中止：${completed}/${total}`);
  });
}

function stopBatch(message) {
  BATCH = null;
  $("batch-status").textContent = message || "";
  validateSelection();
}

async function cancel() {
  const batch = BATCH;
  if (batch) batch.cancelled = true;
  if (!CURRENT) {
    if (batch) stopBatch("批量已取消");
    return;
  }
  await postJSON(`/api/runs/${CURRENT}/cancel`, {}).catch(() => {});
  if (batch) stopBatch("批量已取消");
}

async function loadHistory() {
  try {
    const { runs } = await getJSON("/api/runs");
    const filter = $("history-task").value;
    const tb = $("history").querySelector("tbody");
    tb.innerHTML = "";
    let shown = 0;
    for (const r of runs) {
      const task = (r.config || {}).task;
      if (task === "toy") continue;
      if (filter && task !== filter) continue;
      shown += 1;
      const s = r.summary || {};
      const tr = document.createElement("tr");
      tr.className = "history-row";
      const time = new Date(r.created * 1000).toLocaleTimeString();
      const report = r.run_dir
        ? `<a href="/api/runs/${r.id}/artifacts/report.html" target="_blank">report</a>` : "";
      const versions = r.tool_versions || {};
      const versionText = Object.entries(versions)
        .map(([name, version]) => `${name} v${version}`).join(" · ") || "—";
      tr.innerHTML = `<td>${time}</td><td>${r.config.task}</td><td>${r.config.policy}</td>` +
        `<td>${r.agent_version || "—"}</td>` +
        `<td>${r.prompt_version || "—"}</td>` +
        `<td class="muted">${r.config.tools.length} 个</td>` +
        `<td class="tool-versions" title="${versionText}">${versionText}</td>` +
        `<td>${r.status}</td>` +
        `<td class="resolved-${s.resolved}">${s.resolved ?? ""}</td><td>${report}</td>`;
      tr.addEventListener("click", (event) => {
        if (event.target.closest("a")) return;
        openHistoryRun(r.id);
      });
      tb.append(tr);
    }
    $("history-count").textContent = `${shown} 笔`;
    if (!shown) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 10;
      td.className = "muted";
      td.textContent = filter ? "该 task 暂无评测记录。" : "暂无评测记录。";
      tr.append(td);
      tb.append(tr);
    }
  } catch (e) { /* ignore */ }
}

function openHistoryRun(runId) {
  if (BATCH) {
    $("error").textContent = "批量运行中，请先取消再查看历史。";
    return;
  }
  resetResults();
  CURRENT = runId;
  $("start").disabled = true;
  $("cancel").disabled = true;
  showTab("run");
  startStream(runId);
}

function taskOptionLabel(task) {
  if (!task.group) return `(old) ${task.title}`;
  const size = task.source_file_count === 1 ? "single" : "multi";
  return `(${task.group}, ${size}) ${task.title}`;
}

function fillTasks() {
  const select = $("task");
  const groups = new Map();
  for (const [key, label] of [["dev", "dev（开发集）"], ["test", "test（留测集）"]]) {
    const group = document.createElement("optgroup");
    group.label = label;
    groups.set(key, group);
  }
  for (const task of CATALOG.tasks) {
    const option = document.createElement("option");
    option.value = task.task_id;
    option.textContent = taskOptionLabel(task);
    (groups.get(task.group) || select).append(option);
  }
  for (const group of groups.values()) {
    if (group.childElementCount) select.append(group);
  }
}

async function init() {
  CATALOG = await getJSON("/api/catalog");
  const sel = $("task");
  for (const t of CATALOG.tasks) {
    const o = document.createElement("option");
    o.value = t.task_id; o.textContent = taskOptionLabel(t); sel.append(o);
  }
  sel.addEventListener("change", onTaskChange);
  const historySel = $("history-task");
  for (const t of CATALOG.tasks) {
    if (t.task_id === "toy") continue;
    const o = document.createElement("option");
    o.value = t.task_id; o.textContent = taskOptionLabel(t);
    historySel.append(o);
  }
  historySel.addEventListener("change", loadHistory);
  const toolsetSel = $("toolset");
  for (const ts of CATALOG.toolsets || []) {
    const o = document.createElement("option");
    o.value = ts.name; o.textContent = ts.name; toolsetSel.append(o);
  }
  toolsetSel.addEventListener("change", () => {
    renderTools(toolsetSel.value);
    $("preflight-list").innerHTML = "";
  });
  $("policy").addEventListener("change", () => {
    $("preflight-list").innerHTML = "";
    validateSelection();
  });
  $("workflow-phased").addEventListener("change", applyPhasedWorkflowDefaults);
  $("preflight-btn").addEventListener("click", runPreflight);
  $("start").addEventListener("click", start);
  $("cancel").addEventListener("click", cancel);
  $("run-all-dev").addEventListener("click", () => startAll("dev"));
  $("run-all-test").addEventListener("click", () => startAll("test"));
  for (const btn of document.querySelectorAll(".tabs .tab")) {
    btn.addEventListener("click", () => showTab(btn.dataset.tab));
  }
  onTaskChange();
}

init().catch((e) => { $("error").textContent = e.message; });
