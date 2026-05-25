"""
Historical backtest of the signal system.

For each day in history:
  1. Compute indicators using only data available up to that day.
  2. Compute composite buy score.
  3. If score >= 75 (STRONG BUY), simulate a trade:
     - Entry at next day's open
     - SL = entry - 2 * ATR
     - TP1/2/3 = entry + 3/6/10 * ATR
  4. Walk forward until SL or any TP is hit (or max holding period).
  5. Record outcome and return.

Then aggregate stats per coin and overall.

Usage:
  py backtest.py                # default 90-day max hold, 1000 days history
  py backtest.py --hold 60      # 60-day max hold per trade
  py backtest.py --score 70     # lower the entry threshold to 70
  py backtest.py --coin BTC     # backtest one coin
"""
import argparse
import sys
from typing import List

from colorama import Fore, Style, init
from tabulate import tabulate

import config
from analyzer import trade_levels
from fetcher import DataFetcher
from indicators import calculate_all
from scorer import calculate_buy_score

init(autoreset=True, convert=True)


def fetch_fng_history(fetcher: DataFetcher, days: int = 1000) -> dict:
    """Get historical Fear & Greed values indexed by date string."""
    import requests
    try:
        resp = requests.get(
            config.FEAR_GREED_API,
            params={'limit': days},
            timeout=20,
        )
        data = resp.json()
        if not data or 'data' not in data:
            return {}
        result = {}
        for item in data['data']:
            ts = int(item['timestamp'])
            result[ts] = int(item['value'])
        return result
    except Exception as e:
        print(f"  F&G history unavailable: {e}")
        return {}


def lookup_fng_for_day(fng_history: dict, day_timestamp_ms: float) -> int:
    """Find the F&G value for a given day (closest match)."""
    if not fng_history:
        return 50
    day_sec = int(day_timestamp_ms / 1000)
    # Find closest day in F&G data (round to day)
    day_start = day_sec - (day_sec % 86400)
    if day_start in fng_history:
        return fng_history[day_start]
    # Find closest
    closest = min(fng_history.keys(), key=lambda k: abs(k - day_sec))
    return fng_history[closest]


def backtest_coin(symbol: str, candles: List[dict], weekly_candles: List[dict],
                  fng_history: dict, score_threshold: float = 75,
                  holding_days: int = 90, hodl_mode: bool = False) -> List[dict]:
    """Walk through history day by day and record trades.

    hodl_mode=True: ignore SL/TP, just hold for `holding_days` then exit at close.
    """
    n = len(candles)
    if n < 360:
        return []

    prices = [c['close'] for c in candles]
    highs = [c['high'] for c in candles]
    lows = [c['low'] for c in candles]
    volumes = [c['volume'] for c in candles]

    # Pre-extract weekly closes once; we'll slice by timestamp during loop
    weekly_closes = [c['close'] for c in weekly_candles] if weekly_candles else []
    weekly_times = [c['time'] for c in weekly_candles] if weekly_candles else []

    trades = []
    in_trade = False
    trade_exit_day = -1
    start_day = 350  # need >=350 for Pi Cycle

    for i in range(start_day, n - 1):
        # Skip days while we're "in" an open trade (no overlap)
        if in_trade and i <= trade_exit_day:
            continue
        in_trade = False

        slice_prices = prices[: i + 1]
        slice_highs = highs[: i + 1]
        slice_lows = lows[: i + 1]
        slice_volumes = volumes[: i + 1]

        # Weekly slice based on timestamp
        cur_ts = candles[i]['time']
        if weekly_times:
            cutoff = max(j for j, t in enumerate(weekly_times) if t <= cur_ts) if weekly_times[0] <= cur_ts else 0
            slice_weekly = weekly_closes[: cutoff + 1]
        else:
            slice_weekly = []

        ath_so_far = max(slice_highs)
        current_price = slice_prices[-1]

        # F&G for this historical day
        fng = lookup_fng_for_day(fng_history, cur_ts)

        # Compute indicators (skip divergence for performance)
        indicators = calculate_all(
            prices=slice_prices,
            volumes=slice_volumes,
            highs=slice_highs,
            lows=slice_lows,
            current_price=current_price,
            ath=ath_so_far,
            weekly_prices=slice_weekly,
            skip_divergence=True,
        )
        indicators['current_price'] = current_price
        score_data = calculate_buy_score(indicators, fng)
        score = score_data['total_score']

        if score < score_threshold:
            continue

        # Simulate entry at next day's open
        entry_idx = i + 1
        entry_price = candles[entry_idx]['open']
        atr_val = indicators.get('atr')
        levels = trade_levels(entry_price, atr_val)
        if not levels:
            continue

        sl = levels['stop_loss']
        tp1 = levels['tp1']
        tp2 = levels['tp2']
        tp3 = levels['tp3']

        outcome = None
        exit_price = None
        days_held = 0
        exit_day = entry_idx

        if hodl_mode:
            # Pure HODL: hold full period regardless of SL/TP
            exit_day = min(entry_idx + holding_days - 1, n - 1)
            exit_price = prices[exit_day]
            # Classify outcome based on return
            ret = (exit_price - entry_price) / entry_price * 100
            if ret > 30:    outcome = 'BIG_WIN'
            elif ret > 10:  outcome = 'WIN'
            elif ret > 0:   outcome = 'SMALL_WIN'
            elif ret > -10: outcome = 'SMALL_LOSS'
            elif ret > -30: outcome = 'LOSS'
            else:           outcome = 'BIG_LOSS'
        else:
            # Walk forward day by day - check SL and TPs
            for j in range(entry_idx, min(entry_idx + holding_days, n)):
                day_low = lows[j]
                day_high = highs[j]

                # SL hit first if it's worse than TP (pessimistic assumption)
                if day_low <= sl:
                    outcome = 'SL'
                    exit_price = sl
                    exit_day = j
                    break
                if day_high >= tp3:
                    outcome = 'TP3'
                    exit_price = tp3
                    exit_day = j
                    break
                if day_high >= tp2:
                    outcome = 'TP2'
                    exit_price = tp2
                    exit_day = j
                    break
                if day_high >= tp1:
                    outcome = 'TP1'
                    exit_price = tp1
                    exit_day = j
                    break

            if outcome is None:
                # Held entire period, exit at close of last day
                exit_day = min(entry_idx + holding_days - 1, n - 1)
                exit_price = prices[exit_day]
                outcome = 'TIMEOUT'

        days_held = exit_day - entry_idx + 1
        return_pct = (exit_price - entry_price) / entry_price * 100

        trades.append({
            'symbol':       symbol,
            'entry_day':    entry_idx,
            'entry_ts':     candles[entry_idx]['time'],
            'entry_price':  entry_price,
            'exit_price':   exit_price,
            'outcome':      outcome,
            'return_pct':   return_pct,
            'days_held':    days_held,
            'score':        score,
            'atr':          atr_val,
        })

        # Block re-entry until trade exits to keep results realistic
        in_trade = True
        trade_exit_day = exit_day

    return trades


def summarize(trades: List[dict], symbol: str = "ALL") -> dict:
    """Compute summary statistics for a list of trades."""
    if not trades:
        return {'symbol': symbol, 'count': 0}

    n = len(trades)
    returns = [t['return_pct'] for t in trades]
    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r < 0]

    win_rate = len(wins) / n * 100
    avg_return = sum(returns) / n
    avg_win = sum(wins) / len(wins) if wins else 0
    avg_loss = sum(losses) / len(losses) if losses else 0
    best = max(returns) if returns else 0
    worst = min(returns) if returns else 0
    avg_days = sum(t['days_held'] for t in trades) / n

    # Compound return (assuming reinvested 100% each trade)
    compound = 1.0
    for r in returns:
        compound *= (1 + r / 100)
    compound_pct = (compound - 1) * 100

    # Expectancy = avg win * P(win) + avg loss * P(loss)
    p_win = len(wins) / n
    expectancy = avg_win * p_win + avg_loss * (1 - p_win)

    # Outcome breakdown
    outcomes = {}
    for t in trades:
        outcomes[t['outcome']] = outcomes.get(t['outcome'], 0) + 1

    return {
        'symbol':         symbol,
        'count':          n,
        'win_rate':       win_rate,
        'avg_return':     avg_return,
        'avg_win':        avg_win,
        'avg_loss':       avg_loss,
        'best_trade':     best,
        'worst_trade':    worst,
        'avg_days_held':  avg_days,
        'compound_pct':   compound_pct,
        'expectancy':     expectancy,
        'outcomes':       outcomes,
    }


def print_summary(stats: dict):
    if stats.get('count', 0) == 0:
        return
    sym = stats['symbol']
    print(f"\n{Fore.CYAN + Style.BRIGHT}=== {sym} ==={Style.RESET_ALL}")
    print(f"  Total trades : {stats['count']}")
    color = Fore.GREEN if stats['win_rate'] >= 50 else Fore.YELLOW if stats['win_rate'] >= 35 else Fore.RED
    print(f"  Win rate     : {color}{stats['win_rate']:.1f}%{Style.RESET_ALL}")
    color = Fore.GREEN if stats['avg_return'] > 0 else Fore.RED
    print(f"  Avg return   : {color}{stats['avg_return']:+.2f}%{Style.RESET_ALL} per trade")
    print(f"  Avg winner   : {Fore.GREEN}{stats['avg_win']:+.2f}%{Style.RESET_ALL}")
    print(f"  Avg loser    : {Fore.RED}{stats['avg_loss']:+.2f}%{Style.RESET_ALL}")
    print(f"  Best trade   : {Fore.GREEN + Style.BRIGHT}{stats['best_trade']:+.2f}%{Style.RESET_ALL}")
    print(f"  Worst trade  : {Fore.RED + Style.BRIGHT}{stats['worst_trade']:+.2f}%{Style.RESET_ALL}")
    print(f"  Avg days     : {stats['avg_days_held']:.0f}")
    color = Fore.GREEN if stats['compound_pct'] > 0 else Fore.RED
    print(f"  Compound P&L : {color}{stats['compound_pct']:+.1f}%{Style.RESET_ALL} (if 100% reinvested)")
    print(f"  Expectancy   : {stats['expectancy']:+.2f}% per trade")
    print(f"  Outcomes     : ", end="")
    for outcome, count in sorted(stats['outcomes'].items()):
        pct = count / stats['count'] * 100
        color = (Fore.GREEN if outcome.startswith('TP') else
                 Fore.RED if outcome == 'SL' else Fore.YELLOW)
        print(f"{color}{outcome}={count} ({pct:.0f}%){Style.RESET_ALL}  ", end="")
    print()


def main():
    parser = argparse.ArgumentParser(description="Backtest the signal system")
    parser.add_argument('--hold', type=int, default=90,
                        help="Max days to hold a trade before forcing exit")
    parser.add_argument('--score', type=float, default=75,
                        help="Score threshold to trigger a buy (default 75)")
    parser.add_argument('--coin', type=str, default=None,
                        help="Symbol to backtest (default: all)")
    parser.add_argument('--days', type=int, default=1000,
                        help="Historical days to fetch (max 1000)")
    parser.add_argument('--hodl', action='store_true',
                        help="Pure HODL mode: ignore SL/TP, just hold for --hold days")
    args = parser.parse_args()

    print(f"{Fore.CYAN + Style.BRIGHT}{'=' * 90}")
    print(f"  HISTORICAL BACKTEST")
    print(f"  Score threshold: >= {args.score}")
    print(f"  Max holding days: {args.hold}")
    print(f"  Historical window: {args.days} days")
    print(f"{'=' * 90}{Style.RESET_ALL}\n")

    fetcher = DataFetcher(config.CACHE_FILE)

    print(f"{Fore.CYAN}Fetching historical Fear & Greed index...{Style.RESET_ALL}")
    fng_history = fetch_fng_history(fetcher, days=args.days)
    print(f"  Got {len(fng_history)} F&G data points\n")

    all_trades = []
    per_coin_stats = []

    coin_filter = args.coin.upper() if args.coin else None

    for coin_id, info in config.COINS.items():
        symbol = info['symbol']
        if coin_filter and symbol != coin_filter:
            continue
        binance_sym = config.BINANCE_SYMBOLS.get(coin_id)
        if not binance_sym:
            continue

        print(f"{Fore.CYAN}Backtesting {symbol}...{Style.RESET_ALL}")
        candles = fetcher.get_binance_klines(binance_sym, '1d', min(args.days, 1000))
        if not candles or len(candles) < 360:
            print(f"  {Fore.YELLOW}Insufficient data ({len(candles or [])} days){Style.RESET_ALL}")
            continue
        weekly = fetcher.get_binance_klines(binance_sym, '1w', 250) or []

        trades = backtest_coin(symbol, candles, weekly, fng_history,
                               score_threshold=args.score,
                               holding_days=args.hold,
                               hodl_mode=args.hodl)
        all_trades.extend(trades)

        stats = summarize(trades, symbol)
        per_coin_stats.append(stats)
        if stats.get('count', 0) > 0:
            print(f"  {Fore.GREEN}{stats['count']} signals, "
                  f"win rate {stats['win_rate']:.1f}%, "
                  f"avg {stats['avg_return']:+.2f}% per trade{Style.RESET_ALL}")
        else:
            print(f"  {Fore.YELLOW}No signals triggered.{Style.RESET_ALL}")

    # Print per-coin breakdown
    print(f"\n{Fore.CYAN + Style.BRIGHT}{'=' * 90}")
    print(f"  PER-COIN SUMMARY")
    print(f"{'=' * 90}{Style.RESET_ALL}")

    if per_coin_stats:
        rows = []
        for s in per_coin_stats:
            if s.get('count', 0) == 0:
                rows.append([s['symbol'], 0, 'N/A', 'N/A', 'N/A', 'N/A', 'N/A'])
                continue
            wr_color = Fore.GREEN if s['win_rate'] >= 50 else Fore.YELLOW if s['win_rate'] >= 35 else Fore.RED
            ret_color = Fore.GREEN if s['avg_return'] > 0 else Fore.RED
            comp_color = Fore.GREEN if s['compound_pct'] > 0 else Fore.RED
            rows.append([
                s['symbol'],
                s['count'],
                f"{wr_color}{s['win_rate']:.0f}%{Style.RESET_ALL}",
                f"{ret_color}{s['avg_return']:+.1f}%{Style.RESET_ALL}",
                f"{Fore.GREEN}{s['best_trade']:+.1f}%{Style.RESET_ALL}",
                f"{Fore.RED}{s['worst_trade']:+.1f}%{Style.RESET_ALL}",
                f"{comp_color}{s['compound_pct']:+.1f}%{Style.RESET_ALL}",
            ])
        print(tabulate(rows,
                       headers=["Coin", "Trades", "Win%", "Avg/Trade", "Best", "Worst", "Compound"],
                       tablefmt='simple'))

    # Overall
    overall = summarize(all_trades, "OVERALL")
    if overall.get('count', 0) > 0:
        print_summary(overall)

        # Verdict
        print(f"\n{Fore.CYAN + Style.BRIGHT}=== VERDICT ==={Style.RESET_ALL}")
        if overall['expectancy'] > 1.0 and overall['win_rate'] >= 45:
            print(f"  {Fore.GREEN + Style.BRIGHT}✓ System has positive expectancy. "
                  f"Signals appear profitable historically.{Style.RESET_ALL}")
        elif overall['expectancy'] > 0:
            print(f"  {Fore.YELLOW}~ System is marginally profitable. "
                  f"Use with caution.{Style.RESET_ALL}")
        else:
            print(f"  {Fore.RED + Style.BRIGHT}✗ System has negative expectancy. "
                  f"Consider adjusting weights or threshold.{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}Note: Past performance does NOT guarantee future results.{Style.RESET_ALL}\n")
    else:
        print(f"\n{Fore.YELLOW}No trades were generated. Try lowering --score "
              f"or adding more coins.{Style.RESET_ALL}\n")


if __name__ == '__main__':
    main()
