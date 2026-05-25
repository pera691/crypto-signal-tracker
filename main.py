"""
Crypto Signal Tracker - main entry point.

Usage:
  py main.py                 # run continuously
  py main.py --once          # run a single analysis cycle and exit
  py main.py --tier 1        # only analyze tier-1 (blue chip) coins
  py main.py --portfolio 270 # set portfolio value for position sizing
"""
import argparse
import sys
import time
from typing import Optional

from colorama import Fore, Style

import config
from analyzer import (
    detect_alt_season,
    evaluate_position,
    position_size_kelly,
    risk_class,
    trade_levels,
)
from fetcher import DataFetcher
from indicators import calculate_all
from notifier import (
    log_to_file,
    notify_position_exits,
    notify_strong_buys,
    print_alerts,
    print_alt_season,
    print_header,
    print_portfolio,
    print_score_breakdown,
    print_signals_table,
    print_trade_suggestions,
    save_history,
)
from portfolio import get_open_positions
from scorer import calculate_buy_score


def analyze_coin(coin_id: str, coin_info: dict, fetcher: DataFetcher,
                 fear_greed: Optional[int], ath: float,
                 portfolio_usd: float) -> Optional[dict]:
    """Run the full indicator + scoring + trade-level pipeline for one coin."""
    data = fetcher.get_coin_data(coin_id, coin_info['symbol'], ath,
                                  days=config.HISTORY_DAYS)
    if not data:
        return None

    indicators = calculate_all(
        prices=data['prices'],
        volumes=data['volumes'],
        highs=data['highs'],
        lows=data['lows'],
        current_price=data['current_price'],
        ath=data['ath'],
        weekly_prices=data['weekly_prices'],
    )
    indicators['current_price'] = data['current_price']

    score_data = calculate_buy_score(indicators, fear_greed)

    # Compute trade levels (entry/SL/TP) using ATR
    levels = trade_levels(data['current_price'], indicators.get('atr'))

    # Position size suggestion
    sizing = position_size_kelly(
        score_data['total_score'],
        indicators.get('atr'),
        data['current_price'],
        portfolio_usd,
    )

    # Risk class (combines tier + score + trend strength)
    risk = risk_class(
        coin_info,
        score_data['total_score'],
        indicators.get('mayer_multiple'),
        indicators.get('adx'),
    )

    return {
        'coin_id':           coin_id,
        'symbol':            coin_info['symbol'],
        'tier':              coin_info['tier'],
        'price':             data['current_price'],
        'ath':               data['ath'],
        'ath_distance':      indicators['ath_distance_pct'],
        'change_24h':        data['change_24h'],
        'change_7d':         data['change_7d'],
        'change_30d':        data['change_30d'],

        # Key indicators surfaced for table display
        'rsi':               indicators.get('rsi_14'),
        'stoch_rsi':         indicators.get('stoch_rsi'),
        'mayer':             indicators.get('mayer_multiple'),
        'macd':              indicators.get('macd'),
        'adx':               indicators.get('adx'),
        'atr':               indicators.get('atr'),
        'williams_r':        indicators.get('williams_r'),
        'sma_50':            indicators.get('sma_50'),
        'sma_200':           indicators.get('sma_200'),
        'cross_status':      indicators.get('cross_status'),
        'pi_cycle':          indicators.get('pi_cycle'),
        'weekly_ma':         indicators.get('weekly_ma'),
        'momentum_30d':      indicators.get('momentum_30d'),
        'sparkline':         indicators.get('sparkline'),

        # Scoring
        'fear_greed':        fear_greed,
        'score':             score_data['total_score'],
        'score_components':  score_data['components'],
        'divergence':        score_data.get('divergence'),
        'recommendation':    score_data['recommendation'],

        # Trade suggestions
        'levels':            levels,
        'sizing':            sizing,
        'risk_class':        risk,
    }


def run_analysis_cycle(tier_limit: Optional[int] = None,
                       portfolio_usd: float = 1000) -> list:
    """Run one full analysis cycle for all configured coins."""
    fetcher = DataFetcher(config.CACHE_FILE)

    print(f"{Fore.CYAN}Fetching market context (global, sentiment)...{Style.RESET_ALL}")
    global_data = fetcher.get_global_data()
    fg_data = fetcher.get_fear_greed(history_days=30)
    fear_greed = fg_data['current'] if fg_data else None

    print_header(global_data, fear_greed)

    # Alt-season detection
    alt_season = detect_alt_season(global_data) if global_data else None
    if alt_season:
        print_alt_season(alt_season)

    coins_to_check = {
        cid: info for cid, info in config.COINS.items()
        if tier_limit is None or info['tier'] <= tier_limit
    }

    print(f"{Fore.CYAN}Fetching ATH data (cached 24h)...{Style.RESET_ALL}")
    ath_map = fetcher.get_coingecko_ath(list(coins_to_check.keys()))

    print(f"{Fore.CYAN}Analyzing {len(coins_to_check)} coins "
          f"(portfolio ${portfolio_usd:,.0f})...{Style.RESET_ALL}\n")

    results = []
    for coin_id, coin_info in coins_to_check.items():
        sys.stdout.write(f"  Analyzing {coin_info['symbol']:6}...   \r")
        sys.stdout.flush()
        try:
            r = analyze_coin(coin_id, coin_info, fetcher, fear_greed,
                             ath_map.get(coin_id, 0), portfolio_usd)
            if r:
                results.append(r)
            else:
                print(f"  {Fore.YELLOW}Skipped {coin_info['symbol']} (no data){Style.RESET_ALL}")
        except Exception as e:
            print(f"  {Fore.RED}Error analyzing {coin_info['symbol']}: {e}{Style.RESET_ALL}")
            import traceback
            traceback.print_exc()
        time.sleep(config.RATE_LIMIT_DELAY)

    sys.stdout.write(" " * 50 + "\r")

    if not results:
        print(f"{Fore.RED}No results - API may be unreachable.{Style.RESET_ALL}")
        return []

    print_signals_table(results)
    print_trade_suggestions(results)

    # === Portfolio evaluation ===
    open_positions = get_open_positions()
    position_evaluations = []
    if open_positions:
        # Map results by coin_id for fast lookup
        results_by_coin = {r['coin_id']: r for r in results}
        for pos in open_positions:
            cid = pos.get('coin_id')
            res = results_by_coin.get(cid)
            if not res:
                continue
            # Build indicators dict from result for evaluator
            indicators = {
                'rsi_14':           res.get('rsi'),
                'stoch_rsi':        res.get('stoch_rsi'),
                'mayer_multiple':   res.get('mayer'),
                'williams_r':       res.get('williams_r'),
                'rsi_divergence':   res.get('divergence'),
            }
            evaluation = evaluate_position(pos, res['price'], res['score'], indicators)
            position_evaluations.append({
                'position':   pos,
                'evaluation': evaluation,
                'result':     res,
            })
        print_portfolio(position_evaluations)

    print_score_breakdown(results)
    print_alerts(results)

    # Cache stats
    stats = fetcher.cache_stats()
    print(f"{Fore.CYAN}Cache: {stats['valid']} valid / {stats['total']} total entries{Style.RESET_ALL}")

    log_to_file(results)
    save_history(results)
    notify_strong_buys(results)
    notify_position_exits(position_evaluations)

    return results


def main():
    parser = argparse.ArgumentParser(description="Crypto Signal Tracker")
    parser.add_argument('--once', action='store_true',
                        help="Run one cycle and exit (no looping)")
    parser.add_argument('--tier', type=int, default=None, choices=[1, 2, 3],
                        help="Only analyze coins up to this tier (1=blue chip only)")
    parser.add_argument('--interval', type=int, default=None,
                        help="Override check interval in minutes")
    parser.add_argument('--portfolio', type=float, default=1000,
                        help="Portfolio size in USD (for position sizing)")
    args = parser.parse_args()

    interval_min = args.interval if args.interval else config.CHECK_INTERVAL_MINUTES

    print(f"{Fore.CYAN + Style.BRIGHT}")
    print("=" * 95)
    print("  CRYPTO SIGNAL TRACKER v2.0")
    print("  Tracking:", ", ".join(c['symbol'] for c in config.COINS.values()))
    print(f"  Mode: {'single run' if args.once else f'continuous (every {interval_min} min)'}")
    print(f"  Portfolio: ${args.portfolio:,.0f}    "
          f"Telegram: {'ENABLED' if config.ENABLE_TELEGRAM else 'disabled'}")
    print(f"  Indicators: Mayer, RSI, StochRSI, Williams%R, MACD, ADX, ATR,")
    print(f"              Pi Cycle, 200w MA, Bollinger, Fear&Greed, RSI Divergence")
    print("=" * 95)
    print(Style.RESET_ALL)

    if args.once:
        run_analysis_cycle(tier_limit=args.tier, portfolio_usd=args.portfolio)
        return

    while True:
        try:
            run_analysis_cycle(tier_limit=args.tier, portfolio_usd=args.portfolio)
            wait_sec = interval_min * 60
            print(f"\n{Fore.CYAN}Sleeping {interval_min} minutes... "
                  f"(Ctrl+C to stop){Style.RESET_ALL}")
            time.sleep(wait_sec)
        except KeyboardInterrupt:
            print(f"\n{Fore.YELLOW}Stopped by user.{Style.RESET_ALL}")
            break
        except Exception as e:
            print(f"\n{Fore.RED}Error in main loop: {e}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}Retrying in 60 seconds...{Style.RESET_ALL}")
            time.sleep(60)


if __name__ == '__main__':
    main()
