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
    # 飞书官方算法：把 "timestamp\nsecret" 作为 HMAC 的 key，对【空字符串】做 HMAC-SHA256，再 Base64。
    # 注意 key 和 message 不要写反：官方示例 hmac.new(string_to_sign.encode(), digestmod=sha256).digest()
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256)
    return base64.b64encode(hmac_code.digest()).decode("utf-8")


def _send_feishu(text: str) -> str:
    if not config.FEISHU_WEBHOOK:
        raise NotifyError("缺少 FEISHU_WEBHOOK")

    def _build_payload(with_sign: bool) -> dict:
        payload = {"msg_type": "text", "content": {"text": text}}
        if with_sign and config.FEISHU_SECRET:
            ts = int(time.time())
            payload["timestamp"] = str(ts)
            payload["sign"] = _feishu_sign(config.FEISHU_SECRET, ts)
        return payload

    # 若配置了签名密钥，先带签名发送；签名校验失败则降级为不带签名重试一次
    # （兼容机器人只开了「自定义关键词/IP白名单」而没开签名校验的情况）
    attempts = [True, False] if config.FEISHU_SECRET else [False]
    last_resp = ""
    for with_sign in attempts:
        resp = _post_json(config.FEISHU_WEBHOOK, _build_payload(with_sign), config.HTTP_TIMEOUT)
        last_resp = resp
        try:
            result = json.loads(resp)
            code = result.get("code", result.get("StatusCode", 0))
            if code in (0, None):
                return resp
            # 签名相关错误码才降级，其他错误直接抛
            if code == 19021 and with_sign:
                continue
            raise NotifyError(f"飞书返回错误: {resp[:200]}")
        except json.JSONDecodeError:
            raise NotifyError(f"飞书返回非 JSON: {resp[:200]}")
    raise NotifyError(
        f"飞书推送失败: {last_resp[:200]}（若开了签名校验，请核对 FEISHU_SECRET 是否与机器人密钥完全一致）"
    )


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
