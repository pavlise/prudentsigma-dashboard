"""
publish_to_web.py — Publishes daily market reports to the PrudentSigma GitHub Pages site.

Steps:
  1. Convert the .md report to a styled HTML page (real Markdown tables, trade cards,
     embedded structured JSON + Chart.js / SVG visuals, custom live ticker, Σ logo)
  2. Update reports/index.json and copy data_YYYY-MM-DD.json + latest.json
  3. Push to the gh-pages branch via git worktree
"""

import os
import json
import shutil
import subprocess
import re
import tempfile
from datetime import datetime
import markdown

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(PROJECT_DIR, "Web_design")
WORKTREE_PATH = os.path.join(tempfile.gettempdir(), "ps-ghpages")
LOG_FILE = os.path.join(PROJECT_DIR, "reports", "generation.log")


def _log(msg):
    print(msg)
    today = datetime.now().strftime("%Y-%m-%d")
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{today} [web] {msg}\n")


def _run(args, cwd=None):
    return subprocess.run(
        args, cwd=cwd or PROJECT_DIR,
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def _format_display_date(date_str):
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return dt.strftime("%B %-d, %Y") if os.name != "nt" else dt.strftime("%B %d, %Y").replace(" 0", " ")


def _strip_report_text(md_text):
    lines = md_text.split("\n")
    start = 0
    for i, line in enumerate(lines):
        if "════" in line or "PRUDENTSIGMA" in line.upper() or "SECTION 1" in line.upper():
            start = i
            break
    lines = lines[start:]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip().startswith("```"):
        lines.pop()

    cleaned = []
    for line in lines:
        st = line.strip()
        if st and len(st) >= 8 and all(ch in "═━─=-_ " for ch in st):
            continue
        if "PRUDENTSIGMA DAILY MARKET REPORT" in st.upper() or "SMARTER STRATEGIES. PRUDENT GROWTH" in st.upper():
            continue
        if re.match(r"^SECTION\s+\d+\s*[—:\-]", st, re.I) and not st.startswith("#"):
            cleaned.append(f"## {st}")
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _parse_first_number(text):
    if not text:
        return None
    rng = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*[–\-]\s*(\d[\d,]*(?:\.\d+)?)", text)
    if rng:
        try:
            a = float(rng.group(1).replace(",", ""))
            b = float(rng.group(2).replace(",", ""))
            return (a + b) / 2.0
        except ValueError:
            pass
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _build_trade_level_bar(direction, entry_txt, stop_txt, t1_txt, t2_txt):
    e_val = _parse_first_number(entry_txt)
    s_val = _parse_first_number(stop_txt)
    t1_val = _parse_first_number(t1_txt)
    t2_val = _parse_first_number(t2_txt)
    pts = [v for v in (s_val, e_val, t1_val, t2_val) if v is not None]
    if len(pts) < 3 or e_val is None or s_val is None or t1_val is None:
        return ""
    if e_val <= 0 or any(v <= 0 or v > e_val * 5 or v < e_val * 0.2 for v in pts):
        return ""
    lo, hi = min(pts), max(pts)
    span = hi - lo
    if span <= 0:
        return ""
    pad = span * 0.08
    lo -= pad
    hi += pad
    total = hi - lo

    def pct(v):
        return max(2.0, min(98.0, ((v - lo) / total) * 100.0))

    p_stop, p_entry, p_t1 = pct(s_val), pct(e_val), pct(t1_val)
    p_t2 = pct(t2_val) if t2_val is not None else None
    risk_left, risk_w = min(p_stop, p_entry), abs(p_entry - p_stop)
    rew_end = p_t2 if p_t2 is not None else p_t1
    rew_left, rew_w = min(p_entry, rew_end), abs(rew_end - p_entry)

    def fmt_n(v):
        return f"{v:,.2f}" if v < 1000 else f"{v:,.0f}"

    t2_marker = f'<span class="tlb-dot tlb-t2" style="left:{p_t2:.1f}%" title="Target 2: {fmt_n(t2_val)}"><span class="tlb-lbl">T2 {fmt_n(t2_val)}</span></span>' if p_t2 is not None else ""
    return f'''<div class="trade-level-bar">
      <div class="tlb-track">
        <div class="tlb-risk" style="left:{risk_left:.1f}%;width:{risk_w:.1f}%;"></div>
        <div class="tlb-reward" style="left:{rew_left:.1f}%;width:{rew_w:.1f}%;"></div>
        <span class="tlb-dot tlb-stop" style="left:{p_stop:.1f}%" title="Stop: {fmt_n(s_val)}"><span class="tlb-lbl">SL {fmt_n(s_val)}</span></span>
        <span class="tlb-dot tlb-entry" style="left:{p_entry:.1f}%" title="Entry: {fmt_n(e_val)}"><span class="tlb-lbl">Entry {fmt_n(e_val)}</span></span>
        <span class="tlb-dot tlb-t1" style="left:{p_t1:.1f}%" title="Target 1: {fmt_n(t1_val)}"><span class="tlb-lbl">T1 {fmt_n(t1_val)}</span></span>
        {t2_marker}
      </div>
    </div>'''


def _render_trade_ideas_section(section_md):
    pattern = re.compile(
        r"^(?:###\s*)?\*\*#(\d+)\s*[—\-–:]\s*(.+?)\s*\|\s*Conviction:\s*(HIGH|MEDIUM|LOW)\*\*\s*$",
        re.M | re.I
    )
    matches = list(pattern.finditer(section_md))
    if not matches:
        return None

    intro = section_md[:matches[0].start()].strip()
    cards_html = []
    for idx, m in enumerate(matches):
        num, title_raw, conviction = m.group(1), m.group(2).strip(), m.group(3).upper()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(section_md)
        body = section_md[m.end():body_end].strip()

        dir_match = re.match(r"^(LONG|SHORT|HEDGE|PAIR)\b\s*(.*)$", title_raw, re.I)
        direction = dir_match.group(1).upper() if dir_match else "IDEA"
        asset_title = (dir_match.group(2).strip() or title_raw) if dir_match else title_raw
        dir_cls = "pill-long" if direction == "LONG" else ("pill-short" if direction == "SHORT" else "pill-neutral")
        conv_cls = f"pill-conv-{conviction.lower()}"

        fields, prose = {}, []
        for raw_line in body.splitlines():
            st = raw_line.strip()
            if not st:
                continue
            if st.startswith(("-", "*")):
                inner = re.sub(r"^[-*]\s+", "", st).strip()
                parts = re.split(r"\s*\|\s*(?=\*\*)", inner)
                matched_kv = False
                for part in parts:
                    km = re.match(r"^\*\*([^:*]+):?\*\*:?\s*(.+)$", part.strip())
                    if km:
                        fields[km.group(1).strip().lower()] = km.group(2).strip()
                        matched_kv = True
                if not matched_kv:
                    prose.append(st)
            else:
                prose.append(st)

        thesis = fields.get("thesis", "")
        tech = fields.get("technical setup", "")
        why = fields.get("why", "")
        entry, t1, t2 = fields.get("entry", ""), fields.get("target 1", ""), fields.get("target 2", "")
        sl, rr = fields.get("stop loss", ""), fields.get("risk/reward", "")
        size, inst = fields.get("position size", ""), fields.get("instrument", "")

        kv_items = [
            ("Entry", entry),
            ("Stop Loss", sl + (f" ({why})" if why else "")),
            ("Target 1", t1), ("Target 2", t2),
            ("Risk / Reward", rr), ("Position Size", size), ("Instrument", inst),
        ]
        kv_html = "".join(
            f'<div class="trade-kv"><span class="trade-k">{k}</span><span class="trade-v">{v}</span></div>'
            for k, v in kv_items if v
        )
        bar_html = _build_trade_level_bar(direction, entry, sl, t1, t2)
        extra_html = markdown.markdown("\n".join(prose), extensions=["nl2br"]) if prose else ""
        thesis_html = f'<p class="trade-thesis"><strong>Thesis:</strong> {thesis}</p>' if thesis else ""
        tech_html = f'<p class="trade-tech"><strong>Setup:</strong> {tech}</p>' if tech else ""

        cards_html.append(f'''<div class="trade-card">
          <div class="trade-card-head">
            <div class="trade-card-title">
              <span class="trade-num">#{num}</span>
              <span class="trade-asset">{asset_title}</span>
            </div>
            <div class="trade-badges">
              <span class="pill {dir_cls}">{direction}</span>
              <span class="pill {conv_cls}">{conviction}</span>
            </div>
          </div>
          {thesis_html}
          {tech_html}
          {bar_html}
          <div class="trade-kv-grid">{kv_html}</div>
          {extra_html}
        </div>''')

    intro_html = markdown.markdown(intro, extensions=["tables", "nl2br"]) if intro else ""
    return f'{intro_html}<div class="trade-cards-grid">{"".join(cards_html)}</div>'


def _postprocess_tables(html):
    def style_table(match):
        tbl = match.group(0)
        def style_td(m):
            attrs, inner = m.group(1) or "", m.group(2).strip()
            plain = re.sub(r"<[^>]+>", "", inner).strip()
            classes = []
            if re.match(r"^\+\d+(?:\.\d+)?%$", plain):
                classes.extend(["num-col", "val-pos"])
            elif re.match(r"^-\d+(?:\.\d+)?%$", plain):
                classes.extend(["num-col", "val-neg"])
            elif re.match(r"^[$€£]?\d[\d,]*(?:\.\d+)?%?$", plain) or plain.lower() in ("n/a", "—", "-"):
                classes.append("num-col")
            low = plain.lower()
            if low in ("high", "high impact"):
                inner = f'<span class="pill pill-impact-high">{plain}</span>'
            elif low in ("medium", "medium-high", "med"):
                inner = f'<span class="pill pill-impact-med">{plain}</span>'
            elif low in ("low",):
                inner = f'<span class="pill pill-impact-low">{plain}</span>'
            elif low in ("bullish", "mildly bullish", "risk-on"):
                inner = f'<span class="pill pill-long">{plain}</span>'
            elif low in ("bearish", "mildly bearish", "risk-off"):
                inner = f'<span class="pill pill-short">{plain}</span>'
            elif low in ("neutral", "mixed"):
                inner = f'<span class="pill pill-neutral">{plain}</span>'
            cls_attr = f' class="{" ".join(classes)}"' if classes else ""
            return f"<td{attrs}{cls_attr}>{inner}</td>"
        tbl = re.sub(r"<td([^>]*)>([\s\S]*?)</td>", style_td, tbl)
        return f'<div class="table-scroll">{tbl}</div>'
    return re.sub(r"<table>[\s\S]*?</table>", style_table, html)


def _inject_visual_anchor(html):
    anchor = '<div id="ps-visual-dashboard" class="ps-visual-dashboard" style="display:none;"></div>'
    m = re.search(r"<h2[^>]*>[^<]*SECTION\s+2", html, re.I)
    if m:
        return html[:m.start()] + anchor + "\n" + html[m.start():]
    return anchor + "\n" + html


def _convert_report_to_html_body(report_text):
    sec4_match = re.search(r"(^##\s+SECTION\s+4[^\n]*\n)([\s\S]*?)(?=^##\s+SECTION\s+\d+|\Z)", report_text, re.M | re.I)
    if sec4_match:
        before_sec4 = report_text[:sec4_match.start()]
        sec4_heading = sec4_match.group(1).strip()
        sec4_body = sec4_match.group(2)
        after_sec4 = report_text[sec4_match.end():]
        trade_html = _render_trade_ideas_section(sec4_body)
        if trade_html:
            md_ext = ["tables", "fenced_code", "nl2br"]
            html_before = _postprocess_tables(markdown.markdown(before_sec4, extensions=md_ext))
            html_after = _postprocess_tables(markdown.markdown(after_sec4, extensions=md_ext)) if after_sec4.strip() else ""
            h2_sec4 = markdown.markdown(sec4_heading, extensions=md_ext)
            full = f'{html_before}\n<div class="report-section-4">{h2_sec4}\n{trade_html}</div>\n{html_after}'
            return _inject_visual_anchor(full)

    html = markdown.markdown(report_text, extensions=["tables", "fenced_code", "nl2br"])
    return _inject_visual_anchor(_postprocess_tables(html))


def _estimate_read_time(text):
    return f"{max(1, round(len(text.split()) / 200))} min read"


def _load_report_json(date):
    candidate = os.path.join(PROJECT_DIR, "reports", f"data_{date}.json")
    if os.path.exists(candidate):
        try:
            with open(candidate, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None


def build_report_html(md_text, date, display_date, prev_report=None, next_report=None, report_data=None):
    report_text = _strip_report_text(md_text)
    body_html = _convert_report_to_html_body(report_text)
    read_time = _estimate_read_time(report_text)
    if report_data is None:
        report_data = _load_report_json(date)
    data_json_str = json.dumps(report_data, ensure_ascii=False) if report_data else "null"

    base_url = "https://pavlise.github.io/prudentsigma-dashboard/"
    report_url = f"{base_url}reports/report_{date}.html"
    og_desc = f"PrudentSigma Daily Market Report for {display_date}. Macro analysis, technical snapshot, investment ideas."

    prev_html = f'<a href="{prev_report["filename"]}" class="report-nav-btn" style="margin-right:auto;">&#8592; {prev_report["display_date"]}</a>' if prev_report else ""
    next_html = f'<a href="{next_report["filename"]}" class="report-nav-btn" style="margin-left:auto;">{next_report["display_date"]} &#8594;</a>' if next_report else ""
    prev_next_bar = f'<div style="display:flex; justify-content:space-between; align-items:center; gap:16px; margin-top:40px; padding-top:32px; border-top:1px solid var(--navy-600); flex-wrap:wrap;">{prev_html}{next_html}</div>' if (prev_html or next_html) else ""

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Market Report {display_date} — PrudentSigma</title>
  <meta name="description" content="{og_desc}">
  <link rel="icon" href="../favicon.svg" type="image/svg+xml">
  <link rel="icon" href="../favicon.ico" sizes="any">
  <link rel="alternate" type="application/rss+xml" title="PrudentSigma Daily Brief" href="feed.xml">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="PrudentSigma">
  <meta property="og:title" content="Market Report {display_date} — PrudentSigma">
  <meta property="og:description" content="{og_desc}">
  <meta property="og:url" content="{report_url}">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="Market Report {display_date} — PrudentSigma">
  <meta name="twitter:description" content="{og_desc}">
  <link rel="stylesheet" href="../style.css">
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    .report-wrapper {{ background: var(--navy-800); border: 1px solid var(--navy-600); border-radius: var(--radius-md); padding: 40px; max-width: 100%; overflow-x: clip; }}
    .report-prose {{ font-family: 'DM Sans', sans-serif; font-size: 0.95rem; line-height: 1.75; color: var(--text-2); }}
    .report-prose h2 {{ font-family: 'Cormorant Garamond', serif; font-size: 1.65rem; font-weight: 400; color: var(--gold-warm); margin: 40px 0 18px; padding-bottom: 10px; border-bottom: 1px solid rgba(197,146,58,0.28); letter-spacing: 0.02em; }}
    .report-prose h2:first-child {{ margin-top: 0; }}
    .report-prose h3 {{ font-family: 'DM Mono', monospace; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-1); margin: 24px 0 12px; }}
    .report-prose p {{ margin: 0 0 14px; }}
    .report-prose strong {{ color: var(--text-1); font-weight: 500; }}
    .report-prose ul, .report-prose ol {{ margin: 0 0 18px 20px; }}
    .report-prose li {{ margin-bottom: 8px; }}
    .report-prose blockquote {{ margin: 0 0 24px; padding: 14px 18px; background: rgba(197,146,58,0.06); border-left: 3px solid var(--gold-mid); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; font-size: 0.875rem; color: var(--text-2); }}
    .report-prose blockquote p:last-child {{ margin-bottom: 0; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 18px 0 26px; border: 1px solid var(--navy-600); border-radius: var(--radius-sm); background: var(--navy-900); }}
    .report-prose table {{ width: 100%; border-collapse: collapse; min-width: 620px; font-size: 0.84rem; }}
    .report-prose thead th {{ background: var(--navy-700); color: var(--gold-pale); font-family: 'DM Mono', monospace; font-size: 0.72rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.08em; text-align: left; padding: 12px 14px; border-bottom: 1px solid rgba(197,146,58,0.35); white-space: nowrap; }}
    .report-prose tbody td {{ padding: 11px 14px; border-bottom: 1px solid rgba(255,255,255,0.05); color: var(--text-2); vertical-align: middle; }}
    .report-prose tbody tr:nth-child(even) {{ background: rgba(255,255,255,0.02); }}
    .report-prose tbody tr:hover {{ background: rgba(197,146,58,0.06); }}
    .report-prose tbody td:first-child, .report-prose thead th:first-child {{ position: sticky; left: 0; z-index: 2; background: var(--navy-900); color: var(--text-1); font-weight: 500; white-space: nowrap; }}
    .report-prose thead th:first-child {{ background: var(--navy-700); color: var(--gold-pale); }}
    .report-prose tbody tr:nth-child(even) td:first-child {{ background: #0a1222; }}
    .report-prose td.num-col {{ text-align: right; font-family: 'DM Mono', monospace; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .val-pos {{ color: #62B8AD !important; font-weight: 500; }}
    .val-neg {{ color: #E06C75 !important; font-weight: 500; }}
    .pill {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-family: 'DM Mono', monospace; font-size: 0.7rem; font-weight: 500; letter-spacing: 0.06em; text-transform: uppercase; white-space: nowrap; }}
    .pill-long, .pill-impact-low {{ background: rgba(98,184,173,0.14); color: #62B8AD; border: 1px solid rgba(98,184,173,0.3); }}
    .pill-short, .pill-impact-high {{ background: rgba(224,108,117,0.14); color: #E06C75; border: 1px solid rgba(224,108,117,0.32); }}
    .pill-neutral, .pill-impact-med {{ background: rgba(197,146,58,0.14); color: var(--gold-warm); border: 1px solid rgba(197,146,58,0.32); }}
    .pill-conv-high {{ background: rgba(98,184,173,0.18); color: #62B8AD; border: 1px solid rgba(98,184,173,0.4); }}
    .pill-conv-medium {{ background: rgba(197,146,58,0.16); color: var(--gold-warm); border: 1px solid rgba(197,146,58,0.35); }}
    .pill-conv-low {{ background: rgba(168,189,212,0.12); color: var(--text-2); border: 1px solid rgba(168,189,212,0.25); }}
    .kpi-strip {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(175px, 1fr)); gap: 12px; margin-bottom: 28px; }}
    .kpi-card {{ background: var(--navy-800); border: 1px solid var(--navy-600); border-radius: var(--radius-sm); padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; }}
    .kpi-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 6px; }}
    .kpi-name {{ font-family: 'DM Mono', monospace; font-size: 0.72rem; color: var(--text-3); letter-spacing: 0.08em; text-transform: uppercase; }}
    .kpi-price {{ font-family: 'DM Mono', monospace; font-size: 1.05rem; color: var(--text-1); font-weight: 500; font-variant-numeric: tabular-nums; }}
    .kpi-deltas {{ display: flex; gap: 8px; align-items: center; font-family: 'DM Mono', monospace; font-size: 0.72rem; }}
    .kpi-spark {{ width: 100%; height: 26px; display: block; margin-top: 2px; }}
    .ps-visual-dashboard {{ margin: 28px 0 32px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px; max-width: 100%; }}
    .viz-panel {{ background: var(--navy-900); border: 1px solid var(--navy-600); border-radius: var(--radius-md); padding: 20px 22px; min-width: 0; max-width: 100%; overflow: hidden; }}
    .viz-title {{ font-family: 'DM Mono', monospace; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.12em; color: var(--gold-mid); margin-bottom: 14px; }}
    .viz-grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 20px; min-width: 0; }}
    .fred-strip {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }}
    .fred-card {{ background: var(--navy-800); border: 1px solid var(--navy-600); border-radius: var(--radius-sm); padding: 12px 14px; }}
    .fred-lbl {{ font-family: 'DM Mono', monospace; font-size: 0.68rem; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.08em; }}
    .fred-val {{ font-family: 'DM Mono', monospace; font-size: 1.15rem; color: var(--text-1); margin-top: 4px; font-weight: 500; }}
    .fred-sub {{ font-size: 0.72rem; color: var(--text-3); margin-top: 2px; }}
    .mom-row {{ display: grid; grid-template-columns: 92px 1fr 1fr; gap: 12px; align-items: center; padding: 7px 0; border-bottom: 1px solid rgba(255,255,255,0.04); font-size: 0.78rem; }}
    .mom-row:last-child {{ border-bottom: none; }}
    .mom-name {{ font-family: 'DM Mono', monospace; color: var(--text-1); font-weight: 500; }}
    .gauge-wrap {{ display: flex; flex-direction: column; gap: 3px; }}
    .gauge-meta {{ display: flex; justify-content: space-between; font-family: 'DM Mono', monospace; font-size: 0.68rem; color: var(--text-3); }}
    .gauge-track {{ position: relative; height: 7px; background: var(--navy-700); border-radius: 4px; overflow: hidden; }}
    .gauge-zone-os {{ position: absolute; left: 0; width: 30%; height: 100%; background: rgba(98,184,173,0.16); }}
    .gauge-zone-ob {{ position: absolute; right: 0; width: 30%; height: 100%; background: rgba(224,108,117,0.16); }}
    .gauge-dot {{ position: absolute; top: -1px; width: 9px; height: 9px; border-radius: 50%; transform: translateX(-50%); background: var(--gold-warm); border: 1px solid #060B17; }}
    .corr-wrap {{ overflow-x: auto; max-width: 100%; -webkit-overflow-scrolling: touch; }}
    .corr-table {{ width: 100%; border-collapse: collapse; font-family: 'DM Mono', monospace; font-size: 0.72rem; min-width: 520px; }}
    .corr-table th {{ padding: 6px; color: var(--text-3); font-weight: 400; text-align: center; }}
    .corr-table th:first-child {{ text-align: left; color: var(--text-1); }}
    .corr-table td {{ padding: 6px 4px; text-align: center; color: var(--text-1); border: 1px solid rgba(6,11,23,0.7); font-variant-numeric: tabular-nums; }}
    .trade-cards-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr)); gap: 18px; margin-top: 18px; min-width: 0; }}
    .trade-card {{ background: var(--navy-900); border: 1px solid var(--navy-600); border-radius: var(--radius-md); padding: 20px; display: flex; flex-direction: column; gap: 12px; }}
    .trade-card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; border-bottom: 1px solid rgba(255,255,255,0.06); padding-bottom: 12px; }}
    .trade-card-title {{ display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }}
    .trade-num {{ font-family: 'DM Mono', monospace; font-size: 0.78rem; color: var(--gold-mid); }}
    .trade-asset {{ font-family: 'Cormorant Garamond', serif; font-size: 1.35rem; color: var(--text-1); font-weight: 500; }}
    .trade-badges {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .trade-thesis, .trade-tech {{ font-size: 0.85rem; line-height: 1.6; color: var(--text-2); margin: 0; }}
    .trade-kv-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.05); }}
    .trade-kv {{ display: flex; flex-direction: column; gap: 2px; }}
    .trade-k {{ font-family: 'DM Mono', monospace; font-size: 0.66rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); }}
    .trade-v {{ font-size: 0.82rem; color: var(--text-1); line-height: 1.4; }}
    .trade-level-bar {{ padding: 20px 6px 8px; }}
    .tlb-track {{ position: relative; height: 6px; background: var(--navy-700); border-radius: 3px; }}
    .tlb-risk {{ position: absolute; top: 0; height: 100%; background: rgba(224,108,117,0.45); border-radius: 3px; }}
    .tlb-reward {{ position: absolute; top: 0; height: 100%; background: rgba(98,184,173,0.45); border-radius: 3px; }}
    .tlb-dot {{ position: absolute; top: -3px; width: 12px; height: 12px; border-radius: 50%; transform: translateX(-50%); border: 2px solid var(--navy-900); }}
    .tlb-stop {{ background: #E06C75; }}
    .tlb-entry {{ background: var(--gold-warm); }}
    .tlb-t1 {{ background: #62B8AD; }}
    .tlb-t2 {{ background: #3D8C82; }}
    .tlb-lbl {{ position: absolute; top: -18px; left: 50%; transform: translateX(-50%); font-family: 'DM Mono', monospace; font-size: 0.62rem; white-space: nowrap; color: var(--text-2); }}
    .back-link {{ display: block; color: var(--gold-mid); font-size: 0.875rem; text-decoration: none; letter-spacing: 0.04em; margin-bottom: 32px; }}
    .back-link:hover {{ color: var(--gold-warm); }}
    .report-meta {{ display: flex; align-items: center; gap: 20px; margin-bottom: 24px; flex-wrap: wrap; }}
    .report-meta-badge {{ font-family: 'DM Mono', monospace; font-size: 0.75rem; color: var(--text-3); letter-spacing: 0.1em; text-transform: uppercase; }}
    .report-nav-btn {{ font-family: 'DM Sans', sans-serif; font-size: 0.875rem; color: var(--gold-mid); text-decoration: none; }}
    .report-nav-btn:hover {{ color: var(--gold-warm); }}
    .read-progress {{ position: fixed; top: 0; left: 0; height: 2px; background: linear-gradient(90deg, var(--gold-deep), var(--gold-mid)); z-index: 9999; width: 0%; }}
    .report-actions {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 24px; }}
    .rpt-act-btn {{
      display: inline-flex; align-items: center; gap: 6px;
      padding: 7px 14px; border-radius: var(--radius-sm);
      background: var(--navy-800); border: 1px solid var(--navy-600);
      color: var(--text-2); font-family: 'DM Mono', monospace; font-size: 0.72rem;
      letter-spacing: 0.06em; text-transform: uppercase; text-decoration: none;
      cursor: pointer; transition: border-color 150ms ease, color 150ms ease;
    }}
    .rpt-act-btn:hover {{ border-color: var(--gold-mid); color: var(--gold-warm); }}
    @media print {{
      body {{ background: #ffffff !important; color: #111827 !important; }}
      .nav, .ticker-bar, .footer, .back-link, .report-actions, .read-progress, .report-nav-btn {{ display: none !important; }}
      section.section {{ padding: 12px 0 !important; }}
      .report-wrapper {{ background: #ffffff !important; border: none !important; padding: 0 !important; }}
      .report-prose, .report-prose p, .report-prose li, .report-prose td {{ color: #1f2937 !important; }}
      .report-prose h2, .display {{ color: #0f172a !important; border-color: #d1d5db !important; }}
      .report-prose thead th {{ background: #f3f4f6 !important; color: #111827 !important; border-bottom: 2px solid #9ca3af !important; }}
      .report-prose tbody td:first-child, .report-prose thead th:first-child {{ position: static !important; background: transparent !important; color: #111827 !important; }}
      .table-scroll {{ overflow: visible !important; border: 1px solid #d1d5db !important; background: #ffffff !important; break-inside: avoid; }}
      .trade-card, .viz-panel, .kpi-card {{ background: #f9fafb !important; border: 1px solid #d1d5db !important; color: #111827 !important; break-inside: avoid; page-break-inside: avoid; }}
      .trade-asset, .trade-v, .kpi-price, .fred-val {{ color: #111827 !important; }}
      .val-pos {{ color: #0f766e !important; }}
      .val-neg {{ color: #b91c1c !important; }}
    }}
    @media (max-width: 720px) {{
      .report-wrapper {{ padding: 20px 16px; }}
      .trade-cards-grid {{ grid-template-columns: 1fr; }}
      .trade-kv-grid {{ grid-template-columns: 1fr; }}
      .mom-row {{ grid-template-columns: 76px 1fr; }}
    }}
  </style>
</head>
<body>
<div class="read-progress" id="read-progress"></div>

<nav class="nav" id="main-nav">
  <div class="container">
    <a href="../index.html" class="nav-logo">
      <svg width="36" height="36" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
        <circle cx="60" cy="60" r="56" stroke="url(#rpt-nfg)" stroke-width="1.5" opacity="0.5"/>
        <path d="M28 32 L92 32 L57 59 L92 86 L28 86" stroke="url(#rpt-nsg)" stroke-width="4" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
        <defs>
          <linearGradient id="rpt-nsg" x1="28" y1="32" x2="92" y2="86" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#C5923A"/><stop offset="50%" stop-color="#DFB06A"/><stop offset="100%" stop-color="#C5923A"/>
          </linearGradient>
          <linearGradient id="rpt-nfg" x1="4" y1="4" x2="116" y2="116" gradientUnits="userSpaceOnUse">
            <stop stop-color="#C5923A" stop-opacity="0.6"/><stop offset="1" stop-color="#C5923A" stop-opacity="0.1"/>
          </linearGradient>
        </defs>
      </svg>
      PrudentSigma
    </a>
    <div class="nav-links">
      <a href="../newsletter.html" class="active">Daily Brief</a>
      <a href="../company-research.html">Research</a>
      <a href="../tools.html">Tools</a>
      <a href="../consulting.html">Consulting</a>
      <a href="../about.html">About</a>
    </div>
    <a href="../contact.html" class="btn btn-outline nav-cta">Contact</a>
    <button class="nav-burger" id="nav-burger" aria-label="Menu"><span></span><span></span><span></span></button>
  </div>
</nav>

<div class="ticker-bar ps-ticker-bar" data-ticker-src="latest.json">
  <div class="ps-ticker-track" id="ps-ticker-track">
    <span class="ps-tk-item"><span class="ps-tk-sym">SPX</span><span class="ps-tk-px">—</span></span>
  </div>
</div>

<section class="section" style="padding-top: calc(var(--nav-height) + var(--ticker-height) + 56px); padding-bottom: 36px;">
  <div class="container">
    <a href="../newsletter.html" class="back-link">&#8592; Back to Daily Brief &amp; Archive</a>
    <span class="label anim-1">Daily Market Report</span>
    <h1 class="display anim-2" style="margin-top:10px;">{display_date}</h1>
    <p class="subtitle anim-3" style="max-width:540px; margin-top:14px;">PrudentSigma Market Intelligence — Macro, Technicals, and Investment Ideas.</p>
  </div>
</section>

<hr class="rule">

<section class="section" style="padding-top: 40px;">
  <div class="container">
    <div class="report-meta">
      <span class="report-meta-badge">Published: {display_date}</span>
      <span class="report-meta-badge" id="meta-regime-badge">Regime: —</span>
      <span class="report-meta-badge">{read_time}</span>
      <span class="report-meta-badge">Source: PrudentSigma Research</span>
    </div>

    <div class="report-actions">
      <button type="button" class="rpt-act-btn" onclick="window.print()">&#9113; Print / Save PDF</button>
      <button type="button" class="rpt-act-btn" id="ps-copy-link">&#128279; Copy Link</button>
      <a class="rpt-act-btn" id="ps-share-x" target="_blank" rel="noopener noreferrer" href="https://twitter.com/intent/tweet?text=PrudentSigma%20Daily%20Market%20Report%20({display_date})&amp;url={report_url}">&#120143; Share on X</a>
    </div>

    <div id="ps-kpi-strip" class="kpi-strip" style="display:none;"></div>

    <div class="report-wrapper">
      <div class="report-prose">{body_html}</div>
    </div>

    {prev_next_bar}
  </div>
</section>

<footer class="footer">
  <div class="container">
    <div class="footer-grid">
      <div class="footer-col">
        <div class="footer-logo">
          <svg width="28" height="28" viewBox="0 0 120 120" fill="none">
            <circle cx="60" cy="60" r="56" stroke="url(#rpt-ffg)" stroke-width="1.5" opacity="0.45"/>
            <path d="M28 32 L92 32 L57 59 L92 86 L28 86" stroke="url(#rpt-ffg)" stroke-width="4" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
            <defs>
              <linearGradient id="rpt-ffg" x1="28" y1="32" x2="92" y2="86" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#C5923A"/><stop offset="50%" stop-color="#DFB06A"/><stop offset="100%" stop-color="#C5923A"/>
              </linearGradient>
            </defs>
          </svg>
          PrudentSigma
        </div>
        <p class="footer-tagline">A finance and decision-intelligence platform for serious people.</p>
      </div>
      <div class="footer-col">
        <h4>Navigate</h4>
        <ul>
          <li><a href="../index.html">Home</a></li>
          <li><a href="../about.html">About</a></li>
          <li><a href="../newsletter.html">Daily Brief</a></li>
          <li><a href="../insights.html">Insights</a></li>
        </ul>
      </div>
      <div class="footer-col">
        <h4>Services &amp; Tools</h4>
        <ul>
          <li><a href="../consulting.html">Consulting</a></li>
          <li><a href="../company-research.html">Company Research</a></li>
          <li><a href="../tools.html">Tools &amp; Calculators</a></li>
          <li><a href="../contact.html">Contact</a></li>
        </ul>
      </div>
    </div>
    <div class="footer-bottom">
      <p class="footer-bottom-copy">&copy; 2026 PrudentSigma. All rights reserved.</p>
      <div class="footer-legal"><a href="../privacy.html">Privacy Policy</a><a href="../terms.html">Terms of Use</a><a href="../disclaimer.html">Disclaimer</a></div>
    </div>
  </div>
</footer>

<script id="report-data" type="application/json">{data_json_str}</script>
<script>
(function() {{
  const nav = document.getElementById('main-nav');
  const burger = document.getElementById('nav-burger');
  window.addEventListener('scroll', () => {{
    nav.classList.toggle('scrolled', window.scrollY > 20);
    const bar = document.getElementById('read-progress');
    const st = document.documentElement.scrollTop;
    const sh = document.documentElement.scrollHeight - document.documentElement.clientHeight;
    if (bar && sh > 0) bar.style.width = (st / sh * 100) + '%';
  }}, {{ passive: true }});
  if (burger) burger.addEventListener('click', () => nav.classList.toggle('nav-open'));
  const copyBtn = document.getElementById('ps-copy-link');
  if (copyBtn) copyBtn.addEventListener('click', () => {{
    if (navigator.clipboard) {{
      navigator.clipboard.writeText(window.location.href).then(() => {{
        const orig = copyBtn.innerHTML;
        copyBtn.textContent = 'Copied!';
        setTimeout(() => {{ copyBtn.innerHTML = orig; }}, 1800);
      }});
    }}
  }});

  function fmtPx(v, name) {{
    if (v === null || v === undefined) return '—';
    if (name && name.includes('Yield')) return v.toFixed(2) + '%';
    if (v >= 1000) return v.toLocaleString('en-US', {{ maximumFractionDigits: 2 }});
    return v.toLocaleString('en-US', {{ minimumFractionDigits: 2, maximumFractionDigits: 3 }});
  }}
  function fmtPct(v) {{
    if (v === null || v === undefined) return '—';
    return (v >= 0 ? '+' : '') + v.toFixed(2) + '%';
  }}
  function sparkSVG(arr, isPos) {{
    if (!arr || arr.length < 2) return '';
    const min = Math.min(...arr), max = Math.max(...arr), span = (max - min) || 1;
    const pts = arr.map((v, i) => (i / (arr.length - 1) * 100).toFixed(1) + ',' + (24 - ((v - min) / span) * 20).toFixed(1)).join(' ');
    const stroke = isPos ? '#62B8AD' : '#E06C75';
    return '<svg class="kpi-spark" viewBox="0 0 100 26" preserveAspectRatio="none"><polyline fill="none" stroke="' + stroke + '" stroke-width="1.6" points="' + pts + '"/></svg>';
  }}

  function renderTicker(data) {{
    const track = document.getElementById('ps-ticker-track');
    if (!track || !data || !data.core_assets) return;
    const html = data.core_assets.map(a => {{
      const d = (a.change_1d !== null && a.change_1d !== 0) ? a.change_1d : a.change_5d;
      const lbl = (a.change_1d !== null && a.change_1d !== 0) ? '1D' : '5D';
      const cls = (d || 0) >= 0 ? 'ps-tk-pos' : 'ps-tk-neg';
      return '<span class="ps-tk-item"><span class="ps-tk-sym">' + a.name + '</span><span class="ps-tk-px">' + fmtPx(a.price, a.name) + '</span><span class="' + cls + '">' + fmtPct(d) + ' <small>' + lbl + '</small></span></span>';
    }}).join('');
    track.innerHTML = html + html;
  }}

  let data = null;
  try {{ data = JSON.parse(document.getElementById('report-data').textContent); }} catch (e) {{}}

  if (data) {{
    renderTicker(data);
    const regEl = document.getElementById('meta-regime-badge');
    if (regEl && data.market_regime) regEl.textContent = 'Regime: ' + data.market_regime;

    const strip = document.getElementById('ps-kpi-strip');
    if (strip && data.core_assets && data.core_assets.length) {{
      strip.innerHTML = data.core_assets.map(a => {{
        const c1 = a.change_1d, c5 = a.change_5d, pos5 = (c5 || 0) >= 0;
        return '<div class="kpi-card">' +
          '<div class="kpi-top"><span class="kpi-name">' + a.name + '</span><span class="kpi-price">' + fmtPx(a.price, a.name) + '</span></div>' +
          '<div class="kpi-deltas"><span class="' + ((c1 || 0) >= 0 ? 'val-pos' : 'val-neg') + '">1D ' + fmtPct(c1) + '</span><span style="color:var(--navy-500)">|</span><span class="' + (pos5 ? 'val-pos' : 'val-neg') + '">5D ' + fmtPct(c5) + '</span></div>' +
          sparkSVG(a.sparkline_20d, pos5) + '</div>';
      }}).join('');
      strip.style.display = 'grid';
    }}

    const dash = document.getElementById('ps-visual-dashboard');
    if (dash) {{
      let panels = '';
      if (data.fred && (data.fred.dgs2 !== null || data.fred.dgs10 !== null || data.fred.spread_2s10s !== null || data.fred.hy_oas !== null || data.fred.cpi_yoy !== null)) {{
        const f = data.fred;
        const d10 = f.dgs10 !== null ? f.dgs10 : (f.dgs2 !== null && f.spread_2s10s !== null ? +(f.dgs2 + f.spread_2s10s).toFixed(2) : null);
        const cards = [
          ['US 2Y Yield', f.dgs2 !== null ? f.dgs2.toFixed(2) + '%' : null, f.as_of && f.as_of.dgs2],
          ['US 10Y Yield', d10 !== null ? d10.toFixed(2) + '%' : null, f.as_of && (f.as_of.dgs10 || f.as_of.spread_2s10s)],
          ['2s10s Spread', f.spread_2s10s !== null ? (f.spread_2s10s >= 0 ? '+' : '') + f.spread_2s10s.toFixed(2) + '%' : null, f.spread_2s10s >= 0 ? 'Normal slope' : 'Inverted'],
          ['US HY Credit OAS', f.hy_oas !== null ? f.hy_oas.toFixed(2) + '%' : null, f.hy_oas !== null ? Math.round(f.hy_oas * 100) + ' bps' : ''],
          ['US CPI YoY', f.cpi_yoy !== null ? f.cpi_yoy.toFixed(2) + '%' : null, f.as_of && f.as_of.cpi],
        ].filter(x => x[1] !== null);
        if (cards.length) {{
          panels += '<div class="viz-panel"><div class="viz-title">US Macro Rates &amp; Credit (FRED)</div><div class="fred-strip">' +
            cards.map(x => '<div class="fred-card"><div class="fred-lbl">' + x[0] + '</div><div class="fred-val">' + x[1] + '</div><div class="fred-sub">' + (x[2] || '') + '</div></div>').join('') +
            '</div></div>';
        }}
      }}

      panels += '<div class="viz-grid-2">' +
        '<div class="viz-panel"><div class="viz-title">Sector Rotation — 5D Relative Return vs SPX</div><div style="height:260px;"><canvas id="ps-sector-chart"></canvas></div></div>' +
        '<div class="viz-panel"><div class="viz-title">Momentum (RSI 14) &amp; 52-Week Range</div><div id="ps-mom-grid"></div></div>' +
        '</div>';

      if (data.correlation_matrix && data.correlation_matrix.labels) {{
        const labels = data.correlation_matrix.labels, mat = data.correlation_matrix.matrix;
        const cellBg = v => v === null ? 'transparent' : (v >= 0 ? 'rgba(98,184,173,' + (0.12 + Math.abs(v) * 0.55).toFixed(2) + ')' : 'rgba(224,108,117,' + (0.12 + Math.abs(v) * 0.55).toFixed(2) + ')');
        const hdr = '<tr><th></th>' + labels.map(l => '<th>' + l + '</th>').join('') + '</tr>';
        const rows = mat.map((row, i) => '<tr><th>' + labels[i] + '</th>' + row.map(v => '<td style="background:' + cellBg(v) + '">' + (v !== null ? v.toFixed(2) : '—') + '</td>').join('') + '</tr>').join('');
        panels += '<div class="viz-panel"><div class="viz-title">30-Day Cross-Asset Correlation Heatmap</div><div class="corr-wrap"><table class="corr-table"><thead>' + hdr + '</thead><tbody>' + rows + '</tbody></table></div></div>';
      }}

      dash.innerHTML = panels;
      dash.style.display = 'grid';

      if (window.Chart && data.sectors && data.sectors.length) {{
        const sorted = [...data.sectors].sort((a, b) => (b.rel_5d_vs_spx || 0) - (a.rel_5d_vs_spx || 0));
        new Chart(document.getElementById('ps-sector-chart'), {{
          type: 'bar',
          data: {{
            labels: sorted.map(s => s.name),
            datasets: [{{ data: sorted.map(s => s.rel_5d_vs_spx || 0), backgroundColor: sorted.map(s => (s.rel_5d_vs_spx || 0) >= 0 ? 'rgba(98,184,173,0.75)' : 'rgba(224,108,117,0.72)'), borderRadius: 3 }}]
          }},
          options: {{
            indexAxis: 'y', responsive: true, maintainAspectRatio: false,
            plugins: {{ legend: {{ display: false }}, tooltip: {{ callbacks: {{ label: ctx => (ctx.raw >= 0 ? '+' : '') + ctx.raw.toFixed(2) + '% vs SPX' }} }} }},
            scales: {{
              x: {{ grid: {{ color: 'rgba(255,255,255,0.06)' }}, ticks: {{ color: '#A8BDD4', font: {{ family: 'DM Mono', size: 11 }}, callback: v => (v > 0 ? '+' : '') + v + '%' }} }},
              y: {{ grid: {{ display: false }}, ticks: {{ color: '#EDE8DF', font: {{ family: 'DM Sans', size: 11 }} }} }}
            }}
          }}
        }});
      }}

      const momEl = document.getElementById('ps-mom-grid');
      if (momEl && data.core_assets) {{
        momEl.innerHTML = data.core_assets.slice(0, 8).map(a => {{
          const rsi = a.rsi_14 !== null ? Math.max(0, Math.min(100, a.rsi_14)) : 50;
          const pos52 = (a.high_52w && a.low_52w && a.high_52w > a.low_52w) ? Math.max(0, Math.min(100, ((a.price - a.low_52w) / (a.high_52w - a.low_52w)) * 100)) : 50;
          return '<div class="mom-row"><span class="mom-name">' + a.name + '</span>' +
            '<div class="gauge-wrap"><div class="gauge-meta"><span>RSI</span><span>' + (a.rsi_14 !== null ? a.rsi_14.toFixed(1) : '—') + '</span></div><div class="gauge-track"><div class="gauge-zone-os"></div><div class="gauge-zone-ob"></div><div class="gauge-dot" style="left:' + rsi + '%"></div></div></div>' +
            '<div class="gauge-wrap"><div class="gauge-meta"><span>52W</span><span>' + pos52.toFixed(0) + '%</span></div><div class="gauge-track"><div class="gauge-dot" style="left:' + pos52 + '%;background:#62B8AD;"></div></div></div></div>';
        }}).join('');
      }}
    }}
  }} else {{
    fetch('latest.json').then(r => r.json()).then(renderTicker).catch(() => {{}});
  }}
}})();
</script>
</body>
</html>'''




def generate_rss_feed(index_reports, feed_path):
    """Generate a valid RSS 2.0 feed (reports/feed.xml) from the latest 20 daily reports."""
    from email.utils import format_datetime
    from datetime import timezone
    base_url = "https://pavlise.github.io/prudentsigma-dashboard/"
    items = []
    for rep in (index_reports or [])[:20]:
        d_str = rep.get("date", "")
        fname = rep.get("filename", "")
        title = rep.get("title") or f"PrudentSigma Daily Market Brief — {rep.get('display_date', d_str)}"
        link = f"{base_url}reports/{fname}"
        try:
            dt = datetime.strptime(d_str, "%Y-%m-%d").replace(hour=6, minute=30, tzinfo=timezone.utc)
            pub_date = format_datetime(dt)
        except Exception:
            pub_date = format_datetime(datetime.now(timezone.utc))
        desc = f"Institutional daily market intelligence for {rep.get('display_date', d_str)}: macro pulse, technical snapshot, cross-asset correlations, economic calendar, and structured trade ideas."
        esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        items.append(
            f"    <item>\n"
            f"      <title>{esc(title)}</title>\n"
            f"      <link>{esc(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{esc(link)}</guid>\n"
            f"      <pubDate>{pub_date}</pubDate>\n"
            f"      <description>{esc(desc)}</description>\n"
            f"    </item>"
        )
    now_rfc = format_datetime(datetime.now(timezone.utc))
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        '  <channel>\n'
        '    <title>PrudentSigma Daily Brief</title>\n'
        f'    <link>{base_url}newsletter.html</link>\n'
        '    <description>Institutional daily market intelligence — macro pulse, technicals, correlations, and structured trade ideas published before the European open.</description>\n'
        '    <language>en-us</language>\n'
        f'    <lastBuildDate>{now_rfc}</lastBuildDate>\n'
        f'    <atom:link href="{base_url}reports/feed.xml" rel="self" type="application/rss+xml" />\n'
        + "\n".join(items) + "\n"
        '  </channel>\n'
        '</rss>\n'
    )
    os.makedirs(os.path.dirname(feed_path), exist_ok=True)
    with open(feed_path, "w", encoding="utf-8") as f:
        f.write(xml)
    return feed_path




def generate_sitemap(index_reports, sitemap_path):
    """Generate a valid XML sitemap.xml listing all root pages, research reports, and daily reports."""
    base_url = "https://pavlise.github.io/prudentsigma-dashboard/"
    today_iso = datetime.now().strftime("%Y-%m-%d")
    root_pages = [
        ("", "daily", "1.0"),
        ("newsletter.html", "daily", "0.9"),
        ("company-research.html", "weekly", "0.85"),
        ("tools.html", "monthly", "0.8"),
        ("monte-carlo.html", "monthly", "0.8"),
        ("insights.html", "weekly", "0.8"),
        ("consulting.html", "monthly", "0.75"),
        ("about.html", "monthly", "0.7"),
        ("contact.html", "monthly", "0.6"),
        ("disclaimer.html", "yearly", "0.3"),
        ("privacy.html", "yearly", "0.3"),
        ("terms.html", "yearly", "0.3"),
    ]
    urls = []
    for path, freq, prio in root_pages:
        urls.append((base_url + path, today_iso, freq, prio))
    # Company research HTML reports
    rr_dir = os.path.join(WEB_DIR, "research-reports")
    if os.path.isdir(rr_dir):
        for fname in sorted(os.listdir(rr_dir)):
            if fname.endswith(".html"):
                m = re.search(r"(\d{4}-\d{2}-\d{2})", fname)
                lastmod = m.group(1) if m else today_iso
                urls.append((f"{base_url}research-reports/{fname}", lastmod, "monthly", "0.75"))
    # Daily market reports
    for rep in (index_reports or []):
        fname = rep.get("filename", "")
        d_str = rep.get("date", today_iso)
        if fname:
            urls.append((f"{base_url}reports/{fname}", d_str, "never", "0.7"))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod, freq, prio in urls:
        lines.append(f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod><changefreq>{freq}</changefreq><priority>{prio}</priority></url>")
    lines.append("</urlset>")
    with open(sitemap_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return sitemap_path


def publish_report(report_md_path, date):
    display_date = _format_display_date(date)
    report_filename = f"report_{date}.html"
    _log(f"Publishing report for {date} to GitHub Pages...")

    try:
        with open(report_md_path, "r", encoding="utf-8", errors="replace") as f:
            md_text = f.read()
        report_data = _load_report_json(date)
    except Exception as e:
        _log(f"Error reading report: {e}")
        return False

    _run(["git", "worktree", "remove", "--force", WORKTREE_PATH])
    shutil.rmtree(WORKTREE_PATH, ignore_errors=True)
    _run(["git", "worktree", "prune"])
    _run(["git", "fetch", "origin", "gh-pages"])
    _run(["git", "branch", "-f", "gh-pages", "origin/gh-pages"])

    result = _run(["git", "worktree", "add", WORKTREE_PATH, "gh-pages"])
    if result.returncode != 0:
        _log(f"git worktree add failed: {result.stderr.strip()}")
        return False

    try:
        reports_dir = os.path.join(WORKTREE_PATH, "reports")
        os.makedirs(reports_dir, exist_ok=True)

        index_path = os.path.join(reports_dir, "index.json")
        index = json.load(open(index_path, "r", encoding="utf-8")) if os.path.exists(index_path) else {"reports": []}
        index["reports"] = [r for r in index["reports"] if r.get("date") != date]
        index["reports"].insert(0, {
            "date": date, "display_date": display_date,
            "filename": report_filename, "title": f"Daily Market Report — {display_date}",
        })
        index["reports"] = index["reports"][:90]
        with open(index_path, "w", encoding="utf-8") as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
        generate_rss_feed(index["reports"], os.path.join(reports_dir, "feed.xml"))
        generate_rss_feed(index["reports"], os.path.join(PROJECT_DIR, "reports", "feed.xml"))
        generate_sitemap(index["reports"], os.path.join(WORKTREE_PATH, "sitemap.xml"))
        generate_sitemap(index["reports"], os.path.join(WEB_DIR, "sitemap.xml"))

        all_reports = index["reports"]
        current_idx = next((i for i, r in enumerate(all_reports) if r["date"] == date), None)
        prev_report = all_reports[current_idx + 1] if current_idx is not None and current_idx + 1 < len(all_reports) else None
        next_report = all_reports[current_idx - 1] if current_idx is not None and current_idx > 0 else None

        html_content = build_report_html(md_text, date, display_date, prev_report=prev_report, next_report=next_report, report_data=report_data)
        with open(os.path.join(reports_dir, report_filename), "w", encoding="utf-8") as f:
            f.write(html_content)

        for jname in (f"data_{date}.json", "latest.json"):
            src_j = os.path.join(PROJECT_DIR, "reports", jname)
            if os.path.exists(src_j):
                shutil.copy2(src_j, os.path.join(reports_dir, jname))

        nl_src = os.path.join(WEB_DIR, "newsletter.html")
        if os.path.exists(nl_src):
            shutil.copy2(nl_src, os.path.join(WORKTREE_PATH, "newsletter.html"))

        _run(["git", "add", "reports/", "newsletter.html", "sitemap.xml"], cwd=WORKTREE_PATH)
        _run(["git", "commit", "-m", f"Add market report {date}"], cwd=WORKTREE_PATH)
        push_result = _run(["git", "push", "origin", "gh-pages"], cwd=WORKTREE_PATH)
        if push_result.returncode != 0:
            _log(f"git push failed: {push_result.stderr.strip()}")
            return False

        _log(f"Report published: https://pavlise.github.io/prudentsigma-dashboard/reports/{report_filename}")
        return True
    except Exception as e:
        _log(f"Publish error: {e}")
        return False
    finally:
        _run(["git", "worktree", "remove", "--force", WORKTREE_PATH])
        shutil.rmtree(WORKTREE_PATH, ignore_errors=True)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        md_file = sys.argv[1]
        date_str = sys.argv[2] if len(sys.argv) >= 3 else datetime.now().strftime("%Y-%m-%d")
        publish_report(md_file, date_str)
    else:
        print("Usage: python publish_to_web.py <report_md_path> [YYYY-MM-DD]")
