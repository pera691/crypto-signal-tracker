"""
Portfolio tracker CLI.

Records your actual crypto positions so main.py can:
  - Show real-time P&L per position
  - Send Telegram EXIT alerts when conditions deteriorate
  - Track cost-basis and total portfolio performance

Commands:
  py portfolio.py buy SOL 0.5 84.65            # add new position
  py portfolio.py sell SOL 0.5 100             # close (or reduce) by symbol
  py portfolio.py list                         # show all open positions
  py portfolio.py history                      # show all closed positions
  py portfolio.py delete <id>                  # remove a position (mistakes)
  py portfolio.py reset                        # wipe all data (confirmation)

The data file is `positions.json` in the same directory.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from typing import List, Optional

from colorama import Fore, Style, init

init(autoreset=True, convert=True)

PORTFOLIO_FILE = "positions.json"


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def load_portfolio() -> dict:
    if not os.path.exists(PORTFOLIO_FILE):
        return {"open": [], "closed": []}
    try:
        with open(PORTFOLIO_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if 'open' not in data:
                data['open'] = []
            if 'closed' not in data:
                data['closed'] = []
            return data
    except (json.JSONDecodeError, IOError):
        return {"open": [], "closed": []}


def save_portfolio(data: dict):
    with open(PORTFOLIO_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, default=str)


def get_open_positions() -> List[dict]:
    return load_portfolio().get('open', [])


def get_closed_positions() -> List[dict]:
    return load_portfolio().get('closed', [])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _symbol_to_coin_id(symbol: str) -> Optional[str]:
    """Map ticker symbol to CoinGecko coin_id used by the tracker."""
    import config
    for cid, info in config.COINS.items():
        if info['symbol'].upper() == symbol.upper():
            return cid
    return None


def _new_id() -> str:
    return f"pos-{int(time.time() * 1000)}"


def _format_price(p: float) -> str:
    return f"${p:,.4f}" if p < 1 else f"${p:,.2f}"


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_buy(symbol: str, amount: float, price: float, notes: str = ""):
    """Add a new open position."""
    coin_id = _symbol_to_coin_id(symbol)
    if not coin_id:
        print(f"{Fore.RED}Unknown symbol '{symbol}'. "
              f"Add it to config.COINS first.{Style.RESET_ALL}")
        return

    if amount <= 0 or price <= 0:
        print(f"{Fore.RED}Amount and price must be positive.{Style.RESET_ALL}")
        return

    portfolio = load_portfolio()
    position = {
        'id':           _new_id(),
        'symbol':       symbol.upper(),
        'coin_id':      coin_id,
        'amount':       float(amount),
        'entry_price':  float(price),
        'entry_value':  float(amount) * float(price),
        'entry_ts':     time.time(),
        'entry_date':   datetime.now().isoformat(timespec='seconds'),
        'notes':        notes,
        'status':       'open',
    }
    portfolio['open'].append(position)
    save_portfolio(portfolio)

    print(f"{Fore.GREEN + Style.BRIGHT}✓ Position added:{Style.RESET_ALL}")
    print(f"  {symbol.upper()}  {amount} units @ {_format_price(price)}")
    print(f"  Total cost: {_format_price(position['entry_value'])}")
    print(f"  ID: {position['id']}")


def cmd_sell(symbol: str, amount: float, price: float, position_id: Optional[str] = None):
    """Close (or reduce) a position by selling at given price."""
    portfolio = load_portfolio()
    open_positions = portfolio['open']

    # Match positions - by ID if given, otherwise by symbol (oldest first = FIFO)
    if position_id:
        candidates = [p for p in open_positions if p['id'] == position_id]
    else:
        candidates = sorted(
            [p for p in open_positions if p['symbol'].upper() == symbol.upper()],
            key=lambda p: p['entry_ts'],
        )

    if not candidates:
        print(f"{Fore.RED}No open position found for '{symbol}'.{Style.RESET_ALL}")
        return

    remaining = float(amount)
    closed_count = 0

    for position in candidates:
        if remaining <= 0:
            break
        sell_amount = min(position['amount'], remaining)
        pnl_per_unit = price - position['entry_price']
        pnl = pnl_per_unit * sell_amount
        pnl_pct = (price - position['entry_price']) / position['entry_price'] * 100

        closed_record = {
            **position,
            'exit_price':   float(price),
            'exit_value':   sell_amount * float(price),
            'exit_ts':      time.time(),
            'exit_date':    datetime.now().isoformat(timespec='seconds'),
            'sold_amount':  sell_amount,
            'pnl':          pnl,
            'pnl_pct':      pnl_pct,
            'days_held':    (time.time() - position['entry_ts']) / 86400,
            'status':       'closed',
        }
        portfolio['closed'].append(closed_record)
        closed_count += 1

        position['amount'] -= sell_amount
        remaining -= sell_amount

        pnl_color = Fore.GREEN if pnl >= 0 else Fore.RED
        print(f"{pnl_color}✓ Sold {sell_amount} {symbol.upper()} @ {_format_price(price)}{Style.RESET_ALL}")
        print(f"  Entry: {_format_price(position['entry_price'])}  Exit: {_format_price(price)}")
        print(f"  P&L: {pnl_color}{pnl:+.2f} USD ({pnl_pct:+.2f}%){Style.RESET_ALL}")
        print(f"  Days held: {closed_record['days_held']:.1f}")

    # Remove fully-closed positions from open list
    portfolio['open'] = [p for p in portfolio['open'] if p['amount'] > 0.0000001]

    save_portfolio(portfolio)


def cmd_list(current_prices: Optional[dict] = None):
    """List all open positions with live P&L if current_prices provided."""
    portfolio = load_portfolio()
    open_positions = portfolio['open']

    if not open_positions:
        print(f"{Fore.YELLOW}No open positions.{Style.RESET_ALL}")
        print(f"Add one with: {Fore.CYAN}py portfolio.py buy SYMBOL AMOUNT PRICE{Style.RESET_ALL}")
        return

    # Fetch live prices if not given
    if current_prices is None:
        current_prices = _fetch_current_prices(open_positions)

    print(f"\n{Fore.CYAN + Style.BRIGHT}=== OPEN POSITIONS ==={Style.RESET_ALL}")

    total_cost = 0.0
    total_value = 0.0
    rows = []

    for p in open_positions:
        symbol = p['symbol']
        current = current_prices.get(p['coin_id'], 0) or 0
        cost = p['amount'] * p['entry_price']
        value = p['amount'] * current
        pnl = value - cost
        pnl_pct = (pnl / cost * 100) if cost else 0
        days = (time.time() - p['entry_ts']) / 86400

        total_cost += cost
        total_value += value

        pnl_color = Fore.GREEN if pnl >= 0 else Fore.RED

        print(f"\n  {Style.BRIGHT}{symbol}{Style.RESET_ALL}  ({p['id']})")
        print(f"    Amount   : {p['amount']:.6f}")
        print(f"    Entry    : {_format_price(p['entry_price'])} on {p['entry_date'][:10]} ({days:.0f}d ago)")
        if current > 0:
            print(f"    Current  : {_format_price(current)}")
            print(f"    Cost     : {_format_price(cost)}")
            print(f"    Value    : {_format_price(value)}")
            print(f"    P&L      : {pnl_color}{pnl:+.2f} USD ({pnl_pct:+.2f}%){Style.RESET_ALL}")
        else:
            print(f"    Cost     : {_format_price(cost)}")
            print(f"    {Fore.YELLOW}(no live price - run main.py to refresh){Style.RESET_ALL}")
        if p.get('notes'):
            print(f"    Notes    : {p['notes']}")

    # Portfolio summary
    if total_value > 0:
        total_pnl = total_value - total_cost
        total_pnl_pct = (total_pnl / total_cost * 100) if total_cost else 0
        pnl_color = Fore.GREEN + Style.BRIGHT if total_pnl >= 0 else Fore.RED + Style.BRIGHT

        print(f"\n{Fore.CYAN + Style.BRIGHT}=== PORTFOLIO TOTAL ==={Style.RESET_ALL}")
        print(f"  Total invested : {_format_price(total_cost)}")
        print(f"  Current value  : {_format_price(total_value)}")
        print(f"  Total P&L      : {pnl_color}{total_pnl:+.2f} USD ({total_pnl_pct:+.2f}%){Style.RESET_ALL}")


def cmd_history():
    """Show all closed positions."""
    portfolio = load_portfolio()
    closed = portfolio['closed']

    if not closed:
        print(f"{Fore.YELLOW}No trade history yet.{Style.RESET_ALL}")
        return

    print(f"\n{Fore.CYAN + Style.BRIGHT}=== CLOSED POSITIONS ==={Style.RESET_ALL}\n")

    total_pnl = 0.0
    wins = 0
    losses = 0

    for c in sorted(closed, key=lambda x: x.get('exit_ts', 0), reverse=True):
        symbol = c['symbol']
        pnl = c.get('pnl', 0)
        pnl_pct = c.get('pnl_pct', 0)
        days = c.get('days_held', 0)
        pnl_color = Fore.GREEN if pnl >= 0 else Fore.RED

        total_pnl += pnl
        if pnl > 0:
            wins += 1
        elif pnl < 0:
            losses += 1

        print(f"  {Style.BRIGHT}{symbol}{Style.RESET_ALL} - {c.get('sold_amount', c.get('amount')):.6f} units")
        print(f"    Entry : {_format_price(c['entry_price'])} on {c['entry_date'][:10]}")
        print(f"    Exit  : {_format_price(c['exit_price'])} on {c.get('exit_date', '?')[:10]}")
        print(f"    Held  : {days:.1f} days")
        print(f"    P&L   : {pnl_color}{pnl:+.2f} USD ({pnl_pct:+.2f}%){Style.RESET_ALL}\n")

    # Summary
    n = wins + losses
    win_rate = (wins / n * 100) if n else 0
    total_color = Fore.GREEN + Style.BRIGHT if total_pnl >= 0 else Fore.RED + Style.BRIGHT

    print(f"{Fore.CYAN + Style.BRIGHT}Summary:{Style.RESET_ALL}")
    print(f"  Closed trades : {n}")
    print(f"  Win rate      : {win_rate:.1f}%  ({wins}W / {losses}L)")
    print(f"  Realized P&L  : {total_color}{total_pnl:+.2f} USD{Style.RESET_ALL}")


def cmd_delete(position_id: str):
    """Delete a position by ID (for fixing mistakes)."""
    portfolio = load_portfolio()
    before = len(portfolio['open']) + len(portfolio['closed'])
    portfolio['open'] = [p for p in portfolio['open'] if p['id'] != position_id]
    portfolio['closed'] = [p for p in portfolio['closed'] if p['id'] != position_id]
    after = len(portfolio['open']) + len(portfolio['closed'])

    if before == after:
        print(f"{Fore.YELLOW}No position with ID '{position_id}'.{Style.RESET_ALL}")
        return

    save_portfolio(portfolio)
    print(f"{Fore.GREEN}Deleted {before - after} position(s).{Style.RESET_ALL}")


def cmd_reset():
    """Wipe all portfolio data after confirmation."""
    ans = input(f"{Fore.RED}This will erase ALL positions. Type 'yes' to confirm: {Style.RESET_ALL}")
    if ans.lower() != 'yes':
        print("Cancelled.")
        return
    save_portfolio({'open': [], 'closed': []})
    print(f"{Fore.GREEN}Portfolio wiped.{Style.RESET_ALL}")


# ---------------------------------------------------------------------------
# Helper: fetch current prices for live P&L
# ---------------------------------------------------------------------------

def _fetch_current_prices(positions: List[dict]) -> dict:
    """Fetch current prices for the symbols in positions. Returns dict keyed by coin_id."""
    try:
        import config
        from fetcher import DataFetcher
        fetcher = DataFetcher(config.CACHE_FILE)
        binance_symbols = []
        symbol_to_coin = {}
        for p in positions:
            bs = config.BINANCE_SYMBOLS.get(p['coin_id'])
            if bs:
                binance_symbols.append(bs)
                symbol_to_coin[bs] = p['coin_id']

        if not binance_symbols:
            return {}
        ticker = fetcher.get_binance_24h_ticker(list(set(binance_symbols)))
        return {
            symbol_to_coin[s]: float(data.get('lastPrice', 0))
            for s, data in ticker.items()
            if s in symbol_to_coin
        }
    except Exception as e:
        print(f"  (price fetch failed: {e})")
        return {}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Portfolio tracker for crypto positions")
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_buy = sub.add_parser('buy', help='Add a new open position')
    p_buy.add_argument('symbol', help='Ticker symbol (e.g. SOL)')
    p_buy.add_argument('amount', type=float, help='Amount of units bought')
    p_buy.add_argument('price', type=float, help='Entry price per unit in USD')
    p_buy.add_argument('--notes', default='', help='Optional notes')

    p_sell = sub.add_parser('sell', help='Close or reduce a position')
    p_sell.add_argument('symbol', help='Ticker symbol')
    p_sell.add_argument('amount', type=float, help='Amount sold')
    p_sell.add_argument('price', type=float, help='Sell price per unit in USD')
    p_sell.add_argument('--id', default=None, help='Specific position ID (else FIFO)')

    sub.add_parser('list', help='List open positions with live P&L')
    sub.add_parser('history', help='Show closed positions')

    p_del = sub.add_parser('delete', help='Delete a position by ID')
    p_del.add_argument('id', help='Position ID to delete')

    sub.add_parser('reset', help='Wipe all portfolio data')

    args = parser.parse_args()

    if args.cmd == 'buy':
        cmd_buy(args.symbol, args.amount, args.price, args.notes)
    elif args.cmd == 'sell':
        cmd_sell(args.symbol, args.amount, args.price, args.id)
    elif args.cmd == 'list':
        cmd_list()
    elif args.cmd == 'history':
        cmd_history()
    elif args.cmd == 'delete':
        cmd_delete(args.id)
    elif args.cmd == 'reset':
        cmd_reset()


if __name__ == '__main__':
    main()
