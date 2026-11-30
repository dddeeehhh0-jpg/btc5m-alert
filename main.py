"""BTC 5 分钟 K 线涨跌幅监控 —— 主入口。

每次运行：拉取已收盘 K 线 -> 找新增 -> 计算涨跌幅 -> 超阈值则推送 -> 记录去重状态。
可被 GitHub Actions 每 5 分钟调用一次，也可本地常驻循环运行。

用法：
    python main.py once        # 跑一次（GitHub Actions 用）
    python main.py loop        # 常驻循环，每 5 分钟对齐运行
    python main.py selftest    # 自检（不联网、不推送）
    python main.py notify      # 发一条测试通知（验证推送链路）
"""
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import config
import fetcher
import notifier
import state

# 日志目录可能不在版本库里（空目录不会被 git 追踪），运行前先建好
_log_dir = os.path.dirname(config.LOG_FILE)
if _log_dir:
    os.makedirs(_log_dir, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.LOG_FILE, encoding="utf-8"),
    ],
)
log = logging.getLogger("btc5m")


def fmt_kline_time(open_ms: int) -> str:
    tz = timezone(timedelta(hours=config.TZ_OFFSET_HOURS))
    return datetime.fromtimestamp(open_ms / 1000, tz=tz).strftime("%Y-%m-%d %H:%M")


def build_message(k: dict, chg: float) -> str:
    direction = "上涨 📈" if chg > 0 else "下跌 📉"
    sign = "+" if chg > 0 else ""
    return (
        f"【BTC/USDT 5分钟异动 · {direction}】\n"
        f"K线时间：{fmt_kline_time(k['open_ms'])} (UTC+{config.TZ_OFFSET_HOURS})\n"
        f"开盘价：{k['open']:.2f} USDT\n"
        f"收盘价：{k['close']:.2f} USDT\n"
        f"涨跌幅：{sign}{chg:.3f}%（阈值 ±{config.THRESHOLD_PCT}%）\n"
        f"成交量：{k.get('volume', 0):.2f} BTC（门槛 ≥{config.MIN_VOLUME_BTC}）\n"
        f"计算方式：收盘价相对开盘价，非振幅\n"
        f"数据源：{getattr(fetcher, 'LAST_SOURCE', 'okx').upper()} 公开 5m K线\n"
        f"—— 本信号仅为行情预警，不构成投资建议 ——"
    )


def volume_ok(k: dict) -> bool:
    """成交量门禁：当前根成交量（BTC 枚数）需 >= MIN_VOLUME_BTC。
    字段缺失视为不达标，避免门槛被悄悄绕过。"""
    vol = k.get("volume")
    if vol is None:
        return False
    return float(vol) >= config.MIN_VOLUME_BTC


def volume_spike_hit(k: dict) -> bool:
    """成交量突刺：当前根成交量 > VOLUME_SPIKE_BTC（严格大于，带浮点容差）。
    字段缺失视为不命中，避免脏数据误报。"""
    vol = k.get("volume")
    if vol is None:
        return False
    return float(vol) > config.VOLUME_SPIKE_BTC + 1e-9


def big_move_hit(chg: float) -> bool:
    """大波动直达：单根涨跌幅绝对值 > BIG_MOVE_PCT（严格大于，带浮点容差）。
    独立于成交量门禁，abs 涨跌达标即推送。"""
    return abs(chg) > config.BIG_MOVE_PCT + 1e-9


def build_volume_message(k: dict, chg: float) -> str:
    vol = k.get("volume", 0)
    sign = "+" if chg > 0 else ""
    return (
        f"【BTC/USDT 5分钟成交量突刺 🔥】\n"
        f"K线时间：{fmt_kline_time(k['open_ms'])} (UTC+{config.TZ_OFFSET_HOURS})\n"
        f"成交量：{vol:.2f} BTC（突刺线 >{config.VOLUME_SPIKE_BTC}）\n"
        f"开收盘：{k['open']:.2f} → {k['close']:.2f} USDT（{sign}{chg:.3f}%）\n"
        f"数据源：{getattr(fetcher, 'LAST_SOURCE', 'okx').upper()} 公开 5m K线\n"
        f"—— 本信号仅为行情预警，不构成投资建议 ——"
    )


def build_big_move_message(k: dict, chg: float) -> str:
    vol = k.get("volume", 0)
    direction = "上涨 📈" if chg > 0 else "下跌 📉"
    sign = "+" if chg > 0 else ""
    return (
        f"【BTC/USDT 5分钟大波动直达 · {direction}】\n"
        f"K线时间：{fmt_kline_time(k['open_ms'])} (UTC+{config.TZ_OFFSET_HOURS})\n"
        f"开盘价：{k['open']:.2f} USDT\n"
        f"收盘价：{k['close']:.2f} USDT\n"
        f"涨跌幅：{sign}{chg:.3f}%（大波动线 >{config.BIG_MOVE_PCT}%，免成交量门槛直达）\n"
        f"成交量：{vol:.2f} BTC（常规门槛 ≥{config.MIN_VOLUME_BTC}，本条不受限）\n"
        f"计算方式：收盘价相对开盘价，非振幅\n"
        f"数据源：{getattr(fetcher, 'LAST_SOURCE', 'okx').upper()} 公开 5m K线\n"
        f"—— 本信号仅为行情预警，不构成投资建议 ——"
    )


def streak_signal(k: dict, klines: list[dict]) -> tuple[bool, str, float, list[dict]]:
    """判断截至 k（含）的最近 STREAK_N 根是否每根同向（全收阳 / 全收阴）。

    返回 (是否命中, 方向文案, 区间累计涨跌幅%, 窗口K线)。窗口不足时返回未命中。
    """
    n = config.STREAK_N
    if n < 2:
        return False, "", 0.0, []
    window = [x for x in klines if x["open_ms"] <= k["open_ms"]][-n:]
    if len(window) < n:
        return False, "", 0.0, []
    eps = 1e-9
    ups = all(x["close"] - x["open"] > eps for x in window)
    downs = all(x["open"] - x["close"] > eps for x in window)
    if not (ups or downs):
        return False, "", 0.0, []
    direction = "连续阳线 📈" if ups else "连续阴线 📉"
    first_open = window[0]["open"]
    last_close = window[-1]["close"]
    cum = (last_close - first_open) / first_open * 100.0
    return True, direction, cum, window


def build_streak_message(direction: str, cum: float, window: list[dict]) -> str:
    n = len(window)
    sign = "+" if cum > 0 else ""
    word = "收阳" if "阳" in direction else "收阴"
    return (
        f"【BTC/USDT {n} 连{word} · {direction}】\n"
        f"连续根数：{n} 根 5分钟 K 线每根{word}\n"
        f"区间：{fmt_kline_time(window[0]['open_ms'])} ~ {fmt_kline_time(window[-1]['open_ms'])} (UTC+{config.TZ_OFFSET_HOURS})\n"
        f"起价：{window[0]['open']:.2f} → 终价：{window[-1]['close']:.2f} USDT\n"
        f"区间累计：{sign}{cum:.3f}%\n"
        f"末根成交量：{window[-1].get('volume', 0):.2f} BTC（门槛 ≥{config.MIN_VOLUME_BTC}）\n"
        f"数据源：{getattr(fetcher, 'LAST_SOURCE', 'okx').upper()} 公开 5m K线\n"
        f"—— 本信号仅为行情预警，不构成投资建议 ——"
    )


def run_once() -> dict:
    result = {"fetched": 0, "new": 0, "triggered": 0, "failed": 0, "last_open_ms": 0}
    try:
        klines = fetcher.fetch_klines()
    except Exception as exc:  # noqa: BLE001
        log.error(f"取数失败，程序不崩溃，等待下次重试：{exc}")
        return result

    result["fetched"] = len(klines)
    last_open = state.load()
    last_notify = state.load_last_notify()
    new_klines = [k for k in klines if k["open_ms"] > last_open]
    result["new"] = len(new_klines)
    if not new_klines:
        log.info(f"无新收盘 K 线（已处理到 {fmt_kline_time(last_open) if last_open else '无'}），本轮跳过")
        return result

    for k in new_klines:
        chg = fetcher.change_pct(k)
        vol = k.get("volume", 0)
        vol_pass = volume_ok(k)
        # 规则三：成交量突刺（独立于量门禁，>VOLUME_SPIKE_BTC 即直达）
        spike_hit = volume_spike_hit(k)
        # 规则四：大波动直达（独立于量门禁，abs 涨跌 >BIG_MOVE_PCT 即直达）
        big_hit = big_move_hit(chg)
        # 成交量是前置门禁：不达标则规则一/二不触发（过滤冷清行情）
        # 规则一：单根涨跌幅超阈值（加 1e-9 容差避免浮点误判）
        single_hit = vol_pass and abs(chg) > config.THRESHOLD_PCT + 1e-9
        # 规则二：最近 N 根每根同向（与规则一并存）
        streak_hit, streak_dir, streak_cum, streak_win = (
            streak_signal(k, klines) if (config.STREAK_ENABLED and vol_pass) else (False, "", 0.0, [])
        )
        hit = single_hit or streak_hit or spike_hit or big_hit
        reasons = []
        if single_hit:
            reasons.append(f"单根{chg:+.3f}%")
        if streak_hit:
            reasons.append(f"{len(streak_win)}连{'阳' if '阳' in streak_dir else '阴'}({streak_cum:+.3f}%)")
        if big_hit:
            reasons.append(f"大波动{chg:+.3f}%")
        if spike_hit:
            reasons.append(f"量突刺{vol:.1f}>{config.VOLUME_SPIKE_BTC}")
        status = "触发[" + ",".join(reasons) + "]" if hit else (f"量不足({vol:.1f}<{config.MIN_VOLUME_BTC})" if not vol_pass else "未触发")
        log.info(
            f"{fmt_kline_time(k['open_ms'])} 开={k['open']:.2f} 收={k['close']:.2f} "
            f"涨跌={chg:+.3f}% 量={vol:.1f} BTC -> {status}"
        )
        if hit:
            # 冷却期：距上次推送不足 COOLDOWN_SEC 则抑制，避免轰炸（10 分钟内最多一次）
            # 例外：成交量突刺 / 大波动要求"直接通知"，不受冷却压制
            direct = spike_hit or big_hit
            gap_sec = (k["close_ms"] - last_notify) / 1000 if last_notify else float("inf")
            in_cooldown = gap_sec < config.COOLDOWN_SEC
            if in_cooldown and not direct:
                log.info(
                    f"冷却中：距上次推送 {gap_sec:.0f}s < {config.COOLDOWN_SEC}s，抑制本次（{'/'.join(reasons)}）"
                )
            else:
                if in_cooldown:
                    log.info(f"直达信号忽略冷却（距上次推送 {gap_sec:.0f}s；{'/'.join(reasons)}）")
                # 文案优先级：大波动 > 量突刺 > 单根/连续；叠加信号追加一行
                if big_hit:
                    msg = build_big_move_message(k, chg)
                    if spike_hit:
                        msg += f"\n另：成交量突刺 {vol:.2f} BTC（>{config.VOLUME_SPIKE_BTC}）"
                    elif streak_hit:
                        msg += f"\n另：{streak_dir} {streak_cum:+.3f}%（{len(streak_win)} 连续）"
                elif spike_hit:
                    msg = build_volume_message(k, chg)
                    if single_hit or streak_hit:
                        msg += f"\n另：{'/'.join(reasons)}"
                elif single_hit and streak_hit:
                    msg = build_message(k, chg) + f"\n另：{streak_dir} {streak_cum:+.3f}%（{len(streak_win)} 连续）"
                elif streak_hit:
                    msg = build_streak_message(streak_dir, streak_cum, streak_win)
                else:
                    msg = build_message(k, chg)
                try:
                    notifier.send_notification(msg)
                    result["triggered"] += 1
                    log.info(f"已推送：{fmt_kline_time(k['open_ms'])} {'/'.join(reasons)}")
                    last_notify = k["close_ms"]
                    state.save_last_notify(last_notify)
                    state.history_append(
                        {
                            "time": fmt_kline_time(k["open_ms"]),
                            "open": k["open"],
                            "close": k["close"],
                            "change_pct": round(chg, 4),
                            "volume_btc": round(vol, 2),
                            "signal": "+".join(reasons),
                            "notified": True,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    result["failed"] += 1
                    log.error(f"推送失败，本根 K 线不推进去重点，下次重试：{exc}")
                    break  # 失败即停，保留去重点让下次重试，避免漏报

        # 成功处理（含未触发）后推进去重点
        if k["open_ms"] > last_open:
            last_open = k["open_ms"]
            state.save(last_open)

    result["last_open_ms"] = last_open
    log.info(
        f"本轮完成：拉取 {result['fetched']} 根，新 {result['new']} 根，"
        f"触发 {result['triggered']} 次，失败 {result['failed']} 次，去重点 {fmt_kline_time(last_open) if last_open else '无'}"
    )
    return result


def run_loop() -> None:
    log.info(
        f"常驻模式启动：交易所={config.EXCHANGE} 阈值=±{config.THRESHOLD_PCT}% "
        f"量门禁={config.MIN_VOLUME_BTC} 突刺线>{config.VOLUME_SPIKE_BTC} "
        f"大波动线>±{config.BIG_MOVE_PCT}%(免量门槛) 渠道={config.NOTIFY_CHANNEL}"
    )
    while True:
        now = datetime.now(timezone(timedelta(hours=config.TZ_OFFSET_HOURS)))
        # 对齐到每 5 分钟整点后 5 秒，确保 K 线已收盘
        run_once()
        seconds_to_next = 300 - (now.minute % 5) * 60 - now.second
        if seconds_to_next <= 10:
            seconds_to_next = 300
        log.info(f"下次检查约 {seconds_to_next}s 后")
        time.sleep(seconds_to_next)


def selftest() -> None:
    """自检：纯计算，不联网、不推送。"""
    samples = [
        ({"open": 100.0, "close": 100.3}, 0.3),
        ({"open": 100.0, "close": 99.7}, -0.3),
        ({"open": 67000.0, "close": 67134.0}, 0.2),
    ]
    ok = True
    for k, expected in samples:
        got = fetcher.change_pct(k)
        passed = abs(got - expected) < 1e-6
        ok = ok and passed
        log.info(f"涨跌幅自检：开={k['open']} 收={k['close']} -> {got:+.4f}% (期望 {expected:+.4f}%) {'OK' if passed else 'FAIL'}")
    # 边界：正好等于阈值不触发（严格大于，带浮点容差）
    k = {"open": 100.0, "close": 100.2}
    edge = abs(fetcher.change_pct(k)) > config.THRESHOLD_PCT + 1e-9
    edge_ok = not edge
    ok = ok and edge_ok
    log.info(f"边界自检 abs(0.2%) > 阈值0.2% = {edge}（应为 False） {'OK' if edge_ok else 'FAIL'}")
    log.info("自检完成：" + ("全部通过" if ok else "存在失败"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "once"
    if cmd == "loop":
        run_loop()
    elif cmd == "selftest":
        selftest()
    elif cmd == "notify":
        try:
            notifier.send_notification(
                "【云端链路测试】BTC 5m 监控 ✅\n"
                f"阈值 ±{config.THRESHOLD_PCT}%，量门禁 ≥{config.MIN_VOLUME_BTC}，"
                f"量突刺 >{config.VOLUME_SPIKE_BTC} BTC 直达，"
                f"大波动 ±{config.BIG_MOVE_PCT}% 免量门槛直达；常规提醒 10 分钟内最多一次。\n"
                "—— 本信号仅为行情预警，不构成投资建议 ——"
            )
            log.info("测试通知已发送")
        except Exception as exc:  # noqa: BLE001
            log.error(f"测试通知失败：{exc}")
            sys.exit(1)
    elif cmd == "once":
        run_once()
    else:
        log.error(f"未知命令: {cmd}")
        sys.exit(2)
