import {
  MAX_FREE_FILE_BYTES,
  clone,
  createDefaultForm,
  createBlock,
  filterCatalog,
  splitPages,
  evaluateFormState,
  interpolateText,
  checkAccessGate,
  validateVisibleBlocks,
  checkDuplicateSubmission,
  publishFormSnapshot,
  generateEmbedCode,
  serializeCSV,
} from "./engine.js";

const STORAGE_KEY = "tally_local_workspace_v1";

let workspace = loadWorkspace();
let undoStack = [];
let focusedBlockId = null;
let openMenuBlockId = null;
let slashSelectedIdx = 0;
let lastView = "";

// Ephemeral respondent runner state (per fill/preview view)
let runnerState = {
  answers: {},
  hidden: {},
  errors: {},
  pageIdx: 0,
  submitted: false,
  duplicateError: "",
  enteredPassword: "",
};

function loadWorkspace() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.forms) && parsed.forms.length > 0) {
        return parsed;
      }
    }
  } catch (_) {}
  const f1 = createDefaultForm("form-1");
  return { activeFormId: f1.id, forms: [f1] };
}

function saveWorkspace() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(workspace));
}

function getActiveForm() {
  return workspace.forms.find((f) => f.id === workspace.activeFormId) || workspace.forms[0];
}

function pushUndo() {
  undoStack.push(clone(getActiveForm()));
  if (undoStack.length > 50) undoStack.shift();
}

function doUndo() {
  if (undoStack.length === 0) return false;
  const prev = undoStack.pop();
  const idx = workspace.forms.findIndex((f) => f.id === prev.id);
  if (idx >= 0) workspace.forms[idx] = prev;
  saveWorkspace();
  renderAll();
  showToast("已撤销最近一次修改", "success");
  return true;
}

function showToast(msg, kind = "info") {
  const el = document.getElementById("global-toast");
  if (!el) return;
  el.textContent = msg;
  el.className = "banner" + (kind === "error" ? " banner-error" : kind === "success" ? " banner-success" : "");
  el.classList.remove("hidden");
}

function hideToast() {
  const el = document.getElementById("global-toast");
  if (el) el.classList.add("hidden");
}

function applyTheme(style) {
  const s = style || { theme: "light", accentColor: "#111827", maxWidth: 720 };
  document.body.setAttribute("data-theme", s.theme === "dark" ? "dark" : "light");
  if (/^#[0-9a-fA-F]{3,8}$/.test(s.accentColor || "")) {
    document.documentElement.style.setProperty("--accent", s.accentColor);
  }
  const w = Number(s.maxWidth);
  if (Number.isFinite(w) && w >= 480 && w <= 1080) {
    document.documentElement.style.setProperty("--max-width", `${w}px`);
  }
}

// Parse route from window.location.hash
function parseRoute() {
  const raw = window.location.hash || "#/build";
  const [pathPart, queryPart] = raw.replace(/^#\/?/, "").split("?");
  const segs = (pathPart || "build").split("/").filter(Boolean);
  const query = {};
  if (queryPart) {
    const sp = new URLSearchParams(queryPart);
    for (const [k, v] of sp.entries()) query[k] = v;
  }
  // Also merge window.location.search for direct ?param=val access
  if (window.location.search) {
    const sp2 = new URLSearchParams(window.location.search);
    for (const [k, v] of sp2.entries()) {
      if (!(k in query)) query[k] = v;
    }
  }
  if (segs[0] === "r" && segs[1]) {
    const pageNum = segs[2] === "page" && segs[3] ? Math.max(1, Number(segs[3]) || 1) : 1;
    return { view: "fill", formId: segs[1], pageIdx: pageNum - 1, query };
  }
  const view = ["build", "preview", "share", "submissions", "settings"].includes(segs[0]) ? segs[0] : "build";
  return { view, formId: workspace.activeFormId, pageIdx: 0, query };
}

function navigateTo(hash) {
  if (window.location.hash !== hash) {
    window.location.hash = hash;
  } else {
    renderRoute();
  }
}

function renderTopbar(route) {
  const form = getActiveForm();
  const sel = document.getElementById("form-select");
  sel.innerHTML = "";
  for (const f of workspace.forms) {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = f.title || f.id;
    if (f.id === form.id) opt.selected = true;
    sel.appendChild(opt);
  }
  document.getElementById("sub-count-badge").textContent = String((form.submissions || []).length);
  const tag = document.getElementById("publish-status-tag");
  tag.textContent = form.status === "published" ? "已发布" : "草稿";

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.route === route.view);
  });
}

function renderBuildView() {
  const form = getActiveForm();
  applyTheme(form.style);

  const titleEl = document.getElementById("title-input");
  const descEl = document.getElementById("desc-input");
  if (titleEl.value !== form.title) titleEl.value = form.title;
  if (descEl.value !== form.description) descEl.value = form.description;

  document.getElementById("style-theme").value = form.style.theme || "light";
  document.getElementById("style-accent").value = form.style.accentColor || "#111827";
  document.getElementById("style-width").value = String(form.style.maxWidth || 720);

  const list = document.getElementById("block-list");
  list.innerHTML = "";

  const inputChoices = form.blocks.filter(
    (b) => !["heading", "text", "page_break", "thank_you", "logic"].includes(b.type)
  );

  form.blocks.forEach((b, idx) => {
    const row = document.createElement("div");
    row.className = "block-row" + (focusedBlockId === b.id ? " focused" : "");
    row.dataset.blockId = b.id;
    row.dataset.blockType = b.type;
    row.addEventListener("click", () => {
      focusedBlockId = b.id;
      document.querySelectorAll(".block-row").forEach((r) => r.classList.toggle("focused", r.dataset.blockId === b.id));
    });

    // Left handle & menu
    const handleWrap = document.createElement("div");
    handleWrap.className = "block-handle-wrap";
    const handleBtn = document.createElement("button");
    handleBtn.type = "button";
    handleBtn.className = "block-handle";
    handleBtn.textContent = "⋮⋮";
    handleBtn.title = "块操作菜单";
    handleBtn.setAttribute("aria-label", `块操作菜单 ${b.label || b.type}`);
    handleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      openMenuBlockId = openMenuBlockId === b.id ? null : b.id;
      renderBuildView();
    });
    handleWrap.appendChild(handleBtn);

    if (openMenuBlockId === b.id) {
      const menu = document.createElement("div");
      menu.className = "block-menu";
      const actions = [
        { label: "Move Up", fn: () => moveBlock(idx, idx - 1) },
        { label: "Move Down", fn: () => moveBlock(idx, idx + 1) },
        { label: "Duplicate", fn: () => duplicateBlock(idx) },
        { label: "Delete", danger: true, fn: () => deleteBlock(idx) },
      ];
      for (const act of actions) {
        const mb = document.createElement("button");
        mb.type = "button";
        mb.textContent = act.label;
        if (act.danger) mb.className = "danger";
        mb.addEventListener("click", (e) => {
          e.stopPropagation();
          openMenuBlockId = null;
          act.fn();
        });
        menu.appendChild(mb);
      }
      handleWrap.appendChild(menu);
    }

    const body = document.createElement("div");
    body.className = "block-body";

    const meta = document.createElement("div");
    meta.className = "block-meta";
    const typeTag = document.createElement("span");
    typeTag.className = "tag";
    typeTag.textContent = `${b.type} (${b.id})`;
    meta.appendChild(typeTag);

    if (!["heading", "text", "page_break", "thank_you", "logic", "hidden", "calc"].includes(b.type)) {
      const reqLabel = document.createElement("label");
      const reqChk = document.createElement("input");
      reqChk.type = "checkbox";
      reqChk.checked = Boolean(b.required);
      reqChk.addEventListener("change", () => {
        pushUndo();
        b.required = reqChk.checked;
        saveWorkspace();
      });
      reqLabel.appendChild(reqChk);
      reqLabel.appendChild(document.createTextNode(" 必填"));
      meta.appendChild(reqLabel);
    }
    body.appendChild(meta);

    if (b.type === "page_break") {
      const p = document.createElement("div");
      p.innerHTML = "<strong>—— 分页符（New Page）——</strong>";
      body.appendChild(p);
    } else if (b.type === "thank_you") {
      const ta = document.createElement("textarea");
      ta.className = "textarea block-thank-input";
      ta.placeholder = "输入感谢页文案（支持 @字段名 动态引用）";
      ta.value = b.text || "";
      ta.addEventListener("input", () => {
        b.text = ta.value;
        saveWorkspace();
      });
      body.appendChild(ta);
    } else if (b.type === "hidden") {
      const inp = document.createElement("input");
      inp.className = "input block-param-input";
      inp.placeholder = "URL 参数名（如 ticket_id）";
      inp.value = b.paramName || "";
      inp.addEventListener("input", () => {
        b.paramName = inp.value.trim();
        saveWorkspace();
      });
      body.appendChild(inp);
    } else if (b.type === "calc") {
      const rowIn = document.createElement("div");
      rowIn.className = "row-inline";
      const vn = document.createElement("input");
      vn.className = "input block-calc-var";
      vn.style.width = "160px";
      vn.placeholder = "变量名（如 total）";
      vn.value = b.varName || "";
      vn.addEventListener("input", () => {
        b.varName = vn.value.trim();
        saveWorkspace();
      });
      const fm = document.createElement("input");
      fm.className = "input block-calc-formula";
      fm.style.flex = "1";
      fm.placeholder = "公式（如 数量 * 10）";
      fm.value = b.formula || "";
      fm.addEventListener("input", () => {
        b.formula = fm.value;
        saveWorkspace();
      });
      rowIn.appendChild(vn);
      rowIn.appendChild(fm);
      body.appendChild(rowIn);
    } else if (b.type === "logic") {
      const rowIn = document.createElement("div");
      rowIn.className = "row-inline";

      const srcSel = document.createElement("select");
      srcSel.className = "select logic-source";
      srcSel.style.width = "auto";
      const defOpt = document.createElement("option");
      defOpt.value = "";
      defOpt.textContent = "当字段...";
      srcSel.appendChild(defOpt);
      for (const ic of inputChoices) {
        const o = document.createElement("option");
        o.value = ic.type === "hidden" ? ic.paramName : ic.id;
        o.textContent = ic.label || ic.paramName || ic.id;
        if (b.sourceBlockId === o.value) o.selected = true;
        srcSel.appendChild(o);
      }
      srcSel.addEventListener("change", () => { b.sourceBlockId = srcSel.value; saveWorkspace(); });

      const opSel = document.createElement("select");
      opSel.className = "select logic-op";
      opSel.style.width = "auto";
      for (const [val, txt] of [["equals", "等于"], ["not_equals", "不等于"], ["contains", "包含"], ["not_empty", "非空"], ["gt", "大于"], ["lt", "小于"]]) {
        const o = document.createElement("option");
        o.value = val;
        o.textContent = txt;
        if (b.operator === val) o.selected = true;
        opSel.appendChild(o);
      }
      opSel.addEventListener("change", () => { b.operator = opSel.value; saveWorkspace(); });

      const cmpInp = document.createElement("input");
      cmpInp.className = "input logic-compare";
      cmpInp.style.width = "120px";
      cmpInp.placeholder = "比较值";
      cmpInp.value = b.compareValue || "";
      cmpInp.addEventListener("input", () => { b.compareValue = cmpInp.value; saveWorkspace(); });

      const actSel = document.createElement("select");
      actSel.className = "select logic-action";
      actSel.style.width = "auto";
      for (const [val, txt] of [["show", "显示块"], ["hide", "隐藏块"], ["require", "设为必填"], ["jump", "跳至页码"], ["calculate", "计算变量"]]) {
        const o = document.createElement("option");
        o.value = val;
        o.textContent = txt;
        if (b.action === val) o.selected = true;
        actSel.appendChild(o);
      }
      actSel.addEventListener("change", () => { b.action = actSel.value; saveWorkspace(); renderBuildView(); });

      rowIn.appendChild(srcSel);
      rowIn.appendChild(opSel);
      rowIn.appendChild(cmpInp);
      rowIn.appendChild(actSel);

      if (b.action === "jump") {
        const tp = document.createElement("input");
        tp.className = "input logic-target-page";
        tp.type = "number";
        tp.min = "1";
        tp.style.width = "80px";
        tp.value = String(b.targetPage || 2);
        tp.addEventListener("input", () => { b.targetPage = Number(tp.value) || 2; saveWorkspace(); });
        rowIn.appendChild(tp);
      } else if (b.action === "calculate") {
        const cv = document.createElement("input");
        cv.className = "input logic-calc-var";
        cv.style.width = "100px";
        cv.placeholder = "变量名";
        cv.value = b.calcVarName || "";
        cv.addEventListener("input", () => { b.calcVarName = cv.value.trim(); saveWorkspace(); });
        const ce = document.createElement("input");
        ce.className = "input logic-calc-expr";
        ce.style.width = "150px";
        ce.placeholder = "公式";
        ce.value = b.calcExpr || "";
        ce.addEventListener("input", () => { b.calcExpr = ce.value; saveWorkspace(); });
        rowIn.appendChild(cv);
        rowIn.appendChild(ce);
      } else {
        const tgtInp = document.createElement("input");
        tgtInp.className = "input logic-target-block";
        tgtInp.style.width = "180px";
        tgtInp.placeholder = "目标块 ID（逗号分隔）";
        tgtInp.value = b.targetBlockId || "";
        tgtInp.addEventListener("input", () => { b.targetBlockId = tgtInp.value.trim(); saveWorkspace(); });
        rowIn.appendChild(tgtInp);
      }
      body.appendChild(rowIn);
    } else {
      const labelInp = document.createElement("input");
      labelInp.className = "input block-label-input";
      labelInp.placeholder = b.type === "text" || b.type === "heading" ? "输入文本内容（支持 @ 引用）" : "输入题干名称（支持 @ 引用）";
      labelInp.value = b.label || "";
      labelInp.addEventListener("input", () => {
        b.label = labelInp.value;
        saveWorkspace();
      });
      body.appendChild(labelInp);

      if (b.type === "multiple_choice" || b.type === "checkboxes" || b.type === "dropdown") {
        const optInp = document.createElement("input");
        optInp.className = "input block-options-input";
        optInp.placeholder = "选项（用英文逗号分隔，如：不适配,破损）";
        optInp.value = (b.options || []).join(",");
        optInp.addEventListener("input", () => {
          b.options = optInp.value.split(",").map((s) => s.trim()).filter(Boolean);
          saveWorkspace();
        });
        body.appendChild(optInp);
      }
    }

    row.appendChild(handleWrap);
    row.appendChild(body);
    list.appendChild(row);
  });
}

function insertBlock(type, overrides = {}, afterBlockId = null) {
  const form = getActiveForm();
  pushUndo();
  const blk = createBlock(type, overrides);
  if (afterBlockId) {
    const idx = form.blocks.findIndex((x) => x.id === afterBlockId);
    if (idx >= 0) {
      form.blocks.splice(idx + 1, 0, blk);
    } else {
      form.blocks.push(blk);
    }
  } else {
    form.blocks.push(blk);
  }
  focusedBlockId = blk.id;
  saveWorkspace();
  renderBuildView();
  return blk;
}

function deleteBlock(idx) {
  const form = getActiveForm();
  if (idx < 0 || idx >= form.blocks.length) return;
  pushUndo();
  form.blocks.splice(idx, 1);
  saveWorkspace();
  renderBuildView();
}

function duplicateBlock(idx) {
  const form = getActiveForm();
  if (idx < 0 || idx >= form.blocks.length) return;
  pushUndo();
  const copy = clone(form.blocks[idx]);
  copy.id = `blk_${Math.random().toString(36).slice(2, 9)}`;
  form.blocks.splice(idx + 1, 0, copy);
  focusedBlockId = copy.id;
  saveWorkspace();
  renderBuildView();
}

function moveBlock(from, to) {
  const form = getActiveForm();
  if (to < 0 || to >= form.blocks.length) return;
  pushUndo();
  const [item] = form.blocks.splice(from, 1);
  form.blocks.splice(to, 0, item);
  saveWorkspace();
  renderBuildView();
}

function renderRunner(containerId, formDef, sourceForm, previewMode, route) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";
  applyTheme(formDef.style);

  // Sync hidden params from route query
  for (const b of formDef.blocks || []) {
    if (b.type === "hidden" && b.paramName) {
      if (route.query && route.query[b.paramName] !== undefined) {
        runnerState.hidden[b.paramName] = route.query[b.paramName];
      } else if (!(b.paramName in runnerState.hidden)) {
        runnerState.hidden[b.paramName] = "";
      }
    }
  }

  const evalRes = evaluateFormState(formDef, runnerState.answers, runnerState.hidden);
  const { pages, thankYou } = splitPages(formDef.blocks);

  if (runnerState.submitted) {
    const ty = document.createElement("div");
    ty.className = "card";
    ty.id = "thank-you-screen";
    const h = document.createElement("h2");
    h.textContent = "提交成功";
    const p = document.createElement("p");
    p.id = "thank-you-message";
    const rawMsg = thankYou ? thankYou.text : "感谢您的提交！";
    p.textContent = interpolateText(rawMsg, formDef, runnerState.answers, runnerState.hidden, evalRes.calcValues);
    ty.appendChild(h);
    ty.appendChild(p);
    container.appendChild(ty);
    return;
  }

  // Check Access Gate for published fill view
  if (!previewMode) {
    const gate = checkAccessGate(sourceForm, sourceForm.submissions, runnerState.enteredPassword);
    if (!gate.allowed) {
      const box = document.createElement("div");
      box.className = "card";
      box.id = "access-gate-screen";
      const h = document.createElement("h2");
      h.textContent = gate.reason === "password_required" ? "需要访问密码" : "表单已关闭";
      const p = document.createElement("p");
      p.id = "access-gate-message";
      p.textContent = gate.message;
      box.appendChild(h);
      box.appendChild(p);
      if (gate.reason === "password_required") {
        const pwInp = document.createElement("input");
        pwInp.id = "gate-password-input";
        pwInp.type = "password";
        pwInp.className = "input";
        pwInp.placeholder = "输入表单密码";
        const pwBtn = document.createElement("button");
        pwBtn.id = "gate-password-submit";
        pwBtn.type = "button";
        pwBtn.className = "btn btn-primary";
        pwBtn.style.marginTop = "10px";
        pwBtn.textContent = "解锁表单";
        pwBtn.addEventListener("click", () => {
          runnerState.enteredPassword = pwInp.value;
          renderRunner(containerId, formDef, sourceForm, previewMode, route);
        });
        box.appendChild(pwInp);
        box.appendChild(pwBtn);
      }
      container.appendChild(box);
      return;
    }
  }

  if (runnerState.duplicateError) {
    const errBox = document.createElement("div");
    errBox.className = "banner banner-error";
    errBox.id = "duplicate-error-screen";
    errBox.textContent = runnerState.duplicateError;
    container.appendChild(errBox);
    const resetBtn = document.createElement("button");
    resetBtn.type = "button";
    resetBtn.className = "btn";
    resetBtn.textContent = "返回修改";
    resetBtn.addEventListener("click", () => {
      runnerState.duplicateError = "";
      renderRunner(containerId, formDef, sourceForm, previewMode, route);
    });
    container.appendChild(resetBtn);
    return;
  }

  const card = document.createElement("div");
  card.className = "card";
  const h1 = document.createElement("h1");
  h1.id = "runner-title";
  h1.textContent = formDef.title || "未命名表单";
  card.appendChild(h1);
  if (formDef.description) {
    const desc = document.createElement("p");
    desc.id = "runner-desc";
    desc.style.color = "var(--muted)";
    desc.textContent = formDef.description;
    card.appendChild(desc);
  }

  const pageIdx = Math.min(Math.max(0, runnerState.pageIdx), Math.max(0, pages.length - 1));
  const currentPageBlocks = pages[pageIdx] || [];

  if (pages.length > 1) {
    const pgTag = document.createElement("div");
    pgTag.className = "tag";
    pgTag.id = "runner-page-indicator";
    pgTag.style.marginBottom = "12px";
    pgTag.textContent = `第 ${pageIdx + 1} / ${pages.length} 页`;
    card.appendChild(pgTag);
  }

  for (const b of currentPageBlocks) {
    if (!evalRes.visibleBlockIds.has(b.id)) continue;

    const qWrap = document.createElement("div");
    qWrap.className = "form-question";
    qWrap.dataset.runnerBlockId = b.id;

    if (b.type === "heading") {
      const h = document.createElement("h3");
      h.textContent = interpolateText(b.label, formDef, runnerState.answers, runnerState.hidden, evalRes.calcValues);
      qWrap.appendChild(h);
      card.appendChild(qWrap);
      continue;
    }
    if (b.type === "text") {
      const p = document.createElement("p");
      p.textContent = interpolateText(b.label, formDef, runnerState.answers, runnerState.hidden, evalRes.calcValues);
      qWrap.appendChild(p);
      card.appendChild(qWrap);
      continue;
    }

    const lbl = document.createElement("label");
    lbl.className = "q-label";
    lbl.textContent = interpolateText(b.label || b.type, formDef, runnerState.answers, runnerState.hidden, evalRes.calcValues);
    if (b.required || evalRes.requiredOverrides.has(b.id)) {
      const star = document.createElement("span");
      star.className = "req-star";
      star.textContent = "*";
      lbl.appendChild(star);
    }
    qWrap.appendChild(lbl);

    if (b.type === "short_answer" || b.type === "email" || b.type === "number" || b.type === "date") {
      const inp = document.createElement("input");
      inp.className = "input runner-input";
      inp.dataset.fieldId = b.id;
      inp.type = b.type === "short_answer" ? "text" : b.type;
      inp.value = runnerState.answers[b.id] ?? "";
      inp.addEventListener("input", () => {
        runnerState.answers[b.id] = inp.value;
        delete runnerState.errors[b.id];
        // Re-evaluate calc & piping dynamically without losing focus
        const updatedEval = evaluateFormState(formDef, runnerState.answers, runnerState.hidden);
        updateCalcDisplay(card, updatedEval.calcValues);
      });
      qWrap.appendChild(inp);
    } else if (b.type === "long_answer") {
      const ta = document.createElement("textarea");
      ta.className = "textarea runner-input";
      ta.dataset.fieldId = b.id;
      ta.value = runnerState.answers[b.id] ?? "";
      ta.addEventListener("input", () => {
        runnerState.answers[b.id] = ta.value;
        delete runnerState.errors[b.id];
      });
      qWrap.appendChild(ta);
    } else if (b.type === "multiple_choice") {
      const grp = document.createElement("div");
      grp.className = "radio-group";
      for (const optText of b.options || []) {
        const optRow = document.createElement("label");
        optRow.className = "option-row";
        const r = document.createElement("input");
        r.type = "radio";
        r.name = `q_${b.id}`;
        r.value = optText;
        r.checked = runnerState.answers[b.id] === optText;
        r.addEventListener("change", () => {
          runnerState.answers[b.id] = optText;
          delete runnerState.errors[b.id];
          renderRunner(containerId, formDef, sourceForm, previewMode, route);
        });
        optRow.appendChild(r);
        optRow.appendChild(document.createTextNode(optText));
        grp.appendChild(optRow);
      }
      qWrap.appendChild(grp);
    } else if (b.type === "checkboxes") {
      const grp = document.createElement("div");
      grp.className = "check-group";
      const cur = Array.isArray(runnerState.answers[b.id]) ? runnerState.answers[b.id] : [];
      for (const optText of b.options || []) {
        const optRow = document.createElement("label");
        optRow.className = "option-row";
        const c = document.createElement("input");
        c.type = "checkbox";
        c.value = optText;
        c.checked = cur.includes(optText);
        c.addEventListener("change", () => {
          const next = new Set(Array.isArray(runnerState.answers[b.id]) ? runnerState.answers[b.id] : []);
          if (c.checked) next.add(optText);
          else next.delete(optText);
          runnerState.answers[b.id] = Array.from(next);
          delete runnerState.errors[b.id];
          renderRunner(containerId, formDef, sourceForm, previewMode, route);
        });
        optRow.appendChild(c);
        optRow.appendChild(document.createTextNode(optText));
        grp.appendChild(optRow);
      }
      qWrap.appendChild(grp);
    } else if (b.type === "dropdown") {
      const sel = document.createElement("select");
      sel.className = "select runner-input";
      sel.dataset.fieldId = b.id;
      const blank = document.createElement("option");
      blank.value = "";
      blank.textContent = "请选择...";
      sel.appendChild(blank);
      for (const optText of b.options || []) {
        const o = document.createElement("option");
        o.value = optText;
        o.textContent = optText;
        if (runnerState.answers[b.id] === optText) o.selected = true;
        sel.appendChild(o);
      }
      sel.addEventListener("change", () => {
        runnerState.answers[b.id] = sel.value;
        delete runnerState.errors[b.id];
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
      });
      qWrap.appendChild(sel);
    } else if (b.type === "file_upload") {
      const fi = document.createElement("input");
      fi.type = "file";
      fi.className = "input runner-file-input";
      fi.dataset.fieldId = b.id;
      fi.addEventListener("change", () => {
        const file = fi.files && fi.files[0];
        if (!file) {
          delete runnerState.answers[b.id];
          return;
        }
        if (file.size > MAX_FREE_FILE_BYTES) {
          delete runnerState.answers[b.id];
          runnerState.errors[b.id] = "单文件大小不能超过 10 MB（Free 套餐限制）";
        } else {
          delete runnerState.errors[b.id];
          runnerState.answers[b.id] = { name: file.name, size: file.size, type: file.type || "application/octet-stream" };
        }
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
      });
      qWrap.appendChild(fi);
      if (runnerState.answers[b.id] && runnerState.answers[b.id].name) {
        const info = document.createElement("div");
        info.className = "tag";
        info.style.marginTop = "6px";
        info.textContent = `已选文件：${runnerState.answers[b.id].name} (${runnerState.answers[b.id].size} B)`;
        qWrap.appendChild(info);
      }
    }

    if (runnerState.errors[b.id]) {
      const err = document.createElement("div");
      err.className = "field-error";
      err.textContent = runnerState.errors[b.id];
      qWrap.appendChild(err);
    }
    card.appendChild(qWrap);
  }

  // Show live calculated values badge if any calc fields exist
  const calcKeys = Object.keys(evalRes.calcValues);
  if (calcKeys.length > 0) {
    const calcBox = document.createElement("div");
    calcBox.id = "runner-calc-display";
    calcBox.className = "banner";
    calcBox.textContent = calcKeys.map((k) => `${k}=${evalRes.calcValues[k]}`).join(" | ");
    card.appendChild(calcBox);
  }

  const actions = document.createElement("div");
  actions.className = "row-inline";
  actions.style.marginTop = "16px";

  if (pageIdx > 0) {
    const prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.className = "btn";
    prevBtn.id = "btn-prev-page";
    prevBtn.textContent = "上一页";
    prevBtn.addEventListener("click", () => {
      runnerState.pageIdx = Math.max(0, pageIdx - 1);
      if (!previewMode) navigateTo(`#/r/${formDef.id}/page/${runnerState.pageIdx + 1}`);
      else renderRunner(containerId, formDef, sourceForm, previewMode, route);
    });
    actions.appendChild(prevBtn);
  }

  const isLastPage = pageIdx >= pages.length - 1;
  if (!isLastPage) {
    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "btn btn-primary";
    nextBtn.id = "btn-next-page";
    nextBtn.textContent = "下一页";
    nextBtn.addEventListener("click", () => {
      const errs = validateVisibleBlocks(currentPageBlocks, evalRes.visibleBlockIds, evalRes.requiredOverrides, runnerState.answers);
      if (Object.keys(errs).length > 0) {
        runnerState.errors = errs;
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
        return;
      }
      const nextIdx = evalRes.jumpTargetPage ? Math.min(pages.length - 1, evalRes.jumpTargetPage - 1) : pageIdx + 1;
      runnerState.pageIdx = nextIdx;
      if (!previewMode) navigateTo(`#/r/${formDef.id}/page/${runnerState.pageIdx + 1}`);
      else renderRunner(containerId, formDef, sourceForm, previewMode, route);
    });
    actions.appendChild(nextBtn);
  } else {
    const subBtn = document.createElement("button");
    subBtn.type = "button";
    subBtn.className = "btn btn-primary";
    subBtn.id = "btn-submit";
    subBtn.textContent = "Submit";
    subBtn.addEventListener("click", () => {
      const latestEval = evaluateFormState(formDef, runnerState.answers, runnerState.hidden);
      const errs = validateVisibleBlocks(formDef.blocks, latestEval.visibleBlockIds, latestEval.requiredOverrides, runnerState.answers);
      if (Object.keys(errs).length > 0) {
        runnerState.errors = errs;
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
        return;
      }
      if (previewMode) {
        runnerState.submitted = true;
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
        return;
      }
      const gate = checkAccessGate(sourceForm, sourceForm.submissions, runnerState.enteredPassword);
      if (!gate.allowed) {
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
        return;
      }
      const dup = checkDuplicateSubmission(sourceForm, sourceForm.submissions, runnerState.answers);
      if (dup.duplicate) {
        runnerState.duplicateError = dup.message;
        renderRunner(containerId, formDef, sourceForm, previewMode, route);
        return;
      }
      sourceForm.submissions.push({
        id: `sub_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        submittedAt: new Date().toISOString(),
        answers: clone(runnerState.answers),
        hidden: clone(runnerState.hidden),
        calc: clone(latestEval.calcValues),
      });
      saveWorkspace();
      document.getElementById("sub-count-badge").textContent = String(sourceForm.submissions.length);
      runnerState.submitted = true;
      renderRunner(containerId, formDef, sourceForm, previewMode, route);
    });
    actions.appendChild(subBtn);
  }

  card.appendChild(actions);
  container.appendChild(card);
}

function updateCalcDisplay(card, calcValues) {
  const box = card.querySelector("#runner-calc-display");
  const keys = Object.keys(calcValues || {});
  if (box && keys.length > 0) {
    box.textContent = keys.map((k) => `${k}=${calcValues[k]}`).join(" | ");
  }
}

function renderShareView() {
  const form = getActiveForm();
  const baseUrl = `${window.location.origin}${window.location.pathname}#/r/${form.id}`;
  document.getElementById("share-link-input").value = baseUrl;
  updateEmbedCode();
}

function updateEmbedCode() {
  const form = getActiveForm();
  const baseUrl = `${window.location.origin}${window.location.pathname}#/r/${form.id}`;
  const mode = (document.querySelector('input[name="embed-mode"]:checked') || { value: "standard" }).value;
  const dynamicHeight = document.getElementById("embed-dynamic-height").checked;
  const transparentBackground = document.getElementById("embed-transparent").checked;
  document.getElementById("embed-code").value = generateEmbedCode(baseUrl, mode, { dynamicHeight, transparentBackground });
}

function renderSubmissionsView() {
  const form = getActiveForm();
  const subs = form.submissions || [];
  document.getElementById("submissions-summary").textContent = `共 ${subs.length} 条已完成答卷`;
  const wrap = document.getElementById("submissions-table-wrap");
  wrap.innerHTML = "";

  const cols = (form.blocks || []).filter(
    (b) => !["heading", "text", "page_break", "thank_you", "logic"].includes(b.type)
  );
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const htr = document.createElement("tr");
  for (const h of ["ID", "提交时间", ...cols.map((c) => c.type === "hidden" ? c.paramName : c.type === "calc" ? c.varName : (c.label || c.id)), "操作"]) {
    const th = document.createElement("th");
    th.textContent = h;
    htr.appendChild(th);
  }
  thead.appendChild(htr);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const sub of subs) {
    const tr = document.createElement("tr");
    tr.dataset.submissionId = sub.id;
    const tdId = document.createElement("td");
    tdId.textContent = sub.id;
    const tdTime = document.createElement("td");
    tdTime.textContent = sub.submittedAt;
    tr.appendChild(tdId);
    tr.appendChild(tdTime);
    for (const c of cols) {
      const td = document.createElement("td");
      if (c.type === "hidden") td.textContent = (sub.hidden || {})[c.paramName] ?? "";
      else if (c.type === "calc") td.textContent = String((sub.calc || {})[c.varName] ?? "");
      else {
        const val = (sub.answers || {})[c.id];
        if (Array.isArray(val)) td.textContent = val.join(", ");
        else if (val && typeof val === "object" && val.name) td.textContent = `${val.name} (${val.size}B)`;
        else td.textContent = val ?? "";
      }
      tr.appendChild(td);
    }
    const tdAct = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-sm btn-danger btn-delete-sub";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => {
      form.submissions = form.submissions.filter((x) => x.id !== sub.id);
      saveWorkspace();
      document.getElementById("sub-count-badge").textContent = String(form.submissions.length);
      renderSubmissionsView();
    });
    tdAct.appendChild(delBtn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
}

function renderSettingsView() {
  const form = getActiveForm();
  const s = form.settings;
  document.getElementById("set-closed").checked = Boolean(s.closed);
  document.getElementById("set-close-at").value = s.closeAt || "";
  document.getElementById("set-max-sub").value = String(s.maxSubmissions || 0);
  document.getElementById("set-closed-msg").value = s.closedMessage || "";
  document.getElementById("set-password-enabled").checked = Boolean(s.passwordEnabled);
  document.getElementById("set-password").value = s.password || "";
  document.getElementById("set-prevent-dup").checked = Boolean(s.preventDuplicate);
  document.getElementById("set-redirect-url").value = s.redirectUrl || "";
  document.getElementById("set-self-email").checked = Boolean(s.selfEmailNotification);

  const uniqSel = document.getElementById("set-unique-field");
  uniqSel.innerHTML = "";
  const noneOpt = document.createElement("option");
  noneOpt.value = "";
  noneOpt.textContent = "选择去重字段...";
  uniqSel.appendChild(noneOpt);
  for (const b of form.blocks || []) {
    if (["short_answer", "email", "number", "multiple_choice", "dropdown"].includes(b.type)) {
      const o = document.createElement("option");
      o.value = b.id;
      o.textContent = b.label || b.id;
      if (s.uniqueFieldId === b.id) o.selected = true;
      uniqSel.appendChild(o);
    }
  }
}

function renderRoute() {
  const route = parseRoute();
  renderTopbar(route);
  hideToast();

  document.querySelectorAll(".view-section").forEach((sec) => sec.classList.add("hidden"));
  const targetSec = document.getElementById(`view-${route.view}`);
  if (targetSec) targetSec.classList.remove("hidden");

  if (route.view === "build") {
    renderBuildView();
  } else if (route.view === "preview") {
    runnerState = { answers: {}, hidden: { ...route.query }, errors: {}, pageIdx: 0, submitted: false, duplicateError: "", enteredPassword: "" };
    renderRunner("preview-runner", getActiveForm(), getActiveForm(), true, route);
  } else if (route.view === "share") {
    renderShareView();
  } else if (route.view === "submissions") {
    renderSubmissionsView();
  } else if (route.view === "settings") {
    renderSettingsView();
  } else if (route.view === "fill") {
    if (lastView !== "fill") {
      runnerState = { answers: {}, hidden: { ...route.query }, errors: {}, pageIdx: route.pageIdx, submitted: false, duplicateError: "", enteredPassword: "" };
    } else {
      runnerState.pageIdx = route.pageIdx;
    }
    const targetForm = workspace.forms.find((f) => f.id === route.formId) || getActiveForm();
    const formDef = targetForm.publishedVersion || targetForm;
    renderRunner("fill-runner", formDef, targetForm, false, route);
  }
  lastView = route.view;
}

function renderAll() {
  renderRoute();
}

// Slash menu wiring
function renderSlashMenu(query) {
  const menu = document.getElementById("slash-menu");
  if (!query.startsWith("/")) {
    menu.classList.add("hidden");
    return;
  }
  const items = filterCatalog(query);
  menu.innerHTML = "";
  if (items.length === 0) {
    const empty = document.createElement("div");
    empty.style.padding = "8px 10px";
    empty.style.color = "var(--muted)";
    empty.textContent = "无匹配块类型";
    menu.appendChild(empty);
  } else {
    slashSelectedIdx = Math.min(slashSelectedIdx, items.length - 1);
    items.forEach((item, i) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "slash-item" + (i === slashSelectedIdx ? " active" : "");
      btn.dataset.blockType = item.type;
      btn.innerHTML = `<span>${item.name}</span><span class="slash-cmd">${item.cmd}</span>`;
      btn.addEventListener("click", () => {
        insertBlock(item.type);
        const si = document.getElementById("slash-input");
        si.value = "";
        menu.classList.add("hidden");
      });
      menu.appendChild(btn);
    });
  }
  menu.classList.remove("hidden");
}

function initEvents() {
  // Tabs & topbar buttons
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => navigateTo(`#/${btn.dataset.route}`));
  });
  document.getElementById("btn-preview").addEventListener("click", () => navigateTo("#/preview"));
  document.getElementById("btn-publish").addEventListener("click", () => {
    const form = getActiveForm();
    const res = publishFormSnapshot(form);
    if (!res.ok) {
      showToast(res.error, "error");
      return;
    }
    form.publishedVersion = res.snapshot;
    form.status = "published";
    saveWorkspace();
    renderTopbar(parseRoute());
    showToast(`表单已发布：#/r/${form.id}`, "success");
  });

  document.getElementById("form-select").addEventListener("change", (e) => {
    workspace.activeFormId = e.target.value;
    undoStack = [];
    focusedBlockId = null;
    saveWorkspace();
    navigateTo("#/build");
  });

  document.getElementById("btn-new-form").addEventListener("click", () => {
    const nextId = `form-${workspace.forms.length + 1}`;
    const nf = createDefaultForm(nextId);
    workspace.forms.push(nf);
    workspace.activeFormId = nf.id;
    undoStack = [];
    focusedBlockId = null;
    saveWorkspace();
    navigateTo("#/build");
  });

  // Title & description
  const titleEl = document.getElementById("title-input");
  titleEl.addEventListener("focus", () => pushUndo());
  titleEl.addEventListener("input", () => {
    getActiveForm().title = titleEl.value;
    saveWorkspace();
  });
  const descEl = document.getElementById("desc-input");
  descEl.addEventListener("focus", () => pushUndo());
  descEl.addEventListener("input", () => {
    getActiveForm().description = descEl.value;
    saveWorkspace();
  });

  // Customize drawer
  document.getElementById("btn-customize").addEventListener("click", () => {
    document.getElementById("customize-drawer").classList.toggle("hidden");
  });
  document.getElementById("style-theme").addEventListener("change", (e) => {
    const form = getActiveForm();
    form.style.theme = e.target.value;
    applyTheme(form.style);
    saveWorkspace();
  });
  document.getElementById("style-accent").addEventListener("input", (e) => {
    const form = getActiveForm();
    form.style.accentColor = e.target.value.trim();
    applyTheme(form.style);
    saveWorkspace();
  });
  document.getElementById("style-width").addEventListener("input", (e) => {
    const form = getActiveForm();
    form.style.maxWidth = Number(e.target.value) || 720;
    applyTheme(form.style);
    saveWorkspace();
  });

  document.getElementById("btn-undo").addEventListener("click", () => doUndo());

  // Slash input
  const slashInput = document.getElementById("slash-input");
  slashInput.addEventListener("input", () => {
    slashSelectedIdx = 0;
    renderSlashMenu(slashInput.value);
  });
  slashInput.addEventListener("keydown", (e) => {
    if (!slashInput.value.startsWith("/")) return;
    const items = filterCatalog(slashInput.value);
    if (e.key === "ArrowDown" && items.length > 0) {
      e.preventDefault();
      slashSelectedIdx = (slashSelectedIdx + 1) % items.length;
      renderSlashMenu(slashInput.value);
    } else if (e.key === "ArrowUp" && items.length > 0) {
      e.preventDefault();
      slashSelectedIdx = (slashSelectedIdx - 1 + items.length) % items.length;
      renderSlashMenu(slashInput.value);
    } else if (e.key === "Enter" && items.length > 0) {
      e.preventDefault();
      insertBlock(items[slashSelectedIdx].type);
      slashInput.value = "";
      document.getElementById("slash-menu").classList.add("hidden");
    } else if (e.key === "Escape") {
      document.getElementById("slash-menu").classList.add("hidden");
    }
  });

  // Global keyboard shortcuts (independent triggers: Cmd/Ctrl+Z and Cmd/Ctrl+Shift+L)
  window.addEventListener("keydown", (e) => {
    const mod = e.metaKey || e.ctrlKey;
    if (mod && e.shiftKey && e.key.toLowerCase() === "l") {
      e.preventDefault();
      insertBlock("logic", {}, focusedBlockId);
      showToast("已通过快捷键插入条件逻辑块", "success");
      return;
    }
    if (mod && !e.shiftKey && e.key.toLowerCase() === "z") {
      if (parseRoute().view === "build" && undoStack.length > 0) {
        e.preventDefault();
        doUndo();
      }
    }
  });

  // Share view events
  document.getElementById("btn-copy-link").addEventListener("click", () => {
    const val = document.getElementById("share-link-input").value;
    window.__lastCopiedLink = val;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).catch(() => {});
    }
    showToast("已复制分享链接", "success");
  });
  document.getElementById("btn-open-published").addEventListener("click", () => {
    runnerState = { answers: {}, hidden: {}, errors: {}, pageIdx: 0, submitted: false, duplicateError: "", enteredPassword: "" };
    navigateTo(`#/r/${getActiveForm().id}`);
  });
  document.getElementById("btn-open-with-query").addEventListener("click", () => {
    const q = document.getElementById("share-query-input").value.trim().replace(/^\?/, "");
    runnerState = { answers: {}, hidden: {}, errors: {}, pageIdx: 0, submitted: false, duplicateError: "", enteredPassword: "" };
    navigateTo(`#/r/${getActiveForm().id}${q ? "?" + q : ""}`);
  });
  document.querySelectorAll('input[name="embed-mode"]').forEach((r) => r.addEventListener("change", updateEmbedCode));
  document.getElementById("embed-dynamic-height").addEventListener("change", updateEmbedCode);
  document.getElementById("embed-transparent").addEventListener("change", updateEmbedCode);
  document.getElementById("btn-copy-embed").addEventListener("click", () => {
    const val = document.getElementById("embed-code").value;
    window.__lastCopiedEmbed = val;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).catch(() => {});
    }
    showToast("已复制嵌入代码", "success");
  });

  // Submissions CSV download
  document.getElementById("btn-download-csv").addEventListener("click", () => {
    const form = getActiveForm();
    const csv = serializeCSV(form, form.submissions || []);
    window.__lastDownloadedCSV = csv;
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${form.id}-submissions.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 500);
    showToast("已导出 CSV 文件", "success");
  });

  // Settings save
  document.getElementById("btn-save-settings").addEventListener("click", () => {
    const form = getActiveForm();
    form.settings.closed = document.getElementById("set-closed").checked;
    form.settings.closeAt = document.getElementById("set-close-at").value;
    form.settings.maxSubmissions = Math.max(0, Number(document.getElementById("set-max-sub").value) || 0);
    form.settings.closedMessage = document.getElementById("set-closed-msg").value;
    form.settings.passwordEnabled = document.getElementById("set-password-enabled").checked;
    form.settings.password = document.getElementById("set-password").value;
    form.settings.preventDuplicate = document.getElementById("set-prevent-dup").checked;
    form.settings.uniqueFieldId = document.getElementById("set-unique-field").value;
    form.settings.redirectUrl = document.getElementById("set-redirect-url").value.trim();
    form.settings.selfEmailNotification = document.getElementById("set-self-email").checked;
    saveWorkspace();
    showToast("设置已保存", "success");
  });

  window.addEventListener("hashchange", () => renderRoute());
  document.addEventListener("click", () => {
    if (openMenuBlockId !== null) {
      openMenuBlockId = null;
      if (parseRoute().view === "build") renderBuildView();
    }
  });
}

initEvents();
renderRoute();
