from __future__ import annotations

import webbrowser
from collections import defaultdict
from typing import Any, Dict, List

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.datastructures import UploadFile

from .service import analyze_statement_bytes


MAX_FILES = 10
MAX_FILE_BYTES = 20 * 1024 * 1024


DEMO_HTML = r"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Private Spend Auditor</title>
  <style>
    :root { color-scheme: light dark; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
    * { box-sizing: border-box; }
    body { margin: 0; background: #0a0c10; color: #edf0f4; }
    main { width: min(1180px, calc(100% - 32px)); margin: 38px auto 80px; }
    header { display: flex; justify-content: space-between; gap: 24px; align-items: end; margin-bottom: 28px; }
    h1 { margin: 0 0 8px; font-size: clamp(28px, 5vw, 48px); letter-spacing: -0.04em; }
    h2, h3 { margin: 0; }
    p { color: #aeb7c4; margin: 0; line-height: 1.5; }
    .privacy { padding: 8px 12px; border: 1px solid #29493f; border-radius: 999px; color: #80e1bc; white-space: nowrap; }
    .panel { background: #11151b; border: 1px solid #242b35; border-radius: 18px; padding: 22px; margin-bottom: 18px; }
    .drop { display: grid; place-items: center; min-height: 130px; border: 1px dashed #465160; border-radius: 14px; background: #0d1117; text-align: center; padding: 20px; }
    .drop:hover, .drop.drag { border-color: #7fe0bc; background: #101a18; }
    input[type=file] { width: 100%; margin-top: 12px; border: 1px solid #343d49; background: #0b0e13; color: #c8d1db; border-radius: 10px; padding: 10px; }
    .file-list { display: grid; gap: 10px; margin-top: 16px; }
    .file-row { display: grid; grid-template-columns: minmax(180px, 1fr) minmax(140px, .6fr) minmax(140px, .6fr); gap: 10px; align-items: center; }
    input[type=text], input[type=password] { width: 100%; border: 1px solid #343d49; background: #0b0e13; color: #edf0f4; border-radius: 10px; padding: 11px 12px; }
    button { border: 0; border-radius: 10px; padding: 11px 16px; font-weight: 650; cursor: pointer; background: #7fe0bc; color: #07120e; }
    button:disabled { opacity: .45; cursor: wait; }
    .actions { display: flex; gap: 12px; align-items: center; margin-top: 16px; }
    .status { color: #aeb7c4; }
    .error { color: #ff9c9c; }
    .result { margin-top: 22px; }
    .result-head { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; align-items: start; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge { border: 1px solid #394451; color: #c8d1db; padding: 5px 9px; border-radius: 999px; font-size: 13px; }
    .badge.ok { color: #80e1bc; border-color: #29493f; }
    .metrics { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 10px; margin: 18px 0; }
    .metric { background: #0c1015; border: 1px solid #202732; border-radius: 12px; padding: 14px; }
    .metric span { display: block; color: #8f9baa; font-size: 12px; margin-bottom: 6px; }
    .metric strong { font-size: 18px; font-weight: 650; }
    .layout { display: grid; grid-template-columns: 280px minmax(0,1fr); gap: 18px; }
    .categories { display: grid; gap: 10px; align-content: start; }
    .bar-label { display: flex; justify-content: space-between; gap: 10px; font-size: 13px; }
    .bar { height: 7px; border-radius: 99px; background: #242b35; overflow: hidden; margin-top: 5px; }
    .bar i { display: block; height: 100%; background: #7fe0bc; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; min-width: 650px; }
    th, td { border-bottom: 1px solid #252d38; padding: 10px 8px; text-align: left; font-size: 13px; vertical-align: top; }
    th { color: #929dab; font-weight: 500; }
    td.amount, th.amount { text-align: right; white-space: nowrap; }
    .credit { color: #80e1bc; }
    .issues { margin: 12px 0 0; color: #ffcb89; }
    .empty { color: #8692a0; text-align: center; padding: 28px; }
    @media (max-width: 760px) { header { align-items: start; flex-direction: column; } .file-row, .layout { grid-template-columns: 1fr; } .metrics { grid-template-columns: repeat(2,1fr); } }
  </style>
</head>
<body>
<main>
  <header>
    <div><h1>Private Spend Auditor</h1><p>Inspect statements in memory. Nothing is uploaded beyond this machine.</p></div>
    <div class="privacy">● 127.0.0.1 only</div>
  </header>
  <section class="panel">
    <div class="drop" id="drop">
      <div><strong>Choose or drop statement files</strong><p>PDF, CSV, HTML, or TXT · up to 10 files</p></div>
    </div>
    <input id="files" type="file" multiple accept=".pdf,.csv,.html,.htm,.txt">
    <div class="file-list" id="file-list"></div>
    <div class="actions"><button id="analyze" disabled>Analyze locally</button><span class="status" id="status"></span></div>
  </section>
  <div id="results"></div>
</main>
<script>
(() => {
  const fileInput = document.getElementById('files');
  const fileList = document.getElementById('file-list');
  const analyze = document.getElementById('analyze');
  const status = document.getElementById('status');
  const results = document.getElementById('results');
  const drop = document.getElementById('drop');
  let selected = [];

  const money = (minor, currency='INR') => minor == null ? '—' : new Intl.NumberFormat('en-IN', { style: 'currency', currency }).format(minor / 100);
  const esc = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));

  function renderFiles(files) {
    selected = Array.from(files).slice(0, 10);
    fileList.innerHTML = selected.map((file, i) => `<div class="file-row">
      <div><strong>${esc(file.name)}</strong><p>${(file.size / 1024).toFixed(1)} KB</p></div>
      <input type="text" data-alias="${i}" aria-label="Account alias for ${esc(file.name)}" placeholder="Account alias" value="card-${i + 1}">
      <input type="password" data-password="${i}" aria-label="PDF password for ${esc(file.name)}" placeholder="Password if protected">
    </div>`).join('');
    analyze.disabled = selected.length === 0;
    status.textContent = selected.length ? `${selected.length} file${selected.length === 1 ? '' : 's'} ready` : '';
  }

  fileInput.addEventListener('change', () => renderFiles(fileInput.files));
  ['dragenter','dragover'].forEach(event => drop.addEventListener(event, e => { e.preventDefault(); drop.classList.add('drag'); }));
  ['dragleave','drop'].forEach(event => drop.addEventListener(event, e => { e.preventDefault(); drop.classList.remove('drag'); }));
  drop.addEventListener('drop', e => renderFiles(e.dataTransfer.files));

  analyze.addEventListener('click', async () => {
    analyze.disabled = true; status.textContent = 'Parsing and validating…'; results.innerHTML = '';
    const form = new FormData();
    selected.forEach((file, i) => {
      form.append('files', file, file.name);
      form.append('passwords', document.querySelector(`[data-password="${i}"]`).value);
      form.append('aliases', document.querySelector(`[data-alias="${i}"]`).value || `card-${i + 1}`);
    });
    try {
      const response = await fetch('/api/analyze', { method: 'POST', body: form });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || 'Analysis failed');
      renderResults(payload.results); status.textContent = `Completed ${payload.results.length} file${payload.results.length === 1 ? '' : 's'}`;
    } catch (error) {
      status.innerHTML = `<span class="error">${esc(error.message)}</span>`;
    } finally { analyze.disabled = false; }
  });

  function renderResults(items) {
    results.innerHTML = items.map(item => {
      if (item.error) return `<section class="panel result"><div class="result-head"><h2>${esc(item.source_name)}</h2><span class="badge error">Could not parse</span></div><p class="issues">${esc(item.error)}</p></section>`;
      const max = Math.max(1, ...item.categories.map(c => c.amount_minor));
      const bars = item.categories.length ? item.categories.map(c => `<div><div class="bar-label"><span>${esc(c.category)}</span><strong>${money(c.amount_minor, item.currency)}</strong></div><div class="bar"><i style="width:${Math.round(c.amount_minor / max * 100)}%"></i></div></div>`).join('') : '<p>No debit categories.</p>';
      const rows = item.transactions.map(tx => `<tr><td>${esc(tx.posted_date)}</td><td>${esc(tx.raw_description)}</td><td>${esc(tx.category)}<br><small>${esc(tx.category_source)} · ${Math.round(tx.confidence * 100)}%</small></td><td class="amount ${tx.direction === 'credit' ? 'credit' : ''}">${tx.direction === 'credit' ? '−' : ''}${money(tx.amount_minor, tx.currency)}</td></tr>`).join('');
      const issues = item.issues.length ? `<div class="issues">${item.issues.map(i => `${esc(i.severity)}: ${esc(i.message)}`).join('<br>')}</div>` : '';
      return `<section class="panel result">
        <div class="result-head"><div><h2>${esc(item.source_name)}</h2><p>${esc(item.issuer)} · ${esc(item.account_alias)}</p></div><div class="badges"><span class="badge">${esc(item.parser_name)}</span><span class="badge ${item.issues.length ? '' : 'ok'}">${item.issues.length ? `${item.issues.length} issues` : 'Validated'}</span></div></div>
        <div class="metrics"><div class="metric"><span>Statement period</span><strong>${esc(item.period_start || '—')} → ${esc(item.period_end || '—')}</strong></div><div class="metric"><span>Payment due</span><strong>${esc(item.due_date || '—')}</strong></div><div class="metric"><span>Total due</span><strong>${money(item.total_due_minor, item.currency)}</strong></div><div class="metric"><span>Transactions</span><strong>${item.transactions.length}</strong></div></div>
        <div class="layout"><div class="categories"><h3>Debit categories</h3>${bars}</div><div class="table-wrap"><table><thead><tr><th>Date</th><th>Description</th><th>Category</th><th class="amount">Amount</th></tr></thead><tbody>${rows}</tbody></table></div></div>${issues}
      </section>`;
    }).join('');
  }
})();
</script>
</body>
</html>
"""


def statement_payload(statement, issues) -> Dict[str, Any]:
    categories: Dict[str, int] = defaultdict(int)
    for transaction in statement.transactions:
        if transaction.direction == "debit":
            categories[transaction.category] += transaction.amount_minor
    return {
        "source_name": statement.source_name,
        "issuer": statement.issuer,
        "account_alias": statement.account_alias,
        "parser_name": statement.parser_name,
        "period_start": statement.period_start.isoformat() if statement.period_start else None,
        "period_end": statement.period_end.isoformat() if statement.period_end else None,
        "due_date": statement.due_date.isoformat() if statement.due_date else None,
        "total_due_minor": statement.total_due_minor,
        "minimum_due_minor": statement.minimum_due_minor,
        "currency": statement.currency,
        "transactions": [transaction.to_dict() for transaction in statement.transactions],
        "categories": [
            {"category": category, "amount_minor": amount}
            for category, amount in sorted(categories.items(), key=lambda item: item[1], reverse=True)
        ],
        "issues": [issue.to_dict() for issue in issues],
    }


def create_app() -> FastAPI:
    app = FastAPI(title="Private Spend Auditor Demo", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def privacy_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:"
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    async def home():
        return DEMO_HTML

    @app.get("/health")
    async def health():
        return {"status": "ok", "network": "loopback-only"}

    @app.post("/api/analyze")
    async def analyze(request: Request):
        form = await request.form()
        files = [item for item in form.getlist("files") if isinstance(item, UploadFile)]
        passwords = [str(item) for item in form.getlist("passwords")]
        aliases = [str(item) for item in form.getlist("aliases")]
        if not files:
            return JSONResponse({"detail": "Choose at least one statement file"}, status_code=400)
        if len(files) > MAX_FILES:
            return JSONResponse({"detail": f"Choose at most {MAX_FILES} files"}, status_code=400)

        results: List[Dict[str, Any]] = []
        for index, upload in enumerate(files):
            source_name = upload.filename or f"statement-{index + 1}.pdf"
            content = await upload.read(MAX_FILE_BYTES + 1)
            await upload.close()
            if len(content) > MAX_FILE_BYTES:
                results.append({"source_name": source_name, "error": "File exceeds the 20 MB limit"})
                continue
            try:
                statement, issues = analyze_statement_bytes(
                    content,
                    source_name=source_name,
                    account_alias=aliases[index] if index < len(aliases) else f"card-{index + 1}",
                    password=passwords[index] if index < len(passwords) and passwords[index] else None,
                )
                results.append(statement_payload(statement, issues))
            except Exception as exc:
                safe_message = str(exc).splitlines()[0][:240]
                results.append({"source_name": source_name, "error": safe_message})
        return {"results": results}

    return app


def run_demo(port: int = 8765, open_browser: bool = False) -> None:
    import uvicorn

    url = f"http://127.0.0.1:{port}"
    if open_browser:
        webbrowser.open(url)
    print(f"Private Spend Auditor demo: {url}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, access_log=False)
