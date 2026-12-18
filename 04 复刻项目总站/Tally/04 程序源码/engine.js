// Pure functional core for Local Tally Form Builder & Runner (zero external dependencies)

export const MAX_FREE_FILE_BYTES = 10 * 1024 * 1024; // 10 MB

export const BLOCK_CATALOG = [
  { cmd: "/short", type: "short_answer", name: "Short answer", category: "Input" },
  { cmd: "/long", type: "long_answer", name: "Long answer", category: "Input" },
  { cmd: "/multiple", type: "multiple_choice", name: "Multiple choice", category: "Input" },
  { cmd: "/check", type: "checkboxes", name: "Checkboxes", category: "Input" },
  { cmd: "/drop", type: "dropdown", name: "Dropdown", category: "Input" },
  { cmd: "/email", type: "email", name: "Email", category: "Input" },
  { cmd: "/number", type: "number", name: "Number", category: "Input" },
  { cmd: "/date", type: "date", name: "Date", category: "Input" },
  { cmd: "/file", type: "file_upload", name: "File upload (10 MB)", category: "Input" },
  { cmd: "/h1", type: "heading", name: "Heading 1", category: "Layout" },
  { cmd: "/text", type: "text", name: "Text block", category: "Layout" },
  { cmd: "/page", type: "page_break", name: "New page", category: "Layout" },
  { cmd: "/thank", type: "thank_you", name: "Thank you page", category: "Layout" },
  { cmd: "/logic", type: "logic", name: "Conditional logic", category: "Advanced" },
  { cmd: "/hidden", type: "hidden", name: "Hidden field", category: "Advanced" },
  { cmd: "/calc", type: "calc", name: "Calculated field", category: "Advanced" },
];

export function clone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

export function createDefaultForm(id = "form-1") {
  return {
    id,
    title: "未命名表单",
    description: "",
    blocks: [],
    style: {
      theme: "light",
      accentColor: "#111827",
      font: "system",
      maxWidth: 720,
    },
    settings: {
      closed: false,
      closeAt: "",
      maxSubmissions: 0,
      closedMessage: "此表单已关闭，不再接受新提交。",
      passwordEnabled: false,
      password: "",
      preventDuplicate: false,
      uniqueFieldId: "",
      redirectUrl: "",
      selfEmailNotification: false,
    },
    status: "draft",
    publishedVersion: null,
    submissions: [],
  };
}

export function createBlock(type, overrides = {}) {
  const id = overrides.id || `blk_${Math.random().toString(36).slice(2, 9)}`;
  const base = {
    id,
    type,
    label: "",
    required: false,
    options: type === "multiple_choice" || type === "checkboxes" || type === "dropdown" ? ["选项 1", "选项 2"] : [],
    paramName: type === "hidden" ? "ref" : "",
    varName: type === "calc" ? "total" : "",
    formula: type === "calc" ? "" : "",
    initialValue: type === "calc" ? 0 : "",
    // Conditional logic fields
    sourceBlockId: "",
    operator: "equals",
    compareValue: "",
    action: "show", // show | hide | jump | require | calculate
    targetBlockId: "",
    targetPage: 2,
    calcVarName: "",
    calcExpr: "",
    text: type === "thank_you" ? "感谢提交！" : "",
  };
  return { ...base, ...overrides };
}

export function filterCatalog(query) {
  const q = String(query || "").trim().toLowerCase();
  if (!q || q === "/") return BLOCK_CATALOG;
  const clean = q.startsWith("/") ? q.slice(1) : q;
  return BLOCK_CATALOG.filter(
    (item) =>
      item.cmd.toLowerCase().includes(clean) ||
      item.type.toLowerCase().includes(clean) ||
      item.name.toLowerCase().includes(clean)
  );
}

// Safe arithmetic expression evaluator (no eval / Function)
export function evalSafeMath(expr, scope = {}) {
  const replaced = String(expr || "").replace(/[A-Za-z_\u4e00-\u9fa5][A-Za-z0-9_\u4e00-\u9fa5]*/g, (ident) => {
    const val = scope[ident];
    const num = Number(val);
    return Number.isFinite(num) ? String(num) : "0";
  });
  const tokens = [];
  let i = 0;
  while (i < replaced.length) {
    const ch = replaced[i];
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }
    if (/[0-9.]/.test(ch)) {
      let numStr = "";
      while (i < replaced.length && /[0-9.]/.test(replaced[i])) {
        numStr += replaced[i];
        i += 1;
      }
      const n = Number(numStr);
      if (!Number.isFinite(n)) return 0;
      tokens.push({ type: "num", value: n });
      continue;
    }
    if ("+-*/()".includes(ch)) {
      tokens.push({ type: "op", value: ch });
      i += 1;
      continue;
    }
    return 0;
  }
  let pos = 0;
  function parseExpr() {
    let left = parseTerm();
    while (pos < tokens.length && (tokens[pos].value === "+" || tokens[pos].value === "-")) {
      const op = tokens[pos++].value;
      const right = parseTerm();
      left = op === "+" ? left + right : left - right;
    }
    return left;
  }
  function parseTerm() {
    let left = parseFactor();
    while (pos < tokens.length && (tokens[pos].value === "*" || tokens[pos].value === "/")) {
      const op = tokens[pos++].value;
      const right = parseFactor();
      if (op === "/") {
        left = right === 0 ? 0 : left / right;
      } else {
        left = left * right;
      }
    }
    return left;
  }
  function parseFactor() {
    if (pos >= tokens.length) return 0;
    const tok = tokens[pos];
    if (tok.value === "-") {
      pos += 1;
      return -parseFactor();
    }
    if (tok.value === "(") {
      pos += 1;
      const val = parseExpr();
      if (pos < tokens.length && tokens[pos].value === ")") pos += 1;
      return val;
    }
    if (tok.type === "num") {
      pos += 1;
      return tok.value;
    }
    return 0;
  }
  const result = parseExpr();
  return Number.isFinite(result) ? result : 0;
}

export function splitPages(blocks) {
  const pages = [[]];
  let thankYou = null;
  for (const b of blocks || []) {
    if (b.type === "thank_you") {
      thankYou = b;
      continue;
    }
    if (b.type === "page_break") {
      pages.push([]);
      continue;
    }
    pages[pages.length - 1].push(b);
  }
  return { pages, thankYou };
}

export function evaluateFormState(form, answers = {}, hiddenValues = {}) {
  const blocks = form.blocks || [];
  const hiddenSet = new Set();
  const shownByRule = new Set();
  const targetedByShow = new Set();
  const requiredOverrides = new Set();
  const calcValues = {};
  let jumpTargetPage = null;

  // Initialize calculated fields
  for (const b of blocks) {
    if (b.type === "calc" && b.varName) {
      calcValues[b.varName] = Number(b.initialValue) || 0;
    }
  }

  // Build scope from answers (by block id & label), hidden fields, and calc vars
  function buildScope() {
    const scope = { ...calcValues };
    for (const [k, v] of Object.entries(hiddenValues || {})) {
      scope[k] = v;
    }
    for (const b of blocks) {
      if (answers[b.id] !== undefined) {
        scope[b.id] = answers[b.id];
        if (b.label) scope[b.label] = answers[b.id];
      }
    }
    return scope;
  }

  // First pass: evaluate static calc formulas if defined directly on /calc block
  for (const b of blocks) {
    if (b.type === "calc" && b.varName && b.formula) {
      calcValues[b.varName] = evalSafeMath(b.formula, buildScope());
    }
  }

  // Second pass: evaluate conditional logic rules
  for (const rule of blocks) {
    if (rule.type !== "logic") continue;
    if (rule.action === "show" && rule.targetBlockId) {
      for (const tid of String(rule.targetBlockId).split(",").map((s) => s.trim()).filter(Boolean)) {
        targetedByShow.add(tid);
      }
    }
    const rawVal = answers[rule.sourceBlockId] ?? hiddenValues[rule.sourceBlockId] ?? "";
    const actual = Array.isArray(rawVal) ? rawVal.join(",") : String(rawVal);
    const expected = String(rule.compareValue ?? "");
    let matched = false;
    if (rule.operator === "equals") matched = actual === expected;
    else if (rule.operator === "not_equals") matched = actual !== expected;
    else if (rule.operator === "contains") matched = actual.includes(expected);
    else if (rule.operator === "not_empty") matched = actual.trim().length > 0;
    else if (rule.operator === "gt") matched = Number(actual) > Number(expected);
    else if (rule.operator === "lt") matched = Number(actual) < Number(expected);

    if (!matched) continue;

    if (rule.action === "show" && rule.targetBlockId) {
      for (const tid of String(rule.targetBlockId).split(",").map((s) => s.trim()).filter(Boolean)) {
        shownByRule.add(tid);
      }
    } else if (rule.action === "hide" && rule.targetBlockId) {
      for (const tid of String(rule.targetBlockId).split(",").map((s) => s.trim()).filter(Boolean)) {
        hiddenSet.add(tid);
      }
    } else if (rule.action === "require" && rule.targetBlockId) {
      for (const tid of String(rule.targetBlockId).split(",").map((s) => s.trim()).filter(Boolean)) {
        requiredOverrides.add(tid);
      }
    } else if (rule.action === "jump") {
      const p = Number(rule.targetPage);
      if (Number.isInteger(p) && p >= 1) jumpTargetPage = p;
    } else if (rule.action === "calculate" && rule.calcVarName && rule.calcExpr) {
      calcValues[rule.calcVarName] = evalSafeMath(rule.calcExpr, buildScope());
    }
  }

  const visibleBlockIds = new Set();
  for (const b of blocks) {
    if (b.type === "logic" || b.type === "hidden" || b.type === "calc") continue;
    if (hiddenSet.has(b.id)) continue;
    if (targetedByShow.has(b.id) && !shownByRule.has(b.id)) continue;
    visibleBlockIds.add(b.id);
  }

  return { visibleBlockIds, requiredOverrides, calcValues, jumpTargetPage };
}

export function interpolateText(template, form, answers = {}, hiddenValues = {}, calcValues = {}) {
  const map = { ...hiddenValues, ...calcValues };
  for (const b of form.blocks || []) {
    if (b.type === "hidden" && b.paramName && hiddenValues[b.paramName] !== undefined) {
      map[b.paramName] = hiddenValues[b.paramName];
    }
    if (answers[b.id] !== undefined) {
      const val = Array.isArray(answers[b.id]) ? answers[b.id].join(", ") : String(answers[b.id]);
      map[b.id] = val;
      if (b.label) map[b.label] = val;
    }
  }
  return String(template || "").replace(/@([A-Za-z0-9_\-\u4e00-\u9fa5]+)/g, (_, key) => {
    const v = map[key];
    return v === undefined || v === null ? "" : String(v);
  });
}

export function checkAccessGate(form, submissions, enteredPassword = "", nowMs = Date.now()) {
  const s = form.settings || {};
  if (s.closed) {
    return { allowed: false, reason: "closed", message: s.closedMessage || "此表单已关闭。" };
  }
  if (s.closeAt) {
    const closeMs = Date.parse(s.closeAt);
    if (Number.isFinite(closeMs) && nowMs >= closeMs) {
      return { allowed: false, reason: "scheduled_close", message: s.closedMessage || "此表单已过截止时间。" };
    }
  }
  if (Number(s.maxSubmissions) > 0 && (submissions || []).length >= Number(s.maxSubmissions)) {
    return { allowed: false, reason: "limit_reached", message: s.closedMessage || "已达到提交上限。" };
  }
  if (s.passwordEnabled && s.password && enteredPassword !== s.password) {
    return { allowed: false, reason: "password_required", message: "此表单受密码保护，请输入访问密码。" };
  }
  return { allowed: true, reason: "", message: "" };
}

export function validateVisibleBlocks(blocks, visibleBlockIds, requiredOverrides, answers = {}) {
  const errors = {};
  for (const b of blocks || []) {
    if (!visibleBlockIds.has(b.id)) continue;
    if (["heading", "text", "page_break", "thank_you", "logic", "hidden", "calc"].includes(b.type)) continue;
    const isReq = Boolean(b.required) || requiredOverrides.has(b.id);
    const val = answers[b.id];
    const empty =
      val === undefined ||
      val === null ||
      (typeof val === "string" && val.trim() === "") ||
      (Array.isArray(val) && val.length === 0) ||
      (typeof val === "object" && !Array.isArray(val) && !val.name);

    if (isReq && empty) {
      errors[b.id] = `${b.label || "此项"}为必填项`;
      continue;
    }
    if (!empty && b.type === "email") {
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(val).trim())) {
        errors[b.id] = "请输入有效的邮箱地址";
      }
    }
    if (!empty && b.type === "number") {
      if (!Number.isFinite(Number(val))) {
        errors[b.id] = "请输入有效数字";
      }
    }
    if (b.type === "file_upload" && val && typeof val === "object" && Number(val.size) > MAX_FREE_FILE_BYTES) {
      errors[b.id] = "单文件大小不能超过 10 MB（Free 套餐限制）";
    }
  }
  return errors;
}

export function checkDuplicateSubmission(form, submissions, answers = {}) {
  const s = form.settings || {};
  if (!s.preventDuplicate || !s.uniqueFieldId) return { duplicate: false };
  const raw = answers[s.uniqueFieldId];
  const norm = String(raw ?? "").trim().toLowerCase();
  if (!norm) return { duplicate: false };
  for (const sub of submissions || []) {
    const prev = String((sub.answers || {})[s.uniqueFieldId] ?? "").trim().toLowerCase();
    if (prev && prev === norm) {
      return { duplicate: true, message: "检测到重复提交：该唯一标识已提交过此表单。" };
    }
  }
  return { duplicate: false };
}

export function publishFormSnapshot(form) {
  const contentBlocks = (form.blocks || []).filter(
    (b) => !["logic", "hidden", "calc", "page_break", "thank_you"].includes(b.type)
  );
  if (contentBlocks.length === 0 && (form.blocks || []).length === 0) {
    return { ok: false, error: "请至少添加 1 个内容块后再发布" };
  }
  const snapshot = {
    id: form.id,
    title: form.title,
    description: form.description,
    blocks: clone(form.blocks),
    style: clone(form.style),
    publishedAt: new Date().toISOString(),
  };
  return { ok: true, snapshot };
}

export function generateEmbedCode(formUrl, mode = "standard", opts = {}) {
  const dyn = Boolean(opts.dynamicHeight);
  const trans = Boolean(opts.transparentBackground);
  const sep = formUrl.includes("?") ? "&" : "?";
  const params = [];
  if (dyn) params.push("dynamicHeight=1");
  if (trans) params.push("transparentBackground=1");
  const fullUrl = params.length ? `${formUrl}${sep}${params.join("&")}` : formUrl;

  if (mode === "popup") {
    return `<button data-tally-open="${fullUrl}" data-tally-layout="modal">打开表单</button>\n<script>/* Local Tally Popup Embed: ${fullUrl} */</script>`;
  }
  if (mode === "fullpage") {
    return `<iframe src="${fullUrl}" width="100%" height="100%" frameborder="0" style="position:fixed;inset:0;border:0;" title="Tally Full Page Form"></iframe>`;
  }
  return `<iframe data-tally-src="${fullUrl}" src="${fullUrl}" loading="lazy" width="100%" height="${dyn ? "auto" : "500"}" frameborder="0" title="Tally Standard Embed"></iframe>`;
}

export function serializeCSV(form, submissions) {
  const inputBlocks = (form.blocks || []).filter(
    (b) => !["heading", "text", "page_break", "thank_you", "logic"].includes(b.type)
  );
  const headers = ["submission_id", "submitted_at"];
  for (const b of inputBlocks) {
    if (b.type === "hidden") headers.push(b.paramName || b.id);
    else if (b.type === "calc") headers.push(b.varName || b.id);
    else headers.push(b.label || b.id);
  }
  const esc = (v) => {
    const str = v === undefined || v === null ? "" : String(v);
    if (/[",\r\n]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const lines = [headers.map(esc).join(",")];
  for (const sub of submissions || []) {
    const row = [sub.id, sub.submittedAt];
    for (const b of inputBlocks) {
      if (b.type === "hidden") {
        row.push((sub.hidden || {})[b.paramName] ?? "");
      } else if (b.type === "calc") {
        row.push((sub.calc || {})[b.varName] ?? "");
      } else {
        const val = (sub.answers || {})[b.id];
        if (Array.isArray(val)) row.push(val.join("; "));
        else if (val && typeof val === "object" && val.name) row.push(`${val.name} (${val.size}B)`);
        else row.push(val ?? "");
      }
    }
    lines.push(row.map(esc).join(","));
  }
  return lines.join("\r\n");
}
