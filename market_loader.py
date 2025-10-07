import ccxt
import asyncio
import ccxt.async_support as ccxt_a
import pandas as pd
from Kucoinbot.config import TRADING_TIERS, ENABLE_FULL_MARKET_SCAN, UPDATE_WATCHLIST_DAILY, CMC_API_KEY, FILTERS
from datetime import datetime, timedelta
import requests
import logging

class MarketLoader:
    def __init__(self, exchange):
        self.exchange = exchange
        self.all_pairs = []
        self.active_pairs = []
        self.new_listings = []
        self.last_watchlist_update = None

    def load_all_markets(self):
        """Load all USDT pairs from KuCoin."""
        try:
            if not self.all_pairs:  # Only load once
                markets = self.exchange.load_markets()
                usdt_pairs = [symbol for symbol, market in markets.items()
                             if market['quote'] == 'USDT' and market['active'] and market['spot']]
                self.all_pairs = usdt_pairs
                print(f"Loaded {len(usdt_pairs)} USDT pairs")
            return self.all_pairs
        except Exception as e:
            print(f"Market load error: {e}")
            return TRADING_TIERS['majors'] + TRADING_TIERS['alts']  # Fallback

    def update_new_listings_watchlist(self):
        """Daily update: Replace with actual <72h KuCoin listings."""
        if not UPDATE_WATCHLIST_DAILY:
            return self.new_listings

        today = datetime.utcnow().date()
        if (self.last_watchlist_update and
            today == self.last_watchlist_update.date()):
            return self.new_listings  # Skip if updated today

        try:
            fresh_listings = []

            # Oct 6 LYN special handling
            if datetime.now().date() == datetime(2025, 10, 6).date():
                fresh_listings = ['LYN/USDT']

            # Method 1: CMC new listings API
            if CMC_API_KEY:
                cmc_url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/new"
                headers = {'X-CMC_PRO_API_KEY': CMC_API_KEY}
                params = {'start': '1', 'limit': '20', 'convert': 'USD'}

                response = requests.get(cmc_url, headers=headers, params=params)
                new_coins = response.json().get('data', [])

                # Filter: KuCoin-listed, <24h, USDT pairs + LYN filter
                for coin in new_coins:
                    symbol = f"{coin['symbol']}/USDT"
                    date_filter = coin.get('date_added', '') > (datetime.utcnow() - timedelta(hours=24)).isoformat()
                    lyn_filter = 'LYN' in coin.get('symbol', '')

                    if (self.is_kucoin_listed(symbol) and (date_filter or lyn_filter)):
                        fresh_listings.append(symbol)
                        if len(fresh_listings) >= 8:
                            break

                # Throttle API calls
                time.sleep(0.2)

            # Method 2: KuCoin announcements RSS
            if len(fresh_listings) < 8:
                try:
                    rss_url = 'https://www.kucoin.com/announcement/new-listings/rss.xml'
                    response = requests.get(rss_url)
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(response.content)
                    for item in root.findall('.//item')[:8 - len(fresh_listings)]:
                        title = item.find('title').text
                        if 'USDT' in title and 'Oct' in title:
                            symbol = title.split()[-1] + '/USDT'
                            if self.is_kucoin_listed(symbol):
                                fresh_listings.append(symbol)
                except Exception as rss_e:
                    pass  # Silently fail RSS fallback

            # Fill gaps with hardcoded list
            old_listings = self.new_listings.copy()
            self.new_listings = fresh_listings or []
            self.last_watchlist_update = datetime.utcnow()

            if self.new_listings != old_listings:  # Only print if changed
                print(f"Updated watchlist: {self.new_listings}")
            return self.new_listings

        except Exception as e:
            print(f"Watchlist update failed: {e}, using current")
            return self.new_listings

    def is_kucoin_listed(self, symbol):
        """Check if symbol exists on KuCoin."""
        try:
            markets = self.exchange.load_markets()
            return symbol in markets
        except:
            return symbol in self.new_listings  # Check current watchlist

    def get_trading_pairs(self, regime='neutral'):
        """Get pairs to trade based on regime and filters."""
        self.update_new_listings_watchlist()

        # Base pairs: Tiers + new listings
        base_pairs = (TRADING_TIERS['majors'] + TRADING_TIERS['alts'] +
                     self.new_listings)

        if ENABLE_FULL_MARKET_SCAN:
            # Scan all, but filter aggressively
            all_pairs = self.load_all_markets()
            filtered_pairs = self.filter_pairs(all_pairs)
            return base_pairs + filtered_pairs[:50]  # Top 50 additional
        else:
            return base_pairs

    def filter_pairs(self, pairs):
        """Filter pairs by volume, liquidity, holders."""
        filtered = []
        for symbol in pairs[:100]:  # Throttle API calls
            try:
                ticker = self.exchange.fetch_ticker(symbol)
                if (ticker['quoteVolume'] > FILTERS['min_volume_usdt'] and
                    self.check_liquidity(symbol) and
                    self.check_holders(symbol)):
                    filtered.append(symbol)
            except:
                continue
            import time
            time.sleep(0.1)  # Rate limit: 10 calls per second
        return filtered

    def check_liquidity(self, symbol):
        """Check $10K+ liquidity using CMC API."""
        try:
            if not CMC_API_KEY:
                return True  # Skip if no key

            base = symbol.split('/')[0]
            url = f"https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest?symbol={base}"
            headers = {'X-CMC_PRO_API_KEY': CMC_API_KEY}
            response = requests.get(url, headers=headers)
            data = response.json()

            if 'data' in data and base in data['data']:
                total_supply = data['data'][base]['total_supply']
                price = data['data'][base]['quote']['USD']['price']
                market_cap = total_supply * price
                return market_cap > FILTERS['min_liquidity_usdt'] and market_cap > FILTERS['min_market_cap_usd']
            return False
        except Exception as e:
            print(f"Liquidity check failed for {symbol}: {e}")
            return True  # Default to allow on error

    def check_holders(self, symbol):
        """Check 100+ holders using CMC circulating_supply proxy."""
        try:
            if not CMC_API_KEY:
                return True  # Skip if no key

            base = symbol.split('/')[0]
            url = f"https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest?symbol={base}"
            headers = {'X-CMC_PRO_API_KEY': CMC_API_KEY}
            response = requests.get(url, headers=headers)
            data = response.json()

            if 'data' in data and base in data['data']:
                circulating_supply = data['data'][base]['circulating_supply']
                return circulating_supply > FILTERS['min_holders']
            return False
        except Exception as e:
            print(f"Holders check failed for {symbol}: {e}")
            return True  # Default to allow on error


async def fetch_all_market_data_async(trading_pairs, timeframe='1h', limit=20):
    exchange = ccxt_a.kucoin({'enableRateLimit': True})
    tasks = [exchange.fetch_ohlcv(symbol, timeframe, limit=limit) for symbol in trading_pairs]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    market_data = {}
    for i, sym in enumerate(trading_pairs):
        if not isinstance(results[i], Exception):
            df = pd.DataFrame(results[i], columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            market_data[sym] = df
        else:
            logging.warning(f"Failed to fetch data for {sym}: {results[i]}")
    await exchange.close()
    return market_data