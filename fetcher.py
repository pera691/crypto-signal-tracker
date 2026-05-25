"""
Data fetching layer with multi-source fallback and disk caching.

Primary source: Binance public API (1200 weight/min, effectively unlimited).
Fallback: CoinGecko (used for ATH, global stats, Fear & Greed).

All historical data is cached on disk for hours since daily candles
don't change within the day.
"""
import time
from typing import Dict, List, Optional

import requests

import config
from cache import DiskCache


# Cache TTLs in seconds
TTL_CURRENT_PRICE = 60          # 1 min for live prices
TTL_HISTORICAL = 4 * 3600       # 4h for daily OHLCV (changes daily)
TTL_ATH = 24 * 3600             # 24h for all-time-high
TTL_GLOBAL = 5 * 60             # 5 min for global market stats
TTL_FEAR_GREED = 3600           # 1h for fear & greed (updates daily)


class DataFetcher:
    """Multi-source crypto data fetcher with caching and fallback."""

    def __init__(self, cache_path: str = "cache.json"):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'CryptoSignalTracker/2.0',
            'Accept': 'application/json',
        })
        self.cache = DiskCache(cache_path)
        self.cache.clear_expired()

    # ---------------------------------------------------------------
    # Low-level HTTP with retry + exponential backoff
    # ---------------------------------------------------------------
    def _get(self, url: str, params: dict = None, retries: int = 3,
             label: str = "") -> Optional[object]:
        """GET with exponential backoff. Returns parsed JSON or None."""
        for attempt in range(retries):
            try:
                resp = self.session.get(url, params=params, timeout=20)
                if resp.status_code == 429:
                    wait = 2 ** attempt * 3
                    if label:
                        print(f"  {label}: rate limited, waiting {wait}s...")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp.json()
            except requests.exceptions.RequestException as e:
                if attempt == retries - 1:
                    if label:
                        print(f"  {label} failed: {e}")
                    return None
                time.sleep(2 ** attempt)
        return None

    # ---------------------------------------------------------------
    # Binance - primary source (high rate limit)
    # ---------------------------------------------------------------
    def get_binance_klines(self, symbol: str, interval: str = "1d",
                           limit: int = 500) -> Optional[List[dict]]:
        """Fetch OHLCV candles from Binance.

        Symbol format: 'BTCUSDT', 'ETHUSDT', etc.
        Returns list of dicts: {open, high, low, close, volume, time}
        """
        cache_key = f"klines:{symbol}:{interval}:{limit}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        data = self._get(
            f"{config.BINANCE_API}/api/v3/klines",
            params={'symbol': symbol, 'interval': interval, 'limit': limit},
            label=f"Binance klines {symbol}",
        )
        if not data or not isinstance(data, list):
            return None

        candles = [{
            'time':   float(c[0]),
            'open':   float(c[1]),
            'high':   float(c[2]),
            'low':    float(c[3]),
            'close':  float(c[4]),
            'volume': float(c[5]),
        } for c in data]

        self.cache.set(cache_key, candles, TTL_HISTORICAL)
        return candles

    def get_binance_24h_ticker(self, symbols: List[str]) -> Dict[str, dict]:
        """Get 24h price stats for multiple symbols in ONE call."""
        cache_key = f"ticker:{','.join(sorted(symbols))}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        # Binance accepts symbols as JSON array string, NO whitespace allowed
        import json as _json
        symbols_param = _json.dumps(symbols, separators=(',', ':'))
        data = self._get(
            f"{config.BINANCE_API}/api/v3/ticker/24hr",
            params={'symbols': symbols_param},
            label="Binance ticker",
        )
        if not data or not isinstance(data, list):
            return {}

        result = {item['symbol']: item for item in data}
        self.cache.set(cache_key, result, TTL_CURRENT_PRICE)
        return result

    # ---------------------------------------------------------------
    # CoinGecko - fallback + special data (ATH, global, dominance)
    # ---------------------------------------------------------------
    def get_coingecko_ath(self, coin_ids: List[str]) -> Dict[str, float]:
        """Fetch ATH values from CoinGecko (cached 24h)."""
        cache_key = f"ath:{','.join(sorted(coin_ids))}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        data = self._get(
            f"{config.COINGECKO_API}/coins/markets",
            params={
                'vs_currency': 'usd',
                'ids': ','.join(coin_ids),
                'sparkline': 'false',
            },
            label="CoinGecko ATH",
        )
        if not data or not isinstance(data, list):
            return {}

        result = {item['id']: float(item.get('ath') or 0) for item in data}
        self.cache.set(cache_key, result, TTL_ATH)
        return result

    def get_global_data(self) -> Optional[dict]:
        """Global market data: BTC dominance, total market cap, etc."""
        cached = self.cache.get("global")
        if cached is not None:
            return cached

        data = self._get(
            f"{config.COINGECKO_API}/global",
            label="CoinGecko global",
        )
        if data and isinstance(data, dict) and 'data' in data:
            self.cache.set("global", data['data'], TTL_GLOBAL)
            return data['data']
        return None

    def get_fear_greed(self, history_days: int = 30) -> Optional[dict]:
        """Crypto Fear & Greed Index with recent history."""
        cached = self.cache.get(f"fng:{history_days}")
        if cached is not None:
            return cached

        data = self._get(
            config.FEAR_GREED_API,
            params={'limit': history_days},
            label="Fear & Greed",
        )
        if not data or 'data' not in data or not data['data']:
            return None

        try:
            values = [int(d['value']) for d in data['data']]
            result = {
                'current': values[0],
                'history': values,
                'avg_7d': sum(values[:7]) / min(7, len(values)),
                'avg_30d': sum(values) / len(values),
            }
            self.cache.set(f"fng:{history_days}", result, TTL_FEAR_GREED)
            return result
        except (KeyError, ValueError, TypeError):
            return None

    # ---------------------------------------------------------------
    # High-level convenience: one-call-per-coin full data
    # ---------------------------------------------------------------
    def get_coin_data(self, coin_id: str, symbol: str, ath: float,
                      days: int = 365) -> Optional[dict]:
        """Get everything needed to analyze a coin.

        Tries Binance first for historical (cached). ATH comes from CoinGecko cache.
        Returns dict with: prices, highs, lows, volumes, current_price,
        ath, change_24h, change_7d, change_30d.
        """
        binance_symbol = config.BINANCE_SYMBOLS.get(coin_id)
        if not binance_symbol:
            return None

        # Historical candles (cached 4h)
        candles = self.get_binance_klines(binance_symbol, "1d", min(days, 1000))
        if not candles or len(candles) < 50:
            return None

        prices = [c['close'] for c in candles]
        highs = [c['high'] for c in candles]
        lows = [c['low'] for c in candles]
        volumes = [c['volume'] for c in candles]

        # Weekly candles for 200-week MA (BTC macro indicator)
        weekly_candles = self.get_binance_klines(binance_symbol, "1w", 250) or []
        weekly_prices = [c['close'] for c in weekly_candles] if weekly_candles else []

        # Current price = last close (already up-to-date enough for daily analysis)
        current_price = prices[-1]

        # Calculate price changes from history
        change_24h = ((prices[-1] - prices[-2]) / prices[-2] * 100) if len(prices) >= 2 else 0
        change_7d = ((prices[-1] - prices[-8]) / prices[-8] * 100) if len(prices) >= 8 else 0
        change_30d = ((prices[-1] - prices[-31]) / prices[-31] * 100) if len(prices) >= 31 else 0

        return {
            'symbol':         symbol,
            'current_price':  current_price,
            'ath':            ath if ath > 0 else max(highs),
            'change_24h':     change_24h,
            'change_7d':      change_7d,
            'change_30d':     change_30d,
            'prices':         prices,
            'highs':          highs,
            'lows':           lows,
            'volumes':        volumes,
            'weekly_prices':  weekly_prices,
        }

    def cache_stats(self) -> dict:
        return self.cache.stats()
