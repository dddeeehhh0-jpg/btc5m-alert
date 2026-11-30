"""配置中心：全部通过环境变量覆盖，改阈值 / 换渠道无需改核心代码。

GitHub Actions 里在 Settings -> Secrets and variables 注入；
本地运行时在命令行或系统环境变量里设置即可。
"""
import os


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


# ---------- 交易所 / 标的 ----------
EXCHANGE = (os.environ.get("EXCHANGE") or "auto").lower()   # auto(币安镜像优先) | binance | okx | coinbase | kraken
SYMBOL = os.environ.get("SYMBOL") or "BTCUSDT"                 # Binance 写法
OKX_INST_ID = os.environ.get("OKX_INST_ID") or "BTC-USDT"      # OKX 写法
INTERVAL = os.environ.get("INTERVAL") or "5m"

# ---------- 策略 ----------
# 涨跌幅 = (收盘价 - 开盘价) / 开盘价 * 100，取绝对值与阈值比较。
# 注意：这里用的是收盘相对开盘，不是最高价最低价之差（振幅）。
THRESHOLD_PCT = _float("THRESHOLD_PCT", 0.20)

# 成交量门槛：K 线成交量（base BTC 枚数）需 >= 该值才允许触发提醒
# 低于此量的 K 线即使涨跌超阈值 / 连续同向，也不推送（过滤冷清行情）
MIN_VOLUME_BTC = _float("MIN_VOLUME_BTC", 80.0)

# 成交量突刺：单根成交量 > 该值即直接推送，独立于涨跌幅 / 连续同向规则。
# 突刺本身已是强信号，不受 MIN_VOLUME_BTC 门禁与冷却期限制（避免被上一条提醒压掉）。
VOLUME_SPIKE_BTC = _float("VOLUME_SPIKE_BTC", 150.0)

# 大波动直达：单根涨跌幅绝对值 > 该值即直接推送，免 MIN_VOLUME_BTC 门禁。
# 与量突刺同级强信号，同样不受冷却期限制（用户要求"直接推送"）。
BIG_MOVE_PCT = _float("BIG_MOVE_PCT", 0.30)

# 冷却期：10 分钟内最多推送一次（用 K 线时间判断，单位秒）
COOLDOWN_SEC = _int("COOLDOWN_SEC", 600)

# 连续同向 K 线（与单根阈值并存，任一命中即推送）
# 判据：最近 STREAK_N 根每根都收阳（close>open）或都收阴（close<open）
STREAK_ENABLED = os.environ.get("STREAK_ENABLED", "1") == "1"
STREAK_N = _int("STREAK_N", 3)

# ---------- 取数 ----------
LOOKBACK = _int("LOOKBACK", 12)          # 每次拉取 K 线根数（12 根 = 1 小时，用于补漏）
HTTP_TIMEOUT = _float("HTTP_TIMEOUT", 10)
RETRIES = _int("RETRIES", 3)

# ---------- 通知渠道 ----------
# feishu | telegram | dingtalk
NOTIFY_CHANNEL = (os.environ.get("NOTIFY_CHANNEL") or "feishu").lower()

FEISHU_WEBHOOK = os.environ.get("FEISHU_WEBHOOK", "")
FEISHU_SECRET = os.environ.get("FEISHU_SECRET", "")

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

DINGTALK_WEBHOOK = os.environ.get("DINGTALK_WEBHOOK", "")
DINGTALK_SECRET = os.environ.get("DINGTALK_SECRET", "")

# ---------- 去重状态 ----------
STATE_FILE = os.environ.get("STATE_FILE", "state.json")

# ---------- 运行模式 ----------
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"   # 1 = 只打印通知，不实际推送
LOG_FILE = os.environ.get("LOG_FILE", "logs/monitor.log")
TZ_OFFSET_HOURS = _int("TZ_OFFSET_HOURS", 8)       # 展示用时区（默认北京时间）
