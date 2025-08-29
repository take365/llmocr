const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const state = {
  settings: null,
  lastRequestId: null,
  lastResult: null,
  normalized: null,
};

function showAlert(msg) {
  const el = $("#alert");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function clearAlert() {
  $("#alert").classList.add("hidden");
}

function stripCodeFence(s) {
  if (typeof s !== "string") return s;
  let t = s.trim();
  if (t.startsWith("```")) {
    t = t.replace(/^```[a-zA-Z0-9_-]*\n?/, "");
    t = t.replace(/```\s*$/, "");
  }
  return t.trim();
}

function parseJsonFromString(s) {
  const t = stripCodeFence(s);
  try { return JSON.parse(t); } catch {}
  const start = t.indexOf("{");
  const end = t.lastIndexOf("}");
  if (start !== -1 && end !== -1 && end > start) {
    const sub = t.slice(start, end + 1);
    try { return JSON.parse(sub); } catch {}
  }
  return null;
}

function toNumberOrNull(x) {
  if (x === null || x === undefined || x === "") return null;
  const s = String(x).replace(/[\s,]/g, "");
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function fmtNumber(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "-";
  try { return Number(n).toLocaleString("ja-JP"); } catch { return String(n); }
}

function normalizeResult(result) {
  let obj = result;
  if (obj && typeof obj === "object" && typeof obj.raw === "string") {
    const parsed = parseJsonFromString(obj.raw);
    if (parsed) obj = parsed;
  }
  const invoice_no = obj.invoice_no ?? obj.invoiceNo ?? obj.invoice_number ?? obj.number ?? null;
  const issuer = obj.issuer ?? obj.vendor ?? obj.company ?? null;
  const addressee = obj.addressee ?? obj.customer ?? obj.to ?? null;
  const issue_date = obj.issue_date ?? obj.date ?? null;
  const subtotal = toNumberOrNull(obj.subtotal ?? obj.total_without_tax ?? obj.sub_total);
  const tax_total = toNumberOrNull(obj.tax_total ?? obj.tax);
  let total = toNumberOrNull(obj.total_with_tax ?? obj.total);
  if (total == null && subtotal != null && tax_total != null) total = subtotal + tax_total;
  const itemsSrc = Array.isArray(obj.items) ? obj.items : [];
  const items = itemsSrc.map((it) => ({
    date: it.date ?? null,
    name: it.name ?? null,
    unit_price: toNumberOrNull(it.unit_price ?? it.unitPrice),
    tax_rate: it.tax_rate ?? it.taxRate ?? null,
    qty: toNumberOrNull(it.qty ?? it.quantity),
    amount: toNumberOrNull(it.amount),
  }));
  return { invoice_no, issuer, addressee, issue_date, subtotal, tax_total, total, items, __original: result };
}

function renderSummary(data) {
  const sumEl = $("#summary");
  const invoice_no = data.invoice_no ?? null;
  const issuer = data.issuer ?? null;
  const addressee = data.addressee ?? null;
  const issue_date = data.issue_date ?? null;
  const subtotal = data.subtotal ?? null;
  const tax_total = data.tax_total ?? null;
  const total = data.total ?? null;
  const items = Array.isArray(data.items) ? data.items : [];

  const head = `
    <table class="summary-table">
      <tbody>
        <tr><th class="w-160">番号</th><td>${invoice_no ?? "-"}</td></tr>
        <tr><th>宛先</th><td>${addressee ?? "-"}</td></tr>
        <tr><th>請求元会社名</th><td>${issuer ?? "-"}</td></tr>
        <tr><th>請求日</th><td>${issue_date ?? "-"}</td></tr>
        <tr><th>合計（税抜き）</th><td>¥ ${fmtNumber(subtotal)}</td></tr>
        <tr><th>消費税合計</th><td>¥ ${fmtNumber(tax_total)}</td></tr>
        <tr><th>合計（税込み）</th><td>¥ ${fmtNumber(total)}</td></tr>
      </tbody>
    </table>`;

  function fmtRate(v) {
    if (v === null || v === undefined || v === "") return "-";
    const s = String(v).trim();
    if (s.endsWith("%")) return s;
    const num = Number(s);
    if (!Number.isFinite(num)) return "-";
    const pct = num <= 1 && num >= 0 ? num * 100 : num;
    // show up to 2 decimals, trim zeros
    const str = (Math.round(pct * 100) / 100).toString();
    return str + "%";
  }

  const rows = items.map((it) => {
    const d = it.date ?? "-";
    const name = it.name ?? "-";
    const unit = it.unit_price ?? null;
    const rate = it.tax_rate ?? null;
    const qty = it.qty ?? null;
    const amount = it.amount ?? null;
    return `<tr>
      <td>${d}</td>
      <td>${name}</td>
      <td class="num">${fmtNumber(unit)}</td>
      <td class="num">${fmtRate(rate)}</td>
      <td class="num">${fmtNumber(qty)}</td>
      <td class="num">${fmtNumber(amount)}</td>
    </tr>`;
  }).join("");

  const itemsTable = `
    <h3 class="muted">明細</h3>
    <table class="items-table">
      <thead>
        <tr>
          <th class="w-120">日付</th>
          <th>品目</th>
          <th class="w-120">単価</th>
          <th class="w-100">税率</th>
          <th class="w-100">数量</th>
          <th class="w-140">金額</th>
        </tr>
      </thead>
      <tbody>${rows || '<tr><td colspan="6" class="muted">明細はありません</td></tr>'}</tbody>
    </table>`;

  sumEl.innerHTML = head + itemsTable;

  // Model label and image size
  const modelLabel = state.lastModelLabel || state.lastModel || '-';
  const sizeStr = state.imageSizeStr || '-';
  const infoHtml = `
    <div class="cost-block">
      <div class="row">
        <span>モデル: ${modelLabel}</span>
        <span>画像サイズ: ${sizeStr}</span>
      </div>
    </div>`;
  sumEl.insertAdjacentHTML('beforeend', infoHtml);

  // API elapsed time
  const ems = state.elapsedMs;
  if (ems != null) {
    const mins = Math.floor(ems / 60000);
    const secs = ((ems % 60000) / 1000);
    const secsStr = secs.toLocaleString('ja-JP', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
    const timeHtml = `
      <div class="cost-block">
        <div class="row">
          <span>API処理時間: ${mins}分 ${secsStr}秒</span>
        </div>
      </div>`;
    sumEl.insertAdjacentHTML('beforeend', timeHtml);
  }

  // cost estimation
  const usage = state.lastUsage || {};
  const promptT = usage?.prompt_tokens ?? null;
  const compT = usage?.completion_tokens ?? null;
  const model = state.lastModel || state?.settings?.models?.[0] || null;
  const prices = state.settings?.model_prices?.[model] || null;
  if (prices && (promptT != null || compT != null)) {
    const usdToJpy = state.settings?.usd_to_jpy ?? 150;
    const inUsd = promptT ? (promptT / 1_000_000) * prices.input : 0;
    const outUsd = compT ? (compT / 1_000_000) * prices.output : 0;
    const totalJpyVal = (inUsd + outUsd) * usdToJpy;
    const totalJpy = totalJpyVal.toLocaleString('ja-JP', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
    const costHtml = `
      <div class="cost-block">
        <div class="row">
          <span>入力トークン数: ${promptT ?? '-'}</span>
          <span>出力トークン数: ${compT ?? '-'}</span>
          <span>合計想定金額: ${totalJpy}円（1$${usdToJpy}円換算）</span>
        </div>
      </div>`;
    sumEl.insertAdjacentHTML('beforeend', costHtml);
  }
}

function setResult(obj) {
  state.lastResult = obj;
  state.normalized = normalizeResult(obj);
  renderSummary(state.normalized);
  $("#result").classList.remove("hidden");
  const form = $("#ocr-form");
  form.classList.add("hidden");
  const tgl = $("#toggleSettings");
  if (tgl) tgl.textContent = "設定を表示";
  const runBtn = $("#runBtn");
  if (runBtn) runBtn.disabled = true;
}

async function fetchSettings() {
  const res = await fetch("/settings");
  if (!res.ok) throw new Error("/settings failed");
  const data = await res.json();
  state.settings = data;
  $("#notice").textContent = data.notice || "";
  $("#prompt").value = data.default_prompt || "";
  const modelSel = $("#model");
  modelSel.innerHTML = "";
  const prices = data.model_prices || {};
  (data.models || []).forEach((m) => {
    const opt = document.createElement("option");
    const p = prices[m];
    const label = p ? `${m} (${p.input}/${p.output})` : m;
    opt.value = m; opt.textContent = label; modelSel.appendChild(opt);
  });
  // Set default model selection to gpt-4.1-mini if available
  const preferred = 'gpt-4.1-mini';
  if ((data.models || []).includes(preferred)) {
    modelSel.value = preferred;
  }
}

function setupUploadPreview() {
  const drop = $("#dropZone");
  const file = $("#file");
  const preview = $("#preview");
  const showFiles = (files) => {
    preview.innerHTML = "";
    if (!files || files.length === 0) return;
    const f = files[0];
    if (f.type === "application/pdf") {
      const p = document.createElement("p");
      p.textContent = `PDF: ${f.name}`;
      preview.appendChild(p);
      state.imageSizeStr = "PDF";
    } else {
      const url = URL.createObjectURL(f);
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        const meta = document.createElement('div');
        meta.className = 'preview-meta';
        meta.textContent = `サイズ: ${img.naturalWidth} x ${img.naturalHeight} px`;
        preview.insertAdjacentElement('afterbegin', meta);
        state.imageSizeStr = `${img.naturalWidth} x ${img.naturalHeight} px`;
      };
      img.src = url;
      preview.appendChild(img);
    }
  };
  file.addEventListener("change", (e) => showFiles(e.target.files));
  ["dragenter","dragover"].forEach(name => drop.addEventListener(name, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ;["dragleave","drop"].forEach(name => drop.addEventListener(name, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
  drop.addEventListener("drop", (e) => {
    if (e.dataTransfer && e.dataTransfer.files) {
      $("#file").files = e.dataTransfer.files;
      showFiles(e.dataTransfer.files);
    }
  });
}

async function onSubmit(e) {
  e.preventDefault();
  clearAlert();
  const runBtn = $("#runBtn");
  const fileInput = $("#file");
  const file = fileInput.files[0];
  const model = $("#model").value;
  const modelLabel = $("#model").selectedOptions?.[0]?.textContent || model;
  const prompt = $("#prompt").value;
  const apiKey = $("#apiKey").value.trim();
  if (!file) { showAlert("画像またはPDFを選択してください。"); return; }
  if (!model) { showAlert("モデルを選択してください。"); return; }
  if (runBtn) runBtn.disabled = true; // 一時的に多重送信防止
  const fd = new FormData();
  fd.append("file", file);
  fd.append("model", model);
  if (prompt) fd.append("prompt", prompt);
  const headers = {};
  if (apiKey) headers["X-OpenAI-Api-Key"] = apiKey;
  const res = await fetch("/ocr/run", { method: "POST", body: fd, headers });
  const data = await res.json().catch(() => null);
  if (!data) { showAlert("サーバ応答の解析に失敗しました。"); if (runBtn) runBtn.disabled = false; return; }
  if (!res.ok) { const msg = (data.error && data.error.message) || `HTTP ${res.status}`; showAlert(msg); if (runBtn) runBtn.disabled = false; return; }
  state.lastRequestId = data.requestId;
  state.lastModelLabel = modelLabel;
  state.lastUsage = data.usage || null;
  state.lastModel = data.model || model;
  state.elapsedMs = data.elapsed_ms || null;
  setResult(data.result);
  if (runBtn) runBtn.disabled = false; // 実行後も常に実行可
}

function setupResultActions() {
  const btn = $("#downloadJson");
  if (!btn) return;
  btn.addEventListener("click", () => {
    if (!state.lastResult) return;
    let contentStr = null;
    if (state.normalized) {
      const { __original, ...out } = state.normalized;
      contentStr = JSON.stringify(out, null, 2);
    } else if (state.lastResult && typeof state.lastResult.raw === "string") {
      contentStr = stripCodeFence(state.lastResult.raw);
    } else {
      contentStr = JSON.stringify(state.lastResult, null, 2);
    }
    const blob = new Blob([contentStr], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const rid = state.lastRequestId || "result";
    a.download = `result-${rid}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });
}

window.addEventListener("DOMContentLoaded", async () => {
  try {
    await fetchSettings();
  } catch (e) {
    showAlert("/settings の取得に失敗しました。サーバを確認してください。");
  }
  setupUploadPreview();
  setupResultActions();
  const tgl = $("#toggleSettings");
  const form = $("#ocr-form");
  if (tgl && form) {
    tgl.addEventListener("click", () => {
      const hidden = form.classList.toggle("hidden");
      tgl.textContent = hidden ? "設定を表示" : "設定を隠す";
    });
  }
  const runBtn = $("#runBtn");
  if (runBtn) {
    runBtn.addEventListener("click", onSubmit);
  }
  $("#ocr-form").addEventListener("submit", onSubmit);
});
