from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _money(value: Any) -> str:
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return "—"


def _ranked_rows(items: Iterable[Dict[str, Any]], filter_type: str = "") -> str:
    rows = list(items)
    maximum = max((float(item.get("spend", 0)) for item in rows), default=1.0) or 1.0
    return "".join(
        f"""<{('button' if filter_type else 'div')} class="rank-row{(' filter-button' if filter_type else '')}"{(f' data-filter-type="{_escape(filter_type)}" data-filter-value="{_escape(item.get("name", "Unknown"))}"' if filter_type else '')}>
          <div class="rank-label"><span>{_escape(item.get('name', 'Unknown'))}</span><strong>{_money(item.get('spend'))}</strong></div>
          <div class="bar"><i style="width:{max(2, round(float(item.get('spend', 0)) / maximum * 100))}%"></i></div>
        </{('button' if filter_type else 'div')}>"""
        for item in rows
    ) or '<p class="empty">No data in this period.</p>'


def _points_rows(items: Iterable[Dict[str, Any]]) -> str:
    rows = list(items)
    maximum = max((abs(int(item.get("points", 0))) for item in rows), default=1) or 1
    return "".join(
        f"""<button class="rank-row filter-button" data-filter-type="card" data-filter-value="{_escape(item.get('name','Unknown'))}">
          <div class="rank-label"><span>{_escape(item.get('name','Unknown'))}</span><strong>{int(item.get('points',0)):,} pts</strong></div>
          <div class="bar points"><i style="width:{max(2,round(abs(int(item.get('points',0))) / maximum * 100))}%"></i></div>
        </button>"""
        for item in rows
    ) or '<p class="empty">No parseable points were found in imported statements.</p>'


def _monthly_rows(items: Iterable[Dict[str, Any]]) -> str:
    rows = list(items)
    maximum = max((float(item.get("spend", 0)) for item in rows), default=1.0) or 1.0
    output: List[str] = []
    for item in rows:
        spend = float(item.get("spend", 0))
        change = item.get("change_from_previous_percent")
        change_label = "First month" if change is None else f"{float(change):+.1f}% vs prior"
        change_class = "neutral" if change is None else ("up" if float(change) > 0 else "down")
        output.append(
            f"""<div class="month">
              <div class="month-head"><span>{_escape(item.get('month'))}</span><strong>{_money(spend)}</strong></div>
              <div class="bar large"><i style="width:{max(2, round(spend / maximum * 100))}%"></i></div>
              <small class="{change_class}">{_escape(change_label)}</small>
            </div>"""
        )
    return "".join(output) or '<p class="empty">No monthly data.</p>'


def _finding_cards(items: Iterable[Dict[str, Any]]) -> str:
    cards = []
    for item in items:
        cards.append(
            f"""<article class="finding">
              <h3>{_escape(item.get('title', 'Finding'))}</h3>
              <p>{_escape(item.get('evidence', ''))}</p>
              <div class="why">Why it matters · {_escape(item.get('significance', ''))}</div>
            </article>"""
        )
    return "".join(cards) or '<p class="empty">No model findings were generated.</p>'


def _actions(items: Iterable[Dict[str, Any]]) -> str:
    rows = []
    for index, item in enumerate(items, start=1):
        rows.append(
            f"""<article class="action">
              <div class="number">{index:02d}</div><div><h3>{_escape(item.get('action', 'Action'))}</h3>
              <p>{_escape(item.get('evidence', ''))}</p>
              <small>{_escape(item.get('caveat', ''))}</small></div>
            </article>"""
        )
    return "".join(rows) or '<p class="empty">No suggested actions.</p>'


def render_insights_html(payload: Dict[str, Any]) -> str:
    metrics = payload.get("metrics") or {}
    analysis = payload.get("analysis") or {}
    window = metrics.get("window") or {}
    forex = metrics.get("forex") or {}
    rewards = metrics.get("rewards") or {}
    transaction_json = (
        json.dumps(metrics.get("transactions") or [], ensure_ascii=True, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    caveats = list(analysis.get("caveats") or []) + list(metrics.get("limitations") or [])
    caveat_html = "".join(f"<li>{_escape(item)}</li>" for item in dict.fromkeys(caveats))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"><title>Private Spend Report</title>
<style>
:root{{--ink:#19201d;--muted:#69736e;--paper:#f2f0e9;--card:#fbfaf6;--line:#d9d8d0;--accent:#006c52;--mint:#bce7d5;--red:#a04337;--shadow:0 18px 45px rgba(24,36,31,.08)}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif}} main{{width:min(1180px,calc(100% - 32px));margin:0 auto;padding:48px 0 80px}}
header{{display:grid;grid-template-columns:1fr auto;gap:24px;align-items:end;padding-bottom:30px;border-bottom:1px solid var(--line)}} .eyebrow{{text-transform:uppercase;letter-spacing:.18em;font-size:11px;font-weight:750;color:var(--accent)}} h1{{font-family:Georgia,serif;font-size:clamp(36px,6vw,68px);line-height:.98;letter-spacing:-.04em;margin:12px 0}} header p{{max-width:720px;color:var(--muted);line-height:1.6;margin:0}} .privacy{{border:1px solid #95c9b4;color:var(--accent);padding:9px 12px;border-radius:999px;font-size:12px;white-space:nowrap}}
.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}} .metric,.panel{{background:var(--card);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow)}} .metric{{padding:20px}} .metric span{{display:block;color:var(--muted);font-size:12px;margin-bottom:9px}} .metric strong{{font-size:24px;letter-spacing:-.03em}}
.summary{{background:var(--ink);color:white;border-radius:22px;padding:28px;margin:24px 0}} .summary h2{{color:var(--mint)}} .summary p{{font-family:Georgia,serif;font-size:22px;line-height:1.5;margin:10px 0 0}}
h2{{font-family:Georgia,serif;font-size:27px;margin:0 0 18px;letter-spacing:-.02em}} h3{{margin:0 0 8px;font-size:16px}} p{{line-height:1.55}} .panel{{padding:24px;margin-top:16px}} .grid-2{{display:grid;grid-template-columns:1fr 1fr;gap:16px}} .grid-3{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.month,.rank-row{{margin:15px 0}} .rank-row.filter-button{{display:block;width:100%;border:0;background:transparent;color:inherit;padding:7px;border-radius:10px;text-align:left;cursor:pointer}} .rank-row.filter-button:hover,.rank-row.filter-button.active{{background:#e8f3ee}} .month-head,.rank-label{{display:flex;justify-content:space-between;gap:16px;align-items:center;font-size:13px}} .bar{{height:6px;background:#e4e3dc;border-radius:99px;overflow:hidden;margin-top:7px}} .bar.large{{height:10px}} .bar i{{height:100%;display:block;background:var(--accent);border-radius:inherit}} .bar.points i{{background:#9b6c22}} small{{color:var(--muted)}} small.up{{color:var(--red)}} small.down{{color:var(--accent)}}
.finding{{padding:20px;border:1px solid var(--line);border-radius:14px;background:#fff}} .finding p,.action p{{color:#4f5954;margin:0 0 12px}} .why{{font-size:12px;color:var(--accent);border-top:1px solid var(--line);padding-top:12px}} .action{{display:grid;grid-template-columns:46px 1fr;gap:14px;padding:18px 0;border-bottom:1px solid var(--line)}} .action:last-child{{border:0}} .number{{font-family:Georgia,serif;font-size:26px;color:var(--accent)}}
.forex{{display:flex;gap:28px;align-items:center}} .forex strong,.reward-number{{font-size:34px}} ul{{color:var(--muted);line-height:1.7;padding-left:20px}} .empty{{color:var(--muted);font-style:italic}} footer{{margin-top:28px;text-align:center;color:var(--muted);font-size:12px}} .section-head{{display:flex;justify-content:space-between;gap:16px;align-items:center}} .reset{{border:1px solid var(--line);background:white;border-radius:999px;padding:8px 12px;cursor:pointer;color:var(--ink)}} .table-wrap{{overflow:auto;margin-top:12px}} table{{border-collapse:collapse;width:100%;min-width:760px}} th,td{{padding:11px 9px;border-bottom:1px solid var(--line);text-align:left;font-size:13px}} th{{color:var(--muted);font-weight:600}} td.amount,th.amount{{text-align:right;white-space:nowrap}} .filter-status{{color:var(--accent);font-size:13px}} .reward-grid{{display:grid;grid-template-columns:220px 1fr 1fr;gap:24px;align-items:start}} .reward-number span{{display:block;font:12px Inter,sans-serif;color:var(--muted);margin-bottom:6px}}
@media(max-width:760px){{header{{grid-template-columns:1fr}}.metrics{{grid-template-columns:1fr 1fr}}.grid-2,.grid-3{{grid-template-columns:1fr}}.privacy{{justify-self:start}}}} @media print{{body{{background:white}}main{{width:100%;padding:20px}}.panel,.metric{{box-shadow:none;break-inside:avoid}}}}
</style></head><body><main>
<header><div><div class="eyebrow">Private Spend Auditor</div><h1>Spending, clarified.</h1><p>Combined local analysis from {_escape(window.get('from','—'))} through {_escape(window.get('to','—'))}. Financial data stays on this machine.</p></div><div class="privacy">● Local report</div></header>
<section class="metrics"><div class="metric"><span>Total spend</span><strong>{_money(metrics.get('total_spend'))}</strong></div><div class="metric"><span>Transactions</span><strong>{_escape(metrics.get('transaction_count',0))}</strong></div><div class="metric"><span>Months represented</span><strong>{len(metrics.get('monthly') or [])}</strong></div><div class="metric"><span>Cards represented</span><strong>{len(metrics.get('cards') or [])}</strong></div></section>
<section class="summary"><h2>Executive summary</h2><p>{_escape(analysis.get('summary','Deterministic metrics only; no AI narrative was generated.'))}</p></section>
<section class="panel"><h2>Monthly trajectory</h2>{_monthly_rows(metrics.get('monthly') or [])}</section>
<div class="grid-3"><section class="panel"><h2>By card</h2><small>Click a card to inspect its spends.</small>{_ranked_rows(metrics.get('cards') or [], 'card')}</section><section class="panel"><h2>By category</h2><small>Click to filter transactions.</small>{_ranked_rows(metrics.get('categories') or [], 'category')}</section><section class="panel"><h2>Top merchants</h2><small>Click to inspect merchant transactions.</small>{_ranked_rows(metrics.get('top_merchants') or [], 'merchant')}</section></div>
<section class="panel"><h2>Rewards earned</h2><div class="reward-grid"><div class="reward-number"><span>Known reward points</span>{int(rewards.get('known_points_earned') or 0):,}</div><div><h3>Points by card</h3>{_points_rows(rewards.get('points_by_card') or [])}</div><div><h3>Cashback captured</h3><div class="reward-number">{_money(rewards.get('cashback_earned'))}</div>{_ranked_rows(rewards.get('cashback_by_card') or [], 'card')}</div></div><small>{_escape(rewards.get('coverage_note',''))}</small></section>
<section class="panel"><div class="section-head"><div><h2>Transaction explorer</h2><div class="filter-status" id="filter-status">All cards · largest spend first</div></div><button class="reset" id="reset-filter" type="button">Show all</button></div><div class="table-wrap"><table><thead><tr><th>Date</th><th>Card</th><th>Merchant</th><th>Category</th><th>Points</th><th class="amount">Amount</th></tr></thead><tbody id="transaction-body"></tbody></table></div></section>
<section class="panel"><h2>Forex watch</h2><div class="forex"><strong>{_money(forex.get('fee_total'))}</strong><p>Observed foreign-exchange fees in this reporting window. Card-switch suggestions appear only when verified policy data is configured.</p></div>{_ranked_rows(forex.get('fees_by_card') or [])}</section>
<section class="panel"><h2>What stands out</h2><div class="grid-2">{_finding_cards(analysis.get('findings') or [])}</div></section>
<section class="panel"><h2>Suggested next moves</h2>{_actions(analysis.get('actions') or [])}</section>
<section class="panel"><h2>Caveats</h2><ul>{caveat_html}</ul></section>
<footer>Generated locally by Private Spend Auditor · No external fonts, analytics, or network calls</footer>
</main><script>
const transactions={transaction_json};
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
const money=(v,c='INR')=>new Intl.NumberFormat('en-IN',{{style:'currency',currency:c||'INR'}}).format(Number(v)||0);
const body=document.getElementById('transaction-body'),status=document.getElementById('filter-status');
function render(type='',value=''){{
  const rows=transactions.filter(t=>!type||String(t[type])===value).sort((a,b)=>Number(b.amount)-Number(a.amount));
  status.textContent=type?`${{value}} · ${{rows.length}} spends · largest first`:`All cards · ${{rows.length}} spends · largest first`;
  body.innerHTML=rows.map(t=>`<tr><td>${{esc(t.date)}}</td><td>${{esc(t.card)}}</td><td>${{esc(t.description||t.merchant)}}</td><td>${{esc(t.category)}}</td><td>${{t.reward_points==null?'—':esc(t.reward_points)}}</td><td class="amount">${{money(t.amount,t.currency)}}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">No matching transactions.</td></tr>';
  document.querySelectorAll('.filter-button').forEach(b=>b.classList.toggle('active',b.dataset.filterType===type&&b.dataset.filterValue===value));
}}
document.querySelectorAll('.filter-button').forEach(button=>button.addEventListener('click',()=>render(button.dataset.filterType,button.dataset.filterValue)));
document.getElementById('reset-filter').addEventListener('click',()=>render()); render();
</script></body></html>"""


def render_insights_file(input_path: Path, output_path: Path) -> Path:
    if input_path.stat().st_size > 5_000_000:
        raise ValueError("Insights JSON exceeds the 5 MB report limit")
    with input_path.open("r", encoding="utf-8") as stream:
        payload = json.load(stream)
    if not isinstance(payload, dict) or not isinstance(payload.get("metrics"), dict):
        raise ValueError("Insights file does not contain a metrics object")
    value = render_insights_html(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(output_path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(value)
    os.chmod(output_path, 0o600)
    return output_path
