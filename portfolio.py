import pandas as pd
from config import STARTING_CAPITAL_USD, TARGET_MULTIPLIER
from utils import logger, calculate_profit, check_target_reached

class Portfolio:
    def __init__(self):
        self.initial_balance_usd = STARTING_CAPITAL_USD
        self.current_balance_usd = STARTING_CAPITAL_USD
        self.trades = []
        self.total_trades = 0
        self.winning_trades = 0

    def update_balance(self, new_balance_usd):
        """Update current balance."""
        self.current_balance_usd = new_balance_usd

    def record_trade(self, symbol, side, amount, price, profit_loss=0):
        """Record a trade."""
        trade = {
            'symbol': symbol,
            'side': side,
            'amount': amount,
            'price': price,
            'profit_loss': profit_loss,
            'timestamp': pd.Timestamp.now()
        }
        self.trades.append(trade)
        self.total_trades += 1
        if profit_loss > 0:
            self.winning_trades += 1
        logger.info(f"Trade recorded: {side} {amount} {symbol} at {price}, P/L: {profit_loss}")

    def get_performance_summary(self):
        """Get performance summary in USD."""
        profit_usd, profit_percent = calculate_profit(self.current_balance_usd)
        win_rate = (self.winning_trades / self.total_trades * 100) if self.total_trades > 0 else 0

        # Check weekly targets (simplified for new system)
        from datetime import datetime
        current_week = ((datetime.now() - datetime(2025, 9, 10)).days // 7) + 1
        weekly_target = STARTING_CAPITAL_USD * (1 + (current_week - 1) * 0.5)  # 50% weekly growth

        summary = {
            'initial_balance_usd': STARTING_CAPITAL_USD,
            'current_balance_usd': self.current_balance_usd,
            'profit_usd': profit_usd,
            'profit_percent': profit_percent,
            'total_trades': self.total_trades,
            'win_rate': win_rate,
            'target_reached': check_target_reached(self.current_balance_usd),
            'current_week': current_week,
            'weekly_target': weekly_target,
            'weekly_target_reached': self.current_balance_usd >= weekly_target
        }
        return summary

    def print_summary(self):
        """Print performance summary in USD."""
        summary = self.get_performance_summary()
        logger.info("=== Portfolio Summary ===")
        logger.info(f"Initial Balance: ${summary['initial_balance_usd']:.2f} USD")
        logger.info(f"Current Balance: ${summary['current_balance_usd']:.2f} USD")
        logger.info(f"Profit: ${summary['profit_usd']:.2f} USD ({summary['profit_percent']:.2f}%)")
        logger.info(f"Total Trades: {summary['total_trades']}")
        logger.info(f"Win Rate: {summary['win_rate']:.2f}%")
        logger.info(f"Week {summary['current_week']} Target: ${summary['weekly_target']:.2f} USD")
        logger.info(f"Weekly Target Reached: {summary['weekly_target_reached']}")
        logger.info(f"Final Target Reached: {summary['target_reached']}")
        if summary['target_reached']:
            target_amount = STARTING_CAPITAL_USD * TARGET_MULTIPLIER
            logger.info(f"Congratulations! Target of ${target_amount:.2f} USD ({TARGET_MULTIPLIER}x growth) reached!")