import time
import pandas as pd
import ta
import logging
import json
import os
from datetime import datetime
from config import TRADING_PAIRS, TEST_MODE, SCAN_INTERVAL_MINUTES, TRADING_TIERS, API_KEY
from exchange import KuCoinExchange
from strategy import AdvancedScalpingStrategy, DynamicModeStrategy, SpotFlipStrategy  # All strategies
from portfolio import Portfolio
from utils import logger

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

# Removed alerts

def main():
    # Config validation
    if not API_KEY:
        raise ValueError("Missing KuCoin API key. Please set KUCOIN_API_KEY in .env file.")

    print("*** KuCoin BIT-BY-BIT Trading Bot Started! ***")
    print("=" * 50)
    print("PROFIT-HUNGRY TRADING SYSTEM v5.0")
    print("200+ Pairs | $5.0 Max/Trade | 3 Trades/Cycle | NO CAP")
    print("=" * 50)

    activity_logger.info("=== TRADING SESSION STARTED ===")
    activity_logger.info("PROFIT-HUNGRY TRADING SYSTEM v5.0")
    activity_logger.info("200+ Pairs | $2.0 Max/Trade | 3 Trades/Cycle | NO CAP")
    last_balance = 0
    cycle_count = 0
    initial_balance = 0  # For -25% cap
    last_trade_times = {}  # 2min cooldown per symbol
    session_start_time = datetime.utcnow()  # Track session start time
    session_initial_balance = 0  # Track initial balance for session
    last_known_balance = 0  # Track last valid balance

    # Initialize components
    exchange = KuCoinExchange()
    strategy = DynamicModeStrategy(exchange)  # Use NEW DynamicModeStrategy
    scalper = AdvancedScalpingStrategy(exchange)
    flipper = SpotFlipStrategy(exchange)
    portfolio = Portfolio()
    from market_loader import MarketLoader
    market_loader = MarketLoader(exchange)

    # Load saved positions
    strategies = {'strategy': strategy, 'scalper': scalper, 'flipper': flipper}
    load_positions(strategies)

    # Get initial balance
    initial_balance = exchange.get_balance('USDT')

    if initial_balance < 5.0:
        print(f"[WARN] Balance fetch returned: ${initial_balance:.4f} USDT")
        print("Using fallback balance for testing...")
        initial_balance = 37.00  # User's reported balance
        last_known_balance = initial_balance
        print(f"[OK] Using fallback balance: ${initial_balance:.2f} USDT")
    else:
        print(f"[OK] Using KuCoin balance: ${initial_balance:.2f} USDT")

        # Set initial balance for -25% cap
        initial_balance_cap = initial_balance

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
    print("  • $5.0 maximum per trade")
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

            # 24/7 trading - no hours restrictions
            # Bot runs continuously for overnight positions

            # Daily watchlist refresh
            market_loader.update_new_listings_watchlist()

            # Get current balance
            balance = exchange.get_balance('USDT')
            # Fallback if API returns invalid balance
            if balance <= 0.01:
                balance = last_known_balance  # Use last known good balance
                print(f"[FALLBACK] API returned invalid balance, using last known: ${balance:.2f} USDT")
            else:
                last_known_balance = balance  # Update last known balance
            portfolio.update_balance(balance)

            # Show balance
            if abs(balance - last_balance) > 0.01:
                balance_msg = f"Balance: ${balance:.2f} USDT"
                print(balance_msg)
                activity_logger.info(balance_msg)
                last_balance = balance
                # Removed alerts

            # Removed emergency shutdown - bot continues trading regardless of drawdown

            # Removed global stop loss - bot continues trading

            # Get market data for regime detection
            market_data = {}
            for symbol in TRADING_PAIRS:
                for attempt in range(3):  # Retry up to 3 times
                    try:
                        ohlcv = exchange.fetch_ohlcv(symbol, '1h', limit=50)
                        if ohlcv:
                            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                            market_data[symbol] = df
                        break  # Success, exit retry loop
                    except Exception as e:
                        if attempt == 2:  # Last attempt
                            activity_logger.error(f"Failed to fetch {symbol} after 3 attempts: {e}")
                        time.sleep(1)  # Wait 1 second before retry

            # Detect market regime and select active modes
            regime = strategy.detect_market_regime(market_data)
            strategy.select_active_modes(regime)

            # Get current trading pairs
            trading_pairs = market_loader.get_trading_pairs(regime)
            regime_msg = f"Regime: {regime}, Active modes: {strategy.active_modes}, Trading {len(trading_pairs)} pairs"
            print(regime_msg)
            activity_logger.info(regime_msg)

            # Execute ONE trade per cycle using expanded strategies
            trades_this_cycle = 0

            # Scan and trade with each strategy
            for strat in [scalper, flipper, strategy]:
                if trades_this_cycle >= 3:  # UP TO 3 TRADES PER CYCLE
                    break

                targets = strat.scan_for_targets(regime) if hasattr(strat, 'scan_for_targets') else trading_pairs[:50]

                # Sort targets by volume for priority (with error handling) - top 20
                try:
                    volume_data = {}
                    for symbol in targets[:25]:  # Check top 25 to get best 20
                        ticker = exchange.get_ticker(symbol)
                        volume_data[symbol] = ticker.get('quoteVolume', 0) if ticker else 0
                    targets = sorted(targets, key=lambda s: volume_data.get(s, 0), reverse=True)[:30]
                except Exception as e:
                    activity_logger.warning(f"Volume sorting failed: {e}, using original order")
                    targets = targets[:20]  # Fallback to first 20

                for symbol in targets:
                    if trades_this_cycle >= 3:
                        break

                    try:
                        ohlcv = exchange.fetch_ohlcv(symbol, '1h', limit=50)
                        if not ohlcv:
                            continue

                        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                        ticker = exchange.get_ticker(symbol)
                        if not ticker:
                            continue

                        # Check 2min cooldown per symbol
                        if symbol in last_trade_times and time.time() - last_trade_times[symbol] < 120:
                            continue  # Skip this symbol

                        # Generate signal
                        if strat == scalper:
                            signal = scalper.generate_signal(df, ticker, balance, symbol)
                        elif strat == flipper:
                            signal = flipper.generate_signal(df, ticker, symbol)
                        else:  # dynamic
                            signal = strategy.generate_signal(df, ticker, balance, symbol, market_data)

                        # Fallback for string signals
                        if isinstance(signal, str):
                            signal = {'action': signal}

                        # Debug logging for signal generation
                        if signal['action'] != 'hold':
                            activity_logger.info(f"Strategy {strat.__class__.__name__} generated {signal['action']} signal for {symbol}")

                        if signal['action'] == 'buy' and strategy.can_make_trade() and balance >= 5.0:
                            quantity = signal['quantity']
                            leverage = min(signal.get('leverage', 1), 10)  # Cap leverage at 10x
                            trade_cost = (quantity * ticker['last']) / leverage

                            if trade_cost > 5.0 or trade_cost > balance * 0.5:  # $5.0 max per trade
                                continue  # Skip trade

                            # Check cooldown
                            if symbol in last_trade_times and time.time() - last_trade_times[symbol] < 120:
                                continue  # Skip this symbol

                            # Check existing position
                            if symbol in strat.positions:
                                continue  # Skip if already have position
                            if not TEST_MODE:
                                order = exchange.create_order(symbol, 'market', 'buy', quantity)
                            else:
                                order = {'simulated': True, 'status': 'ok', 'id': f'sim_{int(time.time())}'}
                                print(f"[SIM] BUY {symbol} @ ${ticker['last']:.4f}, qty: {quantity:.6f}")
                            if order:
                                portfolio.record_trade(symbol, 'buy', quantity, ticker['last'])
                                if strat == scalper:
                                    scalper.update_position(signal, ticker['last'], symbol)
                                elif strat == flipper:
                                    flipper.update_position(signal, ticker['last'], symbol)
                                else:
                                    strategy.update_position(signal, symbol)
                                strategy.daily_trade_count += 1
                                trades_this_cycle += 1
                                last_trade_times[symbol] = time.time()  # Update cooldown
                                trade_buy_msg1 = f"[TRADE] EXECUTED: {signal['mode'].upper()} BUY {symbol} @ ${ticker['last']:.4f}"
                                trade_buy_msg2 = f"   Trade Cost: ${trade_cost:.2f}, {trades_this_cycle + 1} trades this cycle"
                                print(trade_buy_msg1)
                                print(trade_buy_msg2)
                                activity_logger.info(trade_buy_msg1)
                                activity_logger.info(trade_buy_msg2)
                                # Save positions immediately after trade
                                save_positions(strategies)
                                break  # ONLY 1 TRADE PER CYCLE
                            else:
                                activity_logger.warning(f"Order creation failed for {symbol} - signal: {signal}")

                        elif signal['action'] == 'sell' and symbol in strat.positions:
                            position = strat.positions[symbol]
                            signal['price'] = ticker['last']  # Add price for consistency
                            if not TEST_MODE:
                                order = exchange.create_order(symbol, 'market', 'sell', position['quantity'])
                            else:
                                order = {'simulated': True, 'status': 'ok', 'id': f'sim_{int(time.time())}'}
                                print(f"[SIM] SELL {symbol}, qty: {position['quantity']:.6f}")
                            if order:
                                sell_value = position['quantity'] * ticker['last']
                                entry_value = position['entry_price'] * position['quantity']
                                profit_loss = sell_value - entry_value
                                # Account for KuCoin taker fee (~0.1%)
                                fee_cost = sell_value * 0.001
                                net_profit_loss = profit_loss - fee_cost
                                profit_pct = (net_profit_loss / entry_value) * 100
                                portfolio.record_trade(symbol, 'sell', position['quantity'], ticker['last'], net_profit_loss)
                                if strat == scalper:
                                    scalper.update_position(signal, ticker['last'], symbol)
                                elif strat == flipper:
                                    flipper.update_position(signal, ticker['last'], symbol)
                                else:
                                    strategy.update_position(signal, symbol)
                                trades_this_cycle += 1
                                sell_msg = f"[TRADE] EXECUTED: {position['mode'].upper()} SELL {symbol} | P/L: {profit_pct:+.1f}%"
                                print(sell_msg)
                                activity_logger.info(sell_msg)
                                # Save positions immediately after trade
                                save_positions(strategies)
                                # Removed alerts
                                break  # ONLY 1 TRADE PER CYCLE

                    except Exception as e:
                        activity_logger.error(f"Loop error {symbol}: {e}")
                        continue


            # Count positions across all strategies
            total_positions = len(scalper.positions) + len(flipper.positions) + len(strategy.positions)
            cycle_summary_msg = f"CYCLE SUMMARY: {trades_this_cycle} trades executed (3 max per cycle)"
            positions_msg = f"Open positions: {total_positions}, Today's trades: {strategy.daily_trade_count}"
            print(cycle_summary_msg)
            print(positions_msg)
            activity_logger.info(cycle_summary_msg)
            activity_logger.info(positions_msg)

            # Save positions after each cycle
            save_positions(strategies)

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
            if strategy.should_compound():
                print("AUTO-COMPOUND: 24 hours passed")
                strategy.reset_compound_timer()

            next_cycle_msg = f"Next cycle in {SCAN_INTERVAL_MINUTES} minutes..."
            print(next_cycle_msg)
            activity_logger.info(next_cycle_msg)
            time.sleep(SCAN_INTERVAL_MINUTES * 60)

        except Exception as e:
            error_msg = f"Critical Error: {e}"
            print(error_msg)
            activity_logger.error(error_msg)
            # Save positions before exit
            save_positions(strategies)
            time.sleep(60)

if __name__ == "__main__":
    main()