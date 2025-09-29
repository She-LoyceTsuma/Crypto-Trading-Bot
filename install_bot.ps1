# PowerShell script to install the trading bot
Write-Host "=== Trading Bot Installation Script ===" -ForegroundColor Green
Write-Host "This script will install all required packages for your trading bot." -ForegroundColor Yellow
Write-Host ""

# Check Python version
Write-Host "Checking Python version..." -ForegroundColor Cyan
try {
    $pythonVersion = python --version 2>&1
    Write-Host "Python version: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "ERROR: Python is not installed or not in PATH!" -ForegroundColor Red
    Write-Host "Please install Python from https://python.org" -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit
}

# Upgrade pip
Write-Host "Upgrading pip..." -ForegroundColor Cyan
python -m pip install --upgrade pip

# Install packages one by one to avoid conflicts
$packages = @("ccxt", "pandas", "numpy", "python-dotenv", "ta")

foreach ($package in $packages) {
    Write-Host "Installing $package..." -ForegroundColor Cyan
    try {
        python -m pip install $package --quiet
        Write-Host "$package installed successfully!" -ForegroundColor Green
    } catch {
        Write-Host "Failed to install $package. Trying alternative method..." -ForegroundColor Yellow
        try {
            pip install $package --quiet
            Write-Host "$package installed with alternative method!" -ForegroundColor Green
        } catch {
            Write-Host "ERROR: Could not install $package" -ForegroundColor Red
        }
    }
}

# Test installations
Write-Host "Testing installations..." -ForegroundColor Cyan
$testScript = @"
try:
    import ccxt
    import pandas
    import numpy
    import dotenv
    import ta
    print("SUCCESS: All packages imported successfully!")
except ImportError as e:
    print(f"ERROR: Import failed - {e}")
"@

$testResult = python -c $testScript
Write-Host $testResult -ForegroundColor $(if ($testResult -like "*SUCCESS*") { "Green" } else { "Red" })

Write-Host ""
Write-Host "=== Installation Complete ===" -ForegroundColor Green
Write-Host "If all packages were installed successfully, you can now run the bot!" -ForegroundColor Yellow
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "1. Set up your Binance API keys in the .env file" -ForegroundColor White
Write-Host "2. Run the bot with: python main.py" -ForegroundColor White
Write-Host ""
Read-Host "Press Enter to exit"