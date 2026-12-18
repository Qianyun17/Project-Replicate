let currentCaseId = null;
let currentPortalToken = "";

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const text = await res.text();
  let data = {};
  try { data = JSON.parse(text); } catch (_) { data = { raw: text }; }
  return { status: res.status, ok: res.ok, data };
}

function showToast(msg, kind = "ok") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `banner banner-${kind}`;
  el.classList.remove("hidden");
}

function hideToast() {
  document.getElementById("toast").classList.add("hidden");
}

function parseRoute() {
  const raw = window.location.hash || "#/cases";
  const [pathPart, queryPart] = raw.replace(/^#\/?/, "").split("?");
  const segs = (pathPart || "cases").split("/").filter(Boolean);
  const query = new URLSearchParams(queryPart || "");
  if (segs[0] === "portal") return { view: "portal", token: query.get("token") || "" };
  if (segs[0] === "case" && segs[1]) return { view: "detail", caseId: decodeURIComponent(segs[1]) };
  if (segs[0] === "compare") return { view: "compare" };
  if (segs[0] === "templates") return { view: "templates" };
  return { view: "cases" };
}

function navigate(hash) {
  if (window.location.hash !== hash) window.location.hash = hash;
  else renderRoute();
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function loadTemplatesDropdown() {
  const { data } = await api("/api/templates");
  const sel = document.getElementById("new-template");
  const prev = sel.value;
  sel.innerHTML = "";
  for (const t of data.templates || []) {
    const o = document.createElement("option");
    o.value = t.id;
    o.textContent = `${t.name} (${t.items.length} 项)`;
    sel.appendChild(o);
  }
  if (prev && Array.from(sel.options).some((o) => o.value === prev)) sel.value = prev;
  return data.templates || [];
}

async function renderCasesView() {
  await loadTemplatesDropdown();
  const { data } = await api("/api/cases");
  const wrap = document.getElementById("cases-list");
  const cases = data.cases || [];
  if (cases.length === 0) {
    wrap.innerHTML = `<p style="color:var(--muted);">暂无案件，请在上方新建。</p>`;
    return;
  }
  const tbl = document.createElement("table");
  tbl.innerHTML = `<thead><tr><th>案件号</th><th>对象</th><th>场景</th><th>状态</th><th>未解冲突</th><th>操作</th></tr></thead><tbody></tbody>`;
  const tb = tbl.querySelector("tbody");
  for (const c of cases) {
    const tr = document.createElement("tr");
    tr.dataset.caseId = c.id;
    const pillClass = c.status === "已归档" ? "pill-ok" : c.conflicts.length > 0 ? "pill-danger" : "pill-warn";
    tr.innerHTML = `
      <td><strong>${c.id}</strong></td>
      <td>${c.counterpart}</td>
      <td>${c.scenario === "procurement" ? "采购资料" : "售后补图"}</td>
      <td><span class="pill ${pillClass}">${c.status}</span></td>
      <td>${c.conflicts.length}</td>
      <td><button type="button" class="btn btn-open-case">查看详情</button></td>
    `;
    tr.querySelector(".btn-open-case").addEventListener("click", () => navigate(`#/case/${encodeURIComponent(c.id)}`));
    tb.appendChild(tr);
  }
  wrap.innerHTML = "";
  wrap.appendChild(tbl);
}

async function renderDetailView(caseId) {
  currentCaseId = caseId;
  const { ok, data: c } = await api(`/api/cases/${encodeURIComponent(caseId)}`);
  if (!ok) {
    showToast(c.error || "案件加载失败", "danger");
    return;
  }

  const hdr = document.getElementById("detail-header-card");
  hdr.innerHTML = `
    <div class="row" style="justify-content:space-between;">
      <div>
        <h2 style="margin:0 0 4px;" id="detail-case-title">${c.id} · ${c.counterpart}</h2>
        <div style="color:var(--muted);font-size:13px;">${c.title} · 提交次数：${c.submissions.length}</div>
      </div>
      <div class="row">
        <span id="detail-case-status" class="pill ${c.status === "已归档" ? "pill-ok" : "pill-warn"}">${c.status}</span>
        <button id="btn-export-archive" class="btn" type="button">导出统一档案 JSON</button>
      </div>
    </div>
  `;
  hdr.querySelector("#btn-export-archive").addEventListener("click", async () => {
    const res = await api(`/api/cases/${encodeURIComponent(c.id)}/archive.json`);
    window.__lastArchiveJSON = res.data;
    showToast(`已导出案件 ${c.id} 统一档案 JSON`, "ok");
  });

  // Conflicts
  const confWrap = document.getElementById("detail-conflicts");
  if (c.conflicts.length === 0) {
    confWrap.innerHTML = `<div class="banner banner-ok" id="conflict-zero-banner">核验通过：当前无缺失或冲突项</div>`;
  } else {
    confWrap.innerHTML = "";
    for (const cf of c.conflicts) {
      const div = document.createElement("div");
      div.className = "banner banner-danger conflict-item";
      div.dataset.conflictCode = cf.code;
      div.textContent = cf.message;
      confWrap.appendChild(div);
    }
  }

  // Latest AI analysis (Grok)
  const aiWrap = document.getElementById("detail-ai-result");
  if (c.latest_ai) {
    const a = c.latest_ai;
    const r = a.result || {};
    const issuesHtml = (r.issues || []).map((x) => `<li>${x}</li>`).join("") || "<li>未发现额外疑点</li>";
    aiWrap.innerHTML = `
      <div class="item-card" id="ai-analysis-card" style="background:#eff6ff;border-color:#bfdbfe;">
        <div class="row" style="justify-content:space-between;margin-bottom:6px;">
          <strong>AI 深度核验结果（仅提疑点，由人工最终裁决）</strong>
          <span class="pill">${a.model} · ${a.request_id.slice(0, 12)}</span>
        </div>
        <ul style="margin:6px 0 8px 18px;padding:0;font-size:13px;">${issuesHtml}</ul>
        ${r.followup_message ? `<div style="font-size:13px;background:#fff;padding:8px 10px;border-radius:6px;border:1px solid #dbeafe;"><strong>建议追问话术：</strong>${r.followup_message}</div>` : ""}
        <div style="font-size:11px;color:var(--muted);margin-top:6px;">输入摘要：${a.input_sha256.slice(0, 16)}… ｜ 输出摘要：${a.output_sha256.slice(0, 16)}…</div>
      </div>
    `;
  } else {
    aiWrap.innerHTML = `<div style="font-size:12px;color:var(--muted);">可点击右上角「AI 深度核验（Grok）」对上传的非结构化文件执行真实模型核查。</div>`;
  }

  // Items
  const itemsWrap = document.getElementById("detail-items");
  itemsWrap.innerHTML = "";
  for (const it of c.items) {
    const card = document.createElement("div");
    card.className = "item-card" + (it.status === "approved" || it.status === "exception" ? " locked" : "");
    card.dataset.itemKey = it.item_key;
    const stMap = { missing: "待交", submitted: "待复核", approved: "已通过", rejected: "已退回补件", exception: "特批例外" };
    const fileHtml = it.file_id
      ? `<a href="/api/files/${encodeURIComponent(it.file_id)}" target="_blank">附件：${it.file_name} (${it.file_size} B)</a>`
      : `<span style="color:var(--muted);">暂无附件</span>`;
    card.innerHTML = `
      <div class="row" style="justify-content:space-between;margin-bottom:6px;">
        <strong>${it.label}</strong>
        <span class="pill item-status-pill">${stMap[it.status] || it.status}</span>
      </div>
      <div style="font-size:13px;margin-bottom:6px;">内容：${it.value_text || "（未填）"} ｜ ${fileHtml}</div>
      ${it.note ? `<div style="font-size:12px;color:var(--warn);margin-bottom:6px;">备注/例外：${it.note}</div>` : ""}
      <div class="row">
        <button type="button" class="btn btn-ok btn-item-approve">通过</button>
        <button type="button" class="btn btn-warn btn-item-reject">退回补件</button>
        <button type="button" class="btn btn-item-exception">标记特批例外</button>
      </div>
    `;
    card.querySelector(".btn-item-approve").addEventListener("click", async () => {
      await api(`/api/cases/${encodeURIComponent(c.id)}/review`, {
        method: "POST",
        body: JSON.stringify({ action: "item", item_key: it.item_key, decision: "approved", note: "" }),
      });
      renderDetailView(c.id);
    });
    card.querySelector(".btn-item-reject").addEventListener("click", async () => {
      const reason = window.__nextRejectNote || "请补充缺失或更正冲突信息";
      await api(`/api/cases/${encodeURIComponent(c.id)}/review`, {
        method: "POST",
        body: JSON.stringify({ action: "item", item_key: it.item_key, decision: "rejected", note: reason }),
      });
      renderDetailView(c.id);
    });
    card.querySelector(".btn-item-exception").addEventListener("click", async () => {
      const reason = window.__nextExceptionNote || "老供应商特批免检";
      await api(`/api/cases/${encodeURIComponent(c.id)}/review`, {
        method: "POST",
        body: JSON.stringify({ action: "item", item_key: it.item_key, decision: "exception", note: reason }),
      });
      renderDetailView(c.id);
    });
    itemsWrap.appendChild(card);
  }

  // Portal link
  const linkEl = document.getElementById("portal-link-input");
  linkEl.value = c.latest_token ? `${window.location.origin}/index.html#/portal?token=${encodeURIComponent(c.latest_token)}` : "";
}

async function renderCompareView() {
  const { data } = await api("/api/compare");
  const rows = data.rows || [];
  const wrap = document.getElementById("compare-table-wrap");
  if (rows.length === 0) {
    wrap.innerHTML = `<p style="color:var(--muted);">暂无采购比价记录。</p>`;
    return;
  }
  const tbl = document.createElement("table");
  tbl.innerHTML = `<thead><tr><th>案件号</th><th>供应商</th><th>状态</th><th>原报价</th><th>每箱件数</th><th>折算单件价（元/件）</th><th>证书主体</th></tr></thead><tbody></tbody>`;
  const tb = tbl.querySelector("tbody");
  for (const r of rows) {
    const tr = document.createElement("tr");
    tr.dataset.caseId = r.case_id;
    tr.innerHTML = `
      <td>${r.case_id}</td>
      <td>${r.counterpart}</td>
      <td>${r.status}</td>
      <td>${r.quote_price ? `${r.quote_price} 元/${r.quote_unit}` : "待报价"}</td>
      <td>${r.items_per_box || "-"}</td>
      <td class="unit-price-cell"><strong>${r.unit_price_per_piece}</strong></td>
      <td>${r.cert_entity || "-"}</td>
    `;
    tb.appendChild(tr);
  }
  wrap.innerHTML = "";
  wrap.appendChild(tbl);
}

async function renderTemplatesView() {
  const tpls = await loadTemplatesDropdown();
  const wrap = document.getElementById("templates-list");
  wrap.innerHTML = "";
  for (const t of tpls) {
    const div = document.createElement("div");
    div.className = "item-card";
    div.dataset.templateId = t.id;
    div.innerHTML = `
      <div class="row" style="justify-content:space-between;">
        <strong>${t.name}</strong>
        <span class="pill">${t.scenario === "procurement" ? "采购" : "售后"}</span>
      </div>
      <div style="font-size:13px;color:var(--muted);margin:4px 0;">${t.description}</div>
      <div style="font-size:12px;">必交项：${t.items.map((x) => `${x.label}${x.required ? "*" : ""}`).join(" ｜ ")}</div>
    `;
    wrap.appendChild(div);
  }
}

async function renderPortalView(token) {
  currentPortalToken = token;
  const errEl = document.getElementById("portal-error");
  const contentEl = document.getElementById("portal-content");
  errEl.classList.add("hidden");
  contentEl.innerHTML = "";

  const { status, ok, data } = await api(`/api/portal?token=${encodeURIComponent(token)}`);
  if (!ok) {
    errEl.textContent = `[HTTP ${status}] ${data.error || "无法访问此补件链接"}`;
    errEl.dataset.httpStatus = String(status);
    errEl.classList.remove("hidden");
    return;
  }

  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <h2 style="margin-top:0;" id="portal-case-title">受限补件入口 · ${data.case_id}（${data.counterpart}）</h2>
    <p style="color:var(--muted);margin-top:0;">仅展示当前案件所需材料；已通过材料已锁定免重交。</p>
  `;

  if (data.conflicts && data.conflicts.length > 0) {
    for (const cf of data.conflicts) {
      const b = document.createElement("div");
      b.className = "banner banner-warn";
      b.textContent = `需补充/核对：${cf.message}`;
      card.appendChild(b);
    }
  }

  // Procurement structured fields
  if (data.scenario === "procurement") {
    const quoteLocked = data.items.some((x) => x.item_key === "quote" && x.locked);
    const specLocked = data.items.some((x) => x.item_key === "spec" && x.locked);
    const certLocked = data.items.some((x) => x.item_key === "cert" && x.locked);

    const grid = document.createElement("div");
    grid.className = "grid-2";
    if (!quoteLocked) {
      grid.innerHTML += `
        <div class="field"><label for="p-quote-price">报价金额（元）</label><input id="p-quote-price" class="input" type="number" step="0.01" value="${data.fields.quote_price ?? ""}" /></div>
        <div class="field"><label for="p-quote-unit">报价单位</label><select id="p-quote-unit" class="select"><option value="箱" ${data.fields.quote_unit === "箱" ? "selected" : ""}>箱</option><option value="件" ${data.fields.quote_unit === "件" ? "selected" : ""}>件</option></select></div>
      `;
    } else {
      const lockedBox = document.createElement("div");
      lockedBox.className = "banner banner-ok";
      lockedBox.id = "portal-locked-quote";
      lockedBox.textContent = `报价单已审核通过（免重交）：${data.fields.quote_price} 元/${data.fields.quote_unit}`;
      card.appendChild(lockedBox);
    }
    if (!specLocked) {
      grid.innerHTML += `
        <div class="field"><label for="p-spec-unit">包装规格单位</label><select id="p-spec-unit" class="select"><option value="件" ${data.fields.spec_unit === "件" ? "selected" : ""}>件</option><option value="箱" ${data.fields.spec_unit === "箱" ? "selected" : ""}>箱</option></select></div>
        <div class="field"><label for="p-items-per-box">每箱数量（件/箱）</label><input id="p-items-per-box" class="input" type="number" value="${data.fields.items_per_box ?? ""}" placeholder="报价按箱时必填" /></div>
      `;
    }
    if (!certLocked) {
      grid.innerHTML += `
        <div class="field"><label for="p-cert-entity">证书主体名称</label><input id="p-cert-entity" class="input" type="text" value="${data.fields.cert_entity ?? ""}" placeholder="须与供应商名称一致" /></div>
      `;
    }
    card.appendChild(grid);
  }

  // Per-item text/file upload cards
  for (const it of data.items) {
    const ic = document.createElement("div");
    ic.className = "item-card" + (it.locked ? " locked" : "");
    ic.dataset.portalItemKey = it.item_key;
    if (it.locked) {
      ic.innerHTML = `<strong>${it.label}</strong> <span class="pill pill-ok">已通过 · 锁定免重交</span>`;
    } else {
      ic.innerHTML = `
        <div class="row" style="justify-content:space-between;margin-bottom:6px;">
          <strong>${it.label}</strong>
          <span class="pill pill-warn">${it.status === "rejected" ? "需补交" : "待提交"}</span>
        </div>
        ${it.kind === "text" ? `<input class="input portal-item-text" data-key="${it.item_key}" value="${it.value_text || ""}" placeholder="请输入内容..." style="margin-bottom:6px;" />` : ""}
        <input type="file" class="input portal-item-file" data-key="${it.item_key}" />
      `;
    }
    card.appendChild(ic);
  }

  const subBtn = document.createElement("button");
  subBtn.id = "btn-portal-submit";
  subBtn.type = "button";
  subBtn.className = "btn btn-primary";
  subBtn.textContent = "提交材料";
  subBtn.addEventListener("click", async () => {
    const fields = {};
    const qp = document.getElementById("p-quote-price");
    const qu = document.getElementById("p-quote-unit");
    const su = document.getElementById("p-spec-unit");
    const pb = document.getElementById("p-items-per-box");
    const ce = document.getElementById("p-cert-entity");
    if (qp) fields.quote_price = qp.value;
    if (qu) fields.quote_unit = qu.value;
    if (su) fields.spec_unit = su.value;
    if (pb) fields.items_per_box = pb.value;
    if (ce) fields.cert_entity = ce.value;

    const item_values = {};
    card.querySelectorAll(".portal-item-text").forEach((el) => {
      if (el.value.trim()) item_values[el.dataset.key] = el.value.trim();
    });

    const files = {};
    for (const fi of card.querySelectorAll(".portal-item-file")) {
      const f = fi.files && fi.files[0];
      if (!f) continue;
      if (f.size > 10 * 1024 * 1024) {
        showToast(`文件 ${f.name} 超过 10 MB 限制`, "danger");
        return;
      }
      const b64 = await readFileAsBase64(f);
      files[fi.dataset.key] = { name: f.name, size: f.size, mime_type: f.type || "application/octet-stream", content_base64: b64 };
    }

    const subKey = window.__customSubmissionKey || `sub_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    const res = await api("/api/portal/submit", {
      method: "POST",
      body: JSON.stringify({ token: currentPortalToken, submission_key: subKey, fields, item_values, files }),
    });
    if (!res.ok) {
      showToast(`[HTTP ${res.status}] ${res.data.error || "提交失败"}`, "danger");
      return;
    }
    showToast("材料已提交并归回本案件", "ok");
    renderPortalView(currentPortalToken);
  });
  card.appendChild(subBtn);
  contentEl.appendChild(card);
}

async function renderRoute() {
  hideToast();
  const route = parseRoute();
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.route === route.view));

  if (route.view === "cases") {
    document.getElementById("view-cases").classList.remove("hidden");
    await renderCasesView();
  } else if (route.view === "detail") {
    document.getElementById("view-detail").classList.remove("hidden");
    await renderDetailView(route.caseId);
  } else if (route.view === "compare") {
    document.getElementById("view-compare").classList.remove("hidden");
    await renderCompareView();
  } else if (route.view === "templates") {
    document.getElementById("view-templates").classList.remove("hidden");
    await renderTemplatesView();
  } else if (route.view === "portal") {
    document.getElementById("view-portal").classList.remove("hidden");
    await renderPortalView(route.token);
  }
}

function init() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => navigate(`#/${btn.dataset.route}`));
  });
  document.getElementById("btn-back-cases").addEventListener("click", () => navigate("#/cases"));

  document.getElementById("btn-create-case").addEventListener("click", async () => {
    const id = document.getElementById("new-case-id").value.trim();
    const counterpart = document.getElementById("new-counterpart").value.trim();
    const title = document.getElementById("new-title").value.trim();
    const template_id = document.getElementById("new-template").value;
    const res = await api("/api/cases", {
      method: "POST",
      body: JSON.stringify({ id, counterpart, title, template_id }),
    });
    if (!res.ok) {
      showToast(res.data.error || "创建失败", "danger");
      return;
    }
    document.getElementById("new-case-id").value = "";
    document.getElementById("new-counterpart").value = "";
    document.getElementById("new-title").value = "";
    showToast(`案件 ${id} 已创建`, "ok");
    await renderCasesView();
  });

  document.getElementById("btn-issue-token").addEventListener("click", async () => {
    if (!currentCaseId) return;
    const hrs = Number(document.getElementById("token-ttl-hours").value) || 24;
    const res = await api(`/api/cases/${encodeURIComponent(currentCaseId)}/token`, {
      method: "POST",
      body: JSON.stringify({ ttl_seconds: Math.round(hrs * 3600) }),
    });
    if (!res.ok) {
      showToast(res.data.error || "生成失败", "danger");
      return;
    }
    document.getElementById("portal-link-input").value = `${window.location.origin}/index.html#/portal?token=${encodeURIComponent(res.data.token)}`;
    showToast("受限补件链接已生成", "ok");
  });

  document.getElementById("btn-open-portal").addEventListener("click", () => {
    const link = document.getElementById("portal-link-input").value;
    if (!link) return;
    const hashIdx = link.indexOf("#/");
    if (hashIdx >= 0) navigate(link.slice(hashIdx));
  });

  document.getElementById("btn-archive-case").addEventListener("click", async () => {
    if (!currentCaseId) return;
    const res = await api(`/api/cases/${encodeURIComponent(currentCaseId)}/review`, {
      method: "POST",
      body: JSON.stringify({ action: "archive" }),
    });
    if (!res.ok) {
      showToast(res.data.error || "归档失败", "danger");
      return;
    }
    showToast(`案件 ${currentCaseId} 已确认归档`, "ok");
    await renderDetailView(currentCaseId);
  });

  document.getElementById("btn-ai-analyze").addEventListener("click", async () => {
    if (!currentCaseId) return;
    const btn = document.getElementById("btn-ai-analyze");
    btn.disabled = true;
    btn.textContent = "Grok 核验中...";
    try {
      const res = await api(`/api/cases/${encodeURIComponent(currentCaseId)}/ai-analyze`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (!res.ok) {
        showToast(res.data.error || "AI 核验失败", "danger");
        return;
      }
      showToast(`AI 深度核验完成（${res.data.model}）`, "ok");
      await renderDetailView(currentCaseId);
    } finally {
      btn.disabled = false;
      btn.textContent = "AI 深度核验（Grok）";
    }
  });

  document.getElementById("btn-save-template").addEventListener("click", async () => {
    if (!currentCaseId) return;
    const name = document.getElementById("save-tpl-name").value.trim();
    const res = await api("/api/templates", {
      method: "POST",
      body: JSON.stringify({ case_id: currentCaseId, name }),
    });
    if (!res.ok) {
      showToast(res.data.error || "保存模板失败", "danger");
      return;
    }
    document.getElementById("save-tpl-name").value = "";
    showToast(`模板「${name}」已保存`, "ok");
  });

  document.getElementById("btn-export-compare-csv").addEventListener("click", async () => {
    const res = await fetch("/api/compare.csv");
    const csv = await res.text();
    window.__lastCompareCSV = csv;
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "comparison.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 500);
    showToast("比价表 CSV 已导出", "ok");
  });

  window.addEventListener("hashchange", () => renderRoute());
  renderRoute();
}

init();
