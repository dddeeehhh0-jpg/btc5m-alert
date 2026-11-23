"""通知模块：统一入口 send_notification(text)，按配置分发到飞书 / Telegram / 钉钉。

切换渠道只改 NOTIFY_CHANNEL 和对应凭证，核心代码不动。
飞书自定义机器人支持可选签名校验（加签密钥）。
"""
import base64
import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request

import config


class NotifyError(Exception):
    pass


def _post_json(url: str, payload: dict, timeout: float) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "User-Agent": "btc5m-alert/1.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _feishu_sign(secret: str, timestamp: int) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(secret.encode("utf-8"), string_to_sign.encode("utf-8"), digestmod=hashlib.sha256)
    return base64.b64encode(hmac_code.digest()).decode("utf-8")


def _send_feishu(text: str) -> str:
    if not config.FEISHU_WEBHOOK:
        raise NotifyError("缺少 FEISHU_WEBHOOK")
    payload = {"msg_type": "text", "content": {"text": text}}
    if config.FEISHU_SECRET:
        ts = int(time.time())
        payload["timestamp"] = str(ts)
        payload["sign"] = _feishu_sign(config.FEISHU_SECRET, ts)
    resp = _post_json(config.FEISHU_WEBHOOK, payload, config.HTTP_TIMEOUT)
    try:
        result = json.loads(resp)
        if result.get("code", 0) not in (0, None) or result.get("StatusCode") not in (0, None):
            raise NotifyError(f"飞书返回错误: {resp[:200]}")
    except json.JSONDecodeError:
        raise NotifyError(f"飞书返回非 JSON: {resp[:200]}")
    return resp


def _send_telegram(text: str) -> str:
    if not config.TELEGRAM_TOKEN or not config.TELEGRAM_CHAT_ID:
        raise NotifyError("缺少 TELEGRAM_TOKEN / TELEGRAM_CHAT_ID")
    url = f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}
    return _post_json(url, payload, config.HTTP_TIMEOUT)


def _send_dingtalk(text: str) -> str:
    if not config.DINGTALK_WEBHOOK:
        raise NotifyError("缺少 DINGTALK_WEBHOOK")
    url = config.DINGTALK_WEBHOOK
    if config.DINGTALK_SECRET:
        ts = str(int(time.time() * 1000))
        string_to_sign = f"{ts}\n{config.DINGTALK_SECRET}"
        hmac_code = hmac.new(
            config.DINGTALK_SECRET.encode("utf-8"), string_to_sign.encode("utf-8"), digestmod=hashlib.sha256
        )
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code.digest()).decode("utf-8"))
        url = f"{url}&timestamp={ts}&sign={sign}"
    payload = {"msgtype": "text", "text": {"content": text}}
    resp = _post_json(url, payload, config.HTTP_TIMEOUT)
    try:
        result = json.loads(resp)
        if result.get("errcode") not in (0, None):
            raise NotifyError(f"钉钉返回错误: {resp[:200]}")
    except json.JSONDecodeError:
        raise NotifyError(f"钉钉返回非 JSON: {resp[:200]}")
    return resp


def send_notification(text: str) -> bool:
    """发送通知。DRY_RUN=1 时只打印不发送，用于本地零风险测试。"""
    if config.DRY_RUN:
        print("[DRY_RUN] 以下消息不会真正推送：\n" + text)
        return True
    channel = config.NOTIFY_CHANNEL
    if channel == "feishu":
        _send_feishu(text)
    elif channel == "telegram":
        _send_telegram(text)
    elif channel == "dingtalk":
        _send_dingtalk(text)
    else:
        raise NotifyError(f"未知通知渠道: {channel}")
    return True
