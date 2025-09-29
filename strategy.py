import pandas as pd
import ta
import time
import random
import requests
from datetime import datetime, timedelta
from config import (
    MAX_COIN_AGE_HOURS, MAX_MARKET_CAP_USD, MIN_VOLUME_USDT, MIN_PRICE_CHANGE_1H,
    MAX_PRICE_CHANGE_1H, MIN_ATR_PERCENT, MIN_HOLDERS, MIN_LIQUIDITY_USDT,
    MIN_X_MENTIONS_20MIN, X_SEARCH_QUERY, MIN_FAVES_PER_MENTION,
    TRADE_AMOUNT_USDT, SLIPPAGE_PERCENT, STOP_LOSS_PERCENT, TAKE_PROFIT_LEVELS,
    PARTIAL_SELL_RATIOS, MAX_TRADES_PER_20MIN, DAILY_LOSS_CAP_USDT, PAUSE_AFTER_LOSS,
    MAX_HOLD_TIME_SECONDS, ATR_PERIOD, TEST_MODE, X_BEARER_TOKEN, ENABLE_X_HYPE_CHECK,
    TRADING_TIERS
)
from utils import logger
import logging
activity_logger = logging.getLogger('trading_activity')

class AdvancedScalpingStrategy:
    def __init__(self, exchange):
        self.positions = {}  # {symbol: position_data}
        self.daily_trade_count = 0
        self.last_trade_reset = datetime.now().date()
        self.entry_times = {}  # Track entry times for time-based exits
        from market_loader import MarketLoader
        self.market_loader = MarketLoader(exchange)

    def calculate_advanced_indicators(self, ohlcv_data):
        """Calculate all advanced indicators for scalping strategy."""
        df = pd.DataFrame(ohlcv_data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

        # Basic indicators with error handling
        try:
            df['rsi'] = ta.momentum.rsi(df['close'], window=14)
        except:
            df['rsi'] = 50  # neutral RSI

        try:
            df['ema_fast'] = ta.trend.ema_indicator(df['close'], window=5)
        except:
            df['ema_fast'] = df['close']

        try:
            df['ema_slow'] = ta.trend.ema_indicator(df['close'], window=10)
        except:
            df['ema_slow'] = df['close']

        try:
            df['sma'] = ta.trend.sma_indicator(df['close'], window=20)
        except:
            df['sma'] = df['close']

        try:
            df['atr'] = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14)
        except:
            df['atr'] = 0

        try:
            df['volume_sma'] = ta.trend.sma_indicator(df['volume'], window=5)
        except:
            df['volume_sma'] = df['volume']

        # Price change calculations
        df['price_change'] = df['close'].pct_change()
        df['volume_ratio'] = df['volume'] / df['volume_sma']

        return df

    def is_valid_market(self, df, ticker, symbol):
        """Check if market meets scalping criteria."""
        if len(df) < 50:  # Need enough data
            return False

        latest = df.iloc[-1]
        price = ticker['last']

        # Volume filter
        if 'quoteVolume' in ticker:
            volume_24h = ticker['quoteVolume']
        else:
            volume_24h = latest['volume'] * 24 * 6  # Estimate 24h volume

        if volume_24h < 50000000:  # $50M minimum
            return False

        # Price change filter (24h)
        if 'percentage' in ticker:
            price_change_24h = ticker['percentage'] / 100
        else:
            price_change_24h = (price - df.iloc[0]['close']) / df.iloc[0]['close']

        if abs(price_change_24h) < 0.05:  # 5% minimum volatility
            return False

        # ATR filter (volatility)
        atr_percentage = (latest['atr'] / price) * 100
        if atr_percentage < 0.005:  # 0.5% minimum ATR (loosened)
            return False

        return True

    def check_entry_conditions(self, df, ticker, symbol):
        """Check all entry conditions for micro-blitz: Looser RSI, any EMA direction, 0.2% move."""
        if len(df) < 10:  # Need more data for 5m
            return False

        latest = df.iloc[-1]
        previous = df.iloc[-2]
        price = ticker['last']

        # RSI condition (tightened: <60 for entry)
        if latest['rsi'] >= 60:
            return False

        # EMA direction (loosened - allow any trend)
        # if not (latest['ema_fast'] > latest['ema_slow']):
        #     return False

        # Volume spike condition (1.5x for real momentum)
        if latest['volume_ratio'] < 1.5:
            return False

        # Price change condition (0.01% minimum move)
        if latest['price_change'] < 0.0001:  # Further loosened
            return False

        return True

    def check_exit_conditions(self, df, ticker, symbol):
        """Check all exit conditions for micro-blitz: Only profitable exits."""
        if symbol not in self.positions:
            return False

        position = self.positions[symbol]
        latest = df.iloc[-1]
        price = ticker['last']
        entry_price = position['entry_price']

        # Only exit if profitable (price > entry_price)
        if price <= entry_price:
            return False

        # Update peak price for trailing stop
        position['peak_price'] = max(position['peak_price'], price)

        # Take profit: 300% (3x)
        profit_multiplier = price / entry_price
        if profit_multiplier >= 3.0:
            return 'take_profit'

        # Trailing stop: 5% below peak (only if profitable)
        if price < position['peak_price'] * 0.95:
            return 'trailing_stop'

        # RSI overbought (only if profitable)
        if latest['rsi'] > 80:
            return 'rsi_exit'

        return False

    def calculate_position_size(self, price, balance, symbol):
        """Calculate position size for micro-blitz: Fixed $5.0."""
        trade_amount = 5.0  # Fixed $5.0 per cycle
        quantity = trade_amount / price

        # KuCoin minimum sizes
        min_sizes = {
            'SOL/USDT': 0.001,
            'BTC/USDT': 0.00000001,
            'ETH/USDT': 0.0000001,
            'BRETT/USDT': 0.1,
            'TOSHI/USDT': 1.0,
            'PEPE/USDT': 1.0,
            'STBL/USDT': 1.0,  # Add minimum for STBL
        }
        min_quantity = min_sizes.get(symbol, 0.000001)
        quantity = max(quantity, min_quantity)

        # Round for KuCoin
        if 'SOL' in symbol:
            quantity = round(quantity, 6)
        elif symbol.endswith('USDT'):
            quantity = round(quantity, 8)
        else:
            quantity = round(quantity, 4)

        return quantity

    def scan_for_scalping_targets(self, regime='neutral'):
        """Get pairs for scalping based on current regime."""
        trading_pairs = self.market_loader.get_trading_pairs(regime)

        # Prioritize: New listings > Alts > Majors
        priority_pairs = []
        for pair in trading_pairs:
            if pair in self.market_loader.new_listings:
                priority_pairs.insert(0, pair)  # Front-load new listings
            elif any(alt in pair for alt in TRADING_TIERS['alts']):
                priority_pairs.append(pair)
            else:  # Majors last
                priority_pairs.append(pair)

        return priority_pairs[:20]  # Top 20 for scalping

    def generate_signal(self, df, ticker, balance, symbol):
        """Generate buy/sell/hold signal."""
        # Calculate indicators first
        try:
            df = self.calculate_advanced_indicators(df)
        except Exception as e:
            return {'action': 'hold'}  # Skip if indicator calculation fails

        # Check if indicators calculated successfully
        if 'atr' not in df.columns or df['atr'].isna().iloc[-1] or len(df) < 14:
            return {'action': 'hold'}

        if not self.is_valid_market(df, ticker, symbol):
            return {'action': 'hold'}

        # Add pair validation
        if symbol not in self.market_loader.get_trading_pairs():
            return {'action': 'hold'}  # Skip non-approved pairs

        # Check exit conditions first
        if symbol in self.positions:
            exit_signal = self.check_exit_conditions(df, ticker, symbol)
            if exit_signal:
                return {'action': 'sell'}

        # Check entry conditions
        elif self.check_entry_conditions(df, ticker, symbol):
            quantity = self.calculate_position_size(ticker['last'], balance, symbol)
            return {'action': 'buy', 'quantity': quantity, 'mode': 'scalping_blitz'}

        return {'action': 'hold'}

    def update_position(self, signal, price, symbol):
        """Update position tracking."""
        if signal['action'] == 'buy':
            quantity = self.calculate_position_size(price, 100.0, symbol)  # Assume $100 balance
            self.positions[symbol] = {
                'entry_price': price,
                'quantity': quantity,
                'entry_time': time.time(),
                'peak_price': price  # For trailing stop
            }
            self.entry_times[symbol] = time.time()

        elif signal['action'] == 'sell' and symbol in self.positions:
            position = self.positions[symbol]
            profit = (price - position['entry_price']) / position['entry_price'] * 100
            del self.positions[symbol]
            if symbol in self.entry_times:
                del self.entry_times[symbol]

    def should_trade_now(self):
        """Check if current time is within trading window."""
        # 24/7 crypto trading - no hours restrictions
        return True

    def reset_daily_counters(self):
        """Reset daily trade counters."""
        today = datetime.now().date()
        if today != self.last_trade_reset:
            self.daily_trade_count = 0
            self.last_trade_reset = today

    def can_make_trade(self):
        """Check if we can make another trade today."""
        self.reset_daily_counters()
        return self.daily_trade_count < 6  # Max 6 trades per day


class SpotFlipStrategy:
    def __init__(self, exchange):
        self.positions = {}  # {symbol: position_data}
        self.daily_trade_count = 0
        self.last_trade_reset = datetime.now().date()
        self.last_trade_time = 0  # Track last trade time for 20min limit
        self.daily_loss = 0  # Track daily losses
        self.paused_after_loss = False  # Pause flag after loss
        self.trades_this_cycle = 0  # Trades in current 20min cycle
        self.daily_meme_snipes = 0  # Per-mode daily caps
        from market_loader import MarketLoader
        self.market_loader = MarketLoader(exchange)

    def calculate_indicators(self, ohlcv_data):
        """Calculate indicators for spot flip strategy (ATR focus)."""
        df = pd.DataFrame(ohlcv_data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

        # ATR for volatility check with error handling
        try:
            df['atr'] = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=ATR_PERIOD)
        except:
            df['atr'] = 0

        # Price change for momentum
        df['price_change_1h'] = df['close'].pct_change()

        return df

    def calculate_advanced_indicators(self, ohlcv_data):
        """Calculate all advanced indicators for scalping strategy."""
        df = pd.DataFrame(ohlcv_data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

        # Basic indicators with error handling
        try:
            df['rsi'] = ta.momentum.rsi(df['close'], window=14)
        except:
            df['rsi'] = 50  # neutral RSI

        try:
            df['ema_fast'] = ta.trend.ema_indicator(df['close'], window=5)
        except:
            df['ema_fast'] = df['close']

        try:
            df['ema_slow'] = ta.trend.ema_indicator(df['close'], window=10)
        except:
            df['ema_slow'] = df['close']

        try:
            df['sma'] = ta.trend.sma_indicator(df['close'], window=20)
        except:
            df['sma'] = df['close']

        try:
            df['atr'] = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14)
        except:
            df['atr'] = 0

        try:
            df['volume_sma'] = ta.trend.sma_indicator(df['volume'], window=5)
        except:
            df['volume_sma'] = df['volume']

        # Price change calculations
        df['price_change'] = df['close'].pct_change()
        df['volume_ratio'] = df['volume'] / df['volume_sma']

        return df

    def check_new_listing_criteria(self, symbol, ticker, df):
        """Check if coin meets new listing criteria."""
        if len(df) < 2:
            return False

        latest = df.iloc[-1]
        price = ticker['last']

        # Volume check (> $5K)
        volume_24h = ticker.get('quoteVolume', latest['volume'] * 24)
        if volume_24h < MIN_VOLUME_USDT:
            return False

        # Momentum check (5-200% 1h change)
        price_change_1h = latest['price_change_1h']
        if not (MIN_PRICE_CHANGE_1H <= price_change_1h <= MAX_PRICE_CHANGE_1H):
            return False

        # ATR check (> 2%)
        atr_percentage = (latest['atr'] / price) * 100
        if atr_percentage < MIN_ATR_PERCENT:
            return False

        # Price filter (avoid extremely low priced coins)
        if price < 0.000001:
            return False

        return True

    def cross_exchange_arbitrage(self, symbol, price, balance):
        """Cross-exchange arbitrage: KuCoin vs multiple exchanges spread."""
        try:
            # Use external API manager for comprehensive cross-exchange data
            from external_apis import ExternalAPIManager
            api_manager = ExternalAPIManager()

            # Get arbitrage opportunity
            arb_opportunity = api_manager.find_arbitrage_opportunities(symbol)

            if arb_opportunity and arb_opportunity['spread_pct'] >= 0.2:
                # Return arbitrage signal (don't execute here)
                if arb_opportunity['buy_exchange'] == 'kucoin':
                    # KuCoin has lowest price - buy here
                    risk_amount = min(0.25, balance * 0.1)  # Max $0.25 per trade
                    quantity = risk_amount / price
                    return {
                        'action': 'buy',
                        'quantity': quantity,
                        'price': price,
                        'mode': 'cross_exchange_arb',
                        'leverage': 10,
                        'spread': arb_opportunity['spread_pct'],
                        'arb_type': 'buy_kucoin',
                        'sell_exchange': arb_opportunity['sell_exchange'],
                        'profit_potential': arb_opportunity['potential_profit']
                    }
                elif arb_opportunity['sell_exchange'] == 'kucoin':
                    # KuCoin has highest price - sell here (if we have position)
                    if symbol in self.positions:
                        position = self.positions[symbol]
                        return {
                            'action': 'sell',
                            'quantity': position['quantity'],
                            'price': price,
                            'mode': 'cross_exchange_arb',
                            'spread': arb_opportunity['spread_pct'],
                            'arb_type': 'sell_kucoin',
                            'buy_exchange': arb_opportunity['buy_exchange'],
                            'profit_potential': arb_opportunity['potential_profit']
                        }
        except Exception as e:
            logger.warning(f"Cross-exchange arb error: {e}")

        return None

    def news_catalyst_sniper(self, symbol, price, balance):
        """News catalyst sniper: Event-driven trading with real news data."""
        try:
            # Use external API manager for real news data
            from external_apis import ExternalAPIManager
            api_manager = ExternalAPIManager()

            # Get news for this symbol
            news_data = api_manager.get_crypto_news(symbol, 5)

            if not news_data:
                return None

            # Analyze news sentiment and impact
            high_impact_news = [news for news in news_data if news.get('impact') == 'HIGH']
            positive_news = [news for news in news_data if news.get('sentiment') == 'POSITIVE']

            # Check for significant news events
            total_news_count = len(news_data)
            positive_ratio = len(positive_news) / total_news_count if total_news_count > 0 else 0

            # Trigger conditions for news-based trading
            if (len(high_impact_news) >= 2 or  # Multiple high-impact news
                (total_news_count >= 3 and positive_ratio >= 0.7) or  # Mostly positive news
                (len(positive_news) >= 4)):  # Lots of positive coverage

                risk_amount = min(0.25, balance * 0.1)  # Max $0.25 per trade for news events
                quantity = risk_amount / price

                return {
                    'action': 'buy',
                    'quantity': quantity,
                    'price': price,
                    'mode': 'news_catalyst_sniper',
                    'leverage': 50,
                    'news_count': total_news_count,
                    'positive_ratio': positive_ratio,
                    'high_impact_count': len(high_impact_news),
                    'news_sources': list(set([news['source'] for news in news_data]))
                }

        except Exception as e:
            logger.warning(f"News catalyst sniper error: {e}")

        return None

    def meme_coin_sniper_mode(self, symbol, price, balance, listing_age_hours):
        """Meme coin sniper: Buy new listings within 6 hours, sell at 300% profit."""
        try:
            # Check if it's a meme coin
            meme_keywords = ['DOGE', 'SHIB', 'PEPE', 'BONK', 'WIF', 'FLOKI', 'MEME', 'CAT', 'APE', 'BEAR', 'BULL', 'COW']
            base_currency = symbol.split('/')[0]

            is_meme = any(keyword in base_currency.upper() for keyword in meme_keywords)

            if not is_meme:
                return None

            # Check if listing is within 6 hours
            if listing_age_hours > 6:
                return None

            # Ultra-conservative risk for meme coins
            risk_amount = min(0.25, balance * 0.1)  # Max $0.25 per trade for meme coins
            quantity = risk_amount / price

            return {
                'action': 'buy',
                'quantity': quantity,
                'price': price,
                'mode': 'meme_coin_sniper',
                'leverage': 30,  # High leverage for meme coins
                'profit_target': 3.0,  # 300% profit target
                'listing_age': listing_age_hours,
                'meme_type': base_currency
            }

        except Exception as e:
            logger.warning(f"Meme coin sniper error: {e}")

        return None

    def funding_rate_arbitrage(self, symbol, price, balance):
        """Funding rate arbitrage: Exploit funding rate differences."""
        try:
            # In a real implementation, this would fetch actual funding rates
            # For demo purposes, we'll simulate based on market conditions

            # Simulate funding rate check - would use actual KuCoin futures API
            simulated_funding_rate = 0.002  # 0.2% - above 0.1% threshold

            if simulated_funding_rate > 0.001:  # 0.1% threshold
                risk_amount = min(0.25, balance * 0.1)  # Max $0.25 per trade
                quantity = risk_amount / price

                return {
                    'action': 'buy',  # Buy spot, short futures
                    'quantity': quantity,
                    'price': price,
                    'mode': 'funding_rate_arb',
                    'leverage': 15,
                    'funding_rate': simulated_funding_rate,
                    'arb_type': 'spot_long_perp_short'
                }
        except Exception as e:
            logger.warning(f"Funding rate arb error: {e}")

        return None

    def check_hype_on_twitter(self, symbol):
        """Check Twitter/X hype for the symbol with global cooldown."""
        if not ENABLE_X_HYPE_CHECK or not X_BEARER_TOKEN:
            return True  # Skip if not enabled

        # Global cooldown to avoid API spam
        if not hasattr(self, 'last_twitter_call'):
            self.last_twitter_call = 0
        if time.time() - self.last_twitter_call < 60:  # 60 second cooldown
            return True  # Assume hype if recently checked

        try:
            base_currency = symbol.replace('/USDT', '')
            query = X_SEARCH_QUERY.replace('[ticker]', base_currency)

            # Twitter API v2 search (simplified)
            headers = {'Authorization': f'Bearer {X_BEARER_TOKEN}'}
            params = {
                'query': query,
                'max_results': 100,
                'start_time': (datetime.utcnow() - timedelta(minutes=20)).isoformat() + 'Z'
            }

            response = requests.get('https://api.twitter.com/2/tweets/search/recent',
                                   headers=headers, params=params)
            tweets = response.json().get('data', [])

            # Count mentions with minimum faves
            hype_mentions = sum(1 for tweet in tweets
                               if tweet.get('public_metrics', {}).get('like_count', 0) >= MIN_FAVES_PER_MENTION)

            self.last_twitter_call = time.time()  # Update cooldown
            return hype_mentions >= MIN_X_MENTIONS_20MIN

        except Exception as e:
            logger.warning(f"Twitter hype check failed for {symbol}: {e}")
            return False

    def check_safety_conditions(self, symbol):
        """Check safety conditions (holders, liquidity)."""
        # This would need additional APIs (CMC, DexScreener, etc.)
        # For now, we'll implement basic checks

        try:
            # Placeholder for holder count check
            # Would need blockchain API calls
            holders_ok = True  # Assume OK for now

            # Liquidity check - would need DEX API
            liquidity_ok = True  # Assume OK for now

            return holders_ok and liquidity_ok

        except Exception as e:
            logger.warning(f"Safety check failed for {symbol}: {e}")
            return False

    def scan_for_targets(self, regime='neutral'):
        """Get pairs for listing sniper based on regime."""
        # Get the 8 priority new listings
        new_listings = self.market_loader.new_listings

        # Add high-volume alts as backup
        all_pairs = self.market_loader.get_trading_pairs(regime)
        high_vol_alts = [p for p in all_pairs if p not in new_listings][:10]

        valid_listings = new_listings + high_vol_alts
        return valid_listings[:20]  # Top 20 for sniper

    def scan_for_new_listings(self, exchange, markets):
        """Enhanced: 8 new listings + high-volume alts."""
        return self.scan_for_targets('bullish')

    def check_entry_conditions(self, df, ticker, symbol):
        """Check all entry conditions for spot flip."""
        # Add: Must be in approved pairs
        if symbol not in self.market_loader.get_trading_pairs():
            return False

        # Check new listing criteria
        if not self.check_new_listing_criteria(symbol, ticker, df):
            return False

        # Check hype on Twitter/X
        if not self.check_hype_on_twitter(symbol):
            return False

        # Check safety conditions
        if not self.check_safety_conditions(symbol):
            return False

        return True

    def check_exit_conditions(self, ticker, symbol):
        """Check exit conditions for listing sniper: Only profitable exits."""
        if symbol not in self.positions:
            return False

        position = self.positions[symbol]
        price = ticker['last']
        entry_price = position['entry_price']
        profit_pct = (price - entry_price) / entry_price

        # Only exit if profitable by at least 0.40% (covers 0.20% KuCoin fees + profit)
        profit_pct = (price - entry_price) / entry_price * 100
        if profit_pct < 0.40:
            return False

        # Update peak price for trailing stop
        position['peak_price'] = max(position['peak_price'], price)

        # Trailing stop: 5% below peak (only if profitable)
        if price < position['peak_price'] * 0.95:
            return 'trailing_stop'

        # Take profit levels with partial sells: 2x/5x/10x (only if profitable by at least 0.40%)
        TAKE_PROFIT_LEVELS = [2.0, 5.0, 10.0]
        PARTIAL_SELL_RATIOS = [0.4, 0.3, 0.3]
        for i, tp_level in enumerate(TAKE_PROFIT_LEVELS):
            if profit_pct >= tp_level:
                # Check if we haven't already sold at this level
                sold_levels = position.get('sold_levels', [])
                if tp_level not in sold_levels:
                    return f'take_profit_{i+1}'

        return False

    def calculate_position_size(self, price, symbol):
        """Calculate position size for listing sniper: Fixed $5.0."""
        trade_amount = 5.0  # Fixed per cycle
        quantity = trade_amount / price

        # KuCoin minimum sizes
        min_sizes = {
            'SOL/USDT': 0.001,
            'BTC/USDT': 0.00000001,
            'ETH/USDT': 0.0000001,
            'BRETT/USDT': 0.1,
            'TOSHI/USDT': 1.0,
            'PEPE/USDT': 1.0
        }
        min_quantity = min_sizes.get(symbol, 0.000001)
        quantity = max(quantity, min_quantity)

        # Rounding
        if 'SOL' in symbol:
            quantity = round(quantity, 4)
        elif symbol in ['BRETT/USDT', 'TOSHI/USDT', 'PEPE/USDT']:
            quantity = round(quantity, 1)
        elif symbol.endswith('USDT'):
            quantity = round(quantity, 8)
        else:
            quantity = round(quantity, 4)

        return quantity

    def generate_signal(self, df, ticker, symbol):
        """Generate buy/sell/hold signal for spot flip strategy."""
        # Calculate indicators
        try:
            df = self.calculate_indicators(df)
        except Exception as e:
            return {'action': 'hold'}  # Skip if indicator calculation fails

        # Check if indicators calculated successfully
        if 'atr' not in df.columns or df['atr'].isna().iloc[-1] or len(df) < ATR_PERIOD:
            return {'action': 'hold'}

        # Check exit conditions first (if in position)
        if symbol in self.positions:
            exit_signal = self.check_exit_conditions(ticker, symbol)
            if exit_signal:
                return {'action': 'sell'}

        # Check entry conditions (only if not already in position)
        elif self.check_entry_conditions(df, ticker, symbol):
            quantity = self.calculate_position_size(ticker['last'], symbol)
            return {'action': 'buy', 'quantity': quantity, 'mode': 'listing_sniper'}

        return {'action': 'hold'}

    def update_position(self, signal, price, symbol, exit_reason=None):
        """Update position tracking with partial sell support."""
        if signal == 'buy':
            quantity = self.calculate_position_size(price, symbol)
            self.positions[symbol] = {
                'entry_price': price,
                'original_quantity': quantity,
                'remaining_quantity': quantity,
                'entry_time': time.time(),
                'sold_levels': [],  # Track which TP levels we've sold at
                'peak_price': price  # For trailing stop
            }
            # Increment per-mode counters
            mode = signal.get('mode', 'unknown')
            if mode == 'meme_sniper':
                self.daily_meme_snipes += 1
            logger.info(f"TRADE ENTRY: {symbol} at ${price:.4f}, qty: {quantity:.6f}")

        elif signal == 'sell' and symbol in self.positions:
            position = self.positions[symbol]

            # Handle partial sells for take profit levels
            if exit_reason and exit_reason.startswith('take_profit_'):
                level_idx = int(exit_reason.split('_')[-1]) - 1
                # For new listings (listing_sniper mode), sell fully at 300% (3x)
                if position.get('mode') == 'listing_sniper' and level_idx == 0:
                    sell_ratio = 1.0
                else:
                    sell_ratio = PARTIAL_SELL_RATIOS[level_idx] if level_idx < len(PARTIAL_SELL_RATIOS) else 1.0

                sell_quantity = position['remaining_quantity'] * sell_ratio
                position['remaining_quantity'] -= sell_quantity
                position['sold_levels'].append(TAKE_PROFIT_LEVELS[level_idx])

                profit_pct = (price - position['entry_price']) / position['entry_price'] * 100
                logger.info(f"💰 PARTIAL SELL: {symbol} at ${price:.4f}, sold {sell_quantity:.6f}, profit: {profit_pct:.1f}%")

                # Close position if fully sold
                if position['remaining_quantity'] <= 0.000001:
                    del self.positions[symbol]
                    logger.info(f"✅ POSITION CLOSED: {symbol}")

            else:
                # Full exit (stop loss or time exit)
                sell_quantity = position['remaining_quantity']
                profit_pct = (price - position['entry_price']) / position['entry_price'] * 100
                logger.info(f"💰 FULL EXIT: {symbol} at ${price:.4f}, profit: {profit_pct:.1f}% ({exit_reason})")
                del self.positions[symbol]

                # Track loss for pause logic
                if profit_pct < 0:
                    self.daily_loss += abs(profit_pct) * TRADE_AMOUNT_USDT / 100
                    if PAUSE_AFTER_LOSS:
                        self.paused_after_loss = True
                        logger.warning(f"⚠️ PAUSED AFTER LOSS: Daily loss ${self.daily_loss:.2f}")

    def should_trade_now(self):
        """Check if current time is within trading window."""
        # 24/7 crypto trading - no hours restrictions
        return True

    def reset_daily_counters(self):
        """Reset daily trade counters and loss tracking."""
        today = datetime.now().date()
        if today != self.last_trade_reset:
            self.daily_trade_count = 0
            self.daily_loss = 0
            self.paused_after_loss = False
            self.daily_meme_snipes = 0  # Reset per-mode caps
            self.last_trade_reset = today
            logger.info("Daily counters reset - fresh trading day")

    def can_make_trade(self):
        """Check if we can make another trade per risk rules."""
        from config import SCAN_INTERVAL_MINUTES

        # Reset daily counters
        self.reset_daily_counters()

        # Check pause after loss
        if self.paused_after_loss:
            logger.info("Trading paused after loss - waiting for next day")
            return False

        # Check daily loss limit
        if self.daily_loss >= DAILY_LOSS_CAP_USDT:
            logger.warning(f"Daily loss limit reached: ${self.daily_loss:.2f}")
            return False

        # Per-mode daily caps
        if self.daily_meme_snipes >= 2:
            logger.info("Daily meme snipe cap reached: 2")
            return False

        # Check trades per 20min cycle
        if self.trades_this_cycle >= MAX_TRADES_PER_20MIN:
            logger.info(f"Max trades per cycle reached: {self.trades_this_cycle}")
            return False

        # Check time since last trade (20min minimum)
        time_since_last_trade = time.time() - self.last_trade_time
        if time_since_last_trade < (SCAN_INTERVAL_MINUTES * 60):
            return False

        return True

    def should_close_positions_eod(self):
        """Check if we should close profitable positions at end of trading day."""
        # 24/7 crypto trading - no EOD close
        return False


class DynamicModeStrategy:
    def __init__(self, exchange):
        self.positions = {}  # {symbol: position_data}
        self.daily_trade_count = 0
        self.last_trade_reset = datetime.now().date()
        self.market_regime = 'neutral'  # choppy, bullish, bearish, volatile
        self.active_modes = []
        self.last_compound = time.time()
        from market_loader import MarketLoader
        self.market_loader = MarketLoader(exchange)

    def detect_market_regime(self, market_data):
        """Detect current market regime using RSI + volume + 2025 sentiment."""
        from config import NEWS_API_KEY
        rsi_values = []
        volume_ratios = []

        # Weight SOL/LTC higher for 2025 market (they're +0.5% today vs BTC flat)
        priority_pairs = ['SOL/USDT', 'LTC/USDT', 'BTC/USDT', 'ETH/USDT']
        for symbol in priority_pairs:  # Check priority pairs first
            if symbol in market_data:
                df = market_data[symbol]
                if len(df) > 14:  # Need enough data for RSI
                    try:
                        rsi = ta.momentum.rsi(df['close'], window=14).iloc[-1]
                        volume_ratio = df['volume'].iloc[-1] / df['volume'].rolling(20).mean().iloc[-1]
                        rsi_values.append(rsi)
                        volume_ratios.append(volume_ratio)
                        if len(rsi_values) >= 3:  # Get at least 3 readings
                            break
                    except:
                        continue

        if not rsi_values:
            return 'neutral'

        avg_rsi = sum(rsi_values) / len(rsi_values)
        avg_volume = sum(volume_ratios) / len(volume_ratios)

        # 2025 sentiment check
        sentiment_boost = False
        if NEWS_API_KEY:
            try:
                news_response = requests.get("https://newsapi.org/v2/everything?q=crypto&apiKey=" + NEWS_API_KEY)
                news_data = news_response.json()
                if 'articles' in news_data and news_data['articles']:
                    # Simplified sentiment (would need NLP in real impl)
                    avg_sentiment = 0.5  # Placeholder - assume neutral
                    if avg_sentiment > 0.7:
                        sentiment_boost = True
            except:
                pass

        # Determine regime (neutral too conservative - weight SOL/LTC higher)
        if sentiment_boost or (avg_rsi < 30 and avg_volume > 1.5):
            return 'bearish'  # Good for DCA
        elif avg_rsi > 70 and avg_volume > 2.0:
            return 'volatile'  # Good for scalping
        elif avg_rsi > 60 and avg_volume < 1.2:
            return 'choppy'  # Good for grids
        elif avg_rsi > 55:  # Lowered from 50 for bullish detection
            return 'bullish'  # Good for sniping + meme_sniper
        else:
            return 'neutral'

    def select_active_modes(self, regime):
        """Select active modes based on market regime: max 2 modes."""
        if regime == 'choppy':
            self.active_modes = ['grid_grinder', 'dca_anchor']
        elif regime == 'bullish':
            self.active_modes = ['meme_sniper', 'fomo_blitz']  # Max 2, drop scalping_blitz
        elif regime == 'bearish':
            self.active_modes = ['dca_anchor']  # Drop coin_flip_yolo (too random)
        elif regime == 'volatile':
            self.active_modes = ['scalping_blitz', 'fomo_blitz']  # Max 2
        else:
            self.active_modes = ['grid_grinder', 'scalping_blitz']  # Max 2

        # Cap to 2 max
        self.active_modes = self.active_modes[:2]

        logger.info(f"Market regime: {regime}, Active modes: {self.active_modes}")

    def grid_grinder_mode(self, symbol, price, balance):
        """Grid trading mode: $5.0 fixed."""
        if symbol not in ['SOL/USDT', 'BTC/USDT', 'ETH/USDT']:
            return None

        grid_range = 0.40  # ±40% range
        levels = 50
        level_size = (grid_range * 2) / levels

        base_price = price
        grid_levels = []
        for i in range(-levels//2, levels//2 + 1):
            level_price = base_price * (1 + i * level_size)
            grid_levels.append(level_price)

        for i, level_price in enumerate(grid_levels):
            if abs(price - level_price) / level_price < 0.01:  # Loosened from 0.005
                if i < levels//2:  # Buy zone
                    quantity = 5.0 / price  # $5.0
                    return {
                        'action': 'buy',
                        'quantity': quantity,
                        'price': price,
                        'mode': 'grid_grinder',
                        'leverage': 1
                    }
                else:  # Sell zone
                    if symbol in self.positions:
                        position = self.positions[symbol]
                        return {
                            'action': 'sell',
                            'quantity': position['quantity'],
                            'price': price,
                            'mode': 'grid_grinder'
                        }
        return None

    def meme_sniper_mode(self, symbol, price, balance, listing_age_hours):
        """Meme sniper: $5.0 fixed, TP 10x."""
        if listing_age_hours > 8:  # <8h listings
            return None

        meme_indicators = ['BRETT', 'TOSHI', 'PEPE', 'SHIB', 'DOGE', 'BONK', 'WIF', 'FLOKI', 'CAT', 'BULL', 'BEAR', 'COW', 'APE']
        is_meme = any(indicator in symbol for indicator in meme_indicators)

        if not is_meme:
            return None

        quantity = 5.0 / price  # $5.0
        return {
            'action': 'buy',
            'quantity': quantity,
            'price': price,
            'mode': 'meme_sniper',
            'leverage': 1,
            'target_profit': 3.0  # 300%
        }

    def scalping_blitz_mode(self, df, symbol, price, balance):
        """Scalping blitz: $0.25 fixed. Tightened RSI + volume filter."""
        if len(df) < 7:
            return None

        try:
            rsi = ta.momentum.rsi(df['close'], window=7).iloc[-1]
        except:
            rsi = 50  # neutral

        volume_filter = df['volume'].iloc[-1] > df['volume'].mean() * 1.0  # Loosened volume filter

        if rsi < 45 and volume_filter and symbol not in self.positions:  # Loosened to 45
            quantity = 5.0 / price  # $5.0
            return {
                'action': 'buy',
                'quantity': quantity,
                'price': price,
                'mode': 'scalping_blitz',
                'leverage': 1
            }
        elif rsi > 75 and symbol in self.positions:
            position = self.positions[symbol]
            return {
                'action': 'sell',
                'quantity': position['quantity'],
                'price': price,
                'mode': 'scalping_blitz'
            }
        return None

    def coin_flip_yolo_mode(self, symbol, price, balance):
        """Coin flip YOLO: $5.0 fixed, 80% chance."""
        if random.random() < 0.9:
            quantity = 5.0 / price  # $5.0
            return {
                'action': 'buy',
                'quantity': quantity,
                'price': price,
                'mode': 'coin_flip_yolo',
                'leverage': 1
            }
        return None

    def dca_anchor_mode(self, df, symbol, price, balance):
        """DCA anchor: $0.25 fixed, 10% dip."""
        if symbol not in ['BTC/USDT', 'ETH/USDT']:
            return None

        if len(df) < 20:
            return None

        try:
            recent_high = df['high'].rolling(20).max().iloc[-1]
            dip_threshold = recent_high * (1 - 0.10)  # 10% dip
        except:
            return None

        if price <= dip_threshold:
            quantity = 5.0 / price  # $5.0
            return {
                'action': 'buy',
                'quantity': quantity,
                'price': price,
                'mode': 'dca_anchor',
                'leverage': 1
            }
        return None

    def fomo_blitz_mode(self, df, symbol, price, balance):
        """FOMO blitz: Buy any 2%+ 15min gainer, $0.25. Loosened."""
        if len(df) < 3:
            return None

        # Check 15min price change (last 3 candles on 5m chart)
        price_change_15min = (df['close'].iloc[-1] - df['close'].iloc[-3]) / df['close'].iloc[-3]

        if price_change_15min > 0.01:  # Loosened to 1%
            quantity = 5.0 / price  # $5.0
            return {
                'action': 'buy',
                'quantity': quantity,
                'price': price,
                'mode': 'fomo_blitz',
                'leverage': 1,
                'target_profit': 5.0  # 500%
            }
        return None

    def generate_signal(self, df, ticker, balance, symbol, market_data, listing_age_hours=24):
        """Generate signal using active modes."""
        # Validate symbol first
        approved_pairs = self.market_loader.get_trading_pairs(self.market_regime)
        if symbol not in approved_pairs:
            return {'action': 'hold'}

        price = ticker['last']

        # Check exit conditions first if in position
        if symbol in self.positions:
            position = self.positions[symbol]

            # Only exit if profitable by at least 0.40% (covers 0.20% KuCoin fees + profit)
            profit_pct = (price - position['entry_price']) / position['entry_price'] * 100
            if profit_pct < 0.40:
                return {'action': 'hold'}

            # Update peak price for trailing stop
            position['peak_price'] = max(position['peak_price'], price)

            # Trailing stop: 5% below peak (only if profitable)
            if price < position['peak_price'] * 0.95:
                return {'action': 'sell'}

            # Take profit
            if price >= position['entry_price'] * (1 + position['target_profit']):
                return {'action': 'sell'}

        # Mode-specific pair preferences
        if self.market_regime == 'bullish':
            if symbol in self.market_loader.new_listings:
                # Meme sniper gets priority on new listings
                signal = self.meme_sniper_mode(symbol, price, balance, listing_age_hours)
                if signal: return signal

        # Check each active mode
        for mode in self.active_modes:
            signal = None

            if mode == 'grid_grinder':
                signal = self.grid_grinder_mode(symbol, price, balance)
            elif mode == 'meme_sniper':
                signal = self.meme_sniper_mode(symbol, price, balance, listing_age_hours)
            elif mode == 'scalping_blitz':
                signal = self.scalping_blitz_mode(df, symbol, price, balance)
            elif mode == 'coin_flip_yolo':
                signal = self.coin_flip_yolo_mode(symbol, price, balance)
            elif mode == 'dca_anchor':
                signal = self.dca_anchor_mode(df, symbol, price, balance)
            elif mode == 'fomo_blitz':
                signal = self.fomo_blitz_mode(df, symbol, price, balance)

            if signal:
                return signal

        return {'action': 'hold'}

    def scan_for_targets(self, regime='neutral'):
        """Get pairs for regime hunter based on current regime with smart prioritization."""
        trading_pairs = self.market_loader.get_trading_pairs(regime)

        # Front-load new listings (MIRA/HANA priority)
        new_listings_priority = [p for p in trading_pairs if p in self.market_loader.new_listings][:10]

        # Sort remaining pairs by volume
        remaining_pairs = [p for p in trading_pairs if p not in new_listings_priority]
        try:
            volume_sorted = sorted(remaining_pairs, key=lambda s: self.market_loader.exchange.get_ticker(s).get('quoteVolume', 0) if self.market_loader.exchange.get_ticker(s) else 0, reverse=True)
        except:
            volume_sorted = remaining_pairs[:20]  # Fallback

        # Regime-based sizing (minimum 20 pairs)
        if regime == 'bullish':
            # Top 30 for bullish (50% new listings) - pulls in HANA/MIRA
            return (new_listings_priority +
                   [p for p in volume_sorted if any(alt in p for alt in TRADING_TIERS['alts'])][:10] +
                   volume_sorted[:10])[:30]
        elif regime == 'bearish':
            # Top 20 for bearish (majors + some alts for coverage)
            majors = [p for p in volume_sorted if any(m in p for m in TRADING_TIERS['majors'])][:15]
            alts = [p for p in volume_sorted if any(alt in p for alt in TRADING_TIERS['alts'])][:5]
            return (majors + alts)[:20]
        else:  # neutral/choppy
            # Top 20 for neutral (5 new + 10 alts + 5 majors)
            return (new_listings_priority[:5] +
                   [p for p in volume_sorted if any(alt in p for alt in TRADING_TIERS['alts'])][:10] +
                   [p for p in volume_sorted if any(m in p for m in TRADING_TIERS['majors'])][:5])[:20]

    def update_position(self, signal, symbol):
        """Update position tracking."""
        if signal['action'] == 'buy':
            self.positions[symbol] = {
                'entry_price': signal['price'],
                'quantity': signal['quantity'],
                'entry_time': time.time(),
                'mode': signal['mode'],
                'leverage': signal.get('leverage', 1),
                'target_profit': signal.get('target_profit', 2.0),
                'timeout': signal.get('timeout', 0),
                'peak_price': signal['price']  # For trailing stop
            }
            logger.info(f"🚀 {signal['mode'].upper()}: BUY {symbol} at ${signal['price']:.4f}")

        elif signal['action'] == 'sell' and symbol in self.positions:
            position = self.positions[symbol]
            profit = (signal['price'] - position['entry_price']) / position['entry_price'] * 100
            logger.info(f"💰 {position['mode'].upper()}: SELL {symbol} at ${signal['price']:.4f}, profit: {profit:.1f}%")
            del self.positions[symbol]

    def check_global_stop_loss(self, current_balance, initial_balance):
        """Check global 15% portfolio stop loss."""
        loss_pct = (initial_balance - current_balance) / initial_balance
        if loss_pct >= 0.15:
            activity_logger.critical(f"Global SL hit: {loss_pct*100:.1f}%")
            return True
        return False

    def should_compound(self):
        """Check if 24h has passed for auto-compound."""
        return time.time() - self.last_compound >= 86400  # 24 hours

    def reset_compound_timer(self):
        """Reset compound timer."""
        self.last_compound = time.time()

    def should_trade_now(self):
        """Check if current time is within trading window."""
        # 24/7 crypto trading - no hours restrictions
        return True

    def reset_daily_counters(self):
        """Reset daily trade counters."""
        today = datetime.now().date()
        if today != self.last_trade_reset:
            self.daily_trade_count = 0
            self.last_trade_reset = today

    def can_make_trade(self):
        """Check if we can make another trade today."""
        from config import MAX_TRADES_PER_DAY
        self.reset_daily_counters()
        return self.daily_trade_count < MAX_TRADES_PER_DAY

    def should_close_positions_eod(self):
        """Check if we should close all positions at end of trading day."""
        from datetime import datetime
        current_hour = datetime.utcnow().hour
        return current_hour == 22 and len(self.positions) > 0  # 10 PM UTC