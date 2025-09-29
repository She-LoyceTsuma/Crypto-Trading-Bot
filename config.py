import os
from dotenv import load_dotenv

load_dotenv()

# KuCoin API credentials
API_KEY = os.getenv('KUCOIN_API_KEY')
API_SECRET = os.getenv('KUCOIN_API_SECRET')
API_PASSWORD = os.getenv('KUCOIN_API_PASSWORD', '')  # Optional for KuCoin

# Trading configuration - Profit-Hungry Setup
STARTING_CAPITAL_USD = 11.72  # Your actual USDT equivalent balance
TARGET_MULTIPLIER = 10.0  # 10x growth target
SCAN_INTERVAL_MINUTES = 10  # Scan every 10 minutes for higher frequency

# Consolidated filter settings
FILTERS = {
    'max_coin_age_hours': 24,  # <24h for hotter snipes (Sep 2025)
    'min_volume_usdt': 20000000,  # $20M min volume to filter junk (catches MIRA's $56M)
    'max_pairs_to_scan': 50,  # Balance at 50 to avoid API spam
    'max_market_cap_usd': 5000000,  # $5M maximum market cap (bigger coins)
    'min_market_cap_usd': 10000000,  # $10M minimum market cap (avoid microcaps)
    'min_price_change_1h': 0.05,  # 5% minimum 1h change (real movers)
    'max_price_change_1h': 5.00,  # 500% maximum 1h change (allow pumps)
    'min_atr_percent': 0.5,  # ATR > 0.5% of price (lower volatility requirement)
    'min_holders': 100,  # Rug protection
    'min_liquidity_usdt': 10000,  # $10K liquidity minimum
}

# Reference consolidated values
MAX_COIN_AGE_HOURS = FILTERS['max_coin_age_hours']
MIN_VOLUME_USDT = FILTERS['min_volume_usdt']
MAX_PAIRS_TO_SCAN = FILTERS['max_pairs_to_scan']
MAX_MARKET_CAP_USD = FILTERS['max_market_cap_usd']
MIN_PRICE_CHANGE_1H = FILTERS['min_price_change_1h']
MAX_PRICE_CHANGE_1H = FILTERS['max_price_change_1h']
MIN_ATR_PERCENT = FILTERS['min_atr_percent']
MIN_HOLDERS = FILTERS['min_holders']
MIN_LIQUIDITY_USDT = FILTERS['min_liquidity_usdt']

# External API configurations
NEWS_API_KEY = os.getenv('NEWS_API_KEY', '')  # NewsAPI.org key
CRYPTO_NEWS_API_KEY = os.getenv('CRYPTO_NEWS_API_KEY', '')  # CryptoPanic API key
ALPHA_VANTAGE_API_KEY = os.getenv('ALPHA_VANTAGE_API_KEY', '')  # Alpha Vantage API key
CMC_API_KEY = os.getenv('CMC_API_KEY', '')  # CoinMarketCap API key
X_BEARER_TOKEN = os.getenv('X_BEARER_TOKEN', '')  # Twitter API Bearer Token

# Twitter/X hype detection (optional)
MIN_X_MENTIONS_20MIN = 5  # >=5 mentions in 20 minutes (down from 10)
X_SEARCH_QUERY = "[ticker] (pump OR airdrop OR listing)"  # 2025 query for hype detection
MIN_FAVES_PER_MENTION = 5  # Minimum favorites per mention
ENABLE_X_HYPE_CHECK = True  # Enable with external APIs

# Trading parameters - ULTRA AGGRESSIVE MODE
TRADE_AMOUNT_USDT = 5.0  # $5.0 per trade (allows BTC trading)
SLIPPAGE_PERCENT = 0.05  # 5% slippage tolerance
STOP_LOSS_PERCENT = 0.15  # -15% stop loss (looser for more opportunities)
TAKE_PROFIT_LEVELS = [2.0, 5.0, 10.0]  # +200%, +500%, +1000% take profit levels (meaningful profits)
PARTIAL_SELL_RATIOS = [0.5, 0.3, 0.2]  # Sell 50% at +130%, 30% at +200%, 20% at +300%

# Daily limits - ULTRA HIGH FREQUENCY
MAX_TRADES_PER_20MIN = 10  # 10 trades per 20min cycle (maximum aggression)
DAILY_LOSS_CAP_USDT = 15.0  # Maximum $15 daily loss (higher risk tolerance)
PAUSE_AFTER_LOSS = False  # No pause - keep trading
MAX_HOLD_TIME_SECONDS = 600  # 10 minutes maximum hold time (ultra quick scalps)

# Technical indicators
ATR_PERIOD = 14
TIMEFRAME = '1h'

# Trading hours (UTC)
TRADING_START_HOUR = 8   # 8 AM UTC
TRADING_END_HOUR = 22    # 10 PM UTC

# Pairs Pool - Focused on $0.50 transaction pairs (altcoins)
TRADING_PAIRS = [
    'SOL/USDT',     # Micro-blitz, grids
    'BRETT/USDT',   # Meme sniper
    'TOSHI/USDT',   # Meme sniper
    'PEPE/USDT',    # Meme sniper
    # Removed BTC/USDT to focus on pairs allowing $0.50 transactions
]

# New: Tiered pair management
TRADING_TIERS = {
    'majors': ['BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT', 'XRP/USDT',
               'DOGE/USDT', 'TON/USDT', 'ADA/USDT', 'TRX/USDT', 'AVAX/USDT'],  # Top 10
    'alts': ['SHIB/USDT', 'LINK/USDT', 'DOT/USDT', 'MATIC/USDT', 'LTC/USDT',
             'UNI/USDT', 'ATOM/USDT', 'ICP/USDT', 'FIL/USDT', 'NEAR/USDT', 'BABY/USDT'],  # Next 10 + BABY
    'watchlist': []  # Dynamic: 8 new listings, updated daily
}

# New listings watchlist (Sep 2025 - all <48h old, high-vol potential)
NEW_LISTINGS_WATCHLIST = [
    'MIRA/USDT', 'HANA/USDT', 'XPL/USDT', 'BSU/USDT',
    'STBL/USDT', 'HYPE/USDT', 'AVNT/USDT', 'ZKC/USDT'
]

# Scan settings
ENABLE_FULL_MARKET_SCAN = False  # False initially to avoid API overload; flip after 1 day
UPDATE_WATCHLIST_DAILY = True

# New coin detection
NEW_COIN_MAX_AGE_HOURS = 2  # Max 2 hours old for new coins
MIN_PRICE_CHANGE_24H = 0.05  # 5% minimum 24h change

# Allocation weights (for future enhancement)
ALLOCATION_WEIGHTS = {
    'BTC/USDT': 0.40,  # 40% Bitcoin
    'ETH/USDT': 0.30,  # 30% Ethereum
    'SOL/USDT': 0.15,  # 15% Solana
    'XRP/USDT': 0.05,  # 5% XRP
    'BNB/USDT': 0.025, # 2.5% BNB
    'ADA/USDT': 0.025, # 2.5% ADA
    'DOT/USDT': 0.025, # 2.5% DOT
    'LINK/USDT': 0.025, # 2.5% LINK
}

# Normalize allocation weights to sum to 1.0
total = sum(ALLOCATION_WEIGHTS.values())
for k in ALLOCATION_WEIGHTS:
    ALLOCATION_WEIGHTS[k] /= total

# Advanced Scalping Strategy Parameters
TIMEFRAME = '5m'  # 5-minute candles for micro-blitz
CANDLE_LIMIT = 50  # Fetch 50 candles for analysis

# Risk Matrix - AGGRESSIVE HIGH-RISK MODE 🔥
GLOBAL_STOP_LOSS = 0.10  # -10% portfolio stop loss (tightened)
MAX_RISK_PER_MODE = 4.0  # 4 USDT max risk per mode (64% of balance!)
AUTO_COMPOUND_HOURS = 24  # Auto-compound every 24 hours (realistic for small balance)

# Mode-specific Risk Settings - MAXIMUM RISK
MODE_RISKS = {
    'grid_grinder': {'leverage': 10, 'max_risk': 4.0},   # High leverage grids
    'meme_sniper': {'leverage': 15, 'max_risk': 4.0},    # Capped at 15x for MIRA volatility
    'scalping_blitz': {'leverage': 25, 'max_risk': 4.0}, # Very high leverage scalping
    'coin_flip_yolo': {'leverage': 50, 'max_risk': 4.0}, # MAXIMUM risk for YOLO
    'dca_anchor': {'leverage': 10, 'max_risk': 4.0}      # High DCA leverage
}

# Daily Limits - AGGRESSIVE
MAX_TRADES_PER_DAY = 50  # 50 trades per day (very high frequency)
DAILY_PROFIT_TARGET = 5.0  # 500% daily target (ambitious!)
DAILY_LOSS_LIMIT = 1.0  # 100% daily loss limit (very high risk)

# Trading Windows (UTC)
TRADING_START_HOUR = 8  # 8 AM UTC
TRADING_END_HOUR = 22   # 10 PM UTC

# Allocation Strategy
NEW_COIN_ALLOCATION = 0.70  # 70% to new coins
EXISTING_PAIR_ALLOCATION = 0.30  # 30% to existing pairs
MIN_TRADE_SIZE_USD = 5.0  # Minimum $5 per trade

# Time-based Exits
NEW_COIN_HOLD_TIME = 3600  # 1 hour for new coins
EXISTING_PAIR_HOLD_TIME = 1800  # 30 minutes for existing pairs

# Market Regime Detection
REGIME_RSI_PERIOD = 14
REGIME_VOLUME_PERIOD = 20
NEWS_SENTIMENT_THRESHOLD = 0.7  # Sentiment score threshold

# Mode-specific Parameters - AGGRESSIVE
GRID_LEVELS = 50  # 50-level grid (more levels = more trades)
GRID_RANGE_PERCENT = 0.40  # ±40% range (wider range)
MEME_SNIPER_AGE_HOURS = 4  # <4hr fresh (older coins for more opportunities)
MEME_SNIPER_TIMEOUT_MIN = 120  # 2 hour timeout (longer holds)
SCALPING_RSI_PERIOD = 7  # Faster RSI (7-period for quicker signals)
COIN_FLIP_PROBABILITY = 0.7  # 70% chance (more aggressive YOLO)
DCA_DIP_THRESHOLD = 0.10  # 10% dip for DCA (deeper dips)

# Other settings
TIMEFRAME = '1h'  # 1 hour candles
TEST_MODE = False  # Set to False for live trading

# New listing detection
ENABLE_NEW_LISTING_TRADES = True  # ENABLED for Sep 2025 pumps
NEW_LISTING_BUY_AMOUNT = 1.0  # USDT amount to spend on new listings
MIN_STABLECOIN_AGE_HOURS = 1  # Minimum age before considering "new"
MAX_NEW_LISTING_TRADES = 1  # Maximum 1 new listing per cycle (tighter)

# New listing profit taking - MEME COIN TARGETS
NEW_LISTING_PROFIT_TARGET = 3.0  # 300% profit target (3x investment) for meme coins
NEW_LISTING_STOP_LOSS = 0.5  # 50% stop loss (0.5x investment)