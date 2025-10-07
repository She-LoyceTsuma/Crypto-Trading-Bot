import ccxt
import time
import requests
from datetime import datetime, timedelta
from Kucoinbot.config import API_KEY, API_SECRET, API_PASSWORD, NEW_LISTING_BUY_AMOUNT, MIN_STABLECOIN_AGE_HOURS, MAX_NEW_LISTING_TRADES, NEW_LISTING_PROFIT_TARGET, NEW_LISTING_STOP_LOSS
from Kucoinbot.utils import logger

class NewListingTrader:
    def __init__(self, exchange):
        self.exchange = exchange
        self.traded_today = 0
        self.last_check = datetime.now() - timedelta(hours=1)  # Allow first check
        self.known_symbols = set()
        self.positions = {}  # Track open positions: {symbol: {'quantity': x, 'entry_price': y, 'entry_value': z}}
        self.discovery_times = {}  # Track when symbols were first discovered: {symbol: timestamp}

    def get_all_symbols(self):
        """Get all available trading symbols from KuCoin."""
        try:
            markets = self.exchange.load_markets()
            return set(markets.keys())
        except Exception as e:
            logger.error(f"Error loading markets: {e}")
            return set()

    def detect_new_listings(self):
        """Detect newly listed symbols."""
        try:
            current_symbols = self.get_all_symbols()
            new_symbols = current_symbols - self.known_symbols

            if new_symbols:
                current_time = datetime.now()
                logger.info(f"Detected {len(new_symbols)} new symbols: {list(new_symbols)[:5]}...")

                # Record discovery time for new symbols
                for symbol in new_symbols:
                    if symbol not in self.discovery_times:
                        self.discovery_times[symbol] = current_time
                        logger.debug(f"📅 Recorded discovery time for {symbol}: {current_time}")

            # Update known symbols
            self.known_symbols = current_symbols

            return new_symbols
        except Exception as e:
            logger.error(f"Error detecting new listings: {e}")
            return set()

    def filter_meme_coins(self, symbols):
        """Filter for meme coin symbols."""
        # Known meme coins and patterns
        meme_keywords = [
            'DOGE', 'SHIB', 'PEPE', 'BONK', 'WIF', 'FLOKI', 'CUMMIES', 'BABYDOGE',
            'SAMO', 'SAFEMOON', 'KISHU', 'AKITA', 'ELON', 'MOON', 'CAT', 'BIRD',
            'MONKEY', 'APE', 'BEAR', 'BULL', 'COW', 'PIG', 'RABBIT', 'TURTLE',
            'LYN', 'KGEN', 'CYPR'  # Oct 2025
        ]

        # Common meme coin patterns (contains these words)
        meme_patterns = ['DOGE', 'SHIB', 'PEPE', 'MEME', 'MOON', 'CAT', 'APE', 'BEAR']

        meme_coins = set()

        for symbol in symbols:
            # Must be a USDT pair
            if not symbol.endswith('/USDT'):
                continue

            base_currency = symbol.split('/')[0]

            # Special handling for LYN (AI)
            if 'LYN' in base_currency:
                # Set leverage and target for LYN
                self.leverage = 15
                self.target = 3.5
                meme_coins.add(symbol)
                continue

            # Check if it's a known meme coin
            if base_currency in meme_keywords:
                meme_coins.add(symbol)
                continue

            # Check for meme patterns in the name
            for pattern in meme_patterns:
                if pattern in base_currency.upper():
                    meme_coins.add(symbol)
                    break

        return meme_coins

    def is_recent_listing(self, symbol):
        """Check if symbol is a fresh listing (<2h old) with scalping criteria."""
        try:
            from Kucoinbot.config import MIN_VOLUME_USDT, MIN_PRICE_CHANGE_24H

            # On-chain check stub for LYN
            if 'LYN' in symbol:
                return True  # Oct 6 hot

            # First check: Was this symbol discovered recently?
            if symbol not in self.discovery_times:
                return False

            discovery_time = self.discovery_times[symbol]
            current_time = datetime.now()
            time_since_discovery = current_time - discovery_time

            # Must be discovered within last 6 hours (extended for more opportunities)
            if time_since_discovery > timedelta(hours=6):
                return False

            # Must be less than 2 hours old
            if time_since_discovery < timedelta(minutes=5):
                return False  # Too new, might be unstable

            # Get ticker info
            ticker = self.exchange.fetch_ticker(symbol)
            if not ticker or not ticker['last'] or ticker['last'] <= 0:
                return False

            # Price filter for scalping (not too high for micro trades)
            if ticker['last'] > 50:  # Skip coins over $50 for scalping
                return False

            # Volume filter - must have significant volume
            if 'quoteVolume' in ticker:
                volume_24h = ticker['quoteVolume']
            else:
                # Estimate volume from recent trades
                volume_24h = ticker['last'] * ticker.get('baseVolume', 0)

            if volume_24h < MIN_VOLUME_USDT:  # $50M minimum
                return False

            # Price change filter (must be volatile enough)
            if 'percentage' in ticker:
                price_change_24h = abs(ticker['percentage']) / 100
            else:
                # Calculate from OHLCV if available
                try:
                    ohlcv = self.exchange.fetch_ohlcv(symbol, '1d', limit=2)
                    if ohlcv and len(ohlcv) >= 2:
                        price_change_24h = abs(ohlcv[-1][4] - ohlcv[-2][4]) / ohlcv[-2][4]
                    else:
                        price_change_24h = 0
                except:
                    price_change_24h = 0

            if price_change_24h < MIN_PRICE_CHANGE_24H:  # 5% minimum volatility
                return False

            # Verify OHLCV data exists and is recent
            ohlcv = self.exchange.fetch_ohlcv(symbol, '1h', limit=2)
            if not ohlcv or len(ohlcv) < 2:
                return False

            # Check if the coin has been trading for at least a few minutes
            latest_candle_time = ohlcv[-1][0] / 1000  # Convert from ms
            candle_age_minutes = (time.time() - latest_candle_time) / 60

            if candle_age_minutes > 60:  # Candle older than 1 hour
                return False

            return True

        except Exception as e:
            logger.debug(f"Error checking recent listing for {symbol}: {e}")
            return False

    def calculate_micro_position(self, symbol, usd_amount):
        """Calculate position size for micro trades."""
        try:
            ticker = self.exchange.fetch_ticker(symbol)
            if not ticker or not ticker['last']:
                return 0

            price = ticker['last']
            quantity = usd_amount / price

            # Round to appropriate decimal places
            if price < 0.01:
                quantity = round(quantity, 4)
            elif price < 1:
                quantity = round(quantity, 3)
            else:
                quantity = round(quantity, 2)

            # Ensure minimum order size
            min_quantity = 0.000001  # Very small minimum
            quantity = max(quantity, min_quantity)

            return quantity

        except Exception as e:
            logger.error(f"Error calculating position for {symbol}: {e}")
            return 0

    def execute_new_listing_trade(self, symbol, usd_amount):
        """Execute a trade for newly listed meme coin."""
        try:
            quantity = self.calculate_micro_position(symbol, usd_amount)
            if quantity <= 0:
                return False

            # Check if we have enough balance
            balance = self.exchange.fetch_balance()
            usdt_balance = balance.get('USDT', {}).get('free', 0)

            order_value = quantity * self.exchange.fetch_ticker(symbol)['last']
            if order_value > usdt_balance * 0.9:  # Leave 10% buffer
                return False

            # Execute market buy
            order = self.exchange.create_order(
                symbol=symbol,
                type='market',
                side='buy',
                amount=quantity
            )

            if order:
                self.traded_today += 1

                # Track the position
                self.positions[symbol] = {
                    'quantity': quantity,
                    'entry_price': self.exchange.fetch_ticker(symbol)['last'],
                    'entry_value': order_value,
                    'timestamp': datetime.now()
                }

                return True
            else:
                return False

        except Exception as e:
            return False

    def monitor_positions(self):
        """Monitor open positions and sell when profit targets are reached."""
        if not self.positions:
            return

        symbols_to_remove = []

        for symbol, position in self.positions.items():
            try:
                # Get current price
                ticker = self.exchange.fetch_ticker(symbol)
                if not ticker or not ticker['last']:
                    continue

                current_price = ticker['last']
                entry_price = position['entry_price']
                quantity = position['quantity']

                # Calculate profit/loss
                current_value = current_price * quantity
                entry_value = position['entry_value']
                profit_multiplier = current_value / entry_value

                logger.debug(f"Monitoring {symbol}: ${current_value:.2f} (entry: ${entry_value:.2f}) = {profit_multiplier:.2f}x")

                # Check profit target (300% = 3.0x)
                target = NEW_LISTING_PROFIT_TARGET

                # KGEN Oct 7 special handling
                if 'KGEN' in symbol and datetime.now() >= datetime(2025, 10, 7):
                    target = 4.0

                if profit_multiplier >= target:
                    logger.info(f"PROFIT TARGET HIT: {symbol} reached {profit_multiplier:.2f}x (${current_value:.2f})")

                    if self.sell_position(symbol, quantity, current_price, "PROFIT_TARGET"):
                        symbols_to_remove.append(symbol)

                # Check stop loss (50% loss = 0.5x)
                elif profit_multiplier <= NEW_LISTING_STOP_LOSS:
                    logger.warning(f"STOP LOSS HIT: {symbol} fell to {profit_multiplier:.2f}x (${current_value:.2f})")

                    if self.sell_position(symbol, quantity, current_price, "STOP_LOSS"):
                        symbols_to_remove.append(symbol)

            except Exception as e:
                logger.error(f"Error monitoring {symbol}: {e}")

        # Remove sold positions
        for symbol in symbols_to_remove:
            del self.positions[symbol]

    def sell_position(self, symbol, quantity, current_price, reason):
        """Sell a position and record the trade."""
        try:
            # Execute market sell
            order = self.exchange.create_order(
                symbol=symbol,
                type='market',
                side='sell',
                amount=quantity
            )

            if order:
                sell_value = quantity * current_price
                entry_value = self.positions[symbol]['entry_value']
                profit_loss = sell_value - entry_value
                profit_percent = (profit_loss / entry_value) * 100

                logger.info(f"SOLD {symbol}: ${sell_value:.2f} (P/L: ${profit_loss:.2f} / {profit_percent:.1f}%) - {reason}")

                # Record in portfolio (if available)
                try:
                    from portfolio import portfolio
                    portfolio.record_trade(symbol, 'sell', quantity, current_price, profit_loss)
                except:
                    pass  # Portfolio might not be available

                return True
            else:
                logger.error(f"Failed to sell {symbol}")
                return False

        except Exception as e:
            logger.error(f"Error selling {symbol}: {e}")
            return False

    def scan_and_trade_new_listings(self):
        """Main function to scan for and trade new listings."""
        from config import ENABLE_NEW_LISTING_TRADES

        if not ENABLE_NEW_LISTING_TRADES:
            return

        # Rate limiting - don't check too frequently
        if (datetime.now() - self.last_check).seconds < 300:  # 5 minutes
            return

        self.last_check = datetime.now()

        # Check daily trade limit (2 for $112 balance)
        daily_limit = 2
        if self.traded_today >= daily_limit:
            logger.info(f"Daily new listing trade limit reached ({daily_limit})")
            return

        # First, monitor existing positions for profit targets
        self.monitor_positions()

        logger.info("Scanning for new meme coin listings...")

        # Detect new listings
        new_symbols = self.detect_new_listings()
        if not new_symbols:
            logger.debug("No new symbols detected")
            return

        # Filter for meme coins
        new_meme_coins = self.filter_meme_coins(new_symbols)
        if not new_meme_coins:
            logger.debug("No new meme coins detected")
            return

        # Only show fresh coins (< 30 minutes old)
        fresh_meme_coins = []
        for symbol in new_meme_coins:
            if self.is_recent_listing(symbol):
                fresh_meme_coins.append(symbol)

        if fresh_meme_coins:
            logger.info(f"Found {len(fresh_meme_coins)} fresh meme coin listings: {fresh_meme_coins}")
        else:
            logger.debug(f"No fresh meme coins found among {len(new_meme_coins)} detected")

        # Trade new listings
        traded_count = 0
        skipped_count = 0

        for symbol in new_meme_coins:
            daily_limit = 2
            if self.traded_today >= daily_limit:
                logger.info(f"⚠️ Daily trade limit reached ({self.traded_today}/{daily_limit})")
                break

            if self.is_recent_listing(symbol):
                logger.info(f"Trading fresh listing: {symbol}")
                success = self.execute_new_listing_trade(symbol, NEW_LISTING_BUY_AMOUNT)
                if success:
                    traded_count += 1
                    logger.info(f"Successfully bought {symbol}")
                else:
                    logger.warning(f"Failed to buy {symbol}")
            else:
                skipped_count += 1

            # Small delay between trades
            time.sleep(0.5)

        if traded_count > 0:
            logger.info(f"Session summary: {traded_count} bought, {len(fresh_meme_coins) - traded_count} skipped")
        elif fresh_meme_coins:
            logger.info(f"All {len(fresh_meme_coins)} fresh coins were skipped (trading conditions not met)")
        else:
            logger.debug("No fresh meme coins available for trading")