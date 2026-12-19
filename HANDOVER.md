# π² / PrudentSigma — Handover

_Written 2026-12-19. Read this first when setting up on a new machine._

This repo (`github.com/pavlise/prudentsigma-dashboard`) holds two linked projects:

1. **Daily Market Report agent.** A Python job that runs every morning. It pulls market data, asks Claude to write a report, emails it, and publishes it to the website.
2. **PrudentSigma (π²) website.** A static site on GitHub Pages: https://pavlise.github.io/prudentsigma-dashboard/

There is also an older, optional **Streamlit dashboard** (`dashboard.py`) with a login screen for reading reports.

---

## 1. Current status (as of 2026-12-19)

| Item | State |
|---|---|
| Last report published | **2026-09-21** (70 report files are on `gh-pages`) |
| Daily job | Windows Task Scheduler still fires at 07:00, but **every run since 2026-09-22 has failed** |
| Why it fails | The Claude CLI login expired: `Failed to authenticate: OAuth session expired`. Fix this by running `claude` once and logging in again. |
| Email step | **Broken since 2026-04-14.** Gmail returns `535 Username and Password not accepted`, so the Gmail app password must be regenerated. Publishing to the website still worked, because a failed email does not stop the job. |
| Streamlit dashboard task | Fails on start (exit code 1). It is optional and was not investigated. |
| Unpushed work | 2 commits on `main` were never pushed: the rebrand `PrudentSigma → π²` and a larger logo. They are included in this branch. |

---

## 2. Architecture

```
Task Scheduler 07:00 daily
  └─ generate_daily_report.bat
       └─ .venv\Scripts\python.exe automated_report.py
            [1] market_data_fetcher.generate_data_block()   ← yfinance + public APIs (no key)
            [2] loads daily_market_report/docs/DAILY_MARKET_REPORT_PROMPT.md
                (replaces {{TODAY_DATE}}, puts the data block in front)
            [3] runs `claude --print --no-session-persistence` (prompt on stdin, 10-min timeout)
                → writes reports/report_YYYY-MM-DD.md
            [4] send_report_email()  ← Gmail SMTP_SSL, settings from email_config.py
            [5] publish_to_web.publish_report()
                  · turns the .md into styled HTML (π² theme, TradingView ticker bar)
                  · git worktree of gh-pages at %TEMP%\ps-ghpages
                  · writes reports/report_DATE.html, updates reports/index.json + newsletter.html
                  · commits "Add market report DATE" and pushes origin gh-pages
  All steps log to reports/generation.log
```

### Branches
- **`main`**: source code, plus the website source in `Web_design/`.
- **`gh-pages`**: the **live site**. It is a flat copy of `Web_design/*` plus `reports/` (the published daily reports). GitHub Pages serves this branch.
  - To change the website, edit `Web_design/` on `main`, then copy the changed files into `gh-pages` and push. No script does this for site pages; only reports are published automatically.

### Key files
| File | Purpose |
|---|---|
| `automated_report.py` | Runs the whole pipeline |
| `market_data_fetcher.py` | Fetches prices, technicals (RSI/MACD/BB/MAs), sectors, FX, credit, crypto, correlations and options data |
| `daily_market_report/docs/DAILY_MARKET_REPORT_PROMPT.md` | **The report prompt.** Edit this to change the report's content and structure |
| `publish_to_web.py` | Converts the report to HTML and pushes it to `gh-pages` |
| `generate_daily_report.bat` | Wrapper that Task Scheduler runs (**contains hard-coded paths**) |
| `Web_design/*.html`, `style.css` | Website pages: index, about, newsletter, consulting, insights, tools, monte-carlo, company-research, contact, 404 |
| `Web_design/research-index.json`, `research-reports/` | Company research archive (ORCL, NKE, VOW3 …) |
| `financial_research/generate_*.py` | One-off scripts that produced the company research reports |
| `dashboard.py`, `config.yaml`, `start_dashboard.bat` | Optional Streamlit dashboard with login |
| `CLAUDE.md`, `Web_design/CLAUDE.md` | Rules Claude Code follows when editing the website |

### Website design notes
- Plain HTML and custom CSS with no build step. Fonts: Cormorant Garamond (headings), DM Sans (body), DM Mono (labels).
- Colours: navy `--navy-900: #060B17`, gold `--gold-mid: #C5923A`.
- A fixed TradingView ticker bar sits under the nav on every page (`--ticker-height: 44px`, hidden at ≤600px). On each new page, add the ticker snippet after `</nav>` and use `calc(var(--nav-height) + var(--ticker-height) + 80px)` for hero padding.
- `index.html` has a TradingView Market Overview widget. `newsletter.html` has an Economic Calendar widget and the reports archive, which reads `reports/index.json`.

---

## 3. Secrets — NOT in GitHub (move by hand)

These are excluded by `.gitignore`. Copy them over a secure channel such as a password manager or USB drive. **Never commit them.**

| File | What it is | Action on the new machine |
|---|---|---|
| `email_config.py` | Gmail sender, app password, recipient list | Copy `email_config.example.py` to `email_config.py` and fill it in. **Make a new Gmail App Password** (Google Account → Security → App passwords); the old one is rejected. |
| `google_drive_credentials.json` | Google service-account key for the legacy Drive upload (`drive_utils.py`) | The current pipeline does not use it. Copy it only if you bring Drive upload back. |
| Claude Code login | Lets the job call the `claude` CLI | Install Claude Code, then run `claude` once and log in. |
| Claude Code MCP servers (`exa`, `financial-datasets`, etc.) | The prompt tells Claude to use **Exa MCP** for news, and to fall back to WebSearch | Stored in `~/.claude.json`, outside the repo. Add them again with `claude mcp add …` and your Exa / Financial Datasets API keys. Without them, reports still work using WebSearch. |
| GitHub access | `publish_to_web.py` runs `git push` | Log in once (`gh auth login`, or Git Credential Manager) so pushes don't prompt. |

> ⚠️ `config.yaml` **is** committed. It holds bcrypt hashes of the dashboard's default passwords (`admin/admin123`, `trader/trader123`). If you keep using the dashboard, change these with `setup_credentials.py`.

---

## 4. Setup on a new machine (Windows)

```powershell
# 1. Prerequisites: Git, Python 3.12+ (the old machine used 3.14), Node.js (for Claude Code), GitHub CLI (optional)
# 2. Clone
git clone https://github.com/pavlise/prudentsigma-dashboard.git
cd prudentsigma-dashboard

# 3. Python env (pyproject.toml / uv.lock are the source of truth)
python -m venv .venv
.venv\Scripts\pip install yfinance pandas numpy markdown streamlit streamlit-authenticator pyyaml
#    or, with uv:  uv sync

# 4. Claude Code CLI
npm install -g @anthropic-ai/claude-code
claude          # log in, then exit

# 5. Secrets
copy email_config.example.py email_config.py   # then edit it
```

### Fix hard-coded paths
The project path `C:\Users\Pavlos Elpidorou\Documents\AI_Project` is hard-coded in:
- `automated_report.py`: `PROJECT_DIR`
- `publish_to_web.py`: `PROJECT_DIR` and `WORKTREE_PATH` (`%TEMP%\ps-ghpages`)
- `generate_daily_report.bat`: all three paths

If the new folder or username is different, update these. Better still, change the Python files to use `os.path.dirname(os.path.abspath(__file__))`.

### Test run
```powershell
.venv\Scripts\python.exe automated_report.py
```
Check `reports/generation.log`. A good run logs `Report generated successfully`, `Report emailed`, and `[web] Report published: https://…`.

### Schedule it daily (07:00)
```powershell
schtasks /Create /TN "PrudentSigma Daily Market Report" /SC DAILY /ST 07:00 `
  /TR "\"C:\path\to\prudentsigma-dashboard\generate_daily_report.bat\"" /RL LIMITED
```
Task Scheduler only runs the job while you are logged in and the PC is awake. Turn on **"Run task as soon as possible after a scheduled start is missed"** in the task's Settings tab.

### Turn off the old machine's job
After the new machine is working, delete the old tasks so both machines don't push reports:
```powershell
schtasks /Delete /TN "PrudentSigma Daily Market Report" /F
schtasks /Delete /TN "PrudentSigma Dashboard" /F
```

---

## 5. Known issues and ideas

- **Login expiry kills the job without warning.** It ran for 3 months with nobody noticing. Options: email an alert when generation fails; use an Anthropic API key (`ANTHROPIC_API_KEY`) in place of the OAuth login; or move the job to a scheduled cloud agent or GitHub Action so it doesn't depend on one PC being on.
- Email failure doesn't stop publishing. That is good, but it has failed unnoticed since April.
- Website page changes are deployed to `gh-pages` by hand, and the two branches can drift apart.
- `Web_design/CLAUDE.md` mentions a `serve.mjs` / `screenshot.mjs` and Puppeteer paths from a template (`C:/Users/nateh/...`) that are not in this repo. To preview locally, use `python -m http.server 3000` inside `Web_design/`.
- Brand naming is mixed: "PrudentSigma", "PSquare" (in the prompt) and "π²" (the site after the rebrand).

## 6. Not in this repo (personal, kept local on purpose)
`Applications - WORK/`, `Brightpool-IG/`, `WealthManagement/`, `Yoni_memclawgit/`, `etoro/`, `FasoulaHouseProject/`, `Prudentsigma_idea.docx`. Copy them by hand if you need them on the new machine.

## 7. Claude Code skills (separate private repo)
The skills (deep-research, deep-financial-research, cyprus-tax, finance-cv-tailor, value-investing-evaluation and 49 others) live in **private** repo `pavlise/claude-skills`. Restore them on the new machine:
```powershell
git clone https://github.com/pavlise/claude-skills.git "$env:USERPROFILE\.claude\skills"
```
Its README lists the commands to reinstall the store plugins (`frontend-design`, `financial-analysis`, `wealth-management`).
