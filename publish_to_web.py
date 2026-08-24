"""
publish_to_web.py — Publishes daily market reports to the π² GitHub Pages site.

Steps:
  1. Convert the .md report to a styled HTML page (matching π² design)
  2. Update reports/index.json with the new entry
  3. Push both files to the gh-pages branch via git worktree
"""

import os
import json
import shutil
import subprocess
import re
from datetime import datetime

PROJECT_DIR = r"C:\Users\Pavlos Elpidorou\Documents\AI_Project"
WEB_DIR = os.path.join(PROJECT_DIR, "Web_design")
WORKTREE_PATH = r"C:\Users\Pavlos Elpidorou\AppData\Local\Temp\ps-ghpages"
LOG_FILE = os.path.join(PROJECT_DIR, "reports", "generation.log")


def _log(msg):
    print(msg)
    today = datetime.now().strftime("%Y-%m-%d")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{today} [web] {msg}\n")


def _run(args, cwd=None):
    return subprocess.run(
        args, cwd=cwd or PROJECT_DIR,
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def _format_display_date(date_str):
    """Format '2026-04-05' -> 'April 5, 2026'"""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return dt.strftime("%B %-d, %Y") if os.name != "nt" else dt.strftime("%B %d, %Y").replace(" 0", " ")


def _strip_report_text(md_text):
    """Strip Claude preamble and code fence wrappers from the report."""
    lines = md_text.split("\n")

    # Find start: first line with ════ or brand header (supports both old PRUDENTSIGMA and new PSQUARE)
    start = 0
    for i, line in enumerate(lines):
        if "════" in line or "PRUDENTSIGMA" in line or "PSQUARE" in line:
            # Check if the preceding line was a ``` fence
            if i > 0 and lines[i - 1].strip().startswith("```"):
                start = i  # skip the fence, start at ════
            else:
                start = i
            break

    lines = lines[start:]

    # Strip trailing ``` fence
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip().startswith("```"):
        lines.pop()

    return "\n".join(lines)


def _escape_html(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _apply_inline_formatting(text):
    """Convert **bold** and section titles to styled HTML within escaped text."""
    # **bold** → <strong>
    text = re.sub(r"\*\*(.+?)\*\*", r'<strong style="color:var(--text-1);font-weight:500;">\1</strong>', text)
    return text


def _convert_report_to_html_body(report_text):
    """
    Convert the stripped report text to HTML body content.
    Uses <pre> for monospace alignment + applies inline formatting.
    Section headers (──── SECTION N ────) get highlighted.
    """
    lines = report_text.split("\n")
    html_lines = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # ════ header line → report title block
        is_brand_header = "PRUDENTSIGMA" in stripped or "PSQUARE" in stripped
        if "════" in stripped and not is_brand_header:
            html_lines.append('<span class="rpt-rule">════════════════════════════════════════════════════════════════════════════════</span>')
            i += 1
            continue

        # Brand header line (PRUDENTSIGMA or PSQUARE)
        if is_brand_header and "════" not in stripped:
            escaped = _escape_html(stripped)
            html_lines.append(f'<span class="rpt-header">{escaped}</span>')
            i += 1
            continue

        # ──── lines — section separators
        if stripped.startswith("────") and len(stripped) > 20:
            # Check if next non-empty line is a section title
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and not lines[j].strip().startswith("────"):
                # This is the opening separator of a section
                section_line = lines[j].strip()
                escaped_section = _escape_html(section_line)
                html_lines.append('<span class="rpt-sep">────────────────────────────────────────────────────────────────────────────────</span>')
                html_lines.append(f'<span class="rpt-section">{escaped_section}</span>')
                i = j + 1
                # Skip the closing ──── line
                if i < len(lines) and lines[i].strip().startswith("────"):
                    html_lines.append('<span class="rpt-sep">────────────────────────────────────────────────────────────────────────────────</span>')
                    i += 1
                continue
            else:
                html_lines.append('<span class="rpt-sep">────────────────────────────────────────────────────────────────────────────────</span>')
                i += 1
                continue

        # Normal line — escape + apply inline formatting
        escaped = _escape_html(line)
        formatted = _apply_inline_formatting(escaped)
        html_lines.append(formatted)
        i += 1

    return "\n".join(html_lines)


def _estimate_read_time(text):
    """Estimate reading time in minutes (200 wpm)."""
    words = len(text.split())
    minutes = max(1, round(words / 200))
    return f"{minutes} min read"


def build_report_html(md_text, date, display_date, prev_report=None, next_report=None):
    """Build a full HTML page for the report."""
    report_text = _strip_report_text(md_text)
    body_html = _convert_report_to_html_body(report_text)
    read_time = _estimate_read_time(report_text)

    base_url = "https://pavlise.github.io/prudentsigma-dashboard/"
    report_url = f"{base_url}reports/report_{date}.html"
    og_desc = f"π² Daily Market Report for {display_date}. Macro analysis, technical snapshot, investment ideas."

    # Build prev/next nav HTML
    prev_html = ""
    next_html = ""
    if prev_report:
        prev_html = f'<a href="{prev_report["filename"]}" class="report-nav-btn" style="margin-right:auto;">&#8592; {prev_report["display_date"]}</a>'
    if next_report:
        next_html = f'<a href="{next_report["filename"]}" class="report-nav-btn" style="margin-left:auto;">&#8594; {next_report["display_date"]}</a>'

    prevnext_section = ""
    if prev_html or next_html:
        prevnext_section = f"""
<!-- PREV / NEXT NAVIGATION -->
<section style="padding:40px 0; border-top:1px solid var(--navy-600);">
  <div class="container">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap;">
      {prev_html}
      {next_html}
    </div>
  </div>
</section>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Market Report {display_date} — π²</title>
  <meta name="description" content="{og_desc}">
  <!-- Open Graph / Social -->
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="π²">
  <meta property="og:title" content="Market Report {display_date} — π²">
  <meta property="og:description" content="{og_desc}">
  <meta property="og:url" content="{report_url}">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="Market Report {display_date} — π²">
  <meta name="twitter:description" content="{og_desc}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,300;0,400;0,500;1,300;1,400&family=DM+Sans:wght@300;400;500&family=DM+Mono:wght@300;400;500&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../style.css">
  <style>
    .report-wrapper {{
      background: var(--navy-800);
      border: 1px solid var(--navy-600);
      border-radius: var(--radius-md);
      padding: 40px;
      overflow-x: auto;
    }}
    .report-pre {{
      font-family: 'DM Mono', 'Courier New', monospace;
      font-size: 0.8125rem;
      font-weight: 300;
      line-height: 1.7;
      color: var(--text-2);
      white-space: pre-wrap;
      word-wrap: break-word;
      margin: 0;
    }}
    .rpt-rule {{
      color: var(--gold-deep);
      opacity: 0.6;
      display: block;
    }}
    .rpt-header {{
      color: var(--gold-warm);
      font-weight: 400;
      letter-spacing: 0.02em;
      display: block;
    }}
    .rpt-sep {{
      color: var(--navy-600);
      display: block;
    }}
    .rpt-section {{
      color: var(--gold-mid);
      font-weight: 400;
      letter-spacing: 0.05em;
      display: block;
      padding: 4px 0;
    }}
    .back-link {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      color: var(--gold-mid);
      font-family: 'DM Sans', sans-serif;
      font-size: 0.875rem;
      font-weight: 400;
      text-decoration: none;
      letter-spacing: 0.04em;
      transition: color var(--transition-fast);
      margin-bottom: 48px;
      display: block;
    }}
    .back-link:hover {{ color: var(--gold-warm); }}
    .report-meta {{
      display: flex;
      align-items: center;
      gap: 24px;
      margin-bottom: 32px;
      flex-wrap: wrap;
    }}
    .report-meta-badge {{
      font-family: 'DM Mono', monospace;
      font-size: 0.75rem;
      color: var(--text-3);
      letter-spacing: 0.1em;
      text-transform: uppercase;
    }}
    .report-nav-btn {{
      font-family: 'DM Sans', sans-serif;
      font-size: 0.875rem;
      font-weight: 400;
      color: var(--gold-mid);
      text-decoration: none;
      letter-spacing: 0.03em;
      transition: color 150ms ease;
    }}
    .report-nav-btn:hover {{ color: var(--gold-warm); }}
    .read-progress {{
      position: fixed;
      top: 0;
      left: 0;
      height: 2px;
      background: linear-gradient(90deg, var(--gold-deep), var(--gold-mid));
      z-index: 9999;
      transition: width 0.1s linear;
      width: 0%;
    }}
  </style>
</head>
<body>
<div class="read-progress" id="read-progress"></div>

<!-- NAV -->
<nav class="nav" id="main-nav">
  <div class="container">
    <a href="../index.html" class="nav-logo">
      <svg width="44" height="44" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="8" y="8" width="104" height="104" rx="6" stroke="url(#rpt-nfg)" stroke-width="1.5" fill="none"/>
        <path d="M26 42 L94 42 M38 42 L38 84 M82 42 L82 84" stroke="url(#rpt-nsg)" stroke-width="4.5" stroke-linecap="round" fill="none"/>
        <defs>
          <linearGradient id="rpt-nsg" x1="26" y1="42" x2="94" y2="84" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#C5923A"/>
            <stop offset="50%" stop-color="#DFB06A"/>
            <stop offset="100%" stop-color="#C5923A"/>
          </linearGradient>
          <linearGradient id="rpt-nfg" x1="4" y1="4" x2="116" y2="116" gradientUnits="userSpaceOnUse">
            <stop stop-color="#C5923A" stop-opacity="0.6"/>
            <stop offset="1" stop-color="#C5923A" stop-opacity="0.1"/>
          </linearGradient>
        </defs>
      </svg>
      π²
    </a>
    <div class="nav-links">
      <a href="../about.html">About</a>
      <a href="../newsletter.html" class="active">Financial News</a>
      <a href="../consulting.html">Consulting</a>
      <a href="../insights.html">Insights</a>
      <a href="../tools.html">Tools</a>
    </div>
    <div class="nav-cta">
      <a href="../contact.html" class="btn btn-primary">Book a Call</a>
      <button class="nav-burger" id="nav-burger" aria-label="Toggle menu">
        <span></span><span></span><span></span>
      </button>
    </div>
  </div>
</nav>

<!-- TICKER BAR -->
<div class="ticker-bar">
  <div class="tradingview-widget-container" style="height:100%;width:100%;">
    <div class="tradingview-widget-container__widget" style="height:100%;"></div>
    <script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-ticker-tape.js" async>
    {{
      "symbols": [
        {{"proName": "TVC:SPX", "title": "S&P 500"}},
        {{"proName": "TVC:NDX", "title": "Nasdaq 100"}},
        {{"description": "DXY", "proName": "TVC:DXY"}},
        {{"description": "Gold", "proName": "TVC:GOLD"}},
        {{"description": "Silver", "proName": "TVC:SILVER"}},
        {{"description": "WTI Crude", "proName": "TVC:USOIL"}},
        {{"description": "BTC/USD", "proName": "BITSTAMP:BTCUSD"}},
        {{"description": "EUR/USD", "proName": "FX:EURUSD"}},
        {{"description": "GBP/USD", "proName": "FX:GBPUSD"}},
        {{"description": "USD/JPY", "proName": "FX:USDJPY"}}
      ],
      "showSymbolLogo": false,
      "isTransparent": true,
      "displayMode": "adaptive",
      "colorTheme": "dark",
      "locale": "en"
    }}
    </script>
  </div>
</div>

<!-- PAGE HERO -->
<section class="page-hero">
  <div class="container">
    <span class="label anim-1">Daily Market Report</span>
    <h1 class="display anim-2" style="max-width:700px;">{display_date}</h1>
    <p class="subtitle anim-3" style="max-width:500px; margin-top:16px;">π² Market Intelligence — Macro, Technicals, and Ideas.</p>
  </div>
</section>

<!-- REPORT CONTENT -->
<section class="section">
  <div class="container">
    <a href="../newsletter.html#daily-reports" class="back-link">&#8592; Back to all reports</a>
    <div class="report-meta">
      <span class="report-meta-badge">Date: {date}</span>
      <span class="report-meta-badge">Source: π² AI Research</span>
      <span class="report-meta-badge">{read_time}</span>
    </div>
    <div class="report-wrapper reveal">
      <pre class="report-pre">{body_html}</pre>
    </div>
  </div>
</section>

{prevnext_section}

<!-- FOOTER -->
<footer class="footer">
  <div class="container">
    <div class="footer-grid">
      <div class="footer-col">
        <div class="footer-logo">
          <svg width="32" height="32" viewBox="0 0 120 120" fill="none">
            <path d="M26 42 L94 42 M38 42 L38 84 M82 42 L82 84" stroke="url(#rpt-ffg)" stroke-width="4.5" stroke-linecap="round" fill="none"/>
            <defs>
              <linearGradient id="rpt-ffg" x1="26" y1="42" x2="94" y2="84" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#C5923A"/>
                <stop offset="50%" stop-color="#DFB06A"/>
                <stop offset="100%" stop-color="#C5923A"/>
              </linearGradient>
            </defs>
          </svg>
          π²
        </div>
        <p class="footer-tagline">A finance and decision-intelligence platform for serious people.</p>
      </div>
      <div class="footer-col">
        <h4>Navigate</h4>
        <ul>
          <li><a href="../index.html">Home</a></li>
          <li><a href="../about.html">About</a></li>
          <li><a href="../newsletter.html">Financial News</a></li>
          <li><a href="../insights.html">Insights</a></li>
        </ul>
      </div>
      <div class="footer-col">
        <h4>Services</h4>
        <ul>
          <li><a href="../consulting.html">Consulting</a></li>
          <li><a href="../tools.html">Tools</a></li>
          <li><a href="../contact.html">Contact</a></li>
        </ul>
      </div>
      <div class="footer-col">
        <h4>Philosophy</h4>
        <div class="footer-beliefs">
          <div class="footer-belief"><span class="footer-belief-num">01</span><span class="footer-belief-text">Risk comes before return</span></div>
          <div class="footer-belief"><span class="footer-belief-num">02</span><span class="footer-belief-text">Clarity beats complexity</span></div>
          <div class="footer-belief"><span class="footer-belief-num">03</span><span class="footer-belief-text">Discipline compounds</span></div>
        </div>
      </div>
    </div>
    <div class="footer-bottom">
      <p class="footer-bottom-copy">&copy; 2026 π². All rights reserved.</p>
      <div class="footer-bottom-links">
        <a href="#">Privacy Policy</a>
        <a href="#">Terms of Use</a>
        <a href="#">Disclaimer</a>
      </div>
    </div>
  </div>
</footer>

<script>
  const reveals = document.querySelectorAll('.reveal');
  const ro = new IntersectionObserver((entries) => {{
    entries.forEach(e => {{ if (e.isIntersecting) {{ e.target.classList.add('visible'); ro.unobserve(e.target); }}}});
  }}, {{ threshold: 0.1 }});
  reveals.forEach(r => ro.observe(r));

  const burger = document.getElementById('nav-burger');
  const nav = document.getElementById('main-nav');
  if (burger) burger.addEventListener('click', () => nav.classList.toggle('nav-open'));

  // Reading progress bar
  const progressBar = document.getElementById('read-progress');
  if (progressBar) {{
    window.addEventListener('scroll', function() {{
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docHeight > 0 ? (window.scrollY / docHeight) * 100 : 0;
      progressBar.style.width = Math.min(pct, 100) + '%';
    }});
  }}
</script>
</body>
</html>"""


def publish_report(report_md_path, date):
    """
    Publish a daily market report to GitHub Pages.
    Returns True on success, False on failure.
    """
    display_date = _format_display_date(date)
    report_filename = f"report_{date}.html"

    _log(f"Publishing report for {date} to GitHub Pages...")

    # 1. Read and convert the report
    try:
        with open(report_md_path, "r", encoding="utf-8", errors="replace") as f:
            md_text = f.read()
        # We'll add prev/next after updating the index (step 6), rebuild then
        html_content = build_report_html(md_text, date, display_date)
    except Exception as e:
        _log(f"Error converting report to HTML: {e}")
        return False

    # 2. Clean up any existing worktree (remove from git registry + filesystem)
    _run(["git", "worktree", "remove", "--force", WORKTREE_PATH])
    shutil.rmtree(WORKTREE_PATH, ignore_errors=True)
    _run(["git", "worktree", "prune"])  # prune stale entries even if remove failed

    # 3. Fetch latest gh-pages from origin
    _run(["git", "fetch", "origin", "gh-pages"])

    # 4. Create worktree for gh-pages
    result = _run(["git", "worktree", "add", WORKTREE_PATH, "gh-pages"])
    if result.returncode != 0:
        _log(f"git worktree add failed: {result.stderr.strip()}")
        return False

    try:
        reports_dir = os.path.join(WORKTREE_PATH, "reports")
        os.makedirs(reports_dir, exist_ok=True)

        # 5. Update index.json first (so we can derive prev/next)
        index_path = os.path.join(reports_dir, "index.json")
        if os.path.exists(index_path):
            with open(index_path, "r", encoding="utf-8") as f:
                index = json.load(f)
        else:
            index = {"reports": []}

        # Remove existing entry for this date if present (idempotent)
        index["reports"] = [r for r in index["reports"] if r.get("date") != date]
        index["reports"].insert(0, {
            "date": date,
            "display_date": display_date,
            "filename": report_filename,
            "title": f"Daily Market Report — {display_date}",
        })
        # Keep last 90 reports
        index["reports"] = index["reports"][:90]

        with open(index_path, "w", encoding="utf-8") as f:
            json.dump(index, f, indent=2, ensure_ascii=False)

        # Derive prev/next for navigation (index 0 = newest)
        all_reports = index["reports"]
        current_idx = next((i for i, r in enumerate(all_reports) if r["date"] == date), None)
        prev_report = all_reports[current_idx + 1] if current_idx is not None and current_idx + 1 < len(all_reports) else None
        next_report = all_reports[current_idx - 1] if current_idx is not None and current_idx > 0 else None

        # Rebuild HTML with prev/next nav
        html_content = build_report_html(md_text, date, display_date, prev_report=prev_report, next_report=next_report)

        # 6. Write HTML report file
        html_path = os.path.join(reports_dir, report_filename)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        # 7. Also sync newsletter.html from Web_design (keeps it up to date)
        nl_src = os.path.join(WEB_DIR, "newsletter.html")
        nl_dst = os.path.join(WORKTREE_PATH, "newsletter.html")
        if os.path.exists(nl_src):
            shutil.copy2(nl_src, nl_dst)

        # 8. Git commit and push
        _run(["git", "add", "reports/", "newsletter.html"], cwd=WORKTREE_PATH)
        commit_result = _run(
            ["git", "commit", "-m", f"Add market report {date}"],
            cwd=WORKTREE_PATH
        )
        if "nothing to commit" in commit_result.stdout:
            _log(f"Report {date} already published (no changes).")
            return True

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
    # Allow manual test: python publish_to_web.py reports/report_2026-04-05.md 2026-04-05
    if len(sys.argv) == 3:
        success = publish_report(sys.argv[1], sys.argv[2])
        sys.exit(0 if success else 1)
    else:
        print("Usage: python publish_to_web.py <report.md> <YYYY-MM-DD>")
        sys.exit(1)
