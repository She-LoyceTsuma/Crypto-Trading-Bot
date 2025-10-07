# KuCoin Trading Bot

This is a Python-based automated trading bot for KuCoin (v5.1) that implements multiple sophisticated trading strategies to trade cryptocurrencies. The bot uses technical analysis, market regime detection, and risk management to execute trades across various trading pairs.

## ⚠️ Important Warnings

- **High Risk**: Cryptocurrency trading is extremely risky. You can lose all your money.
- **No Guarantees**: Past performance does not guarantee future results.
- **Test First**: Always test with paper trading before using real money.
- **Legal**: Ensure automated trading is allowed in your jurisdiction.
- **Education**: This bot is for educational purposes only.

## Features

- **Multi-Strategy Trading**: Implements Dynamic Mode Strategy, Advanced Scalping Strategy, and Spot Flip Strategy
- **Market Regime Detection**: Automatically adapts to different market conditions (bull, bear, sideways)
- **New Listing Detection**: Automatically detects and trades newly listed coins on KuCoin
- **Risk Management**: Built-in stop-loss, take-profit, and position sizing controls
- **24/7 Operation**: Continuous trading with configurable scan intervals
- **Portfolio Tracking**: Real-time balance and performance monitoring
- **Position Persistence**: Saves and restores positions across bot restarts
- **Comprehensive Logging**: Detailed trading activity logs
- **Profit-Only Exits**: Only exits profitable positions with partial sells at 0.4% threshold
- **$10 Daily Goal Tracking**: Monitors progress toward daily profit targets
- **LYN Auto-Snipe**: Special handling for LYN/USDT in bullish regimes
- **Bullish Position Adds**: Allows adding to existing positions in bullish markets

## Setup

### Prerequisites

- Python 3.8+
- KuCoin account with API access
- Sufficient USDT balance for trading

### Installation

1. **Clone or download the project**:
   ```bash
   cd Kucoinbot
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up API Keys**:
   - Create a KuCoin account and enable API access
   - Generate API credentials (API Key, Secret, and Password)
   - Copy `.env.example` to `.env` and fill in your keys:
     ```
     KUCOIN_API_KEY=your_api_key_here
     KUCOIN_API_SECRET=your_api_secret_here
     KUCOIN_API_PASSWORD=your_api_password_here
     ```

4. **Configure Settings**:
   - Edit `config.py` to adjust trading parameters, risk levels, and trading pairs

## Configuration

Key configuration options in `config.py`:

- **Trading Pairs**: Default pairs include SOL/USDT, BTC/USDT, ETH/USDT, BRETT/USDT, TOSHI/USDT, PEPE/USDT
- **Risk Settings**: Maximum trade size ($5.0), stop-loss (-15%), take-profit levels
- **Scan Interval**: 10-minute cycles for market scanning
- **New Listings**: Automatic detection of coins listed within 2 hours
- **Test Mode**: Enable/disable live trading

## Running the Bot

### Test Mode (Recommended First)

Run in test mode to verify everything works:
```bash
python main.py
```

The bot will simulate trades without executing real orders.

### Live Trading

1. Set `TEST_MODE = False` in `config.py`
2. Ensure you have sufficient USDT balance on KuCoin
3. Run the bot:
   ```bash
   python main.py
   ```

### Alternative Execution Methods

- **Windows**: Double-click `run.bat`
- **PowerShell**: Run `install_bot.ps1` first, then execute

## Trading Strategies

### Dynamic Mode Strategy
- Adapts to market conditions (bull/bear/sideways)
- Uses technical indicators for entry/exit signals
- Implements grid trading, DCA, and scalping modes

### Advanced Scalping Strategy
- Fast-moving trades on 5-minute charts
- Targets quick profits with tight risk management
- Focuses on high-frequency opportunities

### Spot Flip Strategy
- Identifies short-term price movements
- Quick buy/sell cycles for small profits
- Low-risk, high-frequency approach

### New Listing Trading
- Automatically detects fresh coin listings (<2 hours old)
- Trades meme coins and new tokens
- Configurable profit targets (300%) and stop-loss (50%)

## Risk Management

- **Position Sizing**: Maximum $5.0 per trade
- **Stop Loss**: -15% automatic loss cutting
- **Take Profit**: Multiple levels (200%, 500%, 1000%)
- **Daily Limits**: Maximum trades and loss caps
- **Cooldown Periods**: 2-minute minimum between trades per symbol
- **Balance Protection**: 10% buffer and emergency stops

## Monitoring

- **Console Output**: Real-time balance and trade updates
- **Log Files**: `trading_activity.txt` for detailed records
- **Portfolio Summary**: Performance tracking and statistics
- **Position Tracking**: Open positions across all strategies

## Customization

- **Modify Strategies**: Edit `strategy.py` for custom indicators
- **Add Pairs**: Update `TRADING_PAIRS` in `config.py`
- **Adjust Risk**: Modify risk parameters for your tolerance
- **External APIs**: Integrate news sentiment, Twitter hype detection

## New Listing Trading Feature

**EXTREME RISK - USE WITH CAUTION**

The bot can automatically trade newly listed meme coins:
- **Detection**: Scans for listings within 2 hours
- **Investment**: $1.00 per new listing
- **Profit Target**: 300% gain (3x investment)
- **Stop Loss**: 50% loss (0.5x investment)
- **Daily Limit**: Maximum 1 new listing per cycle

### ⚠️ Critical Warnings for New Listings:
- Meme coins are extremely volatile and risky
- 90%+ lose most of their value
- Many are scams or rug pulls
- Only trade what you can afford to lose

## Recent Updates (v5.1)

### Exit Condition Refactoring
- **Profit-Only Exits**: Implemented `is_profitable_exit()` helper ensuring only profitable positions are closed
- **Partial Sells**: Added 50% partial sells at 0.4% profit threshold with net percentage logging
- **Hold Forever**: Commented out time-based exits to maximize profit holding
- **Pre-Execute Gate**: Added profit check before executing sells in main trading loop

### $10 Daily Goal Tracking
- **Daily Profit Increment**: Tracks daily profit progress when net profit > 0.2
- **Goal Monitoring**: Logs progress toward $10 daily profit targets

### LYN Special Handling
- **Auto-Snipe**: Automatic buy signal for LYN/USDT in bullish regime with >0.5% volume trigger
- **Quantity Limit**: $3 maximum per LYN trade
- **Win Prob Boost**: Enhanced win probability for LYN trades

### Bullish Market Enhancements
- **Position Adds**: Allows adding to existing positions in bullish regimes if exposure < 0.5%
- **Adaptive Exposure**: Dynamic position sizing based on market conditions

### Bug Fixes & Improvements
- **Audit Deduplication**: Fixed duplicate position auditing across strategies
- **Position Defaults**: Added default values for missing position attributes (peak_price, target_profit)
- **Parameter Fixes**: Corrected method signatures and argument passing
- **Error Handling**: Improved error handling for missing position data

## Disclaimer

This trading bot is provided for educational purposes only. The authors are not responsible for any financial losses incurred through its use. Cryptocurrency trading involves substantial risk and may not be suitable for all investors. Always conduct your own research and consider consulting with financial advisors before engaging in trading activities.

Past performance does not guarantee future results. Use at your own risk.

## License

This project is proprietary software. All rights reserved. Unauthorized use, copying, modification, or distribution is prohibited. For licensing inquiries (including commercial use), contact loise.kadzukulu@gmail.com