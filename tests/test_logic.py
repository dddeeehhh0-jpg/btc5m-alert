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
    up = main.build_message({"open": 67000.0, "close": 67200.0, "open_ms": 0}, 0.3)
    down = main.build_message({"open": 67000.0, "close": 66800.0, "open_ms": 0}, -0.3)
    check("上涨文案含方向与正号", "上涨" in up and "+0.300%" in up)
    check("下跌文案含方向与负号", "下跌" in down and "-0.300%" in down)
    check("文案含开收盘价", "67000.00" in up and "67200.00" in up)
    check("文案标注非振幅", "非振幅" in up)
    check("文案含风险提示", "不构成投资建议" in up)

    print("== 5. DRY_RUN 不实际推送 ==")
    config.DRY_RUN = True
    check("DRY_RUN 发送返回成功且不抛错", notifier.send_notification("test") is True)

    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
