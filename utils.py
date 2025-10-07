import logging
import requests
from Kucoinbot.config import STARTING_CAPITAL_USD, TARGET_MULTIPLIER

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def get_kes_to_usd_rate():
    """Fetch current KES to USD exchange rate from an API."""
    try:
        response = requests.get('https://api.exchangerate-api.com/v4/latest/KES')
        data = response.json()
        return data['rates']['USD']
    except Exception as e:
        logger.error(f"Error fetching exchange rate: {e}")
        return 0.0077  # Fallback approximate rate

def calculate_profit(current_balance_usd):
    """Calculate profit in USD and percentage."""
    profit_usd = current_balance_usd - STARTING_CAPITAL_USD
    profit_percent = (profit_usd / STARTING_CAPITAL_USD) * 100 if STARTING_CAPITAL_USD > 0 else 0
    return profit_usd, profit_percent

def check_target_reached(current_balance_usd):
    """Check if target has been reached."""
    target_usd = STARTING_CAPITAL_USD * TARGET_MULTIPLIER
    return current_balance_usd >= target_usd

def is_profitable_exit(profit_pct, fees=0.2):
    net = profit_pct - fees
    if net <= 0:
        return False
    else:
        return True