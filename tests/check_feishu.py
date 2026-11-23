"""飞书 webhook 联调诊断：本地运行，验证 webhook + 签名是否正确。

用法：
    python tests/check_feishu.py

按提示粘贴 Webhook 和签名密钥，脚本会发一条测试消息并显示飞书返回。
"""
import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request


def sign(secret: str, ts: int) -> str:
    # 飞书官方：以 "timestamp\nsecret" 为 key，对空字符串做 HMAC-SHA256
    s = f"{ts}\n{secret}"
    return base64.b64encode(
        hmac.new(s.encode("utf-8"), digestmod=hashlib.sha256).digest()
    ).decode("utf-8")


def try_send(webhook: str, secret: str, text: str) -> str:
    ts = int(time.time())
    payload = {"msg_type": "text", "content": {"text": text}}
    if secret:
        payload["timestamp"] = str(ts)
        payload["sign"] = sign(secret, ts)
    req = urllib.request.Request(
        webhook,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}"
    except Exception as exc:  # noqa: BLE001
        return f"网络错误: {exc}"


def main() -> None:
    webhook = input("粘贴 Webhook 地址: ").strip()
    secret = input("粘贴签名密钥（没开签名校验直接回车）: ").strip()
    print("\n正在发送测试消息...")
    result = try_send(webhook, secret, "【联调测试】BTC 5m 监控推送链路验证 ✅")
    print("飞书返回:", result)
    if '"code":0' in result or '"StatusCode":0' in result:
        print("\n✅ 成功！把这两个值配对发我，我写进 Secrets。")
    elif "19021" in result:
        print("\n❌ 签名校验失败。请确认：")
        print("   1) 密钥来自该机器人的「签名校验」设置，复制完整无多余空格")
        print("   2) 若机器人用的是「自定义关键词」而非签名，密钥留空重试")
    else:
        print("\n⚠️ 其他错误，检查 Webhook 地址是否正确、机器人是否还在群里。")


if __name__ == "__main__":
    main()
