import json
import urllib.request

TESTS = {
    "Binance": "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=5m&limit=2",
    "OKX": "https://www.okx.com/api/v5/market/candles?instId=BTC-USDT&bar=5m&limit=2",
    "Coinbase": "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=300",
    "Kraken": "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=5",
}
for name, url in TESTS.items():
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
        print(f"RESULT {name}: OK")
    except Exception as exc:
        print(f"RESULT {name}: FAIL {exc}")
