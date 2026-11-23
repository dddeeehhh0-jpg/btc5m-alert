"""K 线取数模块：交易所公开接口，无密钥；超时 + 重试 + 异常捕获。

只返回【已收盘】的 K 线：用 K 线的收盘时间戳与当前时间比对，
正在走的那根（未收盘）一律排除，避免用半成品价格误判。
"""
import json
import time
import urllib.parse
import urllib.request

import config


class FetchError(Exception):
    pass


def _http_get_json(url: str, timeout: float, retries: int) -> object:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "btc5m-alert/1.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - 网络类异常统一重试
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise FetchError(f"请求失败（重试 {retries} 次）: {url} -> {last_err}")


def _interval_ms(interval: str) -> int:
    unit = interval[-1]
    num = int(interval[:-1])
    return num * {"s": 1000, "m": 60_000, "h": 3_600_000, "d": 86_400_000}[unit]


def _fetch_binance() -> list[dict]:
    params = urllib.parse.urlencode(
        {"symbol": config.SYMBOL, "interval": config.INTERVAL, "limit": config.LOOKBACK}
    )
    url = f"https://api.binance.com/api/v3/klines?{params}"
    raw = _http_get_json(url, config.HTTP_TIMEOUT, config.RETRIES)
    if not isinstance(raw, list):
        raise FetchError(f"Binance 返回格式异常: {str(raw)[:200]}")
    out = []
    for k in raw:
        # [openTime, open, high, low, close, volume, closeTime, ...]
        out.append(
            {
                "open_ms": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "close_ms": int(k[6]),
            }
        )
    return out


def _fetch_okx() -> list[dict]:
    params = urllib.parse.urlencode(
        {"instId": config.OKX_INST_ID, "bar": config.INTERVAL, "limit": config.LOOKBACK}
    )
    url = f"https://www.okx.com/api/v5/market/candles?{params}"
    raw = _http_get_json(url, config.HTTP_TIMEOUT, config.RETRIES)
    if not isinstance(raw, dict) or str(raw.get("code")) != "0":
        raise FetchError(f"OKX 返回格式异常: {str(raw)[:200]}")
    span = _interval_ms(config.INTERVAL)
    out = []
    for k in raw.get("data", []):
        # [ts, o, h, l, c, vol, ...]  ts 为该 K 线开盘时间
        open_ms = int(k[0])
        out.append(
            {
                "open_ms": open_ms,
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "close_ms": open_ms + span - 1,
            }
        )
    return out


def fetch_klines() -> list[dict]:
    """拉取并只保留已收盘 K 线，按开盘时间升序返回。"""
    if config.EXCHANGE == "okx":
        raw = _fetch_okx()
    else:
        raw = _fetch_binance()
    now_ms = int(time.time() * 1000)
    closed = [k for k in raw if k["close_ms"] <= now_ms]
    closed.sort(key=lambda x: x["open_ms"])
    return closed


def change_pct(k: dict) -> float:
    """涨跌幅 = (收盘 - 开盘) / 开盘 * 100 —— 收盘相对开盘，非高低振幅。"""
    return (k["close"] - k["open"]) / k["open"] * 100.0
