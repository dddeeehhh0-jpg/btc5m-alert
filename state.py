"""去重状态：用 K 线开盘时间戳做幂等键，同一根 K 线只通知一次。

本地常驻时 state.json 落在本机；GitHub Actions 时 workflow 会把
state.json 提交回仓库，实现跨次运行（每次 run 都是全新容器）的持久化。
"""
import json
import os

import config


def load() -> int:
    """返回已处理过的最后一根 K 线的 open_ms；没有则返回 0。"""
    path = config.STATE_FILE
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return int(data.get("last_open_ms", 0))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 0


def _read_all() -> dict:
    path = config.STATE_FILE
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save(last_open_ms: int) -> None:
    path = config.STATE_FILE
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    data = _read_all()
    data["last_open_ms"] = int(last_open_ms)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_last_notify() -> int:
    """返回上次成功推送对应的 K 线收盘时间戳（ms）；没有则返回 0。"""
    return int(_read_all().get("last_notify_ms", 0))


def save_last_notify(notify_ms: int) -> None:
    path = config.STATE_FILE
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    data = _read_all()
    data["last_notify_ms"] = int(notify_ms)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def history_append(record: dict, limit: int = 200) -> None:
    """可选：把每次触发记录进 state，便于日志可查（不影响去重字段）。"""
    path = config.STATE_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {}
    hist = data.get("history", [])
    hist.append(record)
    data["history"] = hist[-limit:]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
