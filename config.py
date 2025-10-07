import os
import json
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError
import pandas as pd
from sklearn.model_selection import ParameterGrid
import numpy as np
from cryptography.fernet import Fernet
import base64
import ccxt

load_dotenv()

# Encryption key management
ENCRYPTION_KEY_FILE = '.encryption_key'
SECRETS_FILE = '.encrypted_secrets'

def get_or_create_key():
    """Get existing encryption key or create new one."""
    if os.path.exists(ENCRYPTION_KEY_FILE):
        with open(ENCRYPTION_KEY_FILE, 'rb') as f:
            return f.read()
    else:
        key = Fernet.generate_key()
        with open(ENCRYPTION_KEY_FILE, 'wb') as f:
            f.write(key)
        return key

def encrypt_secret(secret, key):
    """Encrypt a secret value."""
    f = Fernet(key)
    return f.encrypt(secret.encode())

def decrypt_secret(encrypted_secret, key):
    """Decrypt a secret value."""
    f = Fernet(key)
    return f.decrypt(encrypted_secret).decode()

def load_encrypted_secrets():
    """Load and decrypt sensitive environment variables."""
    if not os.path.exists(SECRETS_FILE):
        return {}

    key = get_or_create_key()
    secrets = {}

    try:
        with open(SECRETS_FILE, 'r') as f:
            for line in f:
                if '=' in line:
                    name, encrypted_b64 = line.strip().split('=', 1)
                    encrypted = base64.b64decode(encrypted_b64)
                    secrets[name] = decrypt_secret(encrypted, key)
    except Exception as e:
        print(f"Warning: Failed to decrypt secrets: {e}")
        return {}

    return secrets

def save_encrypted_secrets(secrets_dict):
    """Encrypt and save sensitive environment variables."""
    key = get_or_create_key()
    encrypted_secrets = {}

    for name, value in secrets_dict.items():
        if value:  # Only encrypt non-empty values
            encrypted = encrypt_secret(value, key)
            encrypted_b64 = base64.b64encode(encrypted).decode()
            encrypted_secrets[name] = encrypted_b64

    with open(SECRETS_FILE, 'w') as f:
        for name, encrypted_b64 in encrypted_secrets.items():
            f.write(f"{name}={encrypted_b64}\n")

def rotate_secrets():
    """Rotate encryption key and re-encrypt all secrets."""
    # Generate new key
    new_key = Fernet.generate_key()

    # Load current secrets
    current_secrets = load_encrypted_secrets()

    # Save with new key
    with open(ENCRYPTION_KEY_FILE, 'wb') as f:
        f.write(new_key)

    # Re-encrypt with new key
    save_encrypted_secrets(current_secrets)

    print("Secrets rotated successfully with new encryption key")

# Load encrypted secrets first, then fall back to environment
encrypted_secrets = load_encrypted_secrets()

# KuCoin API credentials (encrypted)
API_KEY = encrypted_secrets.get('KUCOIN_API_KEY') or os.getenv('KUCOIN_API_KEY')
API_SECRET = encrypted_secrets.get('KUCOIN_API_SECRET') or os.getenv('KUCOIN_API_SECRET')

# Kelly fraction calculation
def kelly_fraction(win_prob=0.6, avg_win=0.004, avg_loss=-0.002):
    """Calculate Kelly fraction for optimal position sizing."""
def calculate_kelly_size(balance=112.0, win_prob=0.6, avg_win_pct=5.0, avg_loss_pct=-3.0, fees_pct=0.2, regime='neutral'):
    if regime == 'bullish':
        win_prob = 0.65
    edge = (win_prob * (avg_win_pct/100) - (1-win_prob) * abs(avg_loss_pct/100)) / (avg_win_pct/100)
    kelly_frac = max(0, edge) * 0.25
    size = balance * kelly_frac
    return min(size, 5.0)  # Cap at 5.0 to match validation
    return ((win_prob * avg_win - (1 - win_prob) * avg_loss) / avg_win) * 0.25
API_PASSWORD = encrypted_secrets.get('KUCOIN_API_PASSWORD') or os.getenv('KUCOIN_API_PASSWORD', '')  # Optional for KuCoin

# Decrypt API_KEY for security
if API_KEY:
    ENCRYPT_KEY = get_or_create_key()
    try:
        API_KEY = Fernet(ENCRYPT_KEY).decrypt(API_KEY.encode()).decode()
    except Exception as e:
        # If decryption fails, assume API_KEY is already decrypted
        pass

# Encrypt secrets on first run if not already encrypted
if not os.path.exists(SECRETS_FILE) and (API_KEY or API_SECRET or API_PASSWORD):
    secrets_to_encrypt = {
        'KUCOIN_API_KEY': API_KEY,
        'KUCOIN_API_SECRET': API_SECRET,
        'KUCOIN_API_PASSWORD': API_PASSWORD
    }
    save_encrypted_secrets(secrets_to_encrypt)
    print("API credentials encrypted and saved securely")

# Trading configuration - Profit-Hungry Setup
STARTING_CAPITAL_USD = 112.0  # Starting capital
DAILY_NET_TARGET_USDT = 10.0  # $10 daily net target
REQUIRED_GROSS_PCT = 9.1  # ~9.1% gross daily (60% win rate + 0.2% fees)
TARGET_MULTIPLIER = 10.0  # 10x growth target
SCAN_INTERVAL_MINUTES = 5  # Scan every 5 minutes for higher frequency

# Consolidated filter settings
FILTERS = {
    'max_coin_age_hours': 24,
    'min_volume_usdt': 10000000,  # Lower for more pairs
    'max_pairs_to_scan': 10,  # Reduced
    'max_market_cap_usd': 10000000,
    'min_market_cap_usd': 1000000,  # Lower
    'min_price_change_1h': 0.01,  # Much lower for more signals
    'max_price_change_1h': 10.00,
    'min_atr_percent': 0.2,  # Lower
    'min_holders': 10,  # Lower
    'min_liquidity_usdt': 1000,  # Lower
    'min_projected_net_pct': 0.4,  # Post-fees minimum
}


def tune_params(historical_df=None):
    """Tune parameters using grid search optimization on historical data."""
    if historical_df is None:
        exchange = ccxt.kucoin()
        ohlcv = exchange.fetch_ohlcv('SOL/USDT', '1h', limit=720)
        historical_df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        historical_df['timestamp'] = pd.to_datetime(historical_df['timestamp'], unit='ms')
        historical_df.set_index('timestamp', inplace=True)

    # Parameter grid for optimization
    param_grid = {
        'min_atr_percent': [0.2,0.3,0.4],
        'min_price_change_1h': [0.01,0.02,0.03],
        'trade_amount_usdt': [2.0,3.0,4.0]
    }

    best_score = -np.inf
    best_params = {}

    # Grid search simulation (simplified - in real impl use sklearn)
    for params in ParameterGrid(param_grid):
        score = simulate_strategy_pnl(historical_df, params)
        if score > best_score:
            best_score = score
            best_params = params

    # Update FILTERS with best_params
    FILTERS.update(best_params)
    print(f"Tuned parameters: {best_params}")

    return best_params

def simulate_strategy_pnl(df, params):
    """Simulate strategy PnL for parameter evaluation."""
    # Simplified simulation - count profitable signals
    pnl = 0
    atr_threshold = params['min_atr_percent']
    price_change_threshold = params['min_price_change_1h']

    for i in range(20, len(df)):
        # Calculate ATR
        high_low = df['high'].iloc[i-14:i] - df['low'].iloc[i-14:i]
        atr = high_low.mean()
        atr_pct = (atr / df['close'].iloc[i]) * 100

        # Calculate price change
        price_change = abs(df['close'].iloc[i] - df['close'].iloc[i-1]) / df['close'].iloc[i-1]

        # Simulate signal generation
        if atr_pct > atr_threshold and price_change > price_change_threshold:
            # Assume 60% win rate with 2% profit per trade
            if np.random.random() < 0.6:
                pnl += 0.02 * params.get('trade_amount_usdt', 2.0)
            else:
                pnl -= 0.015 * params.get('trade_amount_usdt', 2.0)
            # Add KuCoin fees and slippage per trade
            pnl -= 0.002 * params['trade_amount_usdt']
            pnl -= abs(np.random.normal(0, 0.001)) * params['trade_amount_usdt']

    return pnl

def regime_adjust(regime):
    """Adjust trading tiers based on market regime for dynamic pair prioritization."""
    tiers = TRADING_TIERS.copy()

    if regime == 'bullish':
        # Boost majors in bullish regime (add priority markers)
        tiers['majors'] = [f"{p}*1.2" for p in tiers['majors']]  # 20% boost marker
        print(f"Regime adjustment: Boosted majors for bullish regime")
    elif regime == 'bearish':
        # Boost alts in bearish regime (safer plays)
        tiers['alts'] = [f"{p}*1.3" for p in tiers['alts']]  # 30% boost marker
        print(f"Regime adjustment: Boosted alts for bearish regime")
    elif regime == 'volatile':
        # Boost watchlist in volatile regime (new opportunities)
        if tiers['watchlist']:
            tiers['watchlist'] = [f"{p}*1.5" for p in tiers['watchlist']]  # 50% boost marker
            print(f"Regime adjustment: Boosted watchlist for volatile regime")
    else:  # neutral/choppy
        print(f"Regime adjustment: No changes for {regime} regime")

    return tiers

# Auto-tune parameters on startup
tuned_params = tune_params()
print(f"Parameter tuning complete. Updated: {tuned_params}")

# Pydantic validation models for fail-fast config safety
class FiltersConfig(BaseModel):
    max_coin_age_hours: float = Field(gt=0, le=168)  # 1 week max
    min_volume_usdt: float = Field(gt=1000000)  # >$1M min volume
    max_pairs_to_scan: int = Field(gt=0, le=200)  # Reasonable scan limit
    max_market_cap_usd: float = Field(gt=0)
    min_market_cap_usd: float = Field(gt=0)
    min_price_change_1h: float = Field(ge=0, le=1)  # 0-100% range
    max_price_change_1h: float = Field(gt=0, le=10)  # Max 1000% pump
    min_atr_percent: float = Field(gt=0, le=5)  # 0-500% ATR
    min_holders: int = Field(gt=0)
    min_liquidity_usdt: float = Field(gt=0)

class ModeRisksConfig(BaseModel):
    grid_grinder: dict = Field(...)
    meme_sniper: dict = Field(...)
    scalping_blitz: dict = Field(...)
    coin_flip_yolo: dict = Field(...)
    dca_anchor: dict = Field(...)

    def __init__(self, **data):
        super().__init__(**data)
        # Validate leverage values
        for mode, settings in data.items():
            if 'leverage' in settings and settings['leverage'] > 50:
                raise ValueError(f"Mode {mode} leverage {settings['leverage']} exceeds maximum 50x")

class TradingConfig(BaseModel):
    filters: FiltersConfig
    mode_risks: ModeRisksConfig
    trade_amount_usdt: float = Field(gt=0, le=5)  # $0.01 to $5 max per trade
    slippage_percent: float = Field(ge=0, le=0.1)  # 0-10% slippage
    stop_loss_percent: float = Field(ge=0, le=0.5)  # 0-50% stop loss
    global_stop_loss: float = Field(ge=0, le=0.5)  # 0-50% portfolio stop



# External API configurations (encrypted)
NEWS_API_KEY = encrypted_secrets.get('NEWS_API_KEY') or os.getenv('NEWS_API_KEY', '')  # NewsAPI.org key
CRYPTO_NEWS_API_KEY = encrypted_secrets.get('CRYPTO_NEWS_API_KEY') or os.getenv('CRYPTO_NEWS_API_KEY', '')  # CryptoPanic API key
ALPHA_VANTAGE_API_KEY = encrypted_secrets.get('ALPHA_VANTAGE_API_KEY') or os.getenv('ALPHA_VANTAGE_API_KEY', '')  # Alpha Vantage API key
CMC_API_KEY = encrypted_secrets.get('CMC_API_KEY') or os.getenv('CMC_API_KEY', '')  # CoinMarketCap API key
X_BEARER_TOKEN = encrypted_secrets.get('X_BEARER_TOKEN') or os.getenv('X_BEARER_TOKEN', '')  # Twitter API Bearer Token

# Encrypt additional secrets on first run
additional_secrets = {
    'NEWS_API_KEY': NEWS_API_KEY,
    'CRYPTO_NEWS_API_KEY': CRYPTO_NEWS_API_KEY,
    'ALPHA_VANTAGE_API_KEY': ALPHA_VANTAGE_API_KEY,
    'CMC_API_KEY': CMC_API_KEY,
    'X_BEARER_TOKEN': X_BEARER_TOKEN
}

# Merge with existing secrets and save
all_secrets = {**encrypted_secrets, **additional_secrets}
if not os.path.exists(SECRETS_FILE) and any(all_secrets.values()):
    save_encrypted_secrets(all_secrets)
    print("All API credentials encrypted and saved securely")

# Twitter/X hype detection (optional)
MIN_X_MENTIONS_20MIN = 5  # >=5 mentions in 20 minutes (down from 10)
X_SEARCH_QUERY = "[ticker] (pump OR airdrop OR listing)"  # 2025 query for hype detection
MIN_FAVES_PER_MENTION = 5  # Minimum favorites per mention
ENABLE_X_HYPE_CHECK = True  # Enable with external APIs

# Trading parameters - ULTRA AGGRESSIVE MODE
TRADE_AMOUNT_USDT = calculate_kelly_size(112.0)
MAX_TRADE_USDT = 3.0  # Maximum trade size with scaling
MIN_ORDER_VALUE_USDT = 5.0  # Minimum order value for KuCoin
MIN_BALANCE_FOR_TRADE = 6.0  # Minimum balance required (2x max cap)
PROFIT_MULTIPLIER_BASE = 1.0  # Base multiplier (1.0 = $2.0)
MAX_MULTIPLIER = 1.5  # Max multiplier (1.5 = $3.0)
MIN_PROJECTED_NET_PCT = 0.3  # Min projected net % for scaling
AVG_EXPECTED_NET_PCT = 0.3  # Average expected net % for scaling
SLIPPAGE_PERCENT = 0.05  # 5% slippage tolerance
STOP_LOSS_PERCENT = 0.05  # -5% stop loss (tighter)
TAKE_PROFIT_LEVELS = [5.0, 10.0, 20.0]  # Higher take profit levels
PARTIAL_SELL_RATIOS = [0.5, 0.3, 0.2]  # Sell 50% at +130%, 30% at +200%, 20% at +300%

# Daily limits - ULTRA HIGH FREQUENCY
MAX_TRADES_PER_20MIN = 10  # 10 trades per 20min cycle (maximum aggression)
PAUSE_AFTER_LOSS = False  # No pause - keep trading
MAX_HOLD_TIME_SECONDS = 600  # 10 minutes maximum hold time (ultra quick scalps)

# Technical indicators
ATR_PERIOD = 14
TIMEFRAME = '1h'

# Trading hours (UTC)
TRADING_START_HOUR = 8   # 8 AM UTC
TRADING_END_HOUR = 22    # 10 PM UTC

# New: Tiered pair management
TRADING_TIERS = {
    'majors': ['BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT', 'XRP/USDT',
               'DOGE/USDT', 'TON/USDT', 'ADA/USDT', 'TRX/USDT', 'AVAX/USDT'],  # Top 10
    'alts': ['SHIB/USDT', 'LINK/USDT', 'DOT/USDT', 'POL/USDT', 'LTC/USDT',
             'UNI/USDT', 'ATOM/USDT', 'ICP/USDT', 'FIL/USDT', 'NEAR/USDT', 'BABY/USDT'],  # Next 10 + BABY
    'watchlist': []  # Dynamic: 8 new listings, updated daily
}

# Pairs Pool - Optimized to 5 pairs for speed
TRADING_PAIRS = TRADING_TIERS['majors'][:5]


# Scan settings
ENABLE_FULL_MARKET_SCAN = False  # False initially to avoid API overload; flip after 1 day
UPDATE_WATCHLIST_DAILY = True

# New coin detection
NEW_COIN_MAX_AGE_HOURS = 2  # Max 2 hours old for new coins
MIN_PRICE_CHANGE_24H = 0.05  # 5% minimum 24h change


# Advanced Scalping Strategy Parameters
TIMEFRAME = '5m'  # 5-minute candles for micro-blitz
CANDLE_LIMIT = 50  # Fetch 50 candles for analysis

# Risk Matrix - AGGRESSIVE HIGH-RISK MODE 🔥
GLOBAL_STOP_LOSS = 0.05  # 5% global stop loss
MAX_RISK_PER_MODE = 2.0  # 2 USDT max risk per mode (64% of balance!)
AUTO_COMPOUND_HOURS = 24  # Auto-compound every 24 hours (realistic for small balance)

# Mode-specific Risk Settings - MAXIMUM RISK
MODE_RISKS = {
    'grid_grinder': {'leverage': 10, 'max_risk': 2.0},   # High leverage grids
    'meme_sniper': {'leverage': 15, 'max_risk': 2.0},    # Capped at 15x for MIRA volatility
    'scalping_blitz': {'leverage': 25, 'max_risk': 2.0}, # Very high leverage scalping
    'coin_flip_yolo': {'leverage': 50, 'max_risk': 2.0}, # MAXIMUM risk for YOLO
    'dca_anchor': {'leverage': 10, 'max_risk': 2.0}      # High DCA leverage
}

# GitOps-style configuration overrides (optional JSON file)
# Sample config_overrides.json:
# {
#   "filters": {
#     "min_atr_percent": 0.6,
#     "min_volume_usdt": 15000000
#   },
#   "risks": {
#     "grid_grinder": {"leverage": 20, "max_risk": 3.0}
#   }
# }
try:
    with open('config_overrides.json', 'r') as f:
        overrides = json.load(f)
        if 'filters' in overrides:
            FILTERS.update(overrides['filters'])
            print(f"Applied filter overrides: {overrides['filters']}")
        if 'risks' in overrides:
            MODE_RISKS.update(overrides['risks'])
            print(f"Applied risk overrides: {overrides['risks']}")
except FileNotFoundError:
    pass  # No overrides file, use defaults
except json.JSONDecodeError as e:
    print(f"Warning: Invalid config_overrides.json, ignoring: {e}")
except Exception as e:
    print(f"Warning: Failed to load config overrides: {e}")

# Apply regime-based tier adjustments (placeholder regime)
TRADING_TIERS = regime_adjust('neutral')

# Daily Limits - AGGRESSIVE
MAX_TRADES_PER_DAY = min(int(DAILY_NET_TARGET_USDT / (TRADE_AMOUNT_USDT * 0.004)), 50)  # ~833 but cap at 50
DAILY_PROFIT_TARGET = 10.0  # $10 daily net target
DAILY_LOSS_LIMIT = 1.0  # 100% daily loss limit (very high risk)

# Trading Windows (UTC)
TRADING_START_HOUR = 8  # 8 AM UTC
TRADING_END_HOUR = 22   # 10 PM UTC

# Allocation Strategy
NEW_COIN_ALLOCATION = 0.70  # 70% to new coins
EXISTING_PAIR_ALLOCATION = 0.30  # 30% to existing pairs
MIN_TRADE_SIZE_USD = 2.0  # Minimum $2 per trade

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

# Fee configuration (KuCoin)
FEES = {
    'taker': 0.001,  # 0.10% taker fee (both buy and sell)
    'maker': 0.001,  # 0.10% maker fee
    'round_trip': 0.002  # 0.20% total for buy + sell
}

# Time-based limits
MAX_HOLD_HOURS = 48  # Maximum hold time in hours

# New listing profit taking - MEME COIN TARGETS
NEW_LISTING_PROFIT_TARGET = 3.0  # 300% profit target (3x investment) for meme coins
NEW_LISTING_STOP_LOSS = 0.5  # 50% stop loss (0.5x investment)

# Validate configuration on load with pydantic for fail-fast safety
try:
    filters_config = FiltersConfig(**FILTERS)
    mode_risks_config = ModeRisksConfig(**MODE_RISKS)
    trading_config = TradingConfig(
        filters=filters_config,
        mode_risks=mode_risks_config,
        trade_amount_usdt=TRADE_AMOUNT_USDT,
        slippage_percent=SLIPPAGE_PERCENT,
        stop_loss_percent=STOP_LOSS_PERCENT,
        global_stop_loss=GLOBAL_STOP_LOSS
    )
    # Validation passed - assign back for runtime use
    FILTERS.update(trading_config.filters.dict())
    MODE_RISKS.update(trading_config.mode_risks.dict())
    TRADE_AMOUNT_USDT = trading_config.trade_amount_usdt
    SLIPPAGE_PERCENT = trading_config.slippage_percent
    STOP_LOSS_PERCENT = trading_config.stop_loss_percent
    GLOBAL_STOP_LOSS = trading_config.global_stop_loss
except ValidationError as e:
    raise ValueError(f"Configuration validation failed: {e}")