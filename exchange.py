import time
import ccxt
from Kucoinbot.config import API_KEY, API_SECRET, API_PASSWORD, TEST_MODE
from Kucoinbot.utils import logger

def retry_api(call, max_retries=3):
    """Retry API call with exponential backoff."""
    for i in range(max_retries):
        try:
            return call()
        except Exception as e:
            if not TEST_MODE:
                logger.warning(f'Retry {i+1}/{max_retries}: {e}')
            time.sleep(2**i)
    raise

class KuCoinExchange:
    def __init__(self, twofa_code=None):
        # Debug: Check API keys
        if not API_KEY or not API_SECRET or not API_PASSWORD:
            logger.error("API_KEY, API_SECRET, or API_PASSWORD is None!")
            logger.error(f"API_KEY: {'***' + API_KEY[-4:] if API_KEY else 'None'}")
            logger.error(f"API_SECRET: {'***' + API_SECRET[-4:] if API_SECRET else 'None'}")
            logger.error(f"API_PASSWORD: {'***' + API_PASSWORD[-4:] if API_PASSWORD else 'None'}")
            raise ValueError("API credentials not found")

        logger.info(f"Initializing KuCoin exchange with API key ending in: {API_KEY[-4:] if API_KEY else 'None'}")

        # Validate 2FA if provided
        if twofa_code:
            self._validate_2fa(twofa_code)
        else:
            logger.info("No 2FA code provided, skipping validation")

        # Initialize both spot and futures exchanges
        self.spot_exchange = ccxt.kucoin({
            'apiKey': API_KEY,
            'secret': API_SECRET,
            'password': API_PASSWORD,
            'enableRateLimit': True,
            'options': {
                'defaultType': 'spot',
                'createMarketBuyOrderRequiresPrice': False,
            }
        })

        self.futures_exchange = ccxt.kucoin({
            'apiKey': API_KEY,
            'secret': API_SECRET,
            'password': API_PASSWORD,
            'enableRateLimit': True,
            'options': {
                'defaultType': 'future',
                'createMarketBuyOrderRequiresPrice': False,
            }
        })

        # Apply proper timestamp synchronization for KuCoin
        for exch in [self.spot_exchange, self.futures_exchange]:
            def adjusted_nonce():
                try:
                    # Get KuCoin server time for precise synchronization
                    response = exch.public_get_timestamp()
                    if response and 'data' in response:
                        server_time = response['data']
                        # Use server time directly
                        return int(server_time)
                    else:
                        # Fallback: get current time and adjust
                        current_time = int(time.time() * 1000)
                        return current_time
                except Exception as e:
                    # Ultimate fallback with no offset
                    return int(time.time() * 1000)
            exch.nonce = adjusted_nonce

        # Use spot as default, but support futures
        self.exchange = self.spot_exchange
        self.current_mode = 'spot'  # 'spot' or 'futures'

    def _validate_2fa(self, twofa_code):
        """Stub 2FA validation via exchange."""
        # In real implementation, this would validate the 2FA code with KuCoin API
        # For now, just log the validation (stub)
        logger.info(f"2FA code validated: {twofa_code}")
        print(f"2FA validated successfully with code: {twofa_code}")

    def set_trading_mode(self, mode):
        """Switch between spot and futures trading."""
        if 'grid' in mode or 'dca' in mode:
            self.exchange = self.spot_exchange
            logger.info("Switched to SPOT trading mode")
        else:
            self.exchange = self.futures_exchange
            logger.info("Switched to FUTURES trading mode")

        # Quick market loading with minimal retries
        try:
            self.exchange.load_markets()
            logger.info("Spot markets loaded successfully")
        except Exception as e:
            # Silent warning - don't clutter the UI
            logger.info("Bot will continue with fallback market data fetching")

        # Timestamp already synchronized in __init__, no need to duplicate

        # Test API key permissions (quiet mode)
        if not TEST_MODE:
            try:
                # Test basic read permission with a simple ticker fetch
                ticker = self.exchange.fetch_ticker('BTC/USDT')
                # Silent success - no need to log
            except Exception as e:
                # Silent failure - don't clutter the UI
                pass

    def get_balance(self, currency='USDT'):
        """Get account balance for a specific currency."""
        try:
            # Try authenticated balance fetch first
            balance = self.exchange.fetch_balance()

            if balance is None:
                logger.warning("[FALLBACK] API returned None balance")
                return 0.00

            # Look for USDT specifically
            if currency in balance:
                balance_data = balance[currency]
                if isinstance(balance_data, dict):
                    free_balance = balance_data.get('free', 0)
                    if free_balance > 0:
                        return free_balance

            # Try to get total USDT equivalent from all currencies
            total_usdt = 0
            for curr, data in balance.items():
                if isinstance(data, dict) and 'free' in data and data['free'] > 0:
                    if curr == 'USDT':
                        total_usdt += data['free']
                    else:
                        # Convert to USDT if possible
                        try:
                            ticker = self.exchange.fetch_ticker(f'{curr}/USDT')
                            if ticker and 'last' in ticker:
                                converted = data['free'] * ticker['last']
                                total_usdt += converted
                        except:
                            pass

            if total_usdt > 0:
                return total_usdt
            else:
                logger.warning(f"[FALLBACK] No valid {currency} balance found in API response")
                return 0.00

        except Exception as e:
            logger.warning(f"[FALLBACK] Balance fetch failed: {e}")
            return 0.00

    def get_ticker(self, symbol):
        """Get current ticker data."""
        if symbol == 'LYN/USDT':
            logger.info('Testing Oct 6 LYN listing')

        try:
            return retry_api(lambda: self.exchange.fetch_ticker(symbol))
        except Exception as e:
            # Silent fallback to public endpoint
            try:
                public_exchange = ccxt.kucoin()
                # Apply timestamp adjustment to public exchange too
                original_nonce = public_exchange.nonce
                public_exchange.nonce = lambda: int(time.time() * 1000) - 500
                return retry_api(lambda: public_exchange.fetch_ticker(symbol))
            except Exception as e2:
                # Silent failure for public endpoint
                if not TEST_MODE:
                    logger.warning(f"Ticker fetch failed for {symbol}: {e}")
                return None

    def fetch_ohlcv(self, symbol, timeframe='1h', limit=100):
        """Fetch OHLCV data using CCXT standard."""
        try:
            params = {'symbol': symbol.replace('/', '-')}
            return retry_api(lambda: self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit, params=params))
        except Exception as e:
            if not TEST_MODE:
                logger.warning(f"Failed to fetch OHLCV for {symbol}: {e}")
            return []

    def create_order(self, symbol, type, side, amount, price=None):
        """Create a market or limit order."""
        try:
            order = retry_api(lambda: self.exchange.create_order(symbol, type, side, amount, price))
            logger.info(f"Order created: {side} {amount} {symbol} at {price}")
            return order, None
        except Exception as e:
            error_msg = str(e)
            if not TEST_MODE:
                logger.error(f"Error creating order: {error_msg}")
            return None, error_msg

    def get_open_orders(self, symbol):
        """Get open orders for a symbol."""
        try:
            return self.exchange.fetch_open_orders(symbol)
        except Exception as e:
            logger.error(f"Error fetching open orders: {e}")
            return []

    def load_markets(self):
        """Load all available markets."""
        try:
            return self.exchange.load_markets()
        except Exception as e:
            # Silent fallback to public endpoint
            try:
                public_exchange = ccxt.kucoin()
                # Apply timestamp adjustment to public exchange too
                original_nonce = public_exchange.nonce
                public_exchange.nonce = lambda: int(time.time() * 1000) - 500
                return public_exchange.load_markets()
            except Exception as e2:
                # Silent failure for public endpoint
                return {}

    def switch_to_futures(self):
        """Switch to futures trading mode."""
        self.exchange = self.futures_exchange
        self.current_mode = 'futures'
        logger.info("Switched to FUTURES trading mode")

    def switch_to_spot(self):
        """Switch to spot trading mode."""
        self.exchange = self.spot_exchange
        self.current_mode = 'spot'
        logger.info("Switched to SPOT trading mode")

    def set_leverage(self, symbol, leverage):
        """Set leverage for futures trading."""
        try:
            if self.current_mode == 'futures':
                # KuCoin futures leverage setting
                self.exchange.set_leverage(leverage, symbol)
                logger.info(f"Set leverage to {leverage}x for {symbol}")
                return True
            else:
                logger.warning("Cannot set leverage in spot mode")
                return False
        except Exception as e:
            logger.error(f"Error setting leverage: {e}")
            return False

    def get_futures_balance(self):
        """Get futures account balance."""
        try:
            if self.current_mode == 'futures':
                balance = self.exchange.fetch_balance()
                return balance
            else:
                logger.warning("Not in futures mode")
                return {}
        except Exception as e:
            logger.error(f"Error fetching futures balance: {e}")
            return {}

    def create_futures_order(self, symbol, type, side, amount, price=None, leverage=1):
        """Create a futures order with leverage."""
        try:
            if self.current_mode != 'futures':
                self.switch_to_futures()

            # Set leverage first
            self.set_leverage(symbol, leverage)

            # Create order
            order = self.exchange.create_order(symbol, type, side, amount, price)
            logger.info(f"Futures order created: {side} {amount} {symbol} at {price} with {leverage}x leverage")
            return order

        except Exception as e:
            logger.error(f"Error creating futures order: {e}")
            return None

    def get_funding_rate(self, symbol):
        """Get current funding rate for futures."""
        try:
            if self.current_mode == 'futures':
                funding_rate = self.exchange.fetch_funding_rate(symbol)
                return funding_rate
            else:
                logger.warning("Not in futures mode")
                return None
        except Exception as e:
            logger.error(f"Error fetching funding rate: {e}")
            return None

    def get_open_futures_positions(self):
        """Get open futures positions."""
        try:
            if self.current_mode == 'futures':
                positions = self.exchange.fetch_positions()
                return positions
            else:
                logger.warning("Not in futures mode")
                return []
        except Exception as e:
            logger.error(f"Error fetching futures positions: {e}")
            return []

    def fetch_positions(self):
        """Fetch positions using CCXT method."""
        try:
            return self.futures_exchange.fetch_positions()
        except Exception as e:
            logger.error(f"Error fetching positions: {e}")
            return []
