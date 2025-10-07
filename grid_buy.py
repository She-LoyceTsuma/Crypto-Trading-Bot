import ccxt
import logging
import time
from Kucoinbot.config import API_KEY, API_SECRET, API_PASSWORD

logger = logging.getLogger(__name__)

def execute_grid_buy(exchange, symbol, amount_usdt, price=None):
    """
    Execute a grid buy order for the given symbol and amount in USDT.

    Args:
        exchange: CCXT exchange instance (e.g., kucoin)
        symbol: Trading pair symbol (e.g., 'ETH/USDT')
        amount_usdt: Amount to buy in USDT
        price: Optional price for limit order, if None uses market order

    Returns:
        dict: Complete order dict from exchange
    """
    # Oct 5 CYPR post-listing boost
    if symbol == 'CYPR/USDT':
        amount_usdt = 1.1

    if price is not None:
        # Use limit buy at specified price for precision
        amount = amount_usdt / price
        order_type = 'limit'
        order_price = price
        logger.info(f"Using limit buy for {symbol}: amount_usdt={amount_usdt}, calculated_amount={amount:.6f}, price={order_price}")
    else:
        # Use market buy for speed, approximate amount with current price
        current_price = exchange.fetch_ticker(symbol)['last']
        amount = amount_usdt / current_price
        order_type = 'market'
        order_price = None
        logger.info(f"Using market buy for {symbol}: amount_usdt={amount_usdt}, calculated_amount={amount:.6f}, approx_price={current_price}")
    
    max_retries = 3
    for attempt in range(max_retries):
        try:
            if order_type == 'market':
                order = exchange.create_market_buy_order(symbol, amount)
            else:
                order = exchange.create_limit_buy_order(symbol, amount, order_price)
            
            # Validate order completeness
            required_fields = ['id', 'status', 'type', 'side', 'price', 'amount']
            if not order or not all(field in order or order.get(field) is not None for field in required_fields):
                logger.warning(f"Incomplete order dict on attempt {attempt+1}: missing or None fields in {list(order.keys()) if order else 'None'}")
                if attempt < max_retries - 1:
                    logger.info("Retrying due to incomplete order...")
                    time.sleep(1)
                    continue
                else:
                    raise ValueError(f"Incomplete order dict after {max_retries} attempts")
            
            # Add fee adjustment for KuCoin 0.1% taker fee
            if 'cost' in order:
                fee = order['cost'] * 0.001
                net_cost = order['cost'] - fee
                logger.info(f'Net cost post-0.1% fee: ${net_cost:.2f}')

            logger.info(f"Order executed successfully on attempt {attempt+1}: id={order['id']}, status={order['status']}, "
                       f"type={order['type']}, side={order['side']}, price={order['price']}, amount={order['amount']}")
            return order
            
        except Exception as e:
            logger.error(f"Order execution failed on attempt {attempt+1}: {str(e)}")
            if attempt < max_retries - 1:
                logger.info(f"Retrying in 1 second...")
                time.sleep(1)
            else:
                logger.error(f"Order failed permanently after {max_retries} attempts")
                raise
    
    # Should not reach here
    raise RuntimeError("Unexpected error in execute_grid_buy")

# Example usage for ETH/USDT buy of $1.84 at $4548.68
if __name__ == "__main__":
    # Setup logging
    logging.basicConfig(level=logging.INFO)

    # Example exchange setup (replace with actual credentials)
    exchange = ccxt.kucoin({
        'apiKey': API_KEY,
        'secret': API_SECRET,
        'password': API_PASSWORD
    })
    
    symbol = 'ETH/USDT'
    amount_usdt = 1.84
    price = 4548.68
    
    try:
        order = execute_grid_buy(exchange, symbol, amount_usdt, price)
        print(f"Executed order: {order}")
    except Exception as e:
        print(f"Failed to execute order: {e}")

# Unit test stub
def test_execute_grid_buy():
    """Unit test stub for execute_grid_buy function."""
    # Mock exchange class
    class MockExchange:
        def fetch_ticker(self, symbol):
            return {'last': 4548.68}
        
        def create_limit_buy_order(self, symbol, amount, price):
            return {
                'id': 'test_12345',
                'status': 'open',
                'type': 'limit',
                'side': 'buy',
                'price': price,
                'amount': amount,
                'filled': 0.0,
                'remaining': amount,
                'timestamp': int(time.time() * 1000)
            }
        
        def create_market_buy_order(self, symbol, amount):
            price = 4548.68
            amount_usdt = amount * price
            return {
                'id': 'kucoin_test',
                'status': 'closed',
                'type': 'market',
                'side': 'buy',
                'price': price,
                'amount': amount_usdt / price,
                'cost': amount_usdt,
                'fee': {'cost': amount_usdt * 0.001},
                'filled': amount_usdt / price,
                'remaining': 0.0,
                'timestamp': int(time.time() * 1000)
            }
    
    # Test limit buy
    exchange = MockExchange()
    order = execute_grid_buy(exchange, 'ETH/USDT', 1.84, 4548.68)
    assert order['id'] == 'test_12345'
    assert order['status'] == 'open'
    assert order['type'] == 'limit'
    assert order['side'] == 'buy'
    assert order['price'] == 4548.68
    expected_amount = 1.84 / 4548.68
    assert abs(order['amount'] - expected_amount) < 1e-6
    print("Limit buy test passed")
    
    # Test market buy
    order_market = execute_grid_buy(exchange, 'ETH/USDT', 1.84)
    assert order_market['id'] == 'kucoin_test'
    assert order_market['status'] == 'closed'
    assert order_market['type'] == 'market'
    assert order_market['side'] == 'buy'
    assert order_market['price'] == 4548.68
    assert 'fee' in order_market
    assert order_market['fee']['cost'] == 1.84 * 0.001
    print("Market buy test passed")
    
    print("All tests passed!")

if __name__ == "__main__":
    test_execute_grid_buy()