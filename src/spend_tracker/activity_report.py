from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _money(value: Any) -> str:
    return f"₹{float(value or 0):,.2f}"


def _ranked(items: Iterable[Dict[str, Any]], filter_type: str) -> str:
    rows = list(items)
    maximum = max((float(row.get("spend", 0)) for row in rows), default=1) or 1
    return "".join(
        f'''<button class="rank filter" data-type="{_escape(filter_type)}" data-value="{_escape(row.get('name'))}">
        <span><b>{_escape(row.get('name'))}</b><em>{_money(row.get('spend'))}</em></span>
        <i><u style="width:{max(2, round(float(row.get('spend', 0)) / maximum * 100))}%"></u></i></button>'''
        for row in rows
    ) or '<p class="empty">No data in this period.</p>'


def _monthly(items: Iterable[Dict[str, Any]]) -> str:
    rows = list(items)
    maximum = max((float(row.get("spend", 0)) for row in rows), default=1) or 1
    return "".join(
        f'''<div class="month"><span><b>{_escape(row.get('month'))}</b><em>{_money(row.get('spend'))}</em></span>
        <i><u style="width:{max(2, round(float(row.get('spend', 0)) / maximum * 100))}%"></u></i>
        <small>{'First month' if row.get('change_from_previous_percent') is None else f"{float(row['change_from_previous_percent']):+.1f}% vs prior"}</small></div>'''
        for row in rows
    ) or '<p class="empty">No monthly data.</p>'


def render_activity_html(payload: Dict[str, Any]) -> str:
    metrics = payload.get("metrics", payload)
    analysis = payload.get("analysis") or {}
    kind = metrics.get("report_kind", "combined")
    is_upi = kind == "upi"
    is_cc = kind == "cc"
    base_title = "UPI spending" if is_upi else ("Credit-card spending" if is_cc else "Your complete spending")
    window = metrics.get("window") or {}
    period = window.get("period", "custom")
    period_label = {"week": "Last 7 days", "month": "Month to date", "ytd": "Year to date"}.get(period, "Selected period")
    title = f"{base_title} · {period_label}"
    subtitle = (
        "HDFC and Canara together, with one-click bank drilldown."
        if is_upi
        else (
            "Every imported credit card, with one-click account drilldown."
            if is_cc else "Credit cards and UPI together, while each source remains inspectable."
        )
    )
    transaction_json = json.dumps(
        metrics.get("transactions") or [], ensure_ascii=True, separators=(",", ":")
    ).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    caveats = "".join(f"<li>{_escape(item)}</li>" for item in metrics.get("limitations") or [])
    findings = "".join(
        f"<article class=\"insight\"><h3>{_escape(item.get('title', 'Finding'))}</h3>"
        f"<p>{_escape(item.get('evidence', ''))}</p></article>"
        for item in analysis.get("findings") or []
    )
    actions = "".join(
        f"<li><b>{_escape(item.get('action', ''))}</b> — {_escape(item.get('reason', ''))}</li>"
        for item in analysis.get("actions") or []
    )
    insight_section = ""
    if analysis:
        insight_section = (
            f'<section class="narrative"><div class="eyebrow">Hermes insight</div>'
            f'<h2>{_escape(analysis.get("summary", ""))}</h2></section>'
            f'<section class="panel"><h2>What changed</h2><div class="insight-grid">{findings}</div></section>'
            f'<section class="panel"><h2>Suggested actions</h2><ul>{actions}</ul></section>'
        )
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"><title>{_escape(title)}</title>
<style>
:root{{--ink:#17201d;--muted:#6a756f;--paper:#f3f0e8;--panel:#fffdf8;--line:#dedbd1;--green:#00664e;--lime:#c9efc9;--orange:#d97a3a}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif}}main{{width:min(1180px,calc(100% - 30px));margin:auto;padding:44px 0 70px}}
header{{border-bottom:1px solid var(--line);padding-bottom:28px}}.eyebrow{{font-size:11px;text-transform:uppercase;letter-spacing:.18em;color:var(--green);font-weight:800}}h1{{font:clamp(40px,7vw,74px)/.95 Georgia,serif;letter-spacing:-.045em;margin:12px 0}}header p{{color:var(--muted);font-size:17px;max-width:720px;line-height:1.5}}.privacy{{float:right;border:1px solid #9bcdb9;border-radius:99px;padding:8px 12px;color:var(--green);font-size:12px}}
.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}}.metric,.panel{{background:var(--panel);border:1px solid var(--line);border-radius:18px}}.metric{{padding:20px}}.metric small{{display:block;color:var(--muted);margin-bottom:9px}}.metric strong{{font-size:25px}}.panel{{padding:24px;margin-top:16px}}h2{{font:28px Georgia,serif;margin:0 0 16px}}.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.narrative{{background:var(--ink);color:white;border-radius:20px;padding:26px;margin:16px 0}}.narrative h2{{margin:10px 0 0;color:white;line-height:1.35}}.insight-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.insight{{border:1px solid var(--line);border-radius:14px;padding:16px;background:white}}.insight h3{{margin:0 0 8px}}.insight p{{color:var(--muted);margin:0;line-height:1.5}}
.rank{{display:block;width:100%;border:0;background:transparent;padding:8px;border-radius:10px;text-align:left;color:inherit;cursor:pointer;margin:7px 0}}.rank:hover,.rank.active{{background:#e8f3ed}}.rank span,.month span{{display:flex;justify-content:space-between;gap:12px;font-size:13px}}em{{font-style:normal;font-weight:700}}.rank i,.month i{{display:block;height:7px;background:#e6e3da;border-radius:20px;overflow:hidden;margin-top:8px}}.rank u,.month u{{display:block;height:100%;background:var(--green);border-radius:20px;text-decoration:none}}.month{{margin:16px 0}}.month i{{height:10px}}.month small{{display:block;color:var(--muted);margin-top:6px}}
.section-head{{display:flex;justify-content:space-between;align-items:center;gap:12px}}#status{{color:var(--green);font-size:13px}}.reset{{border:1px solid var(--line);background:white;border-radius:99px;padding:8px 12px;cursor:pointer}}.table-wrap{{overflow:auto}}table{{border-collapse:collapse;width:100%;min-width:760px}}th,td{{padding:11px 9px;border-bottom:1px solid var(--line);text-align:left;font-size:13px}}th{{color:var(--muted)}}.amount{{text-align:right;white-space:nowrap}}.pill{{display:inline-block;background:#e4f2eb;color:var(--green);border-radius:99px;padding:4px 8px;font-size:11px}}.empty{{color:var(--muted);font-style:italic}}ul{{color:var(--muted);line-height:1.7}}footer{{text-align:center;color:var(--muted);font-size:12px;margin-top:28px}}
@media(max-width:760px){{.metrics{{grid-template-columns:1fr 1fr}}.grid,.insight-grid{{grid-template-columns:1fr}}.privacy{{float:none;display:inline-block}}}}@media print{{body{{background:white}}.panel,.metric{{break-inside:avoid}}}}
</style></head><body><main><header><span class="privacy">● Local-only report</span><div class="eyebrow">Private Spend Auditor · {_escape(kind)}</div><h1>{_escape(title)}</h1><p>{_escape(subtitle)} Reporting window: {_escape(window.get('from'))} to {_escape(window.get('to'))}.</p></header>
<section class="metrics"><div class="metric"><small>Total spend</small><strong>{_money(metrics.get('total_spend'))}</strong></div><div class="metric"><small>Transactions</small><strong>{int(metrics.get('transaction_count') or 0):,}</strong></div><div class="metric"><small>Accounts / banks</small><strong>{len(metrics.get('accounts') or [])}</strong></div><div class="metric"><small>Months represented</small><strong>{len(metrics.get('monthly') or [])}</strong></div></section>
{insight_section}
<section class="panel"><h2>Monthly trajectory</h2>{_monthly(metrics.get('monthly') or [])}</section>
<div class="grid"><section class="panel"><h2>{'By bank' if is_upi else 'By account'}</h2>{_ranked(metrics.get('accounts') or [], 'account')}</section><section class="panel"><h2>By category</h2>{_ranked(metrics.get('categories') or [], 'category')}</section><section class="panel"><h2>Top payees / merchants</h2>{_ranked(metrics.get('top_merchants') or [], 'merchant')}</section></div>
<section class="panel"><h2>By payment rail</h2>{_ranked(metrics.get('sources') or [], 'source')}</section>
<section class="panel"><div class="section-head"><div><h2>Transaction explorer</h2><div id="status">All spends · largest first</div></div><button class="reset" id="reset" type="button">Show all</button></div><div class="table-wrap"><table><thead><tr><th>Date</th><th>Source</th><th>Account / bank</th><th>Payee / merchant</th><th>Category</th><th class="amount">Amount</th></tr></thead><tbody id="rows"></tbody></table></div></section>
<section class="panel"><h2>Coverage notes</h2><ul>{caveats}</ul></section><footer>Generated locally · No external fonts, analytics, or network calls</footer></main>
<script>const tx={transaction_json};const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));const money=v=>new Intl.NumberFormat('en-IN',{{style:'currency',currency:'INR'}}).format(Number(v)||0);const body=document.getElementById('rows'),status=document.getElementById('status');function render(type='',value=''){{const rows=tx.filter(x=>!type||String(x[type])===value).sort((a,b)=>Number(b.amount)-Number(a.amount));status.textContent=type?`${{value}} · ${{rows.length}} spends · largest first`:`All spends · ${{rows.length}} spends · largest first`;body.innerHTML=rows.map(x=>`<tr><td>${{esc(x.date)}}</td><td><span class="pill">${{esc(x.source)}}</span></td><td>${{esc(x.account)}}</td><td>${{esc(x.description||x.merchant)}}</td><td>${{esc(x.category)}}</td><td class="amount">${{money(x.amount)}}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">No matching transactions.</td></tr>';document.querySelectorAll('.filter').forEach(b=>b.classList.toggle('active',b.dataset.type===type&&b.dataset.value===value))}}document.querySelectorAll('.filter').forEach(b=>b.addEventListener('click',()=>render(b.dataset.type,b.dataset.value)));document.getElementById('reset').addEventListener('click',()=>render());render();</script></body></html>'''


def write_activity_report(payload: Dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    value = render_activity_html(payload)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(output_path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(value)
    os.chmod(output_path, 0o600)
    return output_path
