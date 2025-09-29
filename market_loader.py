import ccxt
from config import TRADING_TIERS, NEW_LISTINGS_WATCHLIST, ENABLE_FULL_MARKET_SCAN, MIN_VOLUME_USDT, MIN_HOLDERS, MIN_LIQUIDITY_USDT, UPDATE_WATCHLIST_DAILY, CMC_API_KEY, FILTERS
from datetime import datetime, timedelta
import requests

class MarketLoader:
    def __init__(self, exchange):
        self.exchange = exchange
        self.all_pairs = []
        self.active_pairs = []
        self.new_listings = NEW_LISTINGS_WATCHLIST.copy()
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

            # Method 1: CMC new listings API
            if CMC_API_KEY:
                cmc_url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/new"
                headers = {'X-CMC_PRO_API_KEY': CMC_API_KEY}
                params = {'start': '1', 'limit': '20', 'convert': 'USD'}

                response = requests.get(cmc_url, headers=headers, params=params)
                new_coins = response.json().get('data', [])

                # Filter: KuCoin-listed, <24h, USDT pairs
                for coin in new_coins:
                    symbol = f"{coin['symbol']}/USDT"
                    if (self.is_kucoin_listed(symbol) and
                        coin.get('date_added') > (datetime.utcnow() - timedelta(hours=24)).isoformat()):
                        fresh_listings.append(symbol)
                        if len(fresh_listings) >= 8:
                            break

            # Method 2: KuCoin announcements RSS fallback (disabled - endpoint not available)
            # if len(fresh_listings) < 8:
            #     try:
            #         rss_url = "https://www.kucoin.com/announcement/new-listings/rss.xml"
            #         response = requests.get(rss_url)
            #         import xml.etree.ElementTree as ET
            #         root = ET.fromstring(response.content)
            #         for item in root.findall('.//item')[:8 - len(fresh_listings)]:
            #             title = item.find('title').text
            #             if 'USDT' in title:
            #                 symbol = title.split()[-1] + '/USDT'
            #                 if self.is_kucoin_listed(symbol):
            #                     fresh_listings.append(symbol)
            #     except Exception as rss_e:
            #         pass  # Silently fail RSS fallback

            # Fill gaps with hardcoded list
            old_listings = self.new_listings.copy()
            self.new_listings = fresh_listings or NEW_LISTINGS_WATCHLIST
            self.last_watchlist_update = datetime.utcnow()

            if self.new_listings != old_listings:  # Only print if changed
                print(f"Updated watchlist: {self.new_listings}")
            return self.new_listings

        except Exception as e:
            print(f"Watchlist update failed: {e}, using hardcoded")
            return NEW_LISTINGS_WATCHLIST

    def is_kucoin_listed(self, symbol):
        """Check if symbol exists on KuCoin."""
        try:
            markets = self.exchange.load_markets()
            return symbol in markets
        except:
            return symbol in NEW_LISTINGS_WATCHLIST  # Assume yes for watchlist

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
                if (ticker['quoteVolume'] > MIN_VOLUME_USDT and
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
                return market_cap > MIN_LIQUIDITY_USDT and market_cap > FILTERS['min_market_cap_usd']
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
                return circulating_supply > MIN_HOLDERS
            return False
        except Exception as e:
            print(f"Holders check failed for {symbol}: {e}")
            return True  # Default to allow on error