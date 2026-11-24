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


# 币安公开行情镜像：美国机房访问 api.binance.com 会 451，
# data-api.binance.vision 是币安官方公开数据域名，实测可绕过；主站留作兜底。
BINANCE_KLINE_URLS = (
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
)


def _fetch_binance() -> list[dict]:
    params = urllib.parse.urlencode(
        {"symbol": config.SYMBOL, "interval": config.INTERVAL, "limit": config.LOOKBACK}
    )
    raw = None
    last_err = None
    for base_url in BINANCE_KLINE_URLS:
        try:
            raw = _http_get_json(f"{base_url}?{params}", config.HTTP_TIMEOUT, config.RETRIES)
            break
        except Exception as exc:  # noqa: BLE001 - 镜像失败换主站
            last_err = exc
    if raw is None:
        raise FetchError(f"Binance 所有端点均失败: {last_err}")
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
                "volume": float(k[5]),  # base 币种单位（BTC）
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
                "volume": float(k[5]),  # OKX vol = base 币种单位（BTC）
            }
        )
    return out


def _fetch_coinbase() -> list[dict]:
    # Coinbase 返回 [[time_iso, low, high, open, close, volume], ...]
    url = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=300"
    raw = _http_get_json(url, config.HTTP_TIMEOUT, config.RETRIES)
    if not isinstance(raw, list):
        raise FetchError(f"Coinbase 返回格式异常: {str(raw)[:200]}")
    span = _interval_ms(config.INTERVAL)
    out = []
    for k in raw:
        from datetime import datetime, timezone

        dt = datetime.fromisoformat(str(k[0]).replace("Z", "+00:00"))
        open_ms = int(dt.timestamp() * 1000)
        out.append(
            {
                "open_ms": open_ms,
                "open": float(k[3]),
                "high": float(k[2]),
                "low": float(k[1]),
                "close": float(k[4]),
                "close_ms": open_ms + span - 1,
                "volume": float(k[5]),  # Coinbase volume = base 币种单位（BTC）
            }
        )
    return out


def _fetch_kraken() -> list[dict]:
    # Kraken 返回 {"result": {"XXBTZUSD": [[time, o, h, l, c, v, count], ...]}}
    url = "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=5"
    raw = _http_get_json(url, config.HTTP_TIMEOUT, config.RETRIES)
    try:
        series = next(v for k, v in raw["result"].items() if isinstance(v, list))
    except (KeyError, StopIteration, TypeError):
        raise FetchError(f"Kraken 返回格式异常: {str(raw)[:200]}")
    span = _interval_ms(config.INTERVAL)
    out = []
    for k in series:
        open_ms = int(float(k[0]) * 1000)
        out.append(
            {
                "open_ms": open_ms,
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "close_ms": open_ms + span - 1,
                "volume": float(k[5]),  # Kraken v = base 币种单位（BTC）
            }
        )
    return out


# 取数源优先级：Binance(镜像) -> OKX -> Coinbase -> Kraken
# 用户看盘以币安为准，成交量口径必须一致；镜像失败再逐级降级，避免单点故障漏报。
SOURCE_ORDER = ["binance", "okx", "coinbase", "kraken"]
_FETCHERS = {
    "okx": _fetch_okx,
    "coinbase": _fetch_coinbase,
    "kraken": _fetch_kraken,
    "binance": _fetch_binance,
}


def fetch_klines() -> list[dict]:
    """拉取并只保留已收盘 K 线，按开盘时间升序返回。

    按 SOURCE_ORDER 逐个尝试，某个源失败自动切下一个，避免单点故障漏报。
    若 config.EXCHANGE 不是 auto，则只用指定的单一源。
    """
    now_ms = int(time.time() * 1000)
    order = SOURCE_ORDER if config.EXCHANGE == "auto" else [config.EXCHANGE]
    last_err = None
    for name in order:
        try:
            raw = _FETCHERS[name]()
            closed = [k for k in raw if k["close_ms"] <= now_ms]
            closed.sort(key=lambda x: x["open_ms"])
            if not closed:
                raise FetchError(f"{name} 未返回已收盘 K 线")
            config.LAST_SOURCE = name
            return closed
        except Exception as exc:  # noqa: BLE001 - 逐个源降级
            last_err = exc
            logging_msg = f"数据源 {name} 失败：{exc}"
            try:
                import logging

                logging.getLogger("btc5m").warning(logging_msg)
            except Exception:
                pass
            continue
    raise FetchError(f"所有数据源均失败，最后错误：{last_err}")


# 默认数据源标记（供通知文案显示）
LAST_SOURCE = "binance"


def change_pct(k: dict) -> float:
    """涨跌幅 = (收盘 - 开盘) / 开盘 * 100 —— 收盘相对开盘，非高低振幅。"""
    return (k["close"] - k["open"]) / k["open"] * 100.0
