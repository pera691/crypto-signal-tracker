"""
Composite buy/sell scoring system.

Each indicator is mapped to a 0-100 score where 100 = strongest buy signal.
Final score is the weighted average (weights defined in config.py).
"""
from typing import Optional

import config


# ---------------------------------------------------------------------------
# Individual sub-scores - all return 0-100 where higher = stronger buy signal
# ---------------------------------------------------------------------------

def score_mayer(mm: Optional[float]) -> float:
    """Mayer Multiple: < 0.8 historically marks BTC bottoms."""
    if mm is None:
        return 50.0
    if mm < 0.7:   return 100.0
    if mm < 0.85:  return 90.0
    if mm < 1.0:   return 75.0
    if mm < 1.2:   return 60.0
    if mm < 1.5:   return 45.0
    if mm < 2.0:   return 25.0
    if mm < 2.4:   return 10.0
    return 0.0


def score_rsi(rsi_val: Optional[float]) -> float:
    """RSI: lower = more oversold = better buy."""
    if rsi_val is None:
        return 50.0
    if rsi_val < 20:  return 100.0
    if rsi_val < 30:  return 90.0
    if rsi_val < 40:  return 70.0
    if rsi_val < 50:  return 55.0
    if rsi_val < 60:  return 45.0
    if rsi_val < 70:  return 30.0
    if rsi_val < 80:  return 15.0
    return 5.0


def score_ath_distance(distance: Optional[float]) -> float:
    """Distance from ATH (negative). More negative = bigger discount = better."""
    if distance is None:
        return 50.0
    if distance < -80:  return 100.0
    if distance < -65:  return 90.0
    if distance < -50:  return 75.0
    if distance < -35:  return 60.0
    if distance < -20:  return 45.0
    if distance < -10:  return 30.0
    if distance < 0:    return 20.0
    return 10.0


def score_fear_greed(fg: Optional[int]) -> float:
    """Crypto Fear & Greed: lower = more fear = better entry."""
    if fg is None:
        return 50.0
    if fg < 15:  return 100.0
    if fg < 25:  return 90.0
    if fg < 35:  return 75.0
    if fg < 45:  return 60.0
    if fg < 55:  return 50.0
    if fg < 65:  return 40.0
    if fg < 75:  return 25.0
    if fg < 85:  return 10.0
    return 0.0


def score_bollinger(pos: Optional[float]) -> float:
    """Closer to lower band = better buy. pos: 0=lower, 1=upper."""
    if pos is None:
        return 50.0
    return float((1.0 - pos) * 100.0)


def score_sma_position(current: float, sma_50: Optional[float],
                       sma_200: Optional[float]) -> float:
    """
    Position vs key SMAs.
    Best buys: price below 200 SMA after extended downtrend (capitulation).
    """
    if sma_50 is None or sma_200 is None:
        return 50.0

    below_50 = current < sma_50
    below_200 = current < sma_200
    death_cross = sma_50 < sma_200  # bearish trend

    if below_200 and death_cross:
        return 80.0      # deep value zone
    if below_200 and not death_cross:
        return 70.0      # pullback in bull market
    if below_50 and not below_200:
        return 60.0      # minor dip
    if not below_50 and not below_200:
        return 35.0      # above both, less attractive
    return 50.0


def score_macd(macd_data) -> float:
    """MACD: positive histogram with bullish crossover = strong buy signal."""
    if macd_data is None:
        return 50.0
    macd_line, signal_line, histogram = macd_data
    if histogram > 0 and macd_line > signal_line:
        return 70.0      # bullish
    if histogram < 0 and macd_line < signal_line:
        # Bearish but watch for reversal
        if abs(histogram) > abs(macd_line) * 0.5:
            return 60.0  # possible reversal forming
        return 35.0
    return 50.0


def score_volume(ratio: Optional[float]) -> float:
    """Volume sweet spot: 1.2-1.8x avg = healthy interest."""
    if ratio is None:
        return 50.0
    if ratio < 0.5:  return 30.0  # dead market
    if ratio < 0.8:  return 45.0
    if ratio < 1.2:  return 60.0
    if ratio < 1.5:  return 75.0
    if ratio < 2.0:  return 80.0
    return 60.0  # extreme volume could indicate top


def score_momentum(mom_30d: Optional[float]) -> float:
    """30-day momentum: deeply negative = mean reversion opportunity."""
    if mom_30d is None:
        return 50.0
    if mom_30d < -40:  return 90.0
    if mom_30d < -25:  return 75.0
    if mom_30d < -10:  return 60.0
    if mom_30d < 10:   return 50.0
    if mom_30d < 25:   return 40.0
    if mom_30d < 50:   return 25.0
    return 15.0


def score_stoch_rsi(val: Optional[float]) -> float:
    """Stochastic RSI: similar to RSI but more sensitive."""
    if val is None:
        return 50.0
    if val < 10:   return 100.0
    if val < 20:   return 90.0
    if val < 30:   return 75.0
    if val < 50:   return 55.0
    if val < 70:   return 40.0
    if val < 80:   return 25.0
    if val < 90:   return 15.0
    return 5.0


def score_williams_r(val: Optional[float]) -> float:
    """Williams %R: -100 oversold, 0 overbought."""
    if val is None:
        return 50.0
    if val < -90:  return 100.0
    if val < -80:  return 85.0
    if val < -60:  return 65.0
    if val < -40:  return 50.0
    if val < -20:  return 30.0
    return 15.0


def score_pi_cycle(pi: Optional[dict]) -> float:
    """Pi Cycle ratio: lower = further from top, better for buying."""
    if not pi:
        return 50.0
    ratio = pi.get('ratio', 0.5)
    # Ratio interpretation:
    # > 1.0 = top triggered (sell)
    # 0.7-1.0 = approaching top
    # 0.5-0.7 = mid-cycle
    # < 0.5 = early/accumulation
    if ratio < 0.4:  return 90.0
    if ratio < 0.55: return 75.0
    if ratio < 0.7:  return 60.0
    if ratio < 0.85: return 40.0
    if ratio < 1.0:  return 20.0
    return 5.0


def score_weekly_ma(wma: Optional[dict]) -> float:
    """Distance from 200-week SMA. Below = deep value."""
    if not wma:
        return 50.0
    dist = wma.get('distance_pct', 0)
    if dist < -30:   return 100.0  # Far below 200w (extreme)
    if dist < -10:   return 90.0
    if dist < 0:     return 75.0   # Below 200w (rare for BTC)
    if dist < 25:    return 60.0
    if dist < 75:    return 45.0
    if dist < 150:   return 30.0
    return 15.0


def score_adx(val: Optional[float]) -> float:
    """ADX measures TREND STRENGTH. For mean-reversion buys we prefer LOW ADX.
    But during downtrend, very high ADX = capitulation phase = potential buy.
    Bell curve: low and very high both useful, middle (ranging) least useful."""
    if val is None:
        return 50.0
    if val < 15:   return 50.0  # No trend, neutral
    if val < 25:   return 55.0
    if val < 35:   return 65.0  # Healthy trend
    if val < 50:   return 70.0  # Strong trend
    return 60.0  # Very strong (could be exhaustion either way)


# ---------------------------------------------------------------------------
# Composite
# ---------------------------------------------------------------------------

def calculate_buy_score(indicators: dict, fear_greed: Optional[int]) -> dict:
    """Calculate composite 0-100 buy score with breakdown."""
    current_price = indicators.get('current_price', 0)
    scores = {
        'mayer_multiple': score_mayer(indicators.get('mayer_multiple')),
        'rsi':            score_rsi(indicators.get('rsi_14')),
        'stoch_rsi':      score_stoch_rsi(indicators.get('stoch_rsi')),
        'williams_r':     score_williams_r(indicators.get('williams_r')),
        'ath_distance':   score_ath_distance(indicators.get('ath_distance_pct')),
        'fear_greed':     score_fear_greed(fear_greed),
        'bollinger':      score_bollinger(indicators.get('bollinger_pos')),
        'sma_position':   score_sma_position(
            current_price,
            indicators.get('sma_50'),
            indicators.get('sma_200'),
        ),
        'macd':           score_macd(indicators.get('macd')),
        'adx':            score_adx(indicators.get('adx')),
        'pi_cycle':       score_pi_cycle(indicators.get('pi_cycle')),
        'weekly_ma':      score_weekly_ma(indicators.get('weekly_ma')),
        'volume_trend':   score_volume(indicators.get('volume_ratio')),
        'momentum':       score_momentum(indicators.get('momentum_30d')),
    }

    # Apply divergence bonus/penalty (max +/- 5 points)
    divergence = indicators.get('rsi_divergence')
    weighted = sum(scores[k] * config.WEIGHTS[k] for k in scores if k in config.WEIGHTS) / 100.0
    if divergence == 'bullish':
        weighted = min(100, weighted + 5)
    elif divergence == 'bearish':
        weighted = max(0, weighted - 5)

    return {
        'total_score':    round(weighted, 2),
        'components':     {k: round(v, 1) for k, v in scores.items()},
        'divergence':     divergence,
        'recommendation': get_recommendation(weighted),
    }


def get_recommendation(score: float) -> str:
    """Convert composite score to human-readable signal."""
    if score >= config.BUY_SCORE_STRONG:    return "STRONG BUY"
    if score >= config.BUY_SCORE_MODERATE:  return "BUY"
    if score >= 45:                          return "ACCUMULATE / DCA"
    if score >= 35:                          return "HOLD"
    if score >= config.SELL_SCORE_STRONG:    return "REDUCE"
    return "SELL / WAIT"
