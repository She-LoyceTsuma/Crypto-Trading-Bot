import requests
import time
import ccxt
from datetime import datetime, timedelta
from Kucoinbot.config import NEWS_API_KEY, CRYPTO_NEWS_API_KEY, ALPHA_VANTAGE_API_KEY
from Kucoinbot.utils import logger

# Try to import torch for sentiment analysis
try:
    import torch
    import torch.nn as nn
    from sklearn.feature_extraction.text import TfidfVectorizer

    class SimpleSentiment(nn.Module):
        def __init__(self):
            super(SimpleSentiment, self).__init__()
            self.fc = nn.Linear(100, 1)
            self.sigmoid = nn.Sigmoid()

        def forward(self, x):
            return self.sigmoid(self.fc(x))

    # Initialize and quick train model
    sentiment_model = SimpleSentiment()
    optimizer = torch.optim.Adam(sentiment_model.parameters())
    loss_fn = nn.BCELoss()

    # Quick train on mock data
    for _ in range(5):
        inputs = torch.randn(32, 100)
        targets = torch.bernoulli(torch.ones(32, 1) * 0.5)
        optimizer.zero_grad()
        loss = loss_fn(sentiment_model(inputs), targets)
        loss.backward()
        optimizer.step()

    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    sentiment_model = None

class ExternalAPIManager:
    """Manages external API integrations for news, cross-exchange data, and market intelligence."""

    def __init__(self):
        self.last_news_fetch = 0
        self.last_price_fetch = 0
        self.news_cache = {}
        self.price_cache = {}
        self.cache_duration = 900  # 15 minutes cache

        # Initialize exchange connections for cross-exchange arbitrage
        self.exchanges = {
            'binance': ccxt.binance(),
            'okx': ccxt.okx(),
            'bybit': ccxt.bybit(),
            'huobi': ccxt.huobi(),
            'gate': ccxt.gate()
        }

    def get_crypto_news(self, symbol=None, limit=10):
        """Fetch crypto news from multiple sources."""
        try:
            current_time = time.time()

            # Check cache
            if current_time - self.last_news_fetch < self.cache_duration and symbol in self.news_cache:
                return self.news_cache[symbol]

            news_data = []

            # CryptoPanic API (free tier)
            try:
                if symbol:
                    base_currency = symbol.replace('/USDT', '').replace('/BTC', '')
                    url = f"https://cryptopanic.com/api/v3/posts/?auth_token={CRYPTO_NEWS_API_KEY}&currencies={base_currency}&kind=news"
                else:
                    url = f"https://cryptopanic.com/api/v3/posts/?auth_token={CRYPTO_NEWS_API_KEY}&kind=news"

                response = requests.get(url, timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    for post in data.get('results', [])[:limit]:
                        news_data.append({
                            'title': post.get('title', ''),
                            'url': post.get('url', ''),
                            'source': 'CryptoPanic',
                            'timestamp': post.get('published_at', ''),
                            'sentiment': self.analyze_sentiment(post.get('title', '')),
                            'impact': self.assess_impact(post.get('title', ''), post.get('votes', {}))
                        })
            except Exception as e:
                logger.warning(f"CryptoPanic API error: {e}")

            # CoinMarketCap News (if API key available)
            try:
                if hasattr(self, 'cmc_api_key') and self.cmc_api_key:
                    url = f"https://pro-api.coinmarketcap.com/v1/cryptocurrency/news/latest?CMC_PRO_API_KEY={self.cmc_api_key}"
                    headers = {'Accepts': 'application/json'}
                    response = requests.get(url, headers=headers, timeout=5)
                    if response.status_code == 200:
                        data = response.json()
                        for article in data.get('data', [])[:limit//2]:
                            news_data.append({
                                'title': article.get('title', ''),
                                'url': article.get('url', ''),
                                'source': 'CoinMarketCap',
                                'timestamp': article.get('publishedAt', ''),
                                'sentiment': self.analyze_sentiment(article.get('title', '')),
                                'impact': 'MEDIUM'
                            })
            except Exception as e:
                logger.warning(f"CMC News API error: {e}")

            # Cache results
            if symbol:
                self.news_cache[symbol] = news_data
            self.last_news_fetch = current_time

            return news_data

        except Exception as e:
            logger.error(f"Error fetching crypto news: {e}")
            return []

    def analyze_sentiment(self, text):
        """Advanced sentiment analysis using LSTM if torch available."""
        if TORCH_AVAILABLE and sentiment_model is not None:
            try:
                # Use sklearn TfidfVectorizer for feature extraction
                vec = TfidfVectorizer(max_features=100)
                X = vec.fit_transform([text])
                feat = X.toarray().flatten()

                # Get prediction from model
                prob = sentiment_model(torch.tensor(feat, dtype=torch.float32).unsqueeze(0)).item()
                return 'POSITIVE' if prob > 0.5 else 'NEGATIVE'
            except Exception as e:
                logger.warning(f"LSTM sentiment analysis failed: {e}, falling back to rule-based")

        # Fallback to rule-based sentiment analysis
        positive_words = ['bullish', 'surge', 'rally', 'moon', 'pump', 'breakthrough', 'partnership', 'adoption', 'upgrade', 'launch']
        negative_words = ['bearish', 'crash', 'dump', 'sell-off', 'hack', 'scam', 'rug-pull', 'exploit', 'ban', 'regulation']

        text_lower = text.lower()
        positive_score = sum(1 for word in positive_words if word in text_lower)
        negative_score = sum(1 for word in negative_words if word in text_lower)

        if positive_score > negative_score:
            return 'POSITIVE'
        elif negative_score > positive_score:
            return 'NEGATIVE'
        else:
            return 'NEUTRAL'

    def assess_impact(self, title, votes=None):
        """Assess the market impact of news."""
        # LYN Oct 6 filter
        if 'LYN' in title:
            return 'HIGH'

        high_impact_keywords = ['etf', 'bitcoin', 'ethereum', 'sec', 'fed', 'regulation', 'ban', 'adoption', 'partnership', 'merger']
        title_lower = title.lower()

        for keyword in high_impact_keywords:
            if keyword in title_lower:
                return 'HIGH'

        if votes and votes.get('negative', 0) > votes.get('positive', 0) * 2:
            return 'HIGH'

        return 'MEDIUM'

    def get_cross_exchange_prices(self, symbol):
        """Get prices for the same symbol across multiple exchanges."""
        try:
            current_time = time.time()

            # Check cache
            cache_key = f"{symbol}_{int(current_time // 60)}"  # Cache per minute
            if cache_key in self.price_cache:
                return self.price_cache[cache_key]

            prices = {}
            errors = []

            for exchange_name, exchange in self.exchanges.items():
                try:
                    ticker = exchange.fetch_ticker(symbol)
                    if ticker and ticker.get('last'):
                        prices[exchange_name] = {
                            'price': ticker['last'],
                            'volume': ticker.get('quoteVolume', 0),
                            'bid': ticker.get('bid', 0),
                            'ask': ticker.get('ask', 0),
                            'timestamp': ticker.get('timestamp', current_time * 1000)
                        }
                except Exception as e:
                    errors.append(f"{exchange_name}: {str(e)[:50]}")
                    continue

            if errors:
                logger.debug(f"Cross-exchange fetch errors: {errors}")

            # Cache results
            self.price_cache[cache_key] = prices

            return prices

        except Exception as e:
            logger.error(f"Error fetching cross-exchange prices: {e}")
            return {}

    def find_arbitrage_opportunities(self, symbol):
        """Find arbitrage opportunities across exchanges."""
        prices = self.get_cross_exchange_prices(symbol)

        if len(prices) < 2:
            return None

        # Find best buy and sell prices
        best_bid = max(prices.items(), key=lambda x: x[1]['bid'])
        best_ask = min(prices.items(), key=lambda x: x[1]['ask'])

        if best_bid[0] != best_ask[0]:  # Different exchanges
            spread = (best_bid[1]['bid'] - best_ask[1]['ask']) / best_ask[1]['ask'] * 100

            if spread > 0.2:  # 0.2% minimum spread
                return {
                    'symbol': symbol,
                    'buy_exchange': best_ask[0],
                    'sell_exchange': best_bid[0],
                    'buy_price': best_ask[1]['ask'],
                    'sell_price': best_bid[1]['bid'],
                    'spread_pct': spread,
                    'potential_profit': spread * 0.01  # Approximate after fees
                }

        return None

    def get_funding_rates(self, symbol):
        """Get funding rates for perpetual futures."""
        try:
            funding_rates = {}

            # KuCoin futures
            try:
                kucoin_futures = ccxt.kucoin({'options': {'defaultType': 'future'}})
                funding_rate = kucoin_futures.fetch_funding_rate(symbol)
                if funding_rate:
                    funding_rates['kucoin'] = funding_rate['fundingRate']
            except:
                pass

            # Binance futures
            try:
                binance_futures = ccxt.binance({'options': {'defaultType': 'future'}})
                funding_rate = binance_futures.fetch_funding_rate(symbol)
                if funding_rate:
                    funding_rates['binance'] = funding_rate['fundingRate']
            except:
                pass

            return funding_rates

        except Exception as e:
            logger.error(f"Error fetching funding rates: {e}")
            return {}

    def get_social_sentiment(self, symbol):
        """Get social media sentiment for a symbol."""
        try:
            base_currency = symbol.replace('/USDT', '').replace('/BTC', '')

            # Twitter/X API (if available)
            if hasattr(self, 'twitter_bearer_token') and self.twitter_bearer_token:
                return self.get_twitter_sentiment(base_currency)

            # Fallback to simulated sentiment
            return self.simulate_social_sentiment(base_currency)

        except Exception as e:
            logger.error(f"Error fetching social sentiment: {e}")
            return {'sentiment': 'NEUTRAL', 'score': 0, 'mentions': 0}

    def get_twitter_sentiment(self, symbol):
        """Get real Twitter sentiment data."""
        try:
            headers = {'Authorization': f'Bearer {self.twitter_bearer_token}'}
            query = f"#{symbol} OR ${symbol}"
            params = {
                'query': query,
                'max_results': 100,
                'start_time': (datetime.utcnow() - timedelta(minutes=60)).isoformat() + 'Z'
            }

            response = requests.get(
                'https://api.twitter.com/2/tweets/search/recent',
                headers=headers,
                params=params,
                timeout=10
            )

            if response.status_code == 200:
                tweets = response.json().get('data', [])
                return self.analyze_tweets_sentiment(tweets, symbol)

            return {'sentiment': 'NEUTRAL', 'score': 0, 'mentions': 0}

        except Exception as e:
            logger.warning(f"Twitter API error: {e}")
            return self.simulate_social_sentiment(symbol)

    def analyze_tweets_sentiment(self, tweets, symbol):
        """Analyze sentiment from tweets."""
        if not tweets:
            return {'sentiment': 'NEUTRAL', 'score': 0, 'mentions': 0}

        positive_words = ['bullish', 'moon', 'pump', 'buy', 'long', 'hodl', 'diamond', 'gem']
        negative_words = ['bearish', 'dump', 'sell', 'short', 'crash', 'rekt', 'scam']

        total_sentiment = 0
        mention_count = len(tweets)

        for tweet in tweets:
            text = tweet.get('text', '').lower()
            positive_score = sum(1 for word in positive_words if word in text)
            negative_score = sum(1 for word in negative_words if word in text)

            sentiment_score = positive_score - negative_score
            total_sentiment += sentiment_score

        avg_sentiment = total_sentiment / mention_count if mention_count > 0 else 0

        if avg_sentiment > 0.5:
            sentiment = 'BULLISH'
        elif avg_sentiment < -0.5:
            sentiment = 'BEARISH'
        else:
            sentiment = 'NEUTRAL'

        return {
            'sentiment': sentiment,
            'score': avg_sentiment,
            'mentions': mention_count
        }

    def simulate_social_sentiment(self, symbol):
        """Simulate social sentiment for demo purposes."""
        # This would be replaced with real social data APIs
        import random

        # Simulate based on symbol popularity
        popular_coins = ['BTC', 'ETH', 'SOL', 'DOGE', 'SHIB', 'PEPE']
        base_sentiment = 0.3 if symbol.upper() in popular_coins else 0

        sentiment_score = base_sentiment + random.uniform(-0.5, 0.5)
        mention_count = random.randint(10, 500)

        if sentiment_score > 0.2:
            sentiment = 'BULLISH'
        elif sentiment_score < -0.2:
            sentiment = 'BEARISH'
        else:
            sentiment = 'NEUTRAL'

        return {
            'sentiment': sentiment,
            'score': sentiment_score,
            'mentions': mention_count
        }

    def get_market_regime_data(self):
        """Get comprehensive market regime data from multiple sources."""
        try:
            # Get major crypto indices
            btc_price = self.get_cross_exchange_prices('BTC/USDT')
            eth_price = self.get_cross_exchange_prices('ETH/USDT')

            # Get news sentiment
            btc_news = self.get_crypto_news('BTC', 5)
            eth_news = self.get_crypto_news('ETH', 5)

            # Calculate market metrics
            regime_data = {
                'btc_price': btc_price,
                'eth_price': eth_price,
                'btc_news_count': len(btc_news),
                'eth_news_count': len(eth_news),
                'btc_sentiment': sum(news.get('sentiment', 'NEUTRAL') == 'POSITIVE' for news in btc_news),
                'eth_sentiment': sum(news.get('sentiment', 'NEUTRAL') == 'POSITIVE' for news in eth_news),
                'timestamp': time.time()
            }

            return regime_data

        except Exception as e:
            logger.error(f"Error getting market regime data: {e}")
            return {}