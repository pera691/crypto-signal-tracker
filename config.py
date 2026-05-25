"""
Configuration for the Crypto Signal Tracker.
Adjust coins, weights and thresholds here.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# === API CONFIGURATION ===
COINGECKO_API = "https://api.coingecko.com/api/v3"
FEAR_GREED_API = "https://api.alternative.me/fng/"
BINANCE_API = "https://api.binance.com"

# === COINS TO TRACK ===
# Format: coingecko_id -> {symbol, tier, risk}
# Tier 1 = blue chip, Tier 2 = solid alt, Tier 3 = speculative
COINS = {
    'bitcoin':                  {'symbol': 'BTC',  'tier': 1, 'risk': 'low'},
    'ethereum':                 {'symbol': 'ETH',  'tier': 1, 'risk': 'low'},
    'solana':                   {'symbol': 'SOL',  'tier': 2, 'risk': 'medium'},
    'ripple':                   {'symbol': 'XRP',  'tier': 2, 'risk': 'medium'},
    'cardano':                  {'symbol': 'ADA',  'tier': 2, 'risk': 'medium'},
    'avalanche-2':              {'symbol': 'AVAX', 'tier': 2, 'risk': 'medium'},
    'chainlink':                {'symbol': 'LINK', 'tier': 2, 'risk': 'medium'},
    'polkadot':                 {'symbol': 'DOT',  'tier': 3, 'risk': 'high'},
    'polygon-ecosystem-token':  {'symbol': 'POL',  'tier': 3, 'risk': 'high'},
    'litecoin':                 {'symbol': 'LTC',  'tier': 3, 'risk': 'medium'},
}

# Binance symbol mapping (coingecko_id -> Binance trading pair)
# Used for fast historical data fetching (much higher rate limits than CoinGecko)
BINANCE_SYMBOLS = {
    'bitcoin':                 'BTCUSDT',
    'ethereum':                'ETHUSDT',
    'solana':                  'SOLUSDT',
    'ripple':                  'XRPUSDT',
    'cardano':                 'ADAUSDT',
    'avalanche-2':             'AVAXUSDT',
    'chainlink':               'LINKUSDT',
    'polkadot':                'DOTUSDT',
    'polygon-ecosystem-token': 'POLUSDT',
    'litecoin':                'LTCUSDT',
}

# === SCORING WEIGHTS (must sum to 100) ===
# How much each indicator contributes to final buy score
WEIGHTS = {
    # Cycle / valuation (35%)
    'mayer_multiple':  15,  # Price vs 200-day SMA (Bitcoin cycle classic)
    'ath_distance':    12,  # How far below all-time high
    'weekly_ma':        4,  # Distance from 200-week SMA (macro bottom indicator)
    'pi_cycle':         4,  # Pi Cycle indicator (cycle position)

    # Momentum oscillators (28%)
    'rsi':             12,  # Relative Strength Index 14
    'stoch_rsi':        7,  # Stochastic RSI (faster than RSI)
    'williams_r':       4,  # Williams %R (oversold confirmation)
    'momentum':         5,  # 30-day price momentum

    # Trend / volatility (19%)
    'sma_position':     8,  # Price vs 50/200 SMA
    'macd':             6,  # MACD trend strength
    'adx':              5,  # Average Directional Index (trend strength)

    # Volatility position (7%)
    'bollinger':        7,  # Position in Bollinger bands

    # Sentiment & volume (11%)
    'fear_greed':       7,  # Market sentiment
    'volume_trend':     4,  # Volume confirmation
}

# === ALERT THRESHOLDS ===
BUY_SCORE_STRONG = 75      # >= 75 = STRONG BUY (loud alert)
BUY_SCORE_MODERATE = 60    # >= 60 = BUY
SELL_SCORE_STRONG = 25     # <= 25 = SELL

# === TRADING SUGGESTIONS ===
# Used by analyzer.py for stop-loss and take-profit suggestions
# Wider stops (3x ATR) work better in volatile crypto markets to avoid noise-stops
ATR_STOP_LOSS_MULT = 3.0     # Stop-loss = entry - 3*ATR
ATR_TAKE_PROFIT_1 = 2.0      # TP1 = entry + 2*ATR (R:R ~ 0.67, partial exit)
ATR_TAKE_PROFIT_2 = 4.0      # TP2 = entry + 4*ATR (R:R ~ 1.3)
ATR_TAKE_PROFIT_3 = 8.0      # TP3 = entry + 8*ATR (R:R ~ 2.7)
RISK_PER_TRADE_PCT = 2.0     # Risk 2% of portfolio per trade

# === RUN CONFIGURATION ===
CHECK_INTERVAL_MINUTES = 30   # How often to recheck
HISTORY_DAYS = 500            # Days of historical data to fetch (need 200+ for SMA)
RATE_LIMIT_DELAY = 0.3        # Binance is fast; small delay just to be nice
LOG_FILE = "signals.log"
HISTORY_FILE = "history.json"
CACHE_FILE = "cache.json"

# === NOTIFICATIONS ===
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
ENABLE_TELEGRAM = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
ENABLE_SOUND_ALERT = False    # set True if you want PC beep on strong buys
ENABLE_LOG_FILE = True
ENABLE_HISTORY_FILE = True

# === ALERT DEDUPLICATION ===
# Prevents spamming the same alert every 30 minutes for the same coin.
ALERT_COOLDOWN_HOURS = 6        # don't re-alert same coin within this many hours
ALERT_SCORE_THRESHOLD = 5       # unless score changed by this much (re-alert)
ALERT_STATE_FILE = "alert_state.json"
