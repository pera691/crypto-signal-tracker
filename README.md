# Crypto Signal Tracker v2.0

Professional multi-indicator crypto buy/sell signal tracker with **14 indicators**, weighted composite scoring, ATR-based trade levels, half-Kelly position sizing, and alt-season detection.

**⚠️ Disclaimer:** This is an analytical tool, NOT financial advice. Crypto is highly volatile and you can lose your money. Use at your own risk.

## Features

- **14 technical indicators** (Mayer, RSI, StochRSI, Williams %R, MACD, ADX, ATR, Bollinger, Pi Cycle, 200w MA, SMA crosses, momentum, volume, F&G)
- **Composite 0-100 buy score** with weighted blending
- **RSI divergence detection** (bullish/bearish reversal signals)
- **ATR-based trade levels**: Entry, Stop Loss, TP1/TP2/TP3 with R:R ratios
- **Half-Kelly position sizing** based on score + 2% risk per trade
- **Alt-season detection** via BTC dominance
- **Multi-source data**: Binance (primary, fast) + CoinGecko (ATH, dominance, F&G)
- **Disk caching** so the same data isn't re-fetched (4h TTL for daily candles)
- **Telegram notifications** with full trade levels
- **Sound alerts** + sparkline price charts in console

## Indicators & Weights

| Category | Indicator | Weight | What it measures |
|----------|-----------|-------:|------------------|
| **Cycle/Value** | Mayer Multiple | 15% | Price vs 200-day SMA |
| | ATH Distance | 12% | % below all-time high |
| | Pi Cycle | 4% | BTC cycle position (top/bottom) |
| | 200-week MA | 4% | Macro cycle position |
| **Momentum** | RSI (14) | 12% | Standard oscillator |
| | Stoch RSI | 7% | Faster RSI variant |
| | Williams %R | 4% | Oversold confirmation |
| | 30d Momentum | 5% | Mean reversion |
| **Trend** | SMA Position | 8% | Vs 50/200 SMA |
| | MACD | 6% | Trend strength |
| | ADX | 5% | Directional strength |
| **Volatility** | Bollinger Pos | 7% | Position in 20d band |
| **Sentiment** | Fear & Greed | 7% | Market sentiment |
| | Volume Trend | 4% | 7d vs 30d volume |

Score → Signal:
- **75-100** = STRONG BUY (audible alert + Telegram)
- **60-74** = BUY
- **45-59** = ACCUMULATE / DCA
- **35-44** = HOLD
- **25-34** = REDUCE
- **< 25** = SELL / WAIT

RSI divergence adds ±5 to score.

## Setup

```powershell
# 1. Install dependencies
py -m pip install -r requirements.txt

# 2. Telegram setup (optional but recommended)
#    First, create a bot via @BotFather on Telegram
#    Then edit .env and paste your TELEGRAM_BOT_TOKEN
#    Then run:
py setup_telegram.py
#    (it will guide you through getting your chat_id)
```

## Usage

```powershell
# Run once and exit (use this first to verify setup)
py main.py --once

# Run continuously (default: every 30 minutes)
py main.py

# Set your portfolio size for accurate position sizing
py main.py --portfolio 270

# Only track tier-1 blue chips (BTC, ETH)
py main.py --tier 1

# Custom interval
py main.py --interval 15
```

## Output sections

1. **Market context**: Global market cap, BTC dominance, Fear & Greed, alt-season phase
2. **Signal table**: All coins ranked by score with all key indicators + sparkline
3. **Trade suggestions**: For each strong candidate: Entry/SL/TP1/TP2/TP3, R:R, position size
4. **Top 3 breakdown**: Per-indicator bars showing what's driving the score
5. **Alerts**: Prominent STRONG BUY callouts + sound + Telegram message

## Files

- `signals.log` - human-readable log (one line per coin per cycle)
- `history.json` - full JSON history (last 1000 cycles, for analysis)
- `cache.json` - cached API responses (auto-managed)
- `.env` - your Telegram credentials (DO NOT commit)

## Project structure

```
alt/
├── main.py             # Entry point, orchestration
├── config.py           # Settings, weights, coin list
├── cache.py            # Disk cache with TTL
├── fetcher.py          # Binance + CoinGecko data fetcher
├── indicators.py       # All 14 technical formulas
├── scorer.py           # Per-indicator + composite scoring
├── analyzer.py         # Trade levels, position sizing, alt-season
├── notifier.py         # Console, log, Telegram, sound
├── setup_telegram.py   # Helper to configure Telegram chat_id
├── requirements.txt
└── .env / .env.example
```

## Key formulas

| Indicator | Formula |
|-----------|---------|
| Mayer Multiple | `Price / SMA(200)` |
| RSI | Wilder's smoothing of avg gain/loss ratio |
| Stoch RSI | Stochastic formula applied to RSI series |
| Bollinger Bands | `SMA(20) ± 2 * stdev` |
| MACD | `EMA(12) - EMA(26)`, signal = `EMA(9)` of MACD |
| ATR | Wilder smoothed avg of True Range |
| ADX | Wilder smoothed DX from +DI/-DI |
| Williams %R | `-100 * (HighN - Close) / (HighN - LowN)` |
| Pi Cycle | `SMA(111) / (SMA(350) * 2)` |
| Stop Loss | `Entry - 2 * ATR` |
| Take Profit | `Entry + N * ATR` (N=3, 6, 10) |
| Kelly | `(b*p - q) / b`, halved for safety |

## Why Binance + caching?

- CoinGecko free tier ≈ 30 calls/min (very strict)
- Binance public API ≈ 1200 weight/min (effectively unlimited for our use)
- Daily OHLCV data only changes once per day, so 4h cache TTL = 0 wasted calls
- Result: 10 coins fully analyzed in <10 seconds, no rate limits ever

## Limitations

- All indicators are lagging by nature - they describe the past
- A high buy score = many signals agree this is a discount, NOT a guarantee
- Past performance ≠ future returns
- ATR-based stops assume current volatility persists
- Position sizing assumes you can place exact-amount orders (some exchanges have minimums)
