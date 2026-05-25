"""
Notification & output system.
- Color-coded console table
- Plain-text rotating log file
- Persistent JSON history
- Optional Telegram message (simplified, with TradingView links)
- Alert deduplication (cooldown between repeat alerts)
- Optional Windows beep alert
"""
import json
import os
import sys
import time
from datetime import datetime
from typing import List, Optional, Tuple

import requests
from colorama import Fore, Style, init
from tabulate import tabulate

import config

# Initialize colorama for Windows ANSI support
init(autoreset=True, convert=True)


# ---------------------------------------------------------------------------
# Alert state - deduplicate repeated alerts
# ---------------------------------------------------------------------------

def _load_alert_state() -> dict:
    """Load last-alert timestamps and scores from disk."""
    path = config.ALERT_STATE_FILE
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {}


def _save_alert_state(state: dict):
    try:
        with open(config.ALERT_STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2)
    except IOError as e:
        print(f"  Could not save alert state: {e}")


def _should_alert(coin_id: str, score: float, alert_type: str = 'strong_buy') -> bool:
    """
    Decide if we should send an alert for this coin/type combination.
    Returns True if:
      - never alerted before, OR
      - score moved by config.ALERT_SCORE_THRESHOLD or more, OR
      - cooldown period (config.ALERT_COOLDOWN_HOURS) has passed
    """
    state = _load_alert_state()
    key = f"{alert_type}:{coin_id}"
    last = state.get(key)

    if last is None:
        return True

    now = time.time()
    elapsed_hours = (now - last.get('ts', 0)) / 3600
    score_delta = abs(score - last.get('score', 0))

    if score_delta >= config.ALERT_SCORE_THRESHOLD:
        return True
    if elapsed_hours >= config.ALERT_COOLDOWN_HOURS:
        return True
    return False


def _mark_alerted(coin_id: str, score: float, alert_type: str = 'strong_buy'):
    """Record that we just alerted for this coin/type."""
    state = _load_alert_state()
    state[f"{alert_type}:{coin_id}"] = {
        'ts':    time.time(),
        'score': float(score),
        'when':  datetime.now().isoformat(timespec='seconds'),
    }
    _save_alert_state(state)


# ---------------------------------------------------------------------------
# TradingView chart links - shown in Telegram messages
# ---------------------------------------------------------------------------

_TRADINGVIEW_MAP = {
    'BTC': 'BINANCE:BTCUSDT',
    'ETH': 'BINANCE:ETHUSDT',
    'SOL': 'BINANCE:SOLUSDT',
    'XRP': 'BINANCE:XRPUSDT',
    'ADA': 'BINANCE:ADAUSDT',
    'AVAX': 'BINANCE:AVAXUSDT',
    'LINK': 'BINANCE:LINKUSDT',
    'DOT': 'BINANCE:DOTUSDT',
    'POL': 'BINANCE:POLUSDT',
    'LTC': 'BINANCE:LTCUSDT',
    'MATIC': 'BINANCE:MATICUSDT',
}


def _tradingview_link(symbol: str) -> str:
    pair = _TRADINGVIEW_MAP.get(symbol.upper(), f"BINANCE:{symbol.upper()}USDT")
    return f"https://www.tradingview.com/chart/?symbol={pair}"


# ---------------------------------------------------------------------------
# Backtest verdicts - based on HODL 90d backtest, 1000 days history
# Lets Telegram messages immediately tell user if signal is historically reliable
# ---------------------------------------------------------------------------

_BACKTEST_VERDICTS = {
    # symbol: (tier, compound_pnl_string)
    'LINK':  ('top',     '+145%'),
    'ETH':   ('top',     '+50%'),
    'ADA':   ('top',     '+31%'),
    'AVAX':  ('ok',      '-6%'),
    'BTC':   ('mixed',   '-12%'),
    'LTC':   ('mixed',   '-18%'),
    'SOL':   ('mixed',   '-30%'),
    'XRP':   ('avoid',   '-31%'),
    'DOT':   ('avoid',   '-45%'),
    'POL':   ('avoid',   '-55%'),
}


def _verdict_tag(symbol: str) -> Tuple[str, str]:
    """Return (emoji, label) describing this coin's backtest performance."""
    info = _BACKTEST_VERDICTS.get(symbol.upper())
    if not info:
        return ('', '')
    tier, pnl = info
    return {
        'top':   ('⭐', f'TOP performer ({pnl} backtest)'),
        'ok':    ('🟢', f'OK ({pnl} backtest)'),
        'mixed': ('🟡', f'Mixed ({pnl} backtest)'),
        'avoid': ('⛔', f'AVOID ({pnl} backtest)'),
    }.get(tier, ('', ''))


# ---------------------------------------------------------------------------
# Color helpers
# ---------------------------------------------------------------------------

def _color_for_recommendation(rec: str) -> str:
    if "STRONG BUY" in rec:    return Fore.GREEN + Style.BRIGHT
    if "BUY" in rec:           return Fore.GREEN
    if "ACCUMULATE" in rec:    return Fore.CYAN
    if "HOLD" in rec:          return Fore.YELLOW
    if "REDUCE" in rec:        return Fore.MAGENTA
    return Fore.RED


def _color_for_score(score: float) -> str:
    if score >= 75: return Fore.GREEN + Style.BRIGHT
    if score >= 60: return Fore.GREEN
    if score >= 45: return Fore.CYAN
    if score >= 35: return Fore.YELLOW
    return Fore.RED


def _color_for_pct(pct: float) -> str:
    return Fore.GREEN if pct >= 0 else Fore.RED


# ---------------------------------------------------------------------------
# Console output
# ---------------------------------------------------------------------------

def print_header(global_data: dict, fg_index: int):
    """Print the top section: timestamp, global stats, sentiment."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{Fore.CYAN}{'=' * 90}")
    print(f"{Fore.CYAN + Style.BRIGHT}  CRYPTO SIGNAL TRACKER  -  {now}")
    print(f"{Fore.CYAN}{'=' * 90}{Style.RESET_ALL}")

    if global_data:
        total_mcap_b = (global_data.get('total_market_cap', {}).get('usd', 0) or 0) / 1e9
        vol_24h_b = (global_data.get('total_volume', {}).get('usd', 0) or 0) / 1e9
        btc_dom = global_data.get('market_cap_percentage', {}).get('btc', 0) or 0
        eth_dom = global_data.get('market_cap_percentage', {}).get('eth', 0) or 0
        mcap_change = global_data.get('market_cap_change_percentage_24h_usd', 0) or 0

        mcap_color = _color_for_pct(mcap_change)
        print(f"  Total Market Cap : ${total_mcap_b:,.1f}B  "
              f"({mcap_color}{mcap_change:+.2f}%{Style.RESET_ALL} 24h)")
        print(f"  24h Volume       : ${vol_24h_b:,.1f}B")
        print(f"  BTC Dominance    : {btc_dom:.2f}%       ETH Dominance: {eth_dom:.2f}%")

    if fg_index is not None:
        if fg_index < 25:
            fg_color, fg_label = Fore.GREEN + Style.BRIGHT, "Extreme Fear (BUY ZONE)"
        elif fg_index < 45:
            fg_color, fg_label = Fore.GREEN, "Fear"
        elif fg_index < 55:
            fg_color, fg_label = Fore.YELLOW, "Neutral"
        elif fg_index < 75:
            fg_color, fg_label = Fore.MAGENTA, "Greed"
        else:
            fg_color, fg_label = Fore.RED + Style.BRIGHT, "Extreme Greed (SELL ZONE)"
        print(f"  Fear & Greed     : {fg_color}{fg_index} - {fg_label}{Style.RESET_ALL}")
    print()


def print_alt_season(alt_data: dict):
    """Print alt-season detection result."""
    if not alt_data:
        return
    phase = alt_data.get('phase', 'unknown')
    rec = alt_data.get('recommendation', '')

    phase_colors = {
        'STRONG_ALT_SEASON': Fore.GREEN + Style.BRIGHT,
        'ALT_FAVORABLE':     Fore.GREEN,
        'MIXED':             Fore.CYAN,
        'BTC_FAVORABLE':     Fore.YELLOW,
        'BTC_ONLY':          Fore.RED,
    }
    color = phase_colors.get(phase, Fore.WHITE)
    pretty = phase.replace('_', ' ').title()
    print(f"  Market Phase     : {color}{pretty}{Style.RESET_ALL}")
    if rec:
        print(f"                     {Fore.WHITE}{rec}{Style.RESET_ALL}")
    print()


def _trend_arrow(change_pct: float) -> str:
    """Unicode arrow based on change direction."""
    if change_pct > 5:    return Fore.GREEN + Style.BRIGHT + "▲▲" + Style.RESET_ALL
    if change_pct > 1:    return Fore.GREEN + "▲ " + Style.RESET_ALL
    if change_pct > -1:   return Fore.YELLOW + "= " + Style.RESET_ALL
    if change_pct > -5:   return Fore.RED + "▼ " + Style.RESET_ALL
    return Fore.RED + Style.BRIGHT + "▼▼" + Style.RESET_ALL


def print_signals_table(results: List[dict]):
    """Print sorted ranking table of all coins with all key indicators."""
    if not results:
        print(f"{Fore.RED}No results to display.{Style.RESET_ALL}")
        return

    headers = ["#", "Sym", "Price", "24h%", "7d", "ATH%", "RSI", "StRSI",
               "Mayer", "ADX", "Trend", "Spark", "Score", "Signal"]
    rows = []

    sorted_results = sorted(results, key=lambda r: r['score'], reverse=True)
    for idx, r in enumerate(sorted_results, start=1):
        score = r['score']
        rec = r['recommendation']
        rsi_val = r.get('rsi')
        stoch = r.get('stoch_rsi')
        mayer = r.get('mayer')
        adx_val = r.get('adx')
        change_24h = r.get('change_24h', 0) or 0
        change_7d = r.get('change_7d', 0) or 0
        spark = r.get('sparkline', '')

        price_str = f"${r['price']:>9,.4f}" if r['price'] < 1 else f"${r['price']:>9,.2f}"

        rows.append([
            f"{idx}",
            f"{Style.BRIGHT}{r['symbol']}{Style.RESET_ALL}",
            price_str,
            f"{_color_for_pct(change_24h)}{change_24h:+6.2f}%{Style.RESET_ALL}",
            _trend_arrow(change_7d),
            f"{r['ath_distance']:6.1f}%",
            f"{rsi_val:4.1f}" if rsi_val is not None else " N/A",
            f"{stoch:4.1f}" if stoch is not None else " N/A",
            f"{mayer:4.2f}" if mayer is not None else " N/A",
            f"{adx_val:4.1f}" if adx_val is not None else " N/A",
            f"{Fore.GREEN if r.get('cross_status') == 'golden' else Fore.RED}"
            f"{r.get('cross_status', 'N/A')[:4]:4}{Style.RESET_ALL}",
            f"{Fore.CYAN}{spark}{Style.RESET_ALL}",
            f"{_color_for_score(score)}{score:5.1f}{Style.RESET_ALL}",
            f"{_color_for_recommendation(rec)}{rec}{Style.RESET_ALL}",
        ])

    print(tabulate(rows, headers=headers, tablefmt='simple', stralign='left'))
    print()


def print_trade_suggestions(results: List[dict]):
    """Print suggested entry/SL/TP and position size for top-rated coins."""
    top = [r for r in results if r['score'] >= config.BUY_SCORE_MODERATE]
    top = sorted(top, key=lambda r: r['score'], reverse=True)[:5]
    if not top:
        return

    print(f"\n{Fore.CYAN + Style.BRIGHT}Trade Suggestions (top buy candidates):{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}Entry/SL/TP levels based on 14-day ATR. Position sizing uses "
          f"half-Kelly + 2% risk-per-trade.{Style.RESET_ALL}\n")

    for r in top:
        levels = r.get('levels')
        sizing = r.get('sizing')
        if not levels:
            continue

        risk_color = (Fore.GREEN if r['risk_class'].startswith('LOW') else
                      Fore.YELLOW if 'MED' in r['risk_class'] else Fore.RED)

        print(f"  {Style.BRIGHT}{r['symbol']}{Style.RESET_ALL}  "
              f"Score: {_color_for_score(r['score'])}{r['score']:.1f}{Style.RESET_ALL}  "
              f"Risk: {risk_color}{r['risk_class']}{Style.RESET_ALL}")

        ep = levels['entry']
        sl = levels['stop_loss']
        tp1 = levels['tp1']
        tp2 = levels['tp2']
        tp3 = levels['tp3']

        # Format function adapts to price magnitude
        fmt = lambda x: f"${x:,.4f}" if ep < 1 else f"${x:,.2f}"

        print(f"    Entry  : {fmt(ep)}")
        print(f"    Stop   : {Fore.RED}{fmt(sl)}{Style.RESET_ALL}  "
              f"({levels['risk_pct']:.1f}% risk)")
        print(f"    TP1    : {Fore.GREEN}{fmt(tp1)}{Style.RESET_ALL}  "
              f"(+{levels['tp1_pct']:.1f}%, R:R {levels['rr_tp1']:.1f})")
        print(f"    TP2    : {Fore.GREEN}{fmt(tp2)}{Style.RESET_ALL}  "
              f"(+{levels['tp2_pct']:.1f}%, R:R {levels['rr_tp2']:.1f})")
        print(f"    TP3    : {Fore.GREEN + Style.BRIGHT}{fmt(tp3)}{Style.RESET_ALL}  "
              f"(+{levels['tp3_pct']:.1f}%, R:R {levels['rr_tp3']:.1f})")

        if sizing:
            print(f"    Size   : {Fore.CYAN}${sizing['suggested_usd']:.2f}{Style.RESET_ALL}  "
                  f"({sizing['suggested_units']:.6f} {r['symbol']})  "
                  f"Half-Kelly: {sizing['half_kelly_pct']:.1f}%")

        # Divergence warning
        if r.get('divergence') == 'bullish':
            print(f"    {Fore.GREEN + Style.BRIGHT}► Bullish RSI divergence detected!{Style.RESET_ALL}")
        elif r.get('divergence') == 'bearish':
            print(f"    {Fore.RED + Style.BRIGHT}► Bearish RSI divergence - caution!{Style.RESET_ALL}")
        print()


def print_score_breakdown(results: List[dict]):
    """Print detailed indicator breakdown for top buy candidates."""
    top = sorted(results, key=lambda r: r['score'], reverse=True)[:3]
    if not top:
        return
    print(f"{Fore.CYAN + Style.BRIGHT}Top 3 - Indicator Breakdown:{Style.RESET_ALL}")
    for r in top:
        print(f"\n  {Style.BRIGHT}{r['symbol']}{Style.RESET_ALL} "
              f"(Score: {_color_for_score(r['score'])}{r['score']:.1f}{Style.RESET_ALL}, "
              f"{_color_for_recommendation(r['recommendation'])}{r['recommendation']}{Style.RESET_ALL})")
        components = r.get('score_components', {})
        for indicator, val in components.items():
            bar_len = int(val / 5)
            bar = "█" * bar_len + "░" * (20 - bar_len)
            color = _color_for_score(val)
            print(f"    {indicator:18} {color}{bar}{Style.RESET_ALL} {val:5.1f}")
    print()


def print_alerts(results: List[dict]):
    """Highlight strong buy signals at the bottom."""
    strong_buys = [r for r in results if r['score'] >= config.BUY_SCORE_STRONG]
    if not strong_buys:
        return

    print(f"\n{Fore.GREEN + Style.BRIGHT}{'!' * 90}")
    print(f"{Fore.GREEN + Style.BRIGHT}  ALERT - STRONG BUY SIGNAL{'S' if len(strong_buys) > 1 else ''}!")
    print(f"{Fore.GREEN + Style.BRIGHT}{'!' * 90}{Style.RESET_ALL}")
    for r in strong_buys:
        rsi_str = f"{r['rsi']:.1f}" if r.get('rsi') is not None else "N/A"
        mayer_str = f"{r['mayer']:.2f}" if r.get('mayer') is not None else "N/A"
        print(f"  {Fore.GREEN + Style.BRIGHT}► {r['symbol']:5}{Style.RESET_ALL} "
              f"Score: {r['score']:.1f}  Price: ${r['price']:,.2f}  "
              f"ATH: {r['ath_distance']:.1f}%  RSI: {rsi_str}  Mayer: {mayer_str}")
    print()


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def log_to_file(results: List[dict]):
    """Append a one-line summary per coin to log file."""
    if not config.ENABLE_LOG_FILE:
        return
    timestamp = datetime.now().isoformat(timespec='seconds')
    try:
        with open(config.LOG_FILE, 'a', encoding='utf-8') as f:
            for r in results:
                f.write(f"[{timestamp}] {r['symbol']:6} "
                        f"Price=${r['price']:<12,.4f} "
                        f"Score={r['score']:5.1f} "
                        f"Signal={r['recommendation']}\n")
    except IOError as e:
        print(f"  Log write failed: {e}")


def save_history(results: List[dict]):
    """Persist full results (without color codes) to JSON history."""
    if not config.ENABLE_HISTORY_FILE:
        return
    timestamp = datetime.now().isoformat(timespec='seconds')
    entry = {
        'timestamp': timestamp,
        'data': [{k: v for k, v in r.items() if k != 'score_components'} for r in results],
    }
    history = []
    if os.path.exists(config.HISTORY_FILE):
        try:
            with open(config.HISTORY_FILE, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except (json.JSONDecodeError, IOError):
            history = []
    history.append(entry)
    # Cap history to last 1000 cycles to keep file size manageable
    history = history[-1000:]
    try:
        with open(config.HISTORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(history, f, indent=2, default=str)
    except IOError as e:
        print(f"  History write failed: {e}")


# ---------------------------------------------------------------------------
# External notifications
# ---------------------------------------------------------------------------

def send_telegram(message: str):
    """Send message via Telegram bot, if configured."""
    if not config.ENABLE_TELEGRAM:
        return
    try:
        url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
        requests.post(url, json={
            'chat_id': config.TELEGRAM_CHAT_ID,
            'text': message,
            'parse_mode': 'Markdown',
            'disable_web_page_preview': True,
        }, timeout=10)
    except Exception as e:
        print(f"  Telegram notification failed: {e}")


def beep_alert():
    """Audible alert (Windows beep, fallback to terminal bell)."""
    if not config.ENABLE_SOUND_ALERT:
        return
    if sys.platform == 'win32':
        try:
            import winsound
            winsound.Beep(900, 200)
            winsound.Beep(1200, 200)
            winsound.Beep(1500, 300)
            return
        except Exception:
            pass
    # Cross-platform fallback
    print('\a', end='', flush=True)


def print_portfolio(position_evaluations: List[dict]):
    """Print the open positions with live P&L and action recommendations."""
    if not position_evaluations:
        return

    print(f"\n{Fore.CYAN + Style.BRIGHT}=== OPEN POSITIONS ==={Style.RESET_ALL}")

    total_invested = 0.0
    total_value = 0.0

    for entry in position_evaluations:
        pos = entry['position']
        ev = entry['evaluation']
        res = entry['result']

        amount = float(pos.get('amount') or 0)
        entry_price = float(pos.get('entry_price') or 0)
        current = float(ev.get('current_price') or 0)
        cost = amount * entry_price
        value = amount * current

        total_invested += cost
        total_value += value

        pnl_pct = ev['pnl_pct']
        pnl_usd = ev['pnl_usd']
        pnl_color = Fore.GREEN if pnl_pct >= 0 else Fore.RED

        action_color = (Fore.RED + Style.BRIGHT if ev['action'] == 'SELL' else
                        Fore.MAGENTA if ev['action'] == 'REDUCE' else
                        Fore.YELLOW if ev['action'] == 'REVIEW' else
                        Fore.GREEN)

        fmt = (lambda x: f"${x:,.4f}") if entry_price < 1 else (lambda x: f"${x:,.2f}")

        print(f"\n  {Style.BRIGHT}{pos['symbol']}{Style.RESET_ALL}  "
              f"{action_color}[{ev['action']}]{Style.RESET_ALL}  "
              f"Urgency: {ev['urgency']}/100")
        print(f"    Amount   : {amount:.6f}")
        print(f"    Entry    : {fmt(entry_price)}  ({ev['days_held']:.0f}d ago)")
        print(f"    Current  : {fmt(current)}")
        print(f"    P&L      : {pnl_color}{pnl_usd:+.2f} USD ({pnl_pct:+.2f}%){Style.RESET_ALL}")
        print(f"    Score    : {_color_for_score(res['score'])}{res['score']:.1f}{Style.RESET_ALL}")
        for reason in ev['reasons']:
            print(f"      • {reason}")

    if total_value > 0:
        total_pnl = total_value - total_invested
        total_pnl_pct = (total_pnl / total_invested * 100) if total_invested else 0
        pnl_color = Fore.GREEN + Style.BRIGHT if total_pnl >= 0 else Fore.RED + Style.BRIGHT
        print(f"\n  {Style.BRIGHT}TOTAL{Style.RESET_ALL}")
        print(f"    Invested : ${total_invested:,.2f}")
        print(f"    Value    : ${total_value:,.2f}")
        print(f"    P&L      : {pnl_color}{total_pnl:+.2f} USD ({total_pnl_pct:+.2f}%){Style.RESET_ALL}")
    print()


def notify_position_exits(position_evaluations: List[dict]):
    """
    Send Telegram alerts for positions that need action (SELL/REDUCE/REVIEW).
    Uses cooldown so the same alert is not repeated every 30 minutes.
    """
    if not position_evaluations:
        return

    # Only alert on real action signals with meaningful urgency
    candidates = [
        e for e in position_evaluations
        if e['evaluation']['action'] in ('SELL', 'REDUCE', 'REVIEW')
        and e['evaluation']['urgency'] >= 50
    ]
    if not candidates:
        return

    # Deduplicate per (coin, action) combo
    needs_alert = []
    for e in candidates:
        pos = e['position']
        ev = e['evaluation']
        # Use urgency as the "score" for dedup so re-alert triggers if urgency rises
        alert_type = f"exit_{ev['action'].lower()}"
        if _should_alert(pos['coin_id'], ev['urgency'], alert_type=alert_type):
            needs_alert.append(e)

    if not needs_alert:
        return

    beep_alert()

    if not config.ENABLE_TELEGRAM:
        return

    msg_lines = [f"⚠️ *POSITION ALERTS* ({len(needs_alert)})", ""]
    for e in needs_alert:
        pos = e['position']
        ev = e['evaluation']
        symbol = pos['symbol']
        action_emoji = {'SELL': '🔴', 'REDUCE': '🟠', 'REVIEW': '🟡'}.get(ev['action'], '⚪')

        entry_price = float(pos.get('entry_price') or 0)
        pnl_emoji = "📈" if ev['pnl_pct'] >= 0 else "📉"

        msg_lines.append(f"{action_emoji} *{symbol}* — {ev['action']}")
        msg_lines.append(f"  {pnl_emoji} P&L: `{ev['pnl_pct']:+.2f}%` "
                         f"(`${ev['pnl_usd']:+,.2f}`)")
        # Top reason only (keep message short)
        if ev['reasons']:
            msg_lines.append(f"  • {ev['reasons'][0]}")
        msg_lines.append(f"  📊 [Chart]({_tradingview_link(symbol)})")
        msg_lines.append("")

        alert_type = f"exit_{ev['action'].lower()}"
        _mark_alerted(pos['coin_id'], ev['urgency'], alert_type=alert_type)

    msg_lines.append(f"_Cooldown: {config.ALERT_COOLDOWN_HOURS}h before re-alert._")
    msg_lines.append("_⚠️ Verify before selling. Not financial advice._")
    send_telegram("\n".join(msg_lines))


def notify_strong_buys(results: List[dict]):
    """
    Dispatch alerts for strong-buy signals, with deduplication.
    Only alerts a coin if:
      - First time seeing it as STRONG BUY, OR
      - Score changed significantly since last alert, OR
      - Cooldown period passed
    """
    strong_buys = [r for r in results if r['score'] >= config.BUY_SCORE_STRONG]
    if not strong_buys:
        return

    # Deduplicate: only alert for coins we haven't recently alerted on
    to_alert = [
        r for r in strong_buys
        if _should_alert(r['coin_id'], r['score'], alert_type='strong_buy')
    ]

    if not to_alert:
        # All coins are still on cooldown - quiet pass
        return

    beep_alert()

    if config.ENABLE_TELEGRAM:
        msg_lines = [f"🚨 *STRONG BUY* — {len(to_alert)} coin(s)", ""]

        for r in to_alert:
            symbol = r['symbol']
            price_fmt = f"${r['price']:,.4f}" if r['price'] < 1 else f"${r['price']:,.2f}"

            # Backtest verdict tag - tells user if this signal is historically reliable
            verdict_emoji, verdict_label = _verdict_tag(symbol)

            msg_lines.append(f"{verdict_emoji} *{symbol}* — `${r['price']:.4g}` (Score {r['score']:.0f})")
            if verdict_label:
                msg_lines.append(f"  _{verdict_label}_")

            # Position sizing - the only number the user really needs
            sizing = r.get('sizing')
            if sizing:
                amount = sizing['suggested_usd'] / r['price'] if r['price'] else 0
                msg_lines.append(f"  💰 Buy ~`${sizing['suggested_usd']:.0f}` "
                                 f"(`{amount:.4g}` {symbol})")

            # Direct TradingView chart link
            msg_lines.append(f"  📊 [View chart]({_tradingview_link(symbol)})")
            msg_lines.append("")

            # Mark this coin as alerted so we don't spam
            _mark_alerted(r['coin_id'], r['score'], alert_type='strong_buy')

        msg_lines.append(f"_Cooldown: {config.ALERT_COOLDOWN_HOURS}h before re-alert._")
        msg_lines.append("_⚠️ Not financial advice. DYOR._")
        send_telegram("\n".join(msg_lines))
