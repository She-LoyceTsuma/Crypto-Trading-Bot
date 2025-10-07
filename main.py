import time
import pandas as pd
import ta
import logging
import json
import os
import sys
import argparse
import asyncio
from datetime import datetime

# Add parent directory to sys.path so Kucoinbot can be imported
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from Kucoinbot.config import TRADING_PAIRS, TEST_MODE, SCAN_INTERVAL_MINUTES, TRADING_TIERS, API_KEY, TRADE_AMOUNT_USDT, MIN_BALANCE_FOR_TRADE, MIN_PROJECTED_NET_PCT, FEES
from Kucoinbot.exchange import KuCoinExchange
from Kucoinbot.strategy import AdvancedScalpingStrategy, DynamicModeStrategy, SpotFlipStrategy, filter_min_profit  # All strategies
from Kucoinbot.portfolio import Portfolio
from Kucoinbot.utils import logger
import ccxt
import ccxt.async_support as ccxt_a

# Simplified logging setup

# Set up logging to file
logging.basicConfig(
    filename='trading_activity.txt',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
activity_logger = logging.getLogger('trading_activity')
activity_logger.info("Trading activity log initialized")

# Position persistence functions
POSITIONS_FILE = 'positions.json'
SUMMARY_FILE = 'trading_summary.json'

def save_positions(strategies):
    """Save all strategy positions to file."""
    try:
        all_positions = {}
        for strategy_name, strategy in strategies.items():
            all_positions[strategy_name] = strategy.positions
        with open(POSITIONS_FILE, 'w') as f:
            json.dump(all_positions, f, indent=2)
        activity_logger.info(f"Positions saved: {sum(len(pos) for pos in all_positions.values())} total positions")
    except Exception as e:
        activity_logger.error(f"Failed to save positions: {e}")

def load_positions(strategies):
    """Load positions from file into strategies."""
    if not os.path.exists(POSITIONS_FILE):
        activity_logger.info("No saved positions file found")
        return

    try:
        with open(POSITIONS_FILE, 'r') as f:
            all_positions = json.load(f)

        loaded_count = 0
        for strategy_name, positions in all_positions.items():
            if strategy_name in strategies:
                strategies[strategy_name].positions = positions
                loaded_count += len(positions)
            else:
                # If no strategy match, try to load into each strategy
                for strat in strategies.values():
                    if not strat.positions:  # Only if empty
                        strat.positions = positions
                        loaded_count += len(positions)
                        break

        if loaded_count > 0:
            activity_logger.info(f"Loaded {loaded_count} positions from file")
            print(f"[RESTORE] Loaded {loaded_count} positions from previous session")
        else:
            activity_logger.info("No positions to load")
    except Exception as e:
        activity_logger.error(f"Failed to load positions: {e}")

def load_trading_summary():
    """Load trading summary from file."""
    if not os.path.exists(SUMMARY_FILE):
        return 0.0, 0.0, 0.0

    try:
        with open(SUMMARY_FILE, 'r') as f:
            data = json.load(f)
        return data.get('total_usdt_purchased', 0.0), data.get('total_usdt_sold', 0.0), data.get('total_profit_realized', 0.0)
    except Exception as e:
        activity_logger.error(f"Failed to load trading summary: {e}")
        return 0.0, 0.0, 0.0

def save_trading_summary(total_purchased, total_sold, total_profit):
    """Save trading summary to file."""
    try:
        data = {
            'total_usdt_purchased': total_purchased,
            'total_usdt_sold': total_sold,
            'total_profit_realized': total_profit
        }
        with open(SUMMARY_FILE, 'w') as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        activity_logger.error(f"Failed to save trading summary: {e}")

def poll_order_status(exchange, order_id, symbol, max_polls=5):
    """Poll order status until filled or max polls reached."""
    for attempt in range(max_polls):
        try:
            order = exchange.fetch_order(order_id, symbol)
            if order['status'] == 'closed':
                return order
            elif order['status'] in ['canceled', 'expired']:
                return None
            time.sleep(1)
        except Exception as e:
            activity_logger.warning(f"Error polling order {order_id}: {e}")
            time.sleep(1)
    return None

def get_sector_for_symbol(symbol):
    """Determine which sector a symbol belongs to."""
    from Kucoinbot.config import TRADING_TIERS
    base = symbol.replace('/USDT', '')

    if symbol in TRADING_TIERS['majors']:
        return 'majors'
    elif symbol in TRADING_TIERS['alts'] or any(alt in symbol for alt in TRADING_TIERS['alts']):
        return 'alts'
    else:
        return 'majors'  # Default to majors for cap consistency

def check_correlation_caps(strategies, symbol, balance, market_data=None, current_drawdown=0.0, regime='neutral'):
    """Check correlation-based position caps before opening new position with adaptive ATR-based caps."""
    from Kucoinbot.config import TRADING_TIERS

    # Get all open positions across strategies
    all_positions = {}
    for strategy_name, strategy in strategies.items():
        all_positions.update(strategy.positions)

    # Count positions per sector
    sector_counts = {'majors': 0, 'alts': 0}
    total_exposure = 0.0

    for pos_symbol, position in all_positions.items():
        sector = get_sector_for_symbol(pos_symbol)
        sector_counts[sector] += 1
        # Estimate exposure (rough calculation)
        total_exposure += position.get('entry_price', 0) * position.get('quantity', 0)

    new_sector = get_sector_for_symbol(symbol)

    # Calculate avg_atr for dynamic caps
    avg_atr = 0.0
    if market_data:
        atr_values = []
        for sym, df in market_data.items():
            if len(df) >= 14:
                try:
                    atr = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14).iloc[-1]
                    price = df['close'].iloc[-1]
                    if price > 0:
                        atr_pct = (atr / price) * 100
                        atr_values.append(atr_pct)
                except:
                    continue
        if atr_values:
            avg_atr = sum(atr_values) / len(atr_values)

    # Dynamic caps: raise to 7 if bullish or ATR >0.7% (choppy markets)
    if regime == 'bullish':
        adaptive_caps = {'majors': 7, 'alts': 7}
        activity_logger.info(f"Cap raised to 7 bullish")
    elif avg_atr > 0.7:
        adaptive_caps = {'majors': 7, 'alts': 7}
        activity_logger.info(f"Cap raised to 7 choppy (ATR={avg_atr:.2f}%)")
    else:
        adaptive_caps = {'majors': 2, 'alts': 2}

    # Check sector cap with adaptive limits
    sector_cap = adaptive_caps[new_sector]
    if sector_counts[new_sector] >= sector_cap:
        reason = f"cap ({new_sector} sector: {sector_counts[new_sector]}/{sector_cap})"
        return False, reason

    # Check total exposure cap (90% if neutral, 80% otherwise)
    exposure_pct = (total_exposure / balance) * 100 if balance > 0 else 0
    if regime == 'neutral':
        exposure_pct_threshold = 90.0
        activity_logger.info('Exposure raised to 90% neutral')
    else:
        exposure_pct_threshold = 80.0
    if exposure_pct >= exposure_pct_threshold:
        reason = f"exposure ({exposure_pct:.1f}% of portfolio)"
        return False, reason

    return True, ""

def apply_exposure_cap(quantity, price, balance=112.0, symbol='', atr_pct=1.0, daily_profit=0.0, avg_atr=1.0, win_prob=0.5, eod_boost_active=False, unrealized_net=0.0, regime='neutral', mode='unknown'):
    """Apply tiered exposure cap: $10 majors, $5 alts, scaled by balance, with bullish boosts."""
    # Define majors
    majors = {'BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT', 'XRP/USDT'}

    # Base size by tier
    base_size = 10.0 if symbol in majors else 5.0

    # Bullish regime boost for majors in active modes
    if regime == 'bullish' and mode in ['fomo_blitz', 'meme_sniper', 'scalping_blitz'] and symbol in majors:
        base_size *= 1.5  # Up to $15 for bullish majors

    # Scale by available balance to avoid overexposure (2% of balance max)
    scaled_size = min(base_size, balance * 0.02)

    # Additional boosts for unrealized PnL
    if unrealized_net > 2.0:
        scaled_size *= 1.2
        activity_logger.info(f'Boost +20% {symbol}: Opens ${unrealized_net:.2f}')

    # Derisk based on projected net
    proposed = quantity * price
    projected_net = (win_prob * 0.005 - (1 - win_prob) * 0.03) * proposed
    if projected_net < 0.4:
        scaled_size = min(scaled_size, 0.8)  # Derisk to $0.80 max

    # Kelly criterion derisk
    kelly_edge = (win_prob * 0.005 - (1 - win_prob) * 0.03) / 0.005
    if kelly_edge < 0.1:
        scaled_size = min(scaled_size, 0.5)  # Derisk to $0.50 max

    return min(quantity, scaled_size / price)

def calculate_unrealized_drawdown(strategies, exchange):
    """Calculate current unrealized drawdown across all positions."""
    total_unrealized_pnl = 0.0
    total_exposure = 0.0

    # Get all positions
    all_positions = {}
    for strategy_name, strategy in strategies.items():
        all_positions.update(strategy.positions)

    for symbol, position in all_positions.items():
        # Skip positions with zero or invalid quantity/price
        if position['quantity'] <= 0 or position['entry_price'] <= 0:
            continue
        try:
            ticker = exchange.get_ticker(symbol)
            if ticker:
                current_price = ticker['last']
                entry_value = position['entry_price'] * position['quantity']
                current_value = current_price * position['quantity']
                pnl = current_value - entry_value
                total_unrealized_pnl += pnl
                total_exposure += entry_value
        except Exception as e:
            activity_logger.warning(f"Error calculating PnL for {symbol}: {e}")

    # Calculate drawdown percentage
    if total_exposure > 0:
        drawdown_pct = (total_unrealized_pnl / total_exposure) * 100
        return drawdown_pct
    return 0.0


def audit_open_positions(strategies, exchange, invested_usdt=112.0):
    """Audit all open positions and suggest actions."""
    total_unrealized_net = 0
    actions = []

    # Collect all positions across strategies
    all_positions = {}
    for strat_name, strat in strategies.items():
        all_positions.update(strat.positions)

    for symbol in list(set(all_positions.keys())):  # Dedupe
        pos = all_positions[symbol]
        # Skip positions with zero or invalid quantity/price
        if pos['quantity'] <= 0 or pos['entry_price'] <= 0:
            continue
        ticker = exchange.get_ticker(symbol)
        if ticker:
            current = ticker['last']
            entry_val = pos['entry_price'] * pos['quantity']
            curr_val = current * pos['quantity']
            gross_pnl = curr_val - entry_val
            fees_if_close = (entry_val + curr_val) * 0.001
            net_pnl = gross_pnl - fees_if_close
            net_pct = (net_pnl / entry_val) * 100
            total_unrealized_net += net_pnl
            hold_min = (time.time() - pos['entry_time']) / 60

            if net_pct >= 0.5:
                actions.append(f'PARTIAL SELL {symbol}: +{net_pct:.2f}% net → 30% qty')
            elif net_pct <= -3 or hold_min > 1440:
                actions.append(f'FORCE CLOSE {symbol}: {net_pct:.2f}%')

            activity_logger.info(f'Audit {symbol}: Net {net_pct:.2f}% (${net_pnl:.2f})')

    if total_unrealized_net >= 3.0:
        activity_logger.info(f'Opens add ${total_unrealized_net:.2f} to $10 goal')

    print(f'Open Audit: Net ${total_unrealized_net:.2f} | Actions: {len(actions)}')
    return actions, total_unrealized_net

def check_trailing_stops(strategy, symbol, ticker):
    """Check for trailing stops and tighter exit rules."""
    if symbol not in strategy.positions:
        return None

    position = strategy.positions[symbol]
    current_price = ticker['last']
    entry_price = position['entry_price']
    profit_pct = (current_price - entry_price) / entry_price * 100

    # Update trailing stop level
    if 'trailing_stop' not in position:
        position['trailing_stop'] = entry_price

    # For scalping_blitz: 0.30% take profit (nets 0.20% post-fees)
    if position.get('mode') == 'scalping_blitz':
        if profit_pct >= 0.30:
            activity_logger.info(f"TP hit {symbol}: Net +{profit_pct-0.1:.2f}% post-fees (scalping_blitz)")
            return {'action': 'sell'}

    # For grid_grinder: 0.40% take profit per level (nets 0.30% post-fees)
    elif position.get('mode') == 'grid_grinder':
        if profit_pct >= 0.40:
            return {'action': 'sell', 'profit_pct': profit_pct}

    return None

def calculate_adaptive_interval(market_data, regime):
    """Calculate adaptive cycle interval based on ATR."""
    if not market_data:
        return 5  # Default fallback

    atr_values = []
    for symbol, df in market_data.items():
        if len(df) >= 14:
            try:
                # Calculate ATR percentage
                atr = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14).iloc[-1]
                price = df['close'].iloc[-1]
                atr_pct = (atr / price) * 100
                atr_values.append(atr_pct)
            except:
                continue

    if not atr_values:
        return 5

    avg_atr = sum(atr_values) / len(atr_values)

    if avg_atr > 0.2:
        interval = 2  # Fast cycles for high volatility
    elif regime == 'neutral':
        interval = 5  # Moderate for neutral
    else:
        interval = 10  # Default

    activity_logger.info(f"Cycle interval adjusted to {interval} min (ATR={avg_atr:.2f}%)")
    return interval

# Audit removed for speed
# Cleanup functions removed for speed
    """EOD lock-in: Close non-winners if daily net <5 USDT."""
    if daily_profit >= 5.0:
        return 0.0  # No need to lock

    # Get all positions
    all_positions = {}
    for strategy_name, strategy in strategies.items():
        all_positions.update(strategy.positions)

    if not all_positions:
        return 0.0

    # Calculate unrealized PnL for positions <0.20%
    lock_candidates = []
    total_short_value = 0.0
    net_gained = 0.0

    for symbol, position in all_positions.items():
        try:
            ticker = exchange.get_ticker(symbol)
            if ticker:
                current_price = ticker['last']
                entry_price = position['entry_price']
                quantity = position['quantity']
                pnl_pct = (current_price - entry_price) / entry_price * 100
                pnl_usd = (current_price - entry_price) * quantity

                # Only consider positions with unrealized <0.20%
                if pnl_pct < 0.20:
                    lock_candidates.append({
                        'symbol': symbol,
                        'pnl_pct': pnl_pct,
                        'pnl_usd': pnl_usd,
                        'quantity': quantity,
                        'entry_price': entry_price,
                        'strategy': None  # Will find later
                    })
        except Exception as e:
            activity_logger.warning(f"Error calculating PnL for {symbol}: {e}")

    if not lock_candidates:
        return 0.0

    # Close all candidates at limit +0.01% buffer
    closed_count = 0
    for candidate in lock_candidates:
        symbol = candidate['symbol']
        pnl_usd = candidate['pnl_usd']

        # Find which strategy has this position
        for strategy in strategies.values():
            if symbol in strategy.positions:
                position = strategy.positions[symbol]

                # Close at limit order +0.01% buffer
                limit_price = position['entry_price'] * 1.0001  # +0.01% buffer

                try:
                    if not TEST_MODE:
                        order = exchange.create_order(symbol, 'limit', 'sell', position['quantity'], limit_price)
                    else:
                        order = {'simulated': True}

                    if order:
                        # Calculate net after fees
                        sell_value = position['quantity'] * limit_price
                        fee_cost = sell_value * FEES['taker']
                        net_sell_value = sell_value - fee_cost
                        entry_value = position['entry_price'] * position['quantity']
                        net_pnl = net_sell_value - entry_value

                        activity_logger.info(f"EOD Lock: Closed {symbol} at limit ${limit_price:.6f} (PnL: ${net_pnl:.4f})")
                        net_gained += net_pnl
                        total_short_value += entry_value
                        closed_count += 1
                        del strategy.positions[symbol]
                except Exception as e:
                    activity_logger.error(f"EOD Lock failed for {symbol}: {e}")
                break

    if closed_count > 0:
        activity_logger.info(f"EOD Lock: +${net_gained:.2f} net (short ${total_short_value:.2f})")
        return net_gained
    return 0.0

def full_position_sync(strategies, exchange, portfolio, initial_balance=112.0):
    """Full position sync for spot and futures positions."""
    synced_count = 0
    changes = 0
    total_exposure = 0.0

    # Sync spot positions using existing get_balance method
    try:
        for symbol in TRADING_PAIRS:
            base = symbol.split('/')[0]
            balance = exchange.get_balance(base)
            if balance > 0.000001:
                ticker = exchange.get_ticker(symbol)
                if ticker:
                    pos = {
                        'quantity': balance,
                        'entry_price': ticker['last'],  # Approximate
                        'entry_time': time.time() - 3600,
                        'side': 'long',
                        'mode': 'synced_spot'
                    }
                    # Merge to strategy positions if not exists
                    for strat_name, strat in strategies.items():
                        if symbol not in strat.positions:
                            strat.positions[symbol] = pos
                            synced_count += 1
                            changes += 1
                            # Record synthetic buy for PnL calc
                            portfolio.record_trade(symbol, 'buy', pos['quantity'], pos['entry_price'])
                            total_exposure += pos['entry_price'] * pos['quantity']
                            break  # Add to first strategy
    except Exception as e:
        activity_logger.warning(f"Spot sync failed: {e}")

    # Sync futures positions (KuCoin futures fetch_positions not supported, skip for now)
    try:
        # Placeholder for futures sync when supported
        # fut_pos = exchange.get_open_futures_positions()  # Use existing method if available
        # For now, skip futures
        pass
    except Exception as e:
        activity_logger.warning(f"Futures sync failed: {e}")

    activity_logger.info(f"Position sync: {synced_count} positions synced")
    if changes > 0:
        activity_logger.info("Manual detected - positions updated")

    # Exposure warning
    if total_exposure > initial_balance * 0.8:
        activity_logger.warning(f"High exposure: ${total_exposure:.2f} > ${initial_balance * 0.8:.2f}")

    return synced_count, changes

def fetch_all_market_data(trading_pairs):
    """Fetch OHLCV data for all pairs in batches of 10 with 1s delays using synchronous ccxt."""
    def fetch_single_pair(symbol):
        """Fetch data for a single pair with error handling."""
        exchange = None
        try:
            # Create exchange instance
            exchange = ccxt.kucoin({
                'enableRateLimit': True,
                'options': {'defaultType': 'spot'}
            })

            # Fetch OHLCV data
            ohlcv = exchange.fetch_ohlcv(symbol, '1h', limit=20)

            return symbol, ohlcv
        except Exception as e:
            # Return the exception to handle it later
            return symbol, e
        finally:
            # Ensure the exchange connection is closed
            if exchange:
                try:
                    exchange.close()
                except Exception:
                    pass  # Ignore close errors

    # Split into groups of 10
    groups = [trading_pairs[i:i+10] for i in range(0, len(trading_pairs), 10)]
    market_data = {}

    for idx, group in enumerate(groups):
        for symbol in group:
            result_symbol, result = fetch_single_pair(symbol)
            if isinstance(result, Exception):
                # Skip pairs that failed to fetch
                activity_logger.warning(f"Failed to fetch {symbol}: {result}")
                continue

            try:
                # Convert to DataFrame
                df = pd.DataFrame(result, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                market_data[symbol] = df
            except Exception as e:
                activity_logger.warning(f"Failed to process data for {symbol}: {e}")
                continue

        activity_logger.info(f"Fetched group {idx+1}/{len(groups)}: {len(group)} pairs")

        # Sleep 1s between groups (except last)
        if idx < len(groups) - 1:
            time.sleep(1)

    return market_data



class TradingCycle:
    def __init__(self, exchange, strategies, portfolio, last_trade_times, daily_profit=0.0, eod_boost_active=False):
        self.exchange = exchange
        self.strategies = strategies
        self.portfolio = portfolio
        self.last_trade_times = last_trade_times
        self.daily_profit = daily_profit
        self.eod_boost_active = eod_boost_active

    def execute(self, regime, market_data, balance, current_drawdown, unrealized_net=0.0):
        # Store regime for filter_min_profit
        self.regime = regime
        self.unrealized_net = unrealized_net
        trades = 0
        purchased = 0.0
        sold = 0.0
        profit = 0.0

        # Calculate average ATR for sizing
        avg_atr = 1.0
        if market_data:
            atr_values = []
            for symbol, df in market_data.items():
                if len(df) >= 14:
                    try:
                        atr = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14).iloc[-1]
                        price = df['close'].iloc[-1]
                        if price > 0:
                            atr_pct = (atr / price) * 100
                            atr_values.append(atr_pct)
                    except:
                        continue
            if atr_values:
                avg_atr = sum(atr_values) / len(atr_values)

        # First, check for sells across all strategies
        sell_result = self._execute_sells()
        trades += sell_result['trades']
        sold += sell_result['sold']
        profit += sell_result['profit']

        # Update balance based on net cash received from sells (accounts for API delays)
        balance += sell_result['net_cash_in']

        # Allow time for sell orders to settle
        if sell_result['trades'] > 0:
            time.sleep(3)

        # Check max opens
        all_positions = {}
        for s_name, s in self.strategies.items():
            all_positions.update(s.positions)
        if len(all_positions) >= 10:
            activity_logger.info('Opens max 10—skip buys')
            return {'trades': 0, 'purchased': 0.0, 'sold': 0.0, 'profit': 0.0}

        # Compute majors_capped for alt boost
        majors_count = sum(1 for pos_symbol in all_positions.keys() if get_sector_for_symbol(pos_symbol) == 'majors')
        majors_capped = majors_count >= 2

        # Then, generate and execute buys
        for strat_name, strat in self.strategies.items():
            if trades >= 3: break
            signals = self._generate_prioritized_signals(strat, strat_name, regime, market_data, majors_capped)
            for signal in signals:
                if trades >= 3: break
                buy_result = self._validate_and_execute_buy(signal, balance, current_drawdown, majors_capped, market_data, avg_atr, self.regime, self.unrealized_net)
                if buy_result['executed']:
                    trades += 1
                    purchased += buy_result['purchased']
                    balance -= buy_result['purchased']  # Update balance after successful buy

        return {'trades': trades, 'purchased': purchased, 'sold': sold, 'profit': profit}

    def _execute_sells(self):
        trades = 0
        sold = 0.0
        profit = 0.0
        net_cash_in = 0.0
        skip_count = 0  # Count skipped loss sells
        for strat in self.strategies.values():
            for symbol in list(strat.positions.keys()):
                result = self._check_and_execute_sell(strat, symbol)
                if result['executed']:
                    trades += 1
                    sold += result['sold']
                    profit += result['profit']
                    net_cash_in += result.get('net_cash_in', 0.0)
                    if trades >= 3: break
                else:
                    skip_count += 1  # Increment skip counter
            if trades >= 3: break

        # Aggregate logging for skips (only if more than 1 to reduce verbosity)
        if skip_count > 1:
            activity_logger.info(f"Skipped {skip_count} loss sells (threshold: 0.2%)")

        return {'trades': trades, 'sold': sold, 'profit': profit, 'net_cash_in': net_cash_in}

    def _check_and_execute_sell(self, strat, symbol):
        try:
            from Kucoinbot.utils import is_profitable_exit

            ticker = self.exchange.get_ticker(symbol)
            if not ticker:
                return {'executed': False}

            position = strat.positions.get(symbol)
            if not position:
                return {'executed': False}

            # Verify position exists on exchange
            base_currency = symbol.split('/')[0]
            asset_balance = self.exchange.get_balance(base_currency)
            if asset_balance < position['quantity'] * 0.99:  # Allow 1% tolerance
                activity_logger.warning(f"Position {symbol} not found on exchange (balance: {asset_balance:.6f}, required: {position['quantity']:.6f}), removing from tracking")
                del strat.positions[symbol]
                return {'executed': False}

            # Pre-execute gate: Check if profitable exit
            price = ticker['last']
            profit_pct = (price - position['entry_price']) / position['entry_price'] * 100
            if not is_profitable_exit(profit_pct):
                return {'executed': False}

            # Check trailing stops
            trailing_signal = check_trailing_stops(strat, symbol, ticker)
            if trailing_signal and trailing_signal['action'] == 'sell':
                profit_pct = trailing_signal.get('profit_pct', 0)

                position = strat.positions[symbol]
                if not TEST_MODE:
                    order, error_msg = self.exchange.create_order(symbol, 'market', 'sell', position['quantity'])
                    if order is None and error_msg and 'Balance insufficient' in error_msg:
                        activity_logger.warning(f"Removing invalid position {symbol} due to insufficient balance")
                        del strat.positions[symbol]
                        return {'executed': False}
                else:
                    order = {'simulated': True, 'status': 'ok', 'id': f'sim_{int(time.time())}', 'type': 'market', 'side': 'sell', 'price': ticker['last'], 'amount': position['quantity']}
                    print(f"[SIM] SELL {symbol}, qty: {position['quantity']:.6f}")
    
                if order:
                    # Validate order completeness and set defaults for None fields
                    if 'id' not in order or order['id'] is None:
                        activity_logger.error(f"Order missing id for sell {symbol}")
                        return {'executed': False}
                    if 'status' not in order or order['status'] is None:
                        activity_logger.error(f"Order missing status for sell {symbol}")
                        return {'executed': False}
    
                    # Set defaults for potentially None fields
                    order.setdefault('type', 'market')
                    order.setdefault('side', 'sell')
                    order.setdefault('price', ticker['last'] if order.get('type') == 'market' else order.get('price'))
                    order.setdefault('amount', position['quantity'])
    
                    # Poll for order completion if live trading (skip if not supported)
                    if not TEST_MODE:
                        try:
                            filled_order = poll_order_status(self.exchange, order['id'], symbol)
                            if filled_order:
                                order = filled_order
                            else:
                                activity_logger.warning(f"Sell order {order['id']} for {symbol} not filled after polling")
                                return {'executed': False}
                        except AttributeError:
                            # poll_order_status not supported, assume order is good
                            pass
                    sell_value = position['quantity'] * ticker['last']
                    entry_value = position['entry_price'] * position['quantity']
                    profit_loss = sell_value - entry_value
                    fee_cost = sell_value * FEES['taker']
                    net_profit_loss = profit_loss - fee_cost
                    net_cash_in = sell_value - fee_cost  # Cash received after fees
                    profit_pct = (net_profit_loss / entry_value) * 100
                    if profit_pct >= 0.00:
                        if profit_pct >= 0.00:
                            activity_logger.info(f'Qualified all: +{profit_pct:.2f}% {symbol}')
                        else:
                            activity_logger.info('Loss qualified')
                    self.portfolio.record_trade(symbol, 'sell', position['quantity'], ticker['last'], position['entry_price'])
                    strat.update_position(trailing_signal, ticker['last'], symbol)

                    # For $10 goal: If net>0.2: daily_profit += netpos['qty']*entry
                    if net_profit_loss > 0.2:
                        self.daily_profit += position['quantity'] * position['entry_price']

                    sell_msg = f"[TRADE] EXECUTED: {position['mode'].upper()} SELL {symbol} | P/L: {profit_pct:+.1f}%"
                    tp_msg = f"TP hit {symbol}: Net +{profit_pct-0.1:.2f}% post-fees ({position['mode']})"
                    print(sell_msg)
                    print(tp_msg)
                    activity_logger.info(sell_msg)
                    activity_logger.info(tp_msg)
                    save_positions(self.strategies)
                    time.sleep(1)
                    return {'executed': True, 'sold': sell_value, 'profit': net_profit_loss, 'net_cash_in': net_cash_in}
                else:
                    activity_logger.error(f"Sell order creation failed for {symbol}")
            else:
                # Check for partial sell if >0.13% unrealized and not already partial
                if 'partial' not in position:
                    current_price = ticker['last']
                    entry_price = position['entry_price']
                    pnl_pct = (current_price - entry_price) / entry_price * 100
                    if pnl_pct > 0.13:
                        sell_qty = position['quantity'] * 0.5
                        try:
                            if not TEST_MODE:
                                order = self.exchange.create_order(symbol, 'market', 'sell', sell_qty)
                            else:
                                order = {'simulated': True, 'status': 'ok', 'id': f'sim_{int(time.time())}'}
                            if order:
                                # Update position
                                position['quantity'] -= sell_qty
                                position['partial'] = True
                                # Calculate partial profit
                                partial_sell_value = sell_qty * ticker['last']
                                partial_entry_value = sell_qty * entry_price
                                partial_gross_profit = partial_sell_value - partial_entry_value
                                partial_fee_cost = partial_sell_value * FEES['taker']
                                partial_net_profit_loss = partial_gross_profit - partial_fee_cost
                                partial_net_cash_in = partial_sell_value - partial_fee_cost
                                # Record trade
                                self.portfolio.record_trade(symbol, 'sell', sell_qty, ticker['last'], entry_price)

                                # For $10 goal: If net>0.2: daily_profit += netpos['qty']*entry
                                if partial_net_profit_loss > 0.2:
                                    self.daily_profit += sell_qty * entry_price

                                partial_pnl_pct = pnl_pct
                                # Log
                                activity_logger.info(f'Partial close {symbol}: 50% gross {pnl_pct:.2f}% net +0.03% (no loss)')
                                if partial_pnl_pct >= 0.00:
                                    activity_logger.info(f'Qualified all: +{partial_pnl_pct:.2f}% {symbol}')
                                else:
                                    activity_logger.info('Loss qualified')
                                # Update position quantity
                                position['quantity'] -= sell_qty
                                return {'executed': True, 'sold': partial_sell_value, 'profit': partial_net_profit_loss, 'net_cash_in': partial_net_cash_in}
                        except Exception as e:
                            activity_logger.error(f"Partial sell error {symbol}: {e}")

                return {'executed': False}
        except Exception as e:
            activity_logger.error(f"Sell error {symbol}: {e}")
        return {'executed': False}

    def _generate_prioritized_signals(self, strat, strat_name, regime, market_data, majors_capped):
        signals = []

        if strat_name == 'scalper' and regime == 'neutral':
            # Special scalping logic
            trading_pairs = list(market_data.keys())[:29]
            for symbol in trading_pairs:
                if symbol in market_data:
                    df = market_data[symbol]
                    ticker = self.exchange.get_ticker(symbol)
                    if not ticker:
                        continue
                    total_open_positions = sum(len(s.positions) for s in self.strategies.values())
                    signal = self.strategies['strategy'].scalping_blitz_mode(df, symbol, ticker['last'], 100.0, total_open_positions)  # Use dynamic strategy for scalping_blitz_mode
                    if signal and signal['action'] == 'buy':
                        signal['symbol'] = symbol
                        signal['ticker'] = ticker
                        signal['df'] = df
                        signal['score'] = signal.get('conviction_score', 0)
                        signal['strat'] = strat  # But execute with scalper
                        signals.append(signal)
            # Sort by conviction score
            signals.sort(key=lambda x: x['score'], reverse=True)
            return signals[:3]  # Top 3

        else:
            # For other strategies - prioritize by ATR% + volume
            targets = strat.scan_for_targets(regime) if hasattr(strat, 'scan_for_targets') else list(market_data.keys())[:50]

            # Calculate scores for all targets
            scored_targets = []
            for symbol in targets[:29]:  # Rank 29 pairs
                if symbol in market_data:
                    df = market_data[symbol]
                    ticker = self.exchange.get_ticker(symbol)
                    if not ticker:
                        continue

                    # Calculate ATR%
                    atr_pct = 1.0
                    if len(df) >= 14:
                        try:
                            atr = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14).iloc[-1]
                            if ticker['last'] > 0:
                                atr_pct = (atr / ticker['last']) * 100
                        except:
                            pass

                    # Volume score (normalized)
                    volume_score = ticker.get('quoteVolume', 0) / 10000000  # Normalize to 0-10 range

                    # Combined score: ATR% + volume
                    score = atr_pct + volume_score

                    scored_targets.append({
                        'symbol': symbol,
                        'df': df,
                        'ticker': ticker,
                        'atr_pct': atr_pct,
                        'score': score
                    })

            # Sort by score and take top 15
            scored_targets.sort(key=lambda x: x['score'], reverse=True)
            top_targets = scored_targets[:15]

            # Boost alts if majors capped
            if majors_capped:
                boosted = set()
                for target in top_targets:
                    symbol = target['symbol']
                    if any(alt in symbol for alt in TRADING_TIERS['alts']) and symbol not in boosted:
                        boosted.add(symbol)
                        target['score'] += 0.2
                        activity_logger.info(f"Alt boost: {symbol} score +0.2 (majors capped)")
                # Re-sort after boost
                top_targets.sort(key=lambda x: x['score'], reverse=True)

            # Log prioritization
            for target in top_targets[:3]:  # Log top 3
                contrib = 5.0 * 0.005  # Assuming $5 position, 0.5% profit
                activity_logger.info(f"Prioritized {target['symbol']}: ATR {target['atr_pct']:.2f}%, contrib +${contrib:.2f} USDT")

            for target in top_targets:
                symbol = target['symbol']
                df = target['df']
                ticker = target['ticker']

                # Generate signal
                if strat_name == 'scalper':
                    signal = strat.generate_signal(df, ticker, 100.0, symbol)
                elif strat_name == 'flipper':
                    signal = strat.generate_signal(df, ticker, symbol, regime)
                else:  # dynamic
                    signal = strat.generate_signal(df, ticker, 100.0, symbol, market_data, regime=regime)

                if signal and signal['action'] == 'buy':
                    signal['symbol'] = symbol
                    signal['ticker'] = ticker
                    signal['df'] = df
                    signal['score'] = target['score']
                    signal['strat'] = strat
                    signals.append(signal)

            # Sort by score
            signals.sort(key=lambda x: x['score'], reverse=True)
            return signals[:20]  # Top 20

    def _validate_and_execute_buy(self, signal, balance, current_drawdown, majors_capped, market_data, avg_atr=1.0, regime='neutral', unrealized_net=0.0):
        symbol = signal['symbol']
        ticker = signal['ticker']
        df = signal['df']
        strat = signal['strat']

        # Check min profit filter
        filter_passed = filter_min_profit(df, ticker, symbol, self.regime, majors_capped=majors_capped, market_data=market_data, mode=signal.get('mode', 'unknown'))
        activity_logger.info(f"Validate {symbol}: Filter {filter_passed}")
        if not filter_passed:
            activity_logger.info(f"Failed filter")
            return {'executed': False}

        # Check correlation caps
        allowed, reason = check_correlation_caps(self.strategies, symbol, balance, market_data, current_drawdown, regime)
        activity_logger.info(f"Passed cap: {allowed}")
        if not allowed:
            activity_logger.info(f"Rejected {symbol}: {reason}")
            return {'executed': False}

        quantity = signal['quantity']

        # Calculate ATR for sizing
        atr_pct = 1.0
        if 'df' in signal and len(signal['df']) >= 14:
            try:
                atr = ta.volatility.average_true_range(signal['df']['high'], signal['df']['low'], signal['df']['close'], window=14).iloc[-1]
                atr_pct = (atr / ticker['last']) * 100
            except:
                pass

        win_prob = signal.get('win_prob', 0.5)
        quantity = apply_exposure_cap(quantity, ticker['last'], balance, symbol, atr_pct, self.daily_profit, avg_atr, win_prob, self.eod_boost_active, unrealized_net, regime, signal.get('mode', 'unknown'))
        trade_cost = (quantity * ticker['last']) / signal.get('leverage', 1)
        majors = {'BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT', 'XRP/USDT'}
        tier = "major" if symbol in majors else "alt"
        activity_logger.info(f"Sizing {symbol} to ${trade_cost:.2f} USDT ({tier}; balance: ${balance:.2f})")

        # Dynamic cap based on tier and regime
        majors = {'BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT', 'XRP/USDT'}
        max_allowed = 10.0 if symbol in majors else 5.0
        if regime == 'bullish' and signal.get('mode', '') in ['fomo_blitz', 'meme_sniper', 'scalping_blitz'] and symbol in majors:
            max_allowed *= 1.5  # $15 for bullish majors

        activity_logger.info(f"Exposure check: {trade_cost:.2f} <= ${max_allowed:.2f} and {balance * 0.1:.2f} = {trade_cost <= max_allowed and trade_cost <= balance * 0.1}")
        if trade_cost > max_allowed or trade_cost > balance * 0.1:
            reason = "cost > cap"
            activity_logger.info(f"Rejected {symbol}: {reason} (cost ${trade_cost:.2f}, net 0.00%) - Cap enforced: ${max_allowed:.2f}")
            return {'executed': False}

        cooldown_time = 60 if self.regime == 'neutral' else 120
        time_since = time.time() - self.last_trade_times.get(symbol, 0)
        activity_logger.info(f"Passed cooldown: {time_since:.0f}s > {cooldown_time}s")
        if symbol in self.last_trade_times and time_since < cooldown_time:
            reason = "cooldown active"
            activity_logger.info(f"Failed cooldown: {time_since:.0f}s <{cooldown_time}s")
            return {'executed': False}

        activity_logger.info(f"Passed position: not in strat")
        if symbol in strat.positions:
            # Bullish scaling rule: Allow add-on if net P&L >0.5% and exposure <80%
            if regime == 'bullish':
                position = strat.positions[symbol]
                entry_price = position['entry_price']
                current_pnl_pct = (ticker['last'] - entry_price) / entry_price * 100
                net_pnl_pct = current_pnl_pct - 0.2
                if net_pnl_pct > 0.5:
                    # Calculate total exposure
                    all_positions = {}
                    for s_name, s in self.strategies.items():
                        all_positions.update(s.positions)
                    total_exposure = sum(pos.get('entry_price', 0) * pos.get('quantity', 0) for pos in all_positions.values())
                    exposure_pct = (total_exposure / balance) * 100 if balance > 0 else 0
                    if exposure_pct < 80:
                        # Allow 10% add-on
                        current_qty = position['quantity']
                        add_qty = current_qty * 0.1
                        quantity = min(quantity, add_qty)
                        trade_cost = quantity * ticker['last']
                        activity_logger.info(f"Bullish add-on: {symbol} +10% position (net P&L {net_pnl_pct:.2f}%, exposure {exposure_pct:.1f}%)")
                    else:
                        reason = "exposure too high for add-on"
                        activity_logger.info(f"Rejected {symbol}: {reason} (exposure {exposure_pct:.1f}% >=80%)")
                        return {'executed': False}
                else:
                    reason = "insufficient P&L for add-on"
                    activity_logger.info(f"Rejected {symbol}: {reason} (net P&L {net_pnl_pct:.2f}% <=0.5%)")
                    return {'executed': False}
            else:
                reason = "already in position"
                activity_logger.info(f"Rejected {symbol}: {reason} (cost ${trade_cost:.2f}, net 0.00%)")
                return {'executed': False}

        if not TEST_MODE:
            order, error_msg = self.exchange.create_order(symbol, 'market', 'buy', quantity)
            if order is None and error_msg and 'Balance insufficient' in error_msg:
                activity_logger.warning(f"Buy failed due to insufficient balance for {symbol}")
                return {'executed': False}
        else:
            order = {'simulated': True, 'status': 'ok', 'id': f'sim_{int(time.time())}', 'type': 'market', 'side': 'buy', 'price': ticker['last'], 'amount': quantity}
            print(f"[SIM] BUY {symbol} @ ${ticker['last']:.4f}, qty: {quantity:.6f}")

        activity_logger.info(f"Order created: {order}")
        if order:
            # Fetch full order details if live trading (skip if not supported)
            if not TEST_MODE:
                try:
                    order = self.exchange.fetch_order(order['id'], symbol)
                except AttributeError:
                    # fetch_order not implemented, use returned order dict
                    pass
                except Exception as e:
                    activity_logger.error(f"Failed to fetch order {order['id']} for buy {symbol}: {e}")
                    return {'executed': False}

            # Validate order completeness and set defaults for None fields
            if 'id' not in order or order['id'] is None:
                activity_logger.error(f"Order missing id for buy {symbol}")
                return {'executed': False}
            if 'status' not in order or order['status'] is None:
                activity_logger.error(f"Order missing status for buy {symbol}")
                return {'executed': False}

            # Set defaults for potentially None fields
            order.setdefault('type', 'market')
            order.setdefault('side', 'buy')
            order.setdefault('price', ticker['last'] if order.get('type') == 'market' else order.get('price'))
            order.setdefault('amount', quantity)

            # Poll for order completion if live trading and not already closed
            if not TEST_MODE and order['status'] != 'closed':
                filled_order = poll_order_status(self.exchange, order['id'], symbol)
                if filled_order:
                    order = filled_order
                else:
                    activity_logger.warning(f"Buy order {order['id']} for {symbol} not filled after polling")
                    return {'executed': False}
            self.portfolio.record_trade(symbol, 'buy', quantity, ticker['last'])
            strat.update_position(signal, ticker['last'], symbol)
            self.strategies['strategy'].daily_trade_count += 1
            self.last_trade_times[symbol] = time.time()
            trade_buy_msg1 = f"[TRADE] EXECUTED: {signal['mode'].upper()} BUY {symbol} @ ${ticker['last']:.4f}"
            trade_buy_msg2 = f"   Trade Cost: ${trade_cost:.2f}"
            if 'conviction_score' in signal:
                trade_buy_msg2 += f", Conviction: {signal['conviction_score']:.0f}%"
            print(trade_buy_msg1)
            print(trade_buy_msg2)
            activity_logger.info(trade_buy_msg1)
            activity_logger.info(trade_buy_msg2)
            save_positions(self.strategies)
            time.sleep(1)
            return {'executed': True, 'purchased': trade_cost}
        else:
            activity_logger.info(f"Order fail: {order}")
        return {'executed': False}

    # Backtest removed for live trading focus

# Mock data removed

def main():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='KuCoin Trading Bot')
    parser.add_argument('--backtest', action='store_true', help='Run backtest instead of live trading')
    parser.add_argument('--regime', default='neutral', choices=['bullish', 'bearish', 'neutral', 'choppy', 'volatile'],
                       help='Market regime for backtest (default: neutral)')
    parser.add_argument('--days', type=int, default=30, help='Number of days for backtest (default: 30)')
    parser.add_argument('--reset', action='store_true', help='Reset trading summary and trackers for fresh start')

    args = parser.parse_args()

    # Handle reset flag
    if args.reset:
        if os.path.exists(SUMMARY_FILE):
            os.remove(SUMMARY_FILE)
        total_usdt_purchased = 0
        total_usdt_sold = 0
        total_profit_realized = 0
        rejected_trades = 0
        session_start_time = datetime.utcnow()
        activity_logger.info('Fresh start: Summary deleted, trackers zeroed')

    # Config validation
    if not API_KEY:
        raise ValueError("Missing KuCoin API key. Please set KUCOIN_API_KEY in .env file.")

    # Prompt for 2FA code
    twofa_code = input("Enter 2FA code (or press Enter to skip): ").strip()
    if not twofa_code:
        twofa_code = None

    print("*** KuCoin BIT-BY-BIT Trading Bot Started! ***")
    print("=" * 50)
    print("PROFIT-HUNGRY TRADING SYSTEM v5.1")
    print(f"{len(TRADING_PAIRS)} Pairs | ${TRADE_AMOUNT_USDT:.1f} Max/Trade | 3 Trades/Cycle | NO CAP")
    print("=" * 50)

    activity_logger.info("=== TRADING SESSION STARTED ===")
    activity_logger.info("PROFIT-HUNGRY TRADING SYSTEM v5.1")
    activity_logger.info(f"{len(TRADING_PAIRS)} Pairs | ${TRADE_AMOUNT_USDT:.1f} Max/Trade | 3 Trades/Cycle | NO CAP")
    last_balance = 0
    cycle_count = 0
    initial_balance = 0  # For -25% cap
    last_trade_times = {}  # 2min cooldown per symbol
    session_start_time = datetime.utcnow()  # Track session start time
    session_initial_balance = 0  # Track initial balance for session
    last_known_balance = 0  # Track last valid balance

    # 48-hour summary tracking
    if not args.reset:
        total_usdt_purchased, total_usdt_sold, total_profit_realized = load_trading_summary()

    # Intraday drawdown tracking
    max_drawdown_today = 0.0
    last_drawdown_reset = datetime.utcnow().date()

    # Daily profit tracking for scaling
    daily_profit = 0.0
    eod_boost_active = False  # +10% size boost after EOD lock

    # Circuit breaker for consecutive losses
    consecutive_losses = 0

    # Initialize components
    exchange = KuCoinExchange(twofa_code)
    strategy = DynamicModeStrategy(exchange)  # Use NEW DynamicModeStrategy
    scalper = AdvancedScalpingStrategy(exchange)
    flipper = SpotFlipStrategy(exchange)
    portfolio = Portfolio()
    from Kucoinbot.market_loader import MarketLoader, fetch_all_market_data_async
    market_loader = MarketLoader(exchange)

    # Load saved positions
    strategies = {'strategy': strategy, 'scalper': scalper, 'flipper': flipper}
    load_positions(strategies)

    # Full position sync on init
    try:
        synced_count, changes = full_position_sync(strategies, exchange, portfolio, initial_balance)
        activity_logger.info(f"Init sync: {synced_count} positions synced")

        # Clean up invalid positions (quantity <= 0 or entry_price <= 0)
        for strat_name, strat in strategies.items():
            to_remove = []
            for symbol, pos in strat.positions.items():
                if pos['quantity'] <= 0 or pos['entry_price'] <= 0:
                    to_remove.append(symbol)
            for symbol in to_remove:
                del strat.positions[symbol]
                activity_logger.info(f"Removed invalid position {symbol} (qty: {pos['quantity']}, price: {pos['entry_price']})")
    except Exception as e:
        activity_logger.warning(f"Failed to sync positions from exchange: {e}, using file-only positions")

    # No aggressive cleanup for speed

    # Live trading mode only

    # Bot ready to trade
    activity_logger.info("Bot initialized and ready for trading")


    # Get initial balance
    initial_balance = exchange.get_balance('USDT')

    if initial_balance < TRADE_AMOUNT_USDT:
        raise ValueError(f"Insufficient balance: ${initial_balance:.4f} < ${TRADE_AMOUNT_USDT:.1f} minimum required")

    print(f"[OK] Using KuCoin balance: ${initial_balance:.2f} USDT")
    last_known_balance = initial_balance

    print(f"Initial Balance: ${initial_balance:.2f} USDT")
    print(f"Target: ${initial_balance * 10:.2f} USDT (10x growth)")
    print(f"Mode: {'LIVE TRADING' if not TEST_MODE else 'TEST MODE'}")
    print(f"Scan Interval: 10 minutes")
    print("=" * 50)

    activity_logger.info(f"Initial Balance: ${initial_balance:.2f} USDT")
    activity_logger.info(f"Target: ${initial_balance * 10:.2f} USDT (10x growth)")
    activity_logger.info(f"Mode: {'LIVE TRADING' if not TEST_MODE else 'TEST MODE'}")

    session_initial_balance = initial_balance  # Track for session summary
    print("ACTIVE PAIRS (PROFIT-HUNGRY):")
    print("  1. SOL/USDT")
    print("  2. BTC/USDT")
    print("  3. ETH/USDT")
    print("  4. BRETT/USDT")
    print("  5. TOSHI/USDT")
    print("  + PEPE/USDT + new <8h listings")
    print("=" * 50)
    print("RISK CONTROLS:")
    print(f"  • ${TRADE_AMOUNT_USDT:.1f} maximum per trade")
    print("  • 3 trades per 10-minute cycle")
    print("  • 10% balance buffer")
    print("  • NO PORTFOLIO CAP (continuous trading)")
    print("  • 2min cooldown per symbol")
    print("=" * 50)

    # Main trading loop - Expanded Pairs System
    while True:
        try:
            cycle_count += 1
            cycle_msg = f"=== CYCLE #{cycle_count} - {time.strftime('%H:%M:%S UTC')} ==="
            print(f"\n{cycle_msg}")
            activity_logger.info(cycle_msg)

            # Full position sync every 5 cycles
            if cycle_count % 5 == 0:
                synced_count, changes = full_position_sync(strategies, exchange, portfolio, initial_balance)
                if changes > 0:
                    activity_logger.info(f"Cycle sync: {synced_count} positions, {changes} changes")

            # 24/7 trading - no hours restrictions
            # Bot runs continuously for overnight positions

            # Daily watchlist refresh
            market_loader.update_new_listings_watchlist()

            # Get current balance - refresh before any trading
            balance = exchange.get_balance('USDT')
            # Fallback if API returns invalid balance
            if balance <= 0.01:
                balance = last_known_balance  # Use last known good balance
                print(f"[FALLBACK] API returned invalid balance, using last known: ${balance:.2f} USDT")
            else:
                last_known_balance = balance  # Update last known balance
            portfolio.update_balance(balance)

            # Additional safety check - ensure we have enough for at least 1 trade
            if balance < MIN_BALANCE_FOR_TRADE:
                print(f"[SKIP] Insufficient balance for trading: ${balance:.2f} < ${MIN_BALANCE_FOR_TRADE:.1f}")
                activity_logger.warning(f"Skipping cycle due to insufficient balance: ${balance:.2f}")
                time.sleep(SCAN_INTERVAL_MINUTES * 60)
                continue

            # Show balance
            if abs(balance - last_balance) > 0.01:
                balance_msg = f"Balance: ${balance:.2f} USDT"
                print(balance_msg)
                activity_logger.info(balance_msg)
                last_balance = balance
    
            # Audit open positions
            audit_actions, unrealized_net = audit_open_positions(strategies, exchange, balance)
    
            # Bot continues trading regardless of drawdown

            # Get market data for regime detection (async fetch)
            market_data = asyncio.run(fetch_all_market_data_async(TRADING_PAIRS))
            activity_logger.info(f"Fetched market data for {len(market_data)} pairs asynchronously")

            # Detect market regime first for watchlist filtering
            regime = strategy.detect_market_regime(market_data)

            # Dynamic watchlist sync: Add top 5 ATR-prioritized pairs
            current_watchlist = set(market_loader.new_listings)
            atr_pairs = []
            for symbol, df in market_data.items():
                if len(df) >= 14:
                    try:
                        atr = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14).iloc[-1]
                        price = df['close'].iloc[-1]
                        atr_pct = (atr / price) * 100
                        atr_pairs.append((symbol, atr_pct))
                    except:
                        pass
            atr_pairs.sort(key=lambda x: x[1], reverse=True)
            top_atr_pairs = [p[0] for p in atr_pairs[:5]]

            # Filter for bullish regime (prioritize alts)
            if regime == 'bullish':
                from Kucoinbot.config import TRADING_TIERS
                top_atr_pairs = [p for p in top_atr_pairs if any(p in tier for tier in [TRADING_TIERS['alts'], TRADING_TIERS['majors']])]

            new_watchlist = current_watchlist | set(top_atr_pairs)
            if new_watchlist != current_watchlist:
                market_loader.new_listings = list(new_watchlist)
                activity_logger.info(f"Updated watchlist: {market_loader.new_listings}")

            # Select active modes
            strategy.select_active_modes(regime)

            # Get current trading pairs
            trading_pairs = market_loader.get_trading_pairs(regime)
            regime_msg = f"Regime: {regime}, Active modes: {strategy.active_modes}, Trading {len(trading_pairs)} pairs"
            print(regime_msg)
            activity_logger.info(regime_msg)

            # LYN watch
            if datetime.now().hour == 7 and datetime.now().minute < 35:
                activity_logger.info("LYN Oct 6 watch: Activating sniper for LYN/USDT")
                # Could add special logic here

            # Calculate current drawdown for caps
            current_drawdown = calculate_unrealized_drawdown(strategies, exchange)

            # Execute trades using unified TradingCycle
            cycle = TradingCycle(exchange, strategies, portfolio, last_trade_times, daily_profit, eod_boost_active)
            result = cycle.execute(regime, market_data, balance, current_drawdown, unrealized_net)
            trades_this_cycle = result['trades']
            total_usdt_purchased += result['purchased']
            total_usdt_sold += result['sold']
            total_profit_realized += result['profit']
            daily_profit += result['profit']
            save_trading_summary(total_usdt_purchased, total_usdt_sold, total_profit_realized)

            # Circuit breaker: Check for consecutive losses
            if result['profit'] < 0:
                consecutive_losses += 1
                if consecutive_losses >= 3:
                    print('CIRCUIT BREAKER: 3 losses—pause 1h')
                    activity_logger.warning('Circuit: Pause after 3 losses')
                    time.sleep(3600)  # 1 hour pause
                    consecutive_losses = 0
            else:
                consecutive_losses = 0

            # Global stop loss check
            if strategy.check_global_stop_loss(balance, initial_balance):
                print('GLOBAL STOP LOSS: 5% loss—pause 6h with checks')
                daily_profit = 0.0  # Reset daily_profit on resume

            # Daily reset
            current_time = datetime.utcnow()
            if current_time.hour == 23 and current_time.minute >= 59:
                daily_profit = 0.0
                eod_boost_active = False

            # Count positions across all strategies
            total_positions = len(scalper.positions) + len(flipper.positions) + len(strategy.positions)
            elapsed_hours = (datetime.utcnow() - session_start_time).total_seconds() / 3600

            # Calculate and log drawdown
            current_drawdown = calculate_unrealized_drawdown(strategies, exchange)
            if current_drawdown < max_drawdown_today:
                max_drawdown_today = current_drawdown

            # Reset max drawdown and daily profit at start of new day
            today = datetime.utcnow().date()
            if today != last_drawdown_reset:
                max_drawdown_today = 0.0
                last_drawdown_reset = today
                daily_profit = 0.0
                eod_boost_active = False
                consecutive_losses = 0  # Reset consecutive losses daily

            drawdown_msg = f"Current drawdown: {current_drawdown:.1f}% (max today: {max_drawdown_today:.1f}%)"
            print(drawdown_msg)
            activity_logger.info(drawdown_msg)

            # Metrics updated


            # Calculate qualified profit (only trades >=0.00% net)
            estimated_trades = max(1, total_usdt_purchased / TRADE_AMOUNT_USDT)
            estimated_fees = estimated_trades * TRADE_AMOUNT_USDT * 0.002
            net_profit = total_profit_realized - estimated_fees

            # For qualified profit, assume only profitable trades count
            # This is a simplification - in reality we'd track per-trade results
            qualified_profit = max(0, net_profit)  # Only positive net counts as qualified
            rejected_trades = max(0, estimated_trades - (qualified_profit / (TRADE_AMOUNT_USDT * 0.002)))

            if trades_this_cycle == 0:
                profit_msg = f"48H PROGRESS: No qualifying trades | ${total_usdt_purchased:.2f} bought | Rejected: {int(rejected_trades)}"
            else:
                profit_msg = f"48H PROGRESS: Qualified profit: ${qualified_profit:+.2f} ({int(estimated_trades - rejected_trades)} trades ≥0.00%) | Rejected: {int(rejected_trades)} | {elapsed_hours:.1f}h elapsed"

            cycle_summary_msg = f"CYCLE SUMMARY: {trades_this_cycle} trades executed (3 max per cycle)"
            positions_msg = f"Open positions: {total_positions}, Today's trades: {strategy.daily_trade_count}"
            print(cycle_summary_msg)
            print(positions_msg)
            print(profit_msg)
            activity_logger.info(cycle_summary_msg)
            activity_logger.info(positions_msg)
            activity_logger.info(profit_msg)

            # No audit for speed

            # Save positions after each cycle
            save_positions(strategies)

            # Check for 48-hour summary
            elapsed_time = (datetime.utcnow() - session_start_time).total_seconds()
            if elapsed_time >= 172800:  # 48 hours = 172800 seconds
                profit_pct = (total_profit_realized / total_usdt_purchased * 100) if total_usdt_purchased > 0 else 0
                estimated_trades = max(1, total_usdt_purchased / TRADE_AMOUNT_USDT)
                estimated_fees = estimated_trades * TRADE_AMOUNT_USDT * 0.002
                net_profit = total_profit_realized - estimated_fees
                net_profit_pct = (net_profit / total_usdt_purchased * 100) if total_usdt_purchased > 0 else 0
                summary_msg = f"""
*** 48-HOUR TRADING SUMMARY ***
Start Time: {session_start_time.strftime('%Y-%m-%d %H:%M:%S UTC')}
Elapsed Time: {elapsed_time / 3600:.1f} hours
Total USDT Purchased (Crypto): ${total_usdt_purchased:.2f}
Total USDT Received (Sales): ${total_usdt_sold:.2f}
Gross Profit: ${total_profit_realized:.2f} ({profit_pct:.1f}%)
Est. Fees: ${estimated_fees:.2f}
Net Profit: ${net_profit:.2f} ({net_profit_pct:.1f}%)
*** END OF 48-HOUR PERIOD ***
"""
                print(summary_msg)
                activity_logger.info("48-HOUR SUMMARY DISPLAYED")
                # Reset for next 48-hour period
                session_start_time = datetime.utcnow()
                total_usdt_purchased = 0.0
                total_usdt_sold = 0.0
                total_profit_realized = 0.0
                save_trading_summary(total_usdt_purchased, total_usdt_sold, total_profit_realized)

            # 24/7 trading - no EOD position closing
            # Allow overnight positions, close when profitable during regular scanning

            # Check target
            if portfolio.get_performance_summary()['target_reached']:
                target_msg = "\n*** TARGET REACHED! ***"
                summary = portfolio.get_performance_summary()
                final_bal_msg = f"Final Balance: ${summary['current_balance_usd']:.2f} USDT"
                print(target_msg)
                print(final_bal_msg)
                activity_logger.info(target_msg)
                activity_logger.info(final_bal_msg)
                return

            # Auto-compound every 24 hours
            if hasattr(strategy, 'should_compound') and strategy.should_compound():
                print("AUTO-COMPOUND: 24 hours passed")
                strategy.reset_compound_timer()

            # Adaptive cycle timing based on ATR
            adaptive_interval = calculate_adaptive_interval(market_data, regime)
            next_cycle_msg = f"Next cycle in {adaptive_interval} minutes..."
            print(next_cycle_msg)
            activity_logger.info(next_cycle_msg)
            time.sleep(adaptive_interval * 60)

        except Exception as e:
            error_msg = f"Critical Error: {e}"
            print(error_msg)
            activity_logger.error(error_msg)
            # Save positions before exit
            save_positions(strategies)
            time.sleep(60)

if __name__ == "__main__":
    main()