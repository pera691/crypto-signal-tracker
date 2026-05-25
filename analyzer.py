"""
Trade suggestion engine - turns indicator data into actionable trade levels.

Uses ATR (Average True Range) for volatility-adjusted stop-loss and take-profit
levels. Uses Kelly Criterion (half-Kelly) for position sizing.

Also evaluates existing open positions and determines EXIT signals based on
indicator deterioration, overbought conditions, or holding-period limits.
"""
import time
from typing import Optional

import config


# ---------------------------------------------------------------------------
# Stop loss / take profit (ATR-based)
# ---------------------------------------------------------------------------

def trade_levels(entry: float, atr_value: Optional[float]) -> Optional[dict]:
    """
    Compute SL and TP levels based on ATR (volatility-adjusted).

    SL  = entry - 2 * ATR
    TP1 = entry + 3 * ATR  (R:R 1.5)
    TP2 = entry + 6 * ATR  (R:R 3)
    TP3 = entry + 10 * ATR (R:R 5)
    """
    if atr_value is None or atr_value <= 0 or entry <= 0:
        return None

    sl = entry - config.ATR_STOP_LOSS_MULT * atr_value
    tp1 = entry + config.ATR_TAKE_PROFIT_1 * atr_value
    tp2 = entry + config.ATR_TAKE_PROFIT_2 * atr_value
    tp3 = entry + config.ATR_TAKE_PROFIT_3 * atr_value

    risk = entry - sl
    reward_tp1 = tp1 - entry
    reward_tp2 = tp2 - entry

    return {
        'entry':     entry,
        'stop_loss': sl,
        'tp1':       tp1,
        'tp2':       tp2,
        'tp3':       tp3,
        'risk_pct':  risk / entry * 100 if entry else 0,
        'tp1_pct':   reward_tp1 / entry * 100 if entry else 0,
        'tp2_pct':   reward_tp2 / entry * 100 if entry else 0,
        'tp3_pct':   (tp3 - entry) / entry * 100 if entry else 0,
        'rr_tp1':    reward_tp1 / risk if risk > 0 else 0,
        'rr_tp2':    reward_tp2 / risk if risk > 0 else 0,
        'rr_tp3':    (tp3 - entry) / risk if risk > 0 else 0,
    }


# ---------------------------------------------------------------------------
# Position sizing (Kelly criterion + risk per trade)
# ---------------------------------------------------------------------------

def position_size_kelly(score: float, atr_value: Optional[float], entry: float,
                        portfolio_usd: float = 1000) -> Optional[dict]:
    """
    Compute position size using two methods:

    1. Risk-based: risk RISK_PER_TRADE_PCT of portfolio per trade
       size = (portfolio * risk_pct / 100) / (entry - stop_loss)

    2. Half-Kelly: f* = (b*p - q) / b, then divide by 2 to reduce volatility
       p estimated from score (score/100 used as approx probability)
       b = 3 (assume 3:1 R:R at TP2)
    """
    if atr_value is None or atr_value <= 0 or entry <= 0:
        return None

    sl = entry - config.ATR_STOP_LOSS_MULT * atr_value
    risk_per_unit = entry - sl
    if risk_per_unit <= 0:
        return None

    # 1) Risk-based sizing
    max_risk_usd = portfolio_usd * config.RISK_PER_TRADE_PCT / 100
    units_risk_based = max_risk_usd / risk_per_unit
    usd_risk_based = units_risk_based * entry

    # 2) Half-Kelly sizing using score as probability proxy
    p = max(0.40, min(0.70, score / 100))  # clamp to plausible range
    q = 1 - p
    b = 3.0
    kelly_fraction = (b * p - q) / b
    kelly_fraction = max(0, kelly_fraction) / 2  # half-Kelly
    usd_kelly = portfolio_usd * kelly_fraction

    # Take the smaller of the two for safety
    suggested_usd = min(usd_risk_based, usd_kelly) if kelly_fraction > 0 else usd_risk_based
    suggested_usd = min(suggested_usd, portfolio_usd)  # never exceed portfolio

    return {
        'portfolio_usd':    portfolio_usd,
        'risk_per_unit':    risk_per_unit,
        'max_risk_usd':     max_risk_usd,
        'risk_based_usd':   usd_risk_based,
        'half_kelly_pct':   kelly_fraction * 100,
        'half_kelly_usd':   usd_kelly,
        'suggested_usd':    suggested_usd,
        'suggested_units':  suggested_usd / entry,
    }


# ---------------------------------------------------------------------------
# Alt-season detection
# ---------------------------------------------------------------------------

def detect_alt_season(global_data: dict) -> dict:
    """
    Heuristic to determine if we're in alt-season.

    BTC.D < 45%   -> Strong alt season
    45% - 50%     -> Alts outperforming
    50% - 55%     -> Mixed
    55% - 60%     -> BTC dominance rising
    > 60%         -> BTC-only environment
    """
    if not global_data:
        return {'phase': 'unknown', 'btc_dominance': None, 'recommendation': ''}

    btc_dom = global_data.get('market_cap_percentage', {}).get('btc', 0) or 0

    if btc_dom < 45:
        phase = 'STRONG_ALT_SEASON'
        rec = 'Alts dominating. Tilt toward Tier 2/3 coins.'
    elif btc_dom < 50:
        phase = 'ALT_FAVORABLE'
        rec = 'Alts outperforming. Mix of BTC and alts works well.'
    elif btc_dom < 55:
        phase = 'MIXED'
        rec = 'Mixed market. BTC and select alts both viable.'
    elif btc_dom < 60:
        phase = 'BTC_FAVORABLE'
        rec = 'BTC strengthening. Lean toward BTC, avoid weak alts.'
    else:
        phase = 'BTC_ONLY'
        rec = 'Strong BTC dominance. Money fleeing alts; stay in BTC.'

    return {
        'phase':          phase,
        'btc_dominance':  btc_dom,
        'recommendation': rec,
    }


# ---------------------------------------------------------------------------
# Risk classification
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Position evaluation - decide whether to hold, reduce, or exit
# ---------------------------------------------------------------------------

# Thresholds for exit decisions
EXIT_SCORE_FLOOR = 35       # below this = hard exit signal
EXIT_RSI_CEILING = 75       # above this = overbought exit
EXIT_MAYER_CEILING = 2.0    # above this = extreme top
EXIT_PROFIT_LOCK_PCT = 80   # at +80% gain, lock in some profits
EXIT_MAX_HOLDING_DAYS = 180 # max holding period before forced review
EXIT_STOP_LOSS_PCT = -40    # if down 40%+, signal review

REDUCE_SCORE_BAND = (35, 50)   # score 35-50 = consider reducing
REDUCE_RSI_BAND = (65, 75)     # RSI 65-75 = elevated


def evaluate_position(position: dict, current_price: float, score: float,
                      indicators: dict) -> dict:
    """
    Decide what to do with an existing open position.

    Returns dict with:
      - action: 'HOLD' | 'REDUCE' | 'SELL' | 'REVIEW'
      - urgency: 0-100 (how strong the exit signal is)
      - reasons: list of strings explaining the decision
      - pnl_pct: current P&L percentage
      - days_held: days since entry
    """
    entry = float(position.get('entry_price') or 0)
    if entry <= 0:
        return {'action': 'HOLD', 'urgency': 0, 'reasons': ['no entry price'],
                'pnl_pct': 0, 'days_held': 0}

    pnl_pct = (current_price - entry) / entry * 100
    days_held = (time.time() - position.get('entry_ts', time.time())) / 86400

    rsi = indicators.get('rsi_14')
    stoch_rsi = indicators.get('stoch_rsi')
    mayer = indicators.get('mayer_multiple')
    williams = indicators.get('williams_r')
    divergence = indicators.get('rsi_divergence')

    reasons = []
    urgency = 0
    action = 'HOLD'

    # ===== HARD EXIT signals (full close) =====
    if score < EXIT_SCORE_FLOOR:
        reasons.append(f"Score collapsed to {score:.0f} (< {EXIT_SCORE_FLOOR})")
        urgency = max(urgency, 90)
        action = 'SELL'

    if rsi is not None and rsi > EXIT_RSI_CEILING:
        reasons.append(f"RSI overbought ({rsi:.0f} > {EXIT_RSI_CEILING})")
        urgency = max(urgency, 75)
        action = 'SELL'

    if mayer is not None and mayer > EXIT_MAYER_CEILING:
        reasons.append(f"Mayer {mayer:.2f} > {EXIT_MAYER_CEILING} (extreme top)")
        urgency = max(urgency, 90)
        action = 'SELL'

    if divergence == 'bearish':
        reasons.append("Bearish RSI divergence detected")
        urgency = max(urgency, 70)
        if action == 'HOLD':
            action = 'REDUCE'

    if stoch_rsi is not None and stoch_rsi > 90:
        reasons.append(f"StochRSI extreme ({stoch_rsi:.0f})")
        urgency = max(urgency, 65)
        if action == 'HOLD':
            action = 'REDUCE'

    # ===== PROFIT LOCK =====
    if pnl_pct >= EXIT_PROFIT_LOCK_PCT:
        reasons.append(f"Profit +{pnl_pct:.0f}% - lock in gains")
        urgency = max(urgency, 60)
        if action == 'HOLD':
            action = 'REDUCE'

    # ===== LOSS REVIEW =====
    if pnl_pct <= EXIT_STOP_LOSS_PCT:
        reasons.append(f"Drawdown {pnl_pct:.0f}% - review thesis")
        urgency = max(urgency, 70)
        if action == 'HOLD':
            action = 'REVIEW'

    # ===== TIME-BASED =====
    if days_held > EXIT_MAX_HOLDING_DAYS:
        reasons.append(f"Held {days_held:.0f} days - exceeds max holding")
        urgency = max(urgency, 50)
        if action == 'HOLD':
            action = 'REVIEW'

    # ===== SOFT signals (REDUCE) =====
    if action == 'HOLD':
        if REDUCE_SCORE_BAND[0] <= score < REDUCE_SCORE_BAND[1]:
            reasons.append(f"Score weakened ({score:.0f})")
            urgency = max(urgency, 40)
            action = 'REDUCE'
        elif rsi is not None and REDUCE_RSI_BAND[0] <= rsi < REDUCE_RSI_BAND[1]:
            reasons.append(f"RSI elevated ({rsi:.0f})")
            urgency = max(urgency, 35)
            action = 'REDUCE'

    if not reasons:
        reasons.append(f"All indicators healthy (score {score:.0f})")

    return {
        'action':    action,
        'urgency':   urgency,
        'reasons':   reasons,
        'pnl_pct':   pnl_pct,
        'pnl_usd':   (current_price - entry) * position.get('amount', 0),
        'days_held': days_held,
        'current_price': current_price,
        'entry_price':   entry,
    }


def risk_class(coin_info: dict, score: float, mayer: Optional[float],
               adx_value: Optional[float]) -> str:
    """
    Final risk label combining coin tier + signal strength + trend strength.
    """
    tier_risk = coin_info.get('risk', 'medium')

    # Very strong oversold + high score = lower risk entry
    if score >= 75 and mayer is not None and mayer < 0.85:
        if tier_risk == 'low':     return 'LOW'
        if tier_risk == 'medium':  return 'LOW-MED'
        return 'MEDIUM'

    if score >= 60:
        if tier_risk == 'low':     return 'LOW-MED'
        if tier_risk == 'medium':  return 'MEDIUM'
        return 'MED-HIGH'

    # Strong trend (ADX > 30) but low score = wait
    if adx_value is not None and adx_value > 30 and score < 50:
        return 'AVOID (strong adverse trend)'

    if tier_risk == 'low':     return 'MEDIUM'
    if tier_risk == 'medium':  return 'MED-HIGH'
    return 'HIGH'
