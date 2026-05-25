"""
Technical indicators / mathematical formulas for crypto analysis.

Each function takes price/volume arrays and returns a numeric indicator.
All formulas follow standard TA definitions used by traders.
"""
from typing import List, Optional, Tuple
import numpy as np


# ---------------------------------------------------------------------------
# Moving Averages
# ---------------------------------------------------------------------------

def sma(prices: List[float], period: int) -> Optional[float]:
    """Simple Moving Average over the last `period` data points."""
    if not prices or len(prices) < period:
        return None
    return float(np.mean(prices[-period:]))


def ema(prices: List[float], period: int) -> Optional[float]:
    """Exponential Moving Average (recursive formula, gives weight to recent)."""
    if not prices or len(prices) < period:
        return None
    alpha = 2.0 / (period + 1)
    arr = np.asarray(prices, dtype=float)
    e = arr[0]
    for v in arr[1:]:
        e = alpha * v + (1 - alpha) * e
    return float(e)


def ema_series(prices: List[float], period: int) -> np.ndarray:
    """Full EMA series (needed for MACD)."""
    arr = np.asarray(prices, dtype=float)
    alpha = 2.0 / (period + 1)
    out = np.zeros_like(arr)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1 - alpha) * out[i - 1]
    return out


# ---------------------------------------------------------------------------
# Mayer Multiple - cycle position vs 200d SMA
# ---------------------------------------------------------------------------

def mayer_multiple(current_price: float, sma_200: Optional[float]) -> Optional[float]:
    """
    Mayer Multiple = Price / 200-day SMA
    Classic Bitcoin cycle indicator:
      < 0.8 = extremely undervalued (historical bottoms)
      1.0   = fair value
      > 2.4 = extreme top zone
    """
    if sma_200 is None or sma_200 <= 0:
        return None
    return float(current_price / sma_200)


# ---------------------------------------------------------------------------
# RSI - Relative Strength Index (Wilder's smoothing)
# ---------------------------------------------------------------------------

def rsi(prices: List[float], period: int = 14) -> Optional[float]:
    """
    RSI 0-100:
      < 30 = oversold (potential buy)
      > 70 = overbought (potential sell)
    """
    if not prices or len(prices) < period + 1:
        return None
    deltas = np.diff(np.asarray(prices, dtype=float))
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    # Wilder's smoothing for remaining values
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - (100 / (1 + rs)))


# ---------------------------------------------------------------------------
# Bollinger Bands
# ---------------------------------------------------------------------------

def bollinger_bands(prices: List[float], period: int = 20, num_std: float = 2.0
                    ) -> Optional[Tuple[float, float, float]]:
    """Returns (upper, middle, lower) bands."""
    if not prices or len(prices) < period:
        return None
    recent = np.asarray(prices[-period:], dtype=float)
    middle = float(np.mean(recent))
    std = float(np.std(recent))
    return middle + num_std * std, middle, middle - num_std * std


def bollinger_position(current: float, bands: Optional[Tuple[float, float, float]]) -> Optional[float]:
    """0 = at lower band (oversold), 1 = at upper band (overbought)."""
    if bands is None:
        return None
    upper, _, lower = bands
    if upper == lower:
        return 0.5
    return float(np.clip((current - lower) / (upper - lower), 0.0, 1.0))


# ---------------------------------------------------------------------------
# MACD - Moving Average Convergence Divergence
# ---------------------------------------------------------------------------

def macd(prices: List[float], fast: int = 12, slow: int = 26, signal: int = 9
         ) -> Optional[Tuple[float, float, float]]:
    """
    Returns (macd_line, signal_line, histogram).
    Histogram > 0 = bullish; bullish crossovers = buy signal.
    """
    if not prices or len(prices) < slow + signal:
        return None
    fast_ema = ema_series(prices, fast)
    slow_ema = ema_series(prices, slow)
    macd_line = fast_ema - slow_ema
    signal_line = ema_series(macd_line.tolist(), signal)
    histogram = macd_line - signal_line
    return float(macd_line[-1]), float(signal_line[-1]), float(histogram[-1])


# ---------------------------------------------------------------------------
# ATH Distance
# ---------------------------------------------------------------------------

def ath_distance(current: float, ath: float) -> float:
    """Percentage distance from all-time high (negative = below ATH)."""
    if ath <= 0:
        return 0.0
    return float((current - ath) / ath * 100)


# ---------------------------------------------------------------------------
# Stochastic Oscillator
# ---------------------------------------------------------------------------

def stochastic(prices: List[float], period: int = 14) -> Optional[float]:
    """%K oscillator. < 20 = oversold, > 80 = overbought."""
    if not prices or len(prices) < period:
        return None
    window = prices[-period:]
    high = max(window)
    low = min(window)
    if high == low:
        return 50.0
    return float((prices[-1] - low) / (high - low) * 100)


# ---------------------------------------------------------------------------
# Volume & Momentum
# ---------------------------------------------------------------------------

def volume_trend(volumes: List[float], short: int = 7, long: int = 30) -> Optional[float]:
    """Ratio of short-term avg volume to long-term avg volume."""
    if not volumes or len(volumes) < long:
        return None
    short_avg = float(np.mean(volumes[-short:]))
    long_avg = float(np.mean(volumes[-long:]))
    if long_avg == 0:
        return None
    return short_avg / long_avg


def momentum(prices: List[float], period: int = 30) -> Optional[float]:
    """% change over `period` days."""
    if not prices or len(prices) < period + 1:
        return None
    past = prices[-period - 1]
    if past == 0:
        return None
    return float((prices[-1] - past) / past * 100)


def price_position_in_range(prices: List[float], period: int = 90) -> Optional[float]:
    """Where is current price in the N-day high/low range? 0=bottom, 1=top."""
    if not prices or len(prices) < period:
        return None
    window = prices[-period:]
    high = max(window)
    low = min(window)
    if high == low:
        return 0.5
    return float((prices[-1] - low) / (high - low))


# ---------------------------------------------------------------------------
# Stochastic RSI (StochRSI) - more sensitive than regular RSI
# ---------------------------------------------------------------------------

def stoch_rsi(prices: List[float], rsi_period: int = 14, stoch_period: int = 14
              ) -> Optional[float]:
    """
    Stochastic RSI 0-100.
    Apply Stochastic formula to RSI values instead of price.
    < 20 = oversold, > 80 = overbought (faster signal than regular RSI).
    """
    if not prices or len(prices) < rsi_period + stoch_period + 1:
        return None

    # Calculate RSI series
    deltas = np.diff(np.asarray(prices, dtype=float))
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    rsi_values = []
    avg_gain = float(np.mean(gains[:rsi_period]))
    avg_loss = float(np.mean(losses[:rsi_period]))
    for i in range(rsi_period, len(deltas)):
        avg_gain = (avg_gain * (rsi_period - 1) + gains[i]) / rsi_period
        avg_loss = (avg_loss * (rsi_period - 1) + losses[i]) / rsi_period
        if avg_loss == 0:
            rsi_values.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi_values.append(100 - 100 / (1 + rs))

    if len(rsi_values) < stoch_period:
        return None

    recent = rsi_values[-stoch_period:]
    rsi_high = max(recent)
    rsi_low = min(recent)
    if rsi_high == rsi_low:
        return 50.0
    return float((rsi_values[-1] - rsi_low) / (rsi_high - rsi_low) * 100)


# ---------------------------------------------------------------------------
# ATR - Average True Range (for stop-loss sizing)
# ---------------------------------------------------------------------------

def atr(highs: List[float], lows: List[float], closes: List[float],
        period: int = 14) -> Optional[float]:
    """
    Average True Range over `period` days.
    Used to set stop-loss distance based on actual volatility.
    """
    if not highs or len(highs) < period + 1 or len(lows) != len(highs) or len(closes) != len(highs):
        return None

    true_ranges = []
    for i in range(1, len(highs)):
        h_l = highs[i] - lows[i]
        h_c = abs(highs[i] - closes[i - 1])
        l_c = abs(lows[i] - closes[i - 1])
        true_ranges.append(max(h_l, h_c, l_c))

    if len(true_ranges) < period:
        return None

    # Wilder's smoothing
    atr_val = float(np.mean(true_ranges[:period]))
    for tr in true_ranges[period:]:
        atr_val = (atr_val * (period - 1) + tr) / period
    return atr_val


# ---------------------------------------------------------------------------
# ADX - Average Directional Index (trend strength, NOT direction)
# ---------------------------------------------------------------------------

def adx(highs: List[float], lows: List[float], closes: List[float],
        period: int = 14) -> Optional[float]:
    """
    ADX 0-100. Measures STRENGTH of trend regardless of direction.
      < 20 = no trend (ranging)
      20-40 = moderate trend
      > 40 = strong trend
      > 50 = very strong trend
    """
    if not highs or len(highs) < period * 2 + 1:
        return None

    n = len(highs)
    plus_dm = []
    minus_dm = []
    true_ranges = []

    for i in range(1, n):
        up = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up if (up > down and up > 0) else 0.0)
        minus_dm.append(down if (down > up and down > 0) else 0.0)
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        true_ranges.append(tr)

    if len(true_ranges) < period:
        return None

    # Wilder smoothing of TR, +DM, -DM
    def _wilder_smooth(values, p):
        s = sum(values[:p])
        out = [s]
        for v in values[p:]:
            s = s - s / p + v
            out.append(s)
        return out

    tr_smooth = _wilder_smooth(true_ranges, period)
    plus_smooth = _wilder_smooth(plus_dm, period)
    minus_smooth = _wilder_smooth(minus_dm, period)

    dx_values = []
    for i in range(len(tr_smooth)):
        if tr_smooth[i] == 0:
            continue
        plus_di = 100 * plus_smooth[i] / tr_smooth[i]
        minus_di = 100 * minus_smooth[i] / tr_smooth[i]
        di_sum = plus_di + minus_di
        if di_sum == 0:
            continue
        dx = 100 * abs(plus_di - minus_di) / di_sum
        dx_values.append(dx)

    if len(dx_values) < period:
        return None

    # Final ADX = Wilder smoothed DX
    adx_val = float(np.mean(dx_values[:period]))
    for dx in dx_values[period:]:
        adx_val = (adx_val * (period - 1) + dx) / period
    return adx_val


# ---------------------------------------------------------------------------
# Williams %R - oversold confirmation
# ---------------------------------------------------------------------------

def williams_r(highs: List[float], lows: List[float], closes: List[float],
               period: int = 14) -> Optional[float]:
    """
    Williams %R: -100 to 0
      < -80 = oversold (buy)
      > -20 = overbought (sell)
    """
    if not highs or len(highs) < period:
        return None
    recent_high = max(highs[-period:])
    recent_low = min(lows[-period:])
    if recent_high == recent_low:
        return -50.0
    return float(-100 * (recent_high - closes[-1]) / (recent_high - recent_low))


# ---------------------------------------------------------------------------
# Pi Cycle indicator - BTC cycle position
# ---------------------------------------------------------------------------

def pi_cycle_signal(prices: List[float]) -> Optional[dict]:
    """
    Pi Cycle Top: 111-day SMA crossing above 350-day SMA * 2 = TOP signal.
    We return ratio of (sma_111) to (sma_350 * 2):
      > 1.0  = TOP signal triggered
      0.5-1.0 = approaching top
      < 0.5 = far from top
    Inverse: low ratio = potentially close to bottom of cycle.
    """
    if not prices or len(prices) < 350:
        return None
    sma_111 = sma(prices, 111)
    sma_350 = sma(prices, 350)
    if sma_111 is None or sma_350 is None or sma_350 == 0:
        return None
    ratio = sma_111 / (sma_350 * 2)
    return {
        'sma_111': sma_111,
        'sma_350_x2': sma_350 * 2,
        'ratio': ratio,
        'top_triggered': ratio >= 1.0,
    }


# ---------------------------------------------------------------------------
# 200-week MA (BTC macro cycle bottom indicator)
# ---------------------------------------------------------------------------

def weekly_ma_distance(weekly_prices: List[float], current_price: float,
                       period: int = 200) -> Optional[dict]:
    """
    Distance from 200-week SMA. Historically BTC rarely closes below this.
    Negative distance = below 200w SMA (deep value zone).
    """
    if not weekly_prices or len(weekly_prices) < period:
        # Fall back to whatever period we have
        if not weekly_prices:
            return None
        period = len(weekly_prices)
    ma = float(np.mean(weekly_prices[-period:]))
    if ma == 0:
        return None
    return {
        'ma': ma,
        'distance_pct': (current_price - ma) / ma * 100,
        'period_actual': period,
    }


# ---------------------------------------------------------------------------
# RSI Divergence - leading reversal signal
# ---------------------------------------------------------------------------

def rsi_divergence(prices: List[float], lookback: int = 30) -> Optional[str]:
    """
    Detect bullish/bearish divergence between price and RSI in last `lookback` days.
    Bullish: price makes lower low but RSI makes higher low (reversal up).
    Bearish: price makes higher high but RSI makes lower high (reversal down).
    Returns: 'bullish', 'bearish', 'none', or None.
    """
    if not prices or len(prices) < lookback + 15:
        return None

    # Compute RSI for each point in the window
    rsi_series = []
    for end in range(15, len(prices)):
        rsi_val = rsi(prices[:end + 1], 14)
        if rsi_val is not None:
            rsi_series.append(rsi_val)

    if len(rsi_series) < lookback:
        return None

    window_prices = prices[-lookback:]
    window_rsi = rsi_series[-lookback:]

    # Find local lows and highs (simple peak detection)
    mid = lookback // 2
    first_half_low_idx = window_prices.index(min(window_prices[:mid]))
    second_half_low_idx = mid + window_prices[mid:].index(min(window_prices[mid:]))
    first_half_high_idx = window_prices.index(max(window_prices[:mid]))
    second_half_high_idx = mid + window_prices[mid:].index(max(window_prices[mid:]))

    # Bullish divergence: lower low in price, higher low in RSI
    if (window_prices[second_half_low_idx] < window_prices[first_half_low_idx]
            and window_rsi[second_half_low_idx] > window_rsi[first_half_low_idx]):
        return 'bullish'

    # Bearish divergence: higher high in price, lower high in RSI
    if (window_prices[second_half_high_idx] > window_prices[first_half_high_idx]
            and window_rsi[second_half_high_idx] < window_rsi[first_half_high_idx]):
        return 'bearish'

    return 'none'


# ---------------------------------------------------------------------------
# Trend detection: golden / death cross
# ---------------------------------------------------------------------------

def cross_status(sma_50: Optional[float], sma_200: Optional[float]) -> Optional[str]:
    """Return 'golden' if 50 SMA > 200 SMA (bullish), 'death' otherwise."""
    if sma_50 is None or sma_200 is None:
        return None
    return 'golden' if sma_50 > sma_200 else 'death'


# ---------------------------------------------------------------------------
# Sparkline - tiny price chart for console display
# ---------------------------------------------------------------------------

def sparkline(prices: List[float], width: int = 12) -> str:
    """Return a tiny unicode sparkline of the last `width` price points."""
    if not prices:
        return ""
    blocks = "▁▂▃▄▅▆▇█"
    recent = prices[-width:]
    lo = min(recent)
    hi = max(recent)
    if hi == lo:
        return blocks[3] * len(recent)
    return "".join(
        blocks[min(len(blocks) - 1, int((p - lo) / (hi - lo) * (len(blocks) - 1)))]
        for p in recent
    )


# ---------------------------------------------------------------------------
# Aggregate - calculate everything at once
# ---------------------------------------------------------------------------

def calculate_all(prices: List[float], volumes: List[float], highs: List[float],
                  lows: List[float], current_price: float, ath: float,
                  weekly_prices: Optional[List[float]] = None,
                  skip_divergence: bool = False) -> dict:
    """Compute every indicator and return as a single dict.

    Set skip_divergence=True for ~100x speedup during backtesting
    (rsi_divergence recomputes RSI in a loop which is O(N^2)).
    """
    sma_20 = sma(prices, 20)
    sma_50 = sma(prices, 50)
    sma_200 = sma(prices, 200)
    ema_21 = ema(prices, 21)

    bb = bollinger_bands(prices, 20, 2.0)
    macd_data = macd(prices)
    rsi_14 = rsi(prices, 14)

    return {
        # Moving averages
        'sma_20':            sma_20,
        'sma_50':            sma_50,
        'sma_200':           sma_200,
        'ema_21':            ema_21,
        'cross_status':      cross_status(sma_50, sma_200),

        # Cycle / valuation
        'mayer_multiple':    mayer_multiple(current_price, sma_200),
        'ath_distance_pct':  ath_distance(current_price, ath),
        'pi_cycle':          pi_cycle_signal(prices),
        'weekly_ma':         weekly_ma_distance(weekly_prices, current_price, 200) if weekly_prices else None,

        # Momentum oscillators
        'rsi_14':            rsi_14,
        'stoch_rsi':         stoch_rsi(prices, 14, 14),
        'williams_r':        williams_r(highs, lows, prices, 14),
        'stochastic_14':     stochastic(prices, 14),

        # Trend & volatility
        'bollinger':         bb,
        'bollinger_pos':     bollinger_position(current_price, bb),
        'macd':              macd_data,
        'atr':               atr(highs, lows, prices, 14),
        'adx':               adx(highs, lows, prices, 14),

        # Momentum / sentiment
        'volume_ratio':      volume_trend(volumes) if volumes else None,
        'momentum_7d':       momentum(prices, 7),
        'momentum_30d':      momentum(prices, 30),
        'momentum_90d':      momentum(prices, 90),
        'price_pos_90d':     price_position_in_range(prices, 90),
        'price_pos_365d':    price_position_in_range(prices, 365),

        # Divergences & visuals
        'rsi_divergence':    None if skip_divergence else rsi_divergence(prices, 30),
        'sparkline':         sparkline(prices, 14),
    }
