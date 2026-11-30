"""本地逻辑测试：不联网、不推送，覆盖验收要点。
运行：python tests/test_logic.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config  # noqa: E402
import fetcher  # noqa: E402
import notifier  # noqa: E402
import state  # noqa: E402

PASS, FAIL = 0, 0


def check(name: str, cond: bool) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK]   {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}")


def main() -> None:
    print("== 1. 涨跌幅计算（收盘相对开盘，非振幅）==")
    k = {"open": 100.0, "high": 105.0, "low": 95.0, "close": 100.3, "open_ms": 1, "close_ms": 2}
    check("涨 0.3% 计算正确", abs(fetcher.change_pct(k) - 0.3) < 1e-9)
    k2 = {"open": 100.0, "high": 105.0, "low": 95.0, "close": 99.7, "open_ms": 1, "close_ms": 2}
    check("跌 0.3% 计算正确", abs(fetcher.change_pct(k2) + 0.3) < 1e-9)
    check("振幅(10%)未被误当涨跌幅", abs(fetcher.change_pct(k)) < 1.0)

    print("== 2. 阈值判断（严格大于 abs > 阈值）==")
    th = config.THRESHOLD_PCT
    def hit(chg: float) -> bool:
        return abs(chg) > th + 1e-9  # 与 main.py 同款容差

    check(f"{th}% 等于阈值 不触发", not hit(fetcher.change_pct({"open": 100, "close": 100 + th})))
    check(f"{th+0.01}% 大于阈值 触发", hit(fetcher.change_pct({"open": 100, "close": 100 + th + 0.01})))
    check(f"跌 -{th+0.01}% 绝对值时触发", hit(fetcher.change_pct({"open": 100, "close": 100 - th - 0.01})))

    print("== 3. 去重状态（同一根只处理一次）==")
    old_file = config.STATE_FILE
    with tempfile.TemporaryDirectory() as d:
        config.STATE_FILE = os.path.join(d, "state.json")
        check("初始去重点为 0", state.load() == 0)
        state.save(1000)
        check("保存后去重点=1000", state.load() == 1000)
        state.history_append({"time": "t1", "change_pct": 0.5})
        check("history 追加成功", len(state._read_all()["history"]) == 1)
        state.save(2000)
        check("再次保存去重点=2000", state.load() == 2000)
        check("save 不丢 history", len(state._read_all()["history"]) == 1)
        check("初始上次推送时间=0", state.load_last_notify() == 0)
        state.save_last_notify(12345)
        check("保存上次推送时间=12345", state.load_last_notify() == 12345)
        check("保存推送时间不丢去重字段", state.load() == 2000)
    config.STATE_FILE = old_file

    print("== 4. 通知文案（涨跌方向 + 正负号 + 关键字段）==")
    import main
    up = main.build_message({"open": 67000.0, "close": 67200.0, "open_ms": 0, "volume": 150.0}, 0.3)
    down = main.build_message({"open": 67000.0, "close": 66800.0, "open_ms": 0, "volume": 150.0}, -0.3)
    check("上涨文案含方向与正号", "上涨" in up and "+0.300%" in up)
    check("下跌文案含方向与负号", "下跌" in down and "-0.300%" in down)
    check("文案含开收盘价", "67000.00" in up and "67200.00" in up)
    check("文案标注非振幅", "非振幅" in up)
    check("文案含成交量与门槛", "150.00 BTC" in up and "门槛" in up)
    check("文案含风险提示", "不构成投资建议" in up)

    print("== 5. 连续 N 根同向（与单根并存）==")
    import main
    n = config.STREAK_N

    def streak_ks(closes: list[float]) -> list[dict]:
        # 每根 open=100，close 给定；open_ms 递增
        return [
            {"open": 100.0, "close": c, "open_ms": i * 300000, "close_ms": i * 300000 + 1}
            for i, c in enumerate(closes)
        ]

    all_up = streak_ks([100.1, 100.2, 100.3, 100.4][:n])
    hit_up, dir_up, cum_up, win_up = main.streak_signal(all_up[-1], all_up)
    check(f"{n} 连阳 命中且方向为阳", hit_up and "阳" in dir_up)
    check(f"{n} 连阳 累计幅度为正", cum_up > 0)
    check(f"{n} 连阳 窗口根数={n}", len(win_up) == n)

    all_down = streak_ks([99.9, 99.8, 99.7, 99.6][:n])
    hit_dn, dir_dn, cum_dn, _ = main.streak_signal(all_down[-1], all_down)
    check(f"{n} 连阴 命中且方向为阴", hit_dn and "阴" in dir_dn)
    check(f"{n} 连阴 累计幅度为负", cum_dn < 0)

    mixed = streak_ks([100.1, 99.8, 100.3, 99.6][:n])
    hit_mix, *_ = main.streak_signal(mixed[-1], mixed)
    check("阴阳交替 不触发", not hit_mix)

    too_few = streak_ks([100.1, 100.2])[: max(2, n - 1)]
    hit_few, *_ = main.streak_signal(too_few[-1], too_few)
    check(f"窗口不足 {n} 根 不触发", not hit_few)

    flat = streak_ks([100.0, 100.0, 100.0][:n])
    hit_flat, *_ = main.streak_signal(flat[-1], flat)
    check("平盘(开=收) 不算阳/阴 不触发", not hit_flat)

    streak_msg = main.build_streak_message(dir_up, cum_up, win_up)
    check("连续文案含连阳与风险提示", "连" in streak_msg and "不构成投资建议" in streak_msg)

    print("== 6. 成交量门禁（BTC 枚数 >= 门槛才触发）==")
    import main
    vmin = config.MIN_VOLUME_BTC
    check(f"量达标({vmin+1}) 通过", main.volume_ok({"volume": vmin + 1}))
    check(f"量恰好等于门槛({vmin}) 通过", main.volume_ok({"volume": vmin}))
    check(f"量不足({vmin-1}) 拦截", not main.volume_ok({"volume": vmin - 1}))
    check("量字段缺失 拦截（不绕过门槛）", not main.volume_ok({"open": 100, "close": 101}))
    check(f"阈值已降到 {config.THRESHOLD_PCT}%", abs(config.THRESHOLD_PCT - 0.20) < 1e-9)

    print("== 7. DRY_RUN 不实际推送 ==")
    config.DRY_RUN = True
    check("DRY_RUN 发送返回成功且不抛错", notifier.send_notification("test") is True)

    print("== 8. 成交量突刺（>150 BTC 直接通知）==")
    vs = config.VOLUME_SPIKE_BTC
    check(f"量 {vs+1} 命中突刺", main.volume_spike_hit({"volume": vs + 1}))
    check(f"量恰好 {vs} 不命中（严格大于）", not main.volume_spike_hit({"volume": vs}))
    check("量字段缺失 不命中", not main.volume_spike_hit({"open": 100, "close": 101}))
    vk = {"open": 67000.0, "close": 67010.0, "open_ms": 0, "volume": vs + 10}
    vmsg = main.build_volume_message(vk, 0.015)
    check("突刺文案含成交量与突刺线", f"{vs+10:.2f} BTC" in vmsg and "突刺" in vmsg)
    check("突刺文案含风险提示", "不构成投资建议" in vmsg)

    print("== 9. 突刺端到端（冷却期内仍直达）==")
    with tempfile.TemporaryDirectory() as d:
        old_state = config.STATE_FILE
        config.STATE_FILE = os.path.join(d, "state.json")
        state.save(0)
        state.save_last_notify(60000)  # 距本根 close 仅 5 分钟：常规规则应被 10 分钟冷却压掉
        kline = {
            "open": 67000.0, "close": 67010.0, "high": 67020.0, "low": 66990.0,
            "volume": vs + 10,
            "open_ms": 60000 + 300000, "close_ms": 60000 + 300000 + 1,
        }
        orig_fetch = fetcher.fetch_klines
        fetcher.fetch_klines = lambda: [kline]
        try:
            r = main.run_once()
            check("冷却期内突刺仍触发推送", r["triggered"] == 1)
            check("突刺处理后推进去重点", state.load() == kline["open_ms"])
        finally:
            fetcher.fetch_klines = orig_fetch
            config.STATE_FILE = old_state

    print("== 10. 大波动直达（>0.30% 免成交量门槛）==")
    bm = config.BIG_MOVE_PCT
    check(f"涨跌 +{bm+0.01}% 命中大波动", main.big_move_hit(bm + 0.01))
    check(f"涨跌 -{bm+0.01}% 命中大波动", main.big_move_hit(-(bm + 0.01)))
    check(f"涨跌恰好 {bm}% 不命中（严格大于）", not main.big_move_hit(bm))
    check(f"涨跌 0.25% 不命中大波动", not main.big_move_hit(0.25))
    bm_k = {"open": 67000.0, "close": 67250.0, "open_ms": 0, "volume": 5.0}
    bm_msg = main.build_big_move_message(bm_k, 0.37)
    check("大波动文案含涨跌与免门槛说明", "+0.370%" in bm_msg and "免成交量门槛" in bm_msg)
    check("大波动文案含成交量与风险提示", "5.00 BTC" in bm_msg and "不构成投资建议" in bm_msg)

    print("== 11. 大波动端到端（低量 + 冷却期内仍直达）==")
    with tempfile.TemporaryDirectory() as d:
        old_state = config.STATE_FILE
        config.STATE_FILE = os.path.join(d, "state.json")
        state.save(0)
        state.save_last_notify(60000)  # 距本根 close 仅 5 分钟：常规规则应被冷却压掉
        kline = {
            "open": 67000.0, "close": 67250.0, "high": 67260.0, "low": 66990.0,
            "volume": 5.0,  # 远低于 80 门槛：常规规则应被量门禁压掉
            "open_ms": 60000 + 300000, "close_ms": 60000 + 300000 + 1,
        }
        orig_fetch = fetcher.fetch_klines
        fetcher.fetch_klines = lambda: [kline]
        try:
            r = main.run_once()
            check("量 5<80 且冷却中，大波动 +0.373% 仍触发推送", r["triggered"] == 1)
            check("大波动处理后推进去重点", state.load() == kline["open_ms"])
        finally:
            fetcher.fetch_klines = orig_fetch
            config.STATE_FILE = old_state

    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
