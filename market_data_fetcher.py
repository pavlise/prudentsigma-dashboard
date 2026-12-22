"""
market_data_fetcher.py
Pre-fetches market data via yfinance + financialdatasets.ai REST API.
Calculates technical indicators and fundamentals.
Returns a structured data block to inject into the Claude prompt.
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timezone
import warnings
import os
import urllib.request
import json
warnings.filterwarnings("ignore")

def _load_api_key():
    key = os.environ.get("FINANCIAL_DATASETS_API_KEY", "")
    if key:
        return key
    # Fallback: read from Windows user environment via PowerShell (handles setx persistence)
    try:
        import subprocess
        result = subprocess.run(
            ["powershell", "-Command",
             "[System.Environment]::GetEnvironmentVariable('FINANCIAL_DATASETS_API_KEY', 'User')"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip()
    except Exception:
        return ""

FINANCIAL_DATASETS_API_KEY = _load_api_key()

# Tickers to pull fundamentals for — major bellwethers across sectors
FUNDAMENTAL_TICKERS = [
    # Mega-cap tech / NDX proxies
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META",
    # Energy majors
    "XOM", "CVX",
    # Financials
    "JPM", "GS",
    # Macro / rates sensitive
    "BRK-B", "UNH",
]


# ── Asset Configuration ────────────────────────────────────────────────────────

CORE_ASSETS = {
    "SPX":       "^GSPC",
    "NDX":       "^NDX",
    "DXY":       "DX-Y.NYB",
    "Gold":      "GC=F",
    "Silver":    "SI=F",
    "WTI Crude": "CL=F",
    "10Y Yield": "^TNX",
    "VIX":       "^VIX",
    "BTC/USD":   "BTC-USD",
}

GLOBAL_INDICES = {
    "Nikkei 225": "^N225",
    "DAX":        "^GDAXI",
    "FTSE 100":   "^FTSE",
    "EM (EEM)":   "EEM",
    "Copper":     "HG=F",
    "Nat Gas":    "NG=F",
}

SECTORS = {
    "XLE (Energy)":       "XLE",
    "XLK (Tech)":         "XLK",
    "XLF (Financials)":   "XLF",
    "XLP (Staples)":      "XLP",
    "XLI (Industrials)":  "XLI",
    "XLV (Healthcare)":   "XLV",
    "XLU (Utilities)":    "XLU",
    "XLRE (Real Estate)": "XLRE",
}

FIXED_INCOME_FX = {
    "TLT (20Y Treasury)": "TLT",
    "HYG (High Yield)":   "HYG",
    "LQD (IG Credit)":    "LQD",
    "EUR/USD":            "EURUSD=X",
    "GBP/USD":            "GBPUSD=X",
    "USD/JPY":            "JPY=X",
}

CRYPTO_EXTENDED = {
    "ETH/USD": "ETH-USD",
    "SOL/USD": "SOL-USD",
}

# All unique tickers to download in one batch
_ALL_TICKERS = list(set(
    list(CORE_ASSETS.values()) +
    list(GLOBAL_INDICES.values()) +
    list(SECTORS.values()) +
    list(FIXED_INCOME_FX.values()) +
    list(CRYPTO_EXTENDED.values()) +
    ["SPY", "QQQ", "^VIX3M"]
))


# ── Technical Indicator Calculations ──────────────────────────────────────────

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return float((100 - 100 / (1 + rs)).iloc[-1])


def calc_macd(series, fast=12, slow=26, signal=9):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return float(macd_line.iloc[-1]), float(signal_line.iloc[-1]), float(hist.iloc[-1])


def calc_bollinger_pctb(series, period=20, std_dev=2):
    sma = series.rolling(period).mean()
    sigma = series.rolling(period).std()
    upper = sma + std_dev * sigma
    lower = sma - std_dev * sigma
    pct_b = (series - lower) / (upper - lower)
    return float(pct_b.iloc[-1])


def calc_atr(high, low, close, period=14):
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    return float(tr.ewm(com=period - 1, min_periods=period).mean().iloc[-1])


def macd_label(hist):
    if hist > 0:
        return "Bullish"
    else:
        return "Bearish"


def rsi_label(val):
    if val >= 70:
        return f"{val:.0f} [Overbought]"
    elif val <= 30:
        return f"{val:.0f} [Oversold]"
    else:
        return f"{val:.0f}"


def pctb_label(val):
    if val > 1.0:
        return f"{val:.2f} [Above BB]"
    elif val < 0.0:
        return f"{val:.2f} [Below BB]"
    elif val > 0.8:
        return f"{val:.2f} [Near upper]"
    elif val < 0.2:
        return f"{val:.2f} [Near lower]"
    else:
        return f"{val:.2f}"


# ── Data Access Helpers ────────────────────────────────────────────────────────

def get_close(data, ticker):
    try:
        s = data["Close"][ticker].dropna()
        return s if len(s) >= 5 else None
    except Exception:
        return None


def get_ohlc(data, ticker):
    try:
        c = data["Close"][ticker].dropna()
        h = data["High"][ticker].dropna()
        l = data["Low"][ticker].dropna()
        if len(c) < 20:
            return None, None, None
        return h, l, c
    except Exception:
        return None, None, None


def pct_chg(series, periods):
    if series is None or len(series) <= periods:
        return None
    return (series.iloc[-1] / series.iloc[-periods] - 1) * 100


def ytd_chg(series):
    if series is None:
        return None
    try:
        y = series[series.index >= f"{datetime.now().year}-01-01"]
        if len(y) < 2:
            return None
        return (y.iloc[-1] / y.iloc[0] - 1) * 100
    except Exception:
        return None


def fmt_price(val, ticker=""):
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "N/A"
    if ticker in ["^TNX", "^VIX", "^VIX3M"]:
        return f"{val:.2f}"
    if val > 10000:
        return f"{val:,.0f}"
    if val > 1000:
        return f"{val:,.2f}"
    if val > 10:
        return f"{val:.3f}"
    return f"{val:.5f}"


def fmt_pct(val):
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def vs_ma(price, ma):
    if ma is None or ma == 0:
        return "N/A"
    pct = (price / ma - 1) * 100
    arrow = "^" if pct >= 0 else "v"
    sign = "+" if pct >= 0 else ""
    return f"{arrow}{sign}{pct:.1f}%"


def table(headers, rows):
    """Render a plain-text aligned table."""
    all_rows = [headers] + rows
    widths = [max(len(str(r[i])) for r in all_rows) for i in range(len(headers))]
    sep = "  " + "-+-".join("-" * w for w in widths)

    def fmt_row(row):
        return "  " + " | ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row))

    lines = [fmt_row(headers), sep]
    for row in rows:
        lines.append(fmt_row(row))
    return "\n".join(lines)


# ── Options Intelligence ───────────────────────────────────────────────────────

def get_options_data():
    lines = []
    for name, ticker_str in [("SPY", "SPY"), ("QQQ", "QQQ")]:
        try:
            t = yf.Ticker(ticker_str)
            exps = t.options
            if not exps:
                continue
            chain = t.option_chain(exps[0])
            put_vol = chain.puts["volume"].fillna(0).sum()
            call_vol = chain.calls["volume"].fillna(0).sum()
            put_oi = chain.puts["openInterest"].fillna(0).sum()
            call_oi = chain.calls["openInterest"].fillna(0).sum()
            pc_vol = put_vol / call_vol if call_vol > 0 else None
            pc_oi = put_oi / call_oi if call_oi > 0 else None

            sentiment = ""
            if pc_vol:
                if pc_vol > 1.2:
                    sentiment = " ->Elevated put buying (bearish lean)"
                elif pc_vol < 0.7:
                    sentiment = " ->Call dominated (bullish lean)"
                else:
                    sentiment = " ->Neutral"

            lines.append(f"  {name} P/C Volume ({exps[0]}): {pc_vol:.2f}{sentiment}" if pc_vol else f"  {name} P/C: N/A")
            lines.append(f"  {name} P/C Open Interest: {pc_oi:.2f}" if pc_oi else "")
        except Exception as e:
            lines.append(f"  {name} options: unavailable ({str(e)[:40]})")

    # VIX term structure
    try:
        vix_vals = {}
        for label, sym in [("VIX (1M)", "^VIX"), ("VIX3M (3M)", "^VIX3M")]:
            t = yf.Ticker(sym)
            info = t.fast_info
            if hasattr(info, "last_price") and info.last_price:
                vix_vals[label] = info.last_price
        if len(vix_vals) >= 2:
            vals = list(vix_vals.values())
            structure = "BACKWARDATION (near-term fear elevated)" if vals[0] > vals[-1] else "CONTANGO (normal)"
            lines.append("\n  VIX Term Structure:")
            for k, v in vix_vals.items():
                lines.append(f"    {k}: {v:.2f}")
            lines.append(f"    Structure: {structure}")
    except Exception:
        pass

    return [l for l in lines if l]


# ── Correlation Matrix ─────────────────────────────────────────────────────────

def get_correlations(data, window=30):
    assets = {
        "SPX": "^GSPC", "NDX": "^NDX", "Gold": "GC=F",
        "Silver": "SI=F", "WTI": "CL=F", "10Y": "^TNX",
        "VIX": "^VIX", "BTC": "BTC-USD", "HYG": "HYG", "DXY": "DX-Y.NYB",
    }
    closes = {}
    for name, ticker in assets.items():
        s = get_close(data, ticker)
        if s is not None and len(s) >= window:
            closes[name] = s.pct_change()

    if len(closes) < 4:
        return None

    df = pd.DataFrame(closes).dropna().tail(window)
    if len(df) < window // 2:
        return None
    return df.corr().round(2)


# ── Financial Datasets REST API ───────────────────────────────────────────────

def _fd_get(path):
    """Hit the financialdatasets.ai REST API and return parsed JSON or None."""
    if not FINANCIAL_DATASETS_API_KEY:
        return None
    url = f"https://api.financialdatasets.ai{path}"
    req = urllib.request.Request(url, headers={"X-API-KEY": FINANCIAL_DATASETS_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


def get_fundamentals_block():
    """Fetch key fundamentals via yfinance Ticker.info (free, no API key needed)."""
    lines = []
    rows = []

    for ticker in FUNDAMENTAL_TICKERS:
        try:
            info = yf.Ticker(ticker).info
            if not info or info.get("trailingEps") is None:
                continue

            pe = info.get("trailingPE")
            fwd_pe = info.get("forwardPE")
            eps = info.get("trailingEps")
            eps_fwd = info.get("forwardEps")
            rev = info.get("totalRevenue")
            margin = info.get("profitMargins")
            target = info.get("targetMeanPrice")
            price = info.get("currentPrice") or info.get("regularMarketPrice")
            upside = ((target / price) - 1) * 100 if target and price else None

            rows.append([
                ticker,
                f"{pe:.1f}x" if pe else "N/A",
                f"{fwd_pe:.1f}x" if fwd_pe else "N/A",
                f"${eps:.2f}" if eps else "N/A",
                f"${eps_fwd:.2f}" if eps_fwd else "N/A",
                f"${rev/1e9:.0f}B" if rev else "N/A",
                f"{margin*100:.1f}%" if margin else "N/A",
                f"${target:.0f}" if target else "N/A",
                f"{upside:+.0f}%" if upside is not None else "N/A",
            ])
        except Exception:
            continue

    if rows:
        h = ["Ticker", "P/E", "Fwd P/E", "EPS TTM", "EPS Fwd", "Revenue", "Margin", "Analyst Target", "Upside"]
        lines.append(table(h, rows))
        lines.append("")
        lines.append("  Note: Analyst targets and forward P/E indicate sector valuation vs. macro regime.")
    else:
        lines.append("  Fundamental data unavailable (yfinance may be rate-limiting — retry later)")

    return lines


def get_earnings_results_block():
    """Fetch recent earnings surprise data via yfinance."""
    lines = []
    rows = []

    for ticker in FUNDAMENTAL_TICKERS:
        try:
            t = yf.Ticker(ticker)
            hist = t.earnings_history
            if hist is None or len(hist) == 0:
                continue
            latest = hist.iloc[-1]
            period = str(latest.name)[:7] if hasattr(latest, 'name') else "N/A"
            eps_est = latest.get("epsEstimate") if hasattr(latest, 'get') else latest["epsEstimate"]
            eps_act = latest.get("epsActual") if hasattr(latest, 'get') else latest["epsActual"]
            surprise_pct = latest.get("epsDifference") if hasattr(latest, 'get') else latest.get("epsDifference")
            if eps_act is None or pd.isna(eps_act):
                continue
            beat = "BEAT" if eps_act > eps_est else "MISS" if eps_act < eps_est else "IN-LINE"
            rows.append([
                ticker,
                period,
                f"${eps_est:.2f}" if eps_est and not pd.isna(eps_est) else "N/A",
                f"${eps_act:.2f}",
                beat,
                f"{surprise_pct:+.2f}" if surprise_pct and not pd.isna(surprise_pct) else "N/A",
            ])
        except Exception:
            continue

    if rows:
        h = ["Ticker", "Period", "EPS Est.", "EPS Act.", "Result", "Surprise $"]
        lines.append(table(h, rows))
        lines.append("")
        lines.append("  Note: Earnings beat/miss streaks signal sector momentum and institutional flows.")
    else:
        lines.append("  Earnings history unavailable via yfinance")

    return lines


# ── Main Data Block Builder ────────────────────────────────────────────────────

def build_data_block(data, fred_data=None):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = []

    out.append("=" * 72)
    out.append("  PRE-FETCHED MARKET DATA")
    out.append(f"  Generated: {now} | Source: yfinance (Yahoo Finance)")
    out.append("")
    out.append("  INSTRUCTIONS FOR CLAUDE:")
    out.append("  - Use this data as PRIMARY source for all prices and technicals")
    out.append("  - Do NOT search for prices or asset levels — they are here")
    out.append("  - Use WebSearch ONLY for: today's news, geopolitical events,")
    out.append("    economic calendar, and analyst commentary")
    out.append("=" * 72)

    # ── 1. Core Assets ──
    out.append("\n### 1. CORE ASSETS — PRICES & PERFORMANCE\n")
    h = ["Asset", "Price", "1D%", "5D%", "1M%", "YTD%", "52W High", "52W Low"]
    rows = []
    for name, ticker in CORE_ASSETS.items():
        s = get_close(data, ticker)
        if s is None:
            rows.append([name] + ["N/A"] * 7)
            continue
        price = s.iloc[-1]
        rows.append([
            name,
            fmt_price(price, ticker),
            fmt_pct(pct_chg(s, 1)),
            fmt_pct(pct_chg(s, 5)),
            fmt_pct(pct_chg(s, 21)),
            fmt_pct(ytd_chg(s)),
            fmt_price(s.tail(252).max(), ticker),
            fmt_price(s.tail(252).min(), ticker),
        ])
    out.append(table(h, rows))

    # ── 2. Technical Indicators ──
    out.append("\n### 2. TECHNICAL INDICATORS (Daily)\n")
    tech_assets = {**CORE_ASSETS, "ETH": "ETH-USD", "Copper": "HG=F"}
    skip_tech = {"^VIX", "^TNX"}  # volatility/yield: technicals less meaningful

    th = ["Asset", "Price", "vs SMA20", "vs SMA50", "vs SMA200", "RSI(14)", "MACD", "BB%B", "ATR%"]
    trows = []
    for name, ticker in tech_assets.items():
        if ticker in skip_tech:
            continue
        high, low, close = get_ohlc(data, ticker)
        if close is None:
            continue
        price = close.iloc[-1]
        sma20 = close.rolling(20).mean().iloc[-1]
        sma50 = close.rolling(50).mean().iloc[-1]
        sma200 = close.rolling(200).mean().iloc[-1] if len(close) >= 200 else None

        try:
            rsi_val = rsi_label(calc_rsi(close))
        except Exception:
            rsi_val = "N/A"

        try:
            _, _, hist = calc_macd(close)
            macd_str = macd_label(hist)
        except Exception:
            macd_str = "N/A"

        try:
            pctb = pctb_label(calc_bollinger_pctb(close))
        except Exception:
            pctb = "N/A"

        try:
            atr_val = calc_atr(high, low, close) if high is not None else None
            atr_str = f"{(atr_val / price * 100):.2f}%" if atr_val else "N/A"
        except Exception:
            atr_str = "N/A"

        trows.append([
            name,
            fmt_price(price, ticker),
            vs_ma(price, sma20),
            vs_ma(price, sma50),
            vs_ma(price, sma200) if sma200 else "N/A",
            rsi_val,
            macd_str,
            pctb,
            atr_str,
        ])
    out.append(table(th, trows))

    # ── 3. Sector Performance ──
    out.append("\n### 3. SECTOR ETF PERFORMANCE (relative to SPX)\n")
    spx = get_close(data, "^GSPC")
    spx_1d = pct_chg(spx, 1)
    spx_5d = pct_chg(spx, 5)
    spx_21d = pct_chg(spx, 21)

    def rel(asset_pct, bench_pct):
        if asset_pct is None or bench_pct is None:
            return "N/A"
        diff = asset_pct - bench_pct
        sign = "+" if diff >= 0 else ""
        return f"{sign}{diff:.2f}%"

    sh = ["Sector", "Price", "1D%", "Rel 1D", "5D%", "Rel 5D", "1M%", "Rel 1M"]
    srows = []
    for name, ticker in SECTORS.items():
        s = get_close(data, ticker)
        if s is None:
            continue
        d1 = pct_chg(s, 1)
        d5 = pct_chg(s, 5)
        d21 = pct_chg(s, 21)
        srows.append([
            name, fmt_price(s.iloc[-1]),
            fmt_pct(d1), rel(d1, spx_1d),
            fmt_pct(d5), rel(d5, spx_5d),
            fmt_pct(d21), rel(d21, spx_21d),
        ])
    out.append(table(sh, srows))

    # ── 4. Global Indices & Commodities ──
    out.append("\n### 4. GLOBAL INDICES & COMMODITIES\n")
    gh = ["Asset", "Price", "1D%", "5D%", "1M%", "YTD%"]
    grows = []
    for name, ticker in GLOBAL_INDICES.items():
        s = get_close(data, ticker)
        if s is None:
            continue
        grows.append([
            name, fmt_price(s.iloc[-1], ticker),
            fmt_pct(pct_chg(s, 1)), fmt_pct(pct_chg(s, 5)),
            fmt_pct(pct_chg(s, 21)), fmt_pct(ytd_chg(s)),
        ])
    out.append(table(gh, grows))

    # ── 5. Fixed Income, FX & Credit ──
    out.append("\n### 5. FIXED INCOME, FX & CREDIT\n")
    firows = []
    for name, ticker in FIXED_INCOME_FX.items():
        s = get_close(data, ticker)
        if s is None:
            continue
        firows.append([
            name, fmt_price(s.iloc[-1], ticker),
            fmt_pct(pct_chg(s, 1)), fmt_pct(pct_chg(s, 5)),
            fmt_pct(pct_chg(s, 21)), fmt_pct(ytd_chg(s)),
        ])
    out.append(table(gh, firows))

    # ── 6. Crypto Extended ──
    out.append("\n### 6. CRYPTO (Extended)\n")
    ch = ["Asset", "Price", "1D%", "5D%", "1M%", "YTD%", "RSI(14)"]
    crows = []
    for name, ticker in CRYPTO_EXTENDED.items():
        s = get_close(data, ticker)
        if s is None:
            continue
        try:
            rsi_str = rsi_label(calc_rsi(s))
        except Exception:
            rsi_str = "N/A"
        crows.append([
            name, fmt_price(s.iloc[-1]),
            fmt_pct(pct_chg(s, 1)), fmt_pct(pct_chg(s, 5)),
            fmt_pct(pct_chg(s, 21)), fmt_pct(ytd_chg(s)),
            rsi_str,
        ])
    out.append(table(ch, crows))

    # ── 7. Cross-Asset Correlations ──
    out.append("\n### 7. CROSS-ASSET CORRELATIONS (30-Day Rolling)\n")
    corr = get_correlations(data)
    if corr is not None:
        cols = list(corr.columns)
        name_w = max(len(c) for c in cols)
        cell_w = 6
        header_line = "  " + " " * name_w + " | " + " | ".join(c.rjust(cell_w) for c in cols)
        out.append(header_line)
        out.append("  " + "-" * (len(header_line) - 2))
        for c in cols:
            vals = " | ".join(f"{corr.loc[c, c2]:.2f}".rjust(cell_w) for c2 in cols)
            out.append(f"  {c.ljust(name_w)} | {vals}")
        out.append("\n  Interpretation notes:")
        out.append("  - SPX/VIX near -1.0 = fear gauge normal; divergence = structural shift")
        out.append("  - Gold/DXY negative = dollar-driven gold; positive = pure risk-off flight")
        out.append("  - SPX/HYG divergence = credit stress forming ahead of equity selloff")
    else:
        out.append("  Correlation data unavailable (insufficient history)")

    # ── 8. Options Intelligence ──
    out.append("\n### 8. OPTIONS MARKET INTELLIGENCE\n")
    opt_lines = get_options_data()
    if opt_lines:
        out.extend(opt_lines)
    else:
        out.append("  Options data unavailable")

    # ── 9. Key Technical Levels ──
    out.append("\n### 9. KEY TECHNICAL LEVELS\n")
    level_assets = [
        ("SPX", "^GSPC"), ("NDX", "^NDX"), ("Gold", "GC=F"),
        ("Silver", "SI=F"), ("WTI", "CL=F"), ("BTC", "BTC-USD"),
        ("EUR/USD", "EURUSD=X"), ("DXY", "DX-Y.NYB"),
    ]
    for name, ticker in level_assets:
        s = get_close(data, ticker)
        if s is None or len(s) < 20:
            continue
        price = s.iloc[-1]
        sma20 = s.rolling(20).mean().iloc[-1]
        sma50 = s.rolling(50).mean().iloc[-1]
        sma200 = s.rolling(200).mean().iloc[-1] if len(s) >= 200 else None
        high_20 = s.tail(20).max()
        low_20 = s.tail(20).min()

        signals = []
        if price > sma20:
            signals.append("above SMA20")
        else:
            signals.append("below SMA20")
        if price > sma50:
            signals.append("above SMA50")
        else:
            signals.append("below SMA50")
        if sma200:
            signals.append("above SMA200 [bull]" if price > sma200 else "below SMA200 [bear]")

        ma_str = f"SMA20={fmt_price(sma20, ticker)}  SMA50={fmt_price(sma50, ticker)}"
        if sma200:
            ma_str += f"  SMA200={fmt_price(sma200, ticker)}"

        out.append(f"  {name} @ {fmt_price(price, ticker)}:")
        out.append(f"    {ma_str}")
        out.append(f"    20D Range: {fmt_price(low_20, ticker)} — {fmt_price(high_20, ticker)}")
        out.append(f"    Trend: {', '.join(signals)}")

    # ── 10. Key Company Fundamentals ──
    out.append("\n### 10. KEY COMPANY FUNDAMENTALS (TTM via financialdatasets.ai)\n")
    out.append("  [Major bellwethers — use for macro earnings health, not stock picks]\n")
    fund_lines = get_fundamentals_block()
    out.extend(fund_lines)

    # ── 11. Latest Earnings Results ──
    out.append("\n### 11. LATEST QUARTERLY EARNINGS — ACTUAL vs ESTIMATE\n")
    out.append("  [Beat/miss momentum signals sector health and rotation]\n")
    earn_lines = get_earnings_results_block()
    if earn_lines:
        out.extend(earn_lines)
    else:
        out.append("  Earnings data unavailable")

    # ── 12. FRED Macro Rates & Credit Spreads ──
    out.append("\n### 12. US MACRO RATES, YIELD CURVE & CREDIT SPREADS (FRED)\n")
    if fred_data is None:
        fred_data = fetch_fred_data()
    if any(fred_data.get(k) is not None for k in ("dgs2", "dgs10", "spread_2s10s", "hy_oas", "cpi_yoy")):
        if fred_data.get("dgs2") is not None:
            out.append(f"  US 2Y Treasury Yield (DGS2): {fred_data['dgs2']:.2f}% (as of {fred_data['as_of'].get('dgs2', '')})")
        if fred_data.get("dgs10") is not None:
            out.append(f"  US 10Y Treasury Yield (DGS10): {fred_data['dgs10']:.2f}% (as of {fred_data['as_of'].get('dgs10', '')})")
        if fred_data.get("spread_2s10s") is not None:
            curve_lbl = "Normal (positive slope)" if fred_data["spread_2s10s"] >= 0 else "Inverted"
            out.append(f"  2s10s Yield Curve Spread (T10Y2Y): {fred_data['spread_2s10s']:+.2f}% — {curve_lbl}")
        if fred_data.get("hy_oas") is not None:
            out.append(f"  US High Yield Credit OAS (BAMLH0A0HYM2): {fred_data['hy_oas']:.2f}% ({int(round(fred_data['hy_oas']*100))} bps, as of {fred_data['as_of'].get('hy_oas', '')})")
        if fred_data.get("cpi_yoy") is not None:
            out.append(f"  US CPI YoY (CPIAUCSL): {fred_data['cpi_yoy']:.2f}% (index {fred_data.get('cpi_latest')}, as of {fred_data['as_of'].get('cpi', '')})")
    else:
        out.append("  FRED macro series temporarily unavailable")

    out.append("\n" + "=" * 72)
    out.append("  END PRE-FETCHED DATA")
    out.append("=" * 72 + "\n")

    return "\n".join(out)



# ── FRED Public CSV Macro Data (no API key required) ──────────────────────────

def _fetch_fred_series(series_id, session=None, timeout=12):
    import time
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    text = ""
    for attempt in range(2):
        try:
            if session is not None:
                resp = session.get(url, timeout=timeout)
                head = resp.text[:80].lower()
                if resp.status_code == 200 and ("observation_date" in head or "date," in head):
                    text = resp.text
                    break
            else:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    text = r.read().decode("utf-8", errors="replace")
                    break
        except Exception:
            pass
        time.sleep(1.2)
    rows = []
    for line in text.splitlines()[1:]:
        parts = line.strip().split(",")
        if len(parts) == 2 and parts[1] not in ("", "."):
            try:
                rows.append((parts[0], float(parts[1])))
            except ValueError:
                pass
    return rows

def fetch_fred_data():
    import time
    out = {"dgs2": None, "dgs10": None, "spread_2s10s": None, "hy_oas": None, "cpi_latest": None, "cpi_yoy": None, "as_of": {}}
    session = None
    try:
        from curl_cffi import requests as c_req
        session = c_req.Session(impersonate="chrome")
    except Exception:
        pass
    for sid, key in [("DGS2", "dgs2"), ("DGS10", "dgs10"), ("T10Y2Y", "spread_2s10s"), ("BAMLH0A0HYM2", "hy_oas")]:
        try:
            rows = _fetch_fred_series(sid, session=session)
            if rows:
                d, v = rows[-1]
                out[key] = round(v, 2)
                out["as_of"][key] = d
        except Exception:
            pass
        time.sleep(0.8)
    if out["spread_2s10s"] is None and out["dgs10"] is not None and out["dgs2"] is not None:
        out["spread_2s10s"] = round(out["dgs10"] - out["dgs2"], 2)
        out["as_of"]["spread_2s10s"] = out["as_of"].get("dgs10") or out["as_of"].get("dgs2", "")
    try:
        cpi_rows = _fetch_fred_series("CPIAUCSL", session=session)
        if cpi_rows:
            d_last, v_last = cpi_rows[-1]
            out["cpi_latest"] = round(v_last, 2)
            out["as_of"]["cpi"] = d_last
            if len(cpi_rows) >= 13 and cpi_rows[-13][1] > 0:
                out["cpi_yoy"] = round(((v_last / cpi_rows[-13][1]) - 1.0) * 100.0, 2)
    except Exception:
        pass
    return out


def _safe_num(val, digits=2):
    if val is None:
        return None
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, digits)
    except Exception:
        return None

def get_options_structured():
    res = {"spy_pc_ratio": None, "qqq_pc_ratio": None, "vix": None, "vix3m": None, "vix_term_structure": None}
    for key, ticker_str in [("spy_pc_ratio", "SPY"), ("qqq_pc_ratio", "QQQ")]:
        try:
            t = yf.Ticker(ticker_str)
            exps = t.options
            if not exps: continue
            chain = t.option_chain(exps[0])
            put_vol = chain.puts["volume"].fillna(0).sum()
            call_vol = chain.calls["volume"].fillna(0).sum()
            if call_vol > 0: res[key] = _safe_num(put_vol / call_vol, 2)
        except Exception:
            pass
    try:
        for key, sym in [("vix", "^VIX"), ("vix3m", "^VIX3M")]:
            info = yf.Ticker(sym).fast_info
            if hasattr(info, "last_price") and info.last_price:
                res[key] = _safe_num(info.last_price, 2)
        if res["vix"] is not None and res["vix3m"] is not None:
            res["vix_term_structure"] = "BACKWARDATION" if res["vix"] > res["vix3m"] else "CONTANGO"
    except Exception:
        pass
    return res

def export_structured_json(data, fred_data=None, output_dir=None, date_str=None):
    if output_dir is None:
        output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
    os.makedirs(output_dir, exist_ok=True)
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    if fred_data is None:
        fred_data = fetch_fred_data()
    core_assets = []
    spx_vs_50 = spx_vs_200 = vix_last = None
    for name, ticker in CORE_ASSETS.items():
        s = get_close(data, ticker)
        if s is None or len(s) < 5: continue
        price = float(s.iloc[-1])
        sma20 = float(s.rolling(20).mean().iloc[-1]) if len(s) >= 20 else None
        sma50 = float(s.rolling(50).mean().iloc[-1]) if len(s) >= 50 else None
        sma200 = float(s.rolling(200).mean().iloc[-1]) if len(s) >= 200 else None
        d20 = ((price / sma20) - 1) * 100 if sma20 else None
        d50 = ((price / sma50) - 1) * 100 if sma50 else None
        d200 = ((price / sma200) - 1) * 100 if sma200 else None
        if name == "SPX": spx_vs_50, spx_vs_200 = d50, d200
        if name == "VIX": vix_last = price
        try: rsi_val = calc_rsi(s)
        except Exception: rsi_val = None
        spark = [x for x in (_safe_num(v, 4) for v in s.tail(20).tolist()) if x is not None]
        core_assets.append({
            "symbol": ticker, "name": name,
            "price": _safe_num(price, 3 if price < 100 else 2),
            "change_1d": _safe_num(pct_chg(s, 1), 2),
            "change_5d": _safe_num(pct_chg(s, 5), 2),
            "change_1m": _safe_num(pct_chg(s, 21), 2),
            "change_ytd": _safe_num(ytd_chg(s), 2),
            "high_52w": _safe_num(s.max(), 3 if price < 100 else 2),
            "low_52w": _safe_num(s.min(), 3 if price < 100 else 2),
            "rsi_14": _safe_num(rsi_val, 1),
            "sma_20_dist": _safe_num(d20, 2),
            "sma_50_dist": _safe_num(d50, 2),
            "sma_200_dist": _safe_num(d200, 2),
            "sparkline_20d": spark,
        })
    spx_s = get_close(data, "^GSPC")
    spx_5d = pct_chg(spx_s, 5) if spx_s is not None else None
    spx_1m = pct_chg(spx_s, 21) if spx_s is not None else None
    sectors = []
    pos_sectors = 0
    for name, ticker in SECTORS.items():
        s = get_close(data, ticker)
        if s is None or len(s) < 5: continue
        r1, r5, r1m, rytd = pct_chg(s, 1), pct_chg(s, 5), pct_chg(s, 21), ytd_chg(s)
        rel5 = (r5 - spx_5d) if (r5 is not None and spx_5d is not None) else None
        rel1m = (r1m - spx_1m) if (r1m is not None and spx_1m is not None) else None
        if r5 is not None and r5 > 0: pos_sectors += 1
        sectors.append({
            "symbol": ticker, "name": name,
            "ret_1d": _safe_num(r1, 2), "ret_5d": _safe_num(r5, 2),
            "ret_1m": _safe_num(r1m, 2), "ret_ytd": _safe_num(rytd, 2),
            "rel_5d_vs_spx": _safe_num(rel5, 2), "rel_1m_vs_spx": _safe_num(rel1m, 2),
        })
    def _simple_group(mapping):
        items = []
        for name, ticker in mapping.items():
            s = get_close(data, ticker)
            if s is None or len(s) < 5: continue
            p = float(s.iloc[-1])
            items.append({
                "symbol": ticker, "name": name,
                "price": _safe_num(p, 4 if p < 10 else 2),
                "change_1d": _safe_num(pct_chg(s, 1), 2),
                "change_5d": _safe_num(pct_chg(s, 5), 2),
                "change_1m": _safe_num(pct_chg(s, 21), 2),
                "change_ytd": _safe_num(ytd_chg(s), 2),
            })
        return items
    corr = get_correlations(data)
    corr_obj = None
    if corr is not None:
        labels = list(corr.columns)
        corr_obj = {"labels": labels, "matrix": [[_safe_num(corr.loc[r, c], 2) for c in labels] for r in labels]}
    options = get_options_structured()
    vix_num = options.get("vix") or vix_last
    hyg_s = get_close(data, "HYG")
    hyg_5d = pct_chg(hyg_s, 5) if hyg_s is not None else 0
    score = 0
    if vix_num is not None:
        if vix_num < 18: score += 1
        elif vix_num > 24: score -= 1
    if options.get("vix_term_structure") == "CONTANGO": score += 1
    elif options.get("vix_term_structure") == "BACKWARDATION": score -= 2
    if spx_vs_200 is not None: score += 1 if spx_vs_200 > 0 else -1
    if spx_vs_50 is not None: score += 1 if spx_vs_50 > 0 else -1
    if pos_sectors >= 5: score += 1
    elif pos_sectors <= 2: score -= 1
    if hyg_5d is not None and hyg_5d < -1.0: score -= 1
    regime = "Risk-On" if score >= 3 else ("Risk-Off" if score <= -2 else ("Mixed" if -1 <= score <= 1 else "Cautious Risk-On"))
    payload = {
        "date": date_str,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "market_regime": regime,
        "core_assets": core_assets,
        "sectors": sectors,
        "global_markets": _simple_group(GLOBAL_INDICES),
        "fx_credit": _simple_group(FIXED_INCOME_FX),
        "crypto": _simple_group(CRYPTO_EXTENDED),
        "correlation_matrix": corr_obj,
        "options": options,
        "fred": fred_data,
    }
    for path in (os.path.join(output_dir, f"data_{date_str}.json"), os.path.join(output_dir, "latest.json")):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, allow_nan=False)
    print(f"[MarketData] Exported structured JSON: {output_dir}/data_{date_str}.json")
    return payload


def generate_data_block():
    """Fetch all market data and return formatted block string."""
    print("[MarketData] Downloading data via yfinance...")
    try:
        data = yf.download(
            _ALL_TICKERS,
            period="12mo",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        print(f"[MarketData] Downloaded {len(data)} rows")
        fred_data = fetch_fred_data()
        try:
            export_structured_json(data, fred_data=fred_data)
        except Exception as je:
            print(f'[MarketData] JSON export warning: {je}')
        return build_data_block(data, fred_data=fred_data)
    except Exception as e:
        return f"[MarketData ERROR: {e}]\n\nFall back to WebSearch for all market data.\n"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(generate_data_block())
