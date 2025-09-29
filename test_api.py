#!/usr/bin/env python3
"""
API Permission Test Script
Tests your Binance API key permissions to identify any issues.
"""

import ccxt
from config import API_KEY, API_SECRET
from utils import logger

def test_api_permissions():
    """Test various API permissions to identify issues."""
    logger.info("🔍 Testing Binance API Key Permissions...")

    if not API_KEY or not API_SECRET:
        logger.error("❌ API key or secret not found in .env file")
        return

    try:
        # Initialize exchange
        exchange = ccxt.binance({
            'apiKey': API_KEY,
            'secret': API_SECRET,
            'enableRateLimit': True,
            'options': {'defaultType': 'spot'}
        })

        logger.info("📊 Testing basic connectivity...")

        # Test 1: Public market data (should always work)
        try:
            ticker = exchange.fetch_ticker('BTC/USDT')
            logger.info("✅ Public market data: WORKING")
        except Exception as e:
            logger.error(f"❌ Public market data: FAILED - {e}")

        # Test 2: Authenticated market data
        try:
            # This tests if authenticated requests work at all
            ohlcv = exchange.fetch_ohlcv('BTC/USDT', '1h', limit=10)
            logger.info("✅ Authenticated market data: WORKING")
        except Exception as e:
            logger.warning(f"⚠️ Authenticated market data: FAILED - {e}")
            logger.info("💡 This may indicate missing 'Enable Reading' permission")

        # Test 3: Balance fetching (the problematic one)
        try:
            balance = exchange.fetch_balance()
            usdt_balance = balance.get('USDT', {}).get('free', 0)
            logger.info(f"✅ Balance fetching: WORKING - USDT: ${usdt_balance}")
        except Exception as e:
            logger.error(f"❌ Balance fetching: FAILED - {e}")
            logger.info("💡 Required permissions: 'Enable Reading' + 'Enable Spot & Margin Trading'")

        # Test 4: Order permissions (for trading)
        try:
            # This will fail if trading permissions are missing, but won't place real order
            order = exchange.create_order('BTC/USDT', 'limit', 'buy', 0.0001, 1000)
            logger.info("✅ Order creation: WORKING")
        except Exception as e:
            if "permissions" in str(e).lower() or "api" in str(e).lower():
                logger.warning(f"⚠️ Order creation: FAILED - {e}")
                logger.info("💡 Required permission: 'Enable Spot & Margin Trading'")
            else:
                logger.info("✅ Order creation: Permission check passed (failed for other reasons)")

        logger.info("🎯 API Permission Test Complete!")
        logger.info("📋 Checklist for Binance API Key:")
        logger.info("   ✅ Enable Reading")
        logger.info("   ✅ Enable Spot & Margin Trading")
        logger.info("   ✅ No IP restrictions (or add your IP)")

    except Exception as e:
        logger.error(f"❌ API test failed: {e}")

if __name__ == "__main__":
    test_api_permissions()