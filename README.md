# BTC 5 分钟涨跌幅监控 · 飞书推送

监控 BTC/USDT 的 5 分钟 K 线，四套规则**并存**、任一命中即推送到飞书机器人。部署在 GitHub Actions，电脑关机照样跑。

1. **单根异动**：收盘价相对开盘价的涨跌幅绝对值 > 阈值（默认 0.20%），且成交量达标。
2. **连续同向**：最近 N 根（默认 3 根）5m K 线**每根都收阳**（close>open）或**每根都收阴**（close<open），且成交量达标。
3. **成交量突刺**：单根成交量 **> 150 BTC** 就**直接通知**，不看涨跌幅，也不受量门禁和冷却期限制（极端量能不漏报）。
4. **大波动直达**：单根涨跌幅绝对值 **> 0.30%** 就**直接通知**，**免成交量门槛**，也不受冷却期限制（大行情不漏报）。

**成交量门禁**：规则 1/2 都必须满足当前根成交量 ≥ `MIN_VOLUME_BTC`（默认 80 枚 BTC）才推送，过滤冷清行情；规则 3/4 独立直达。
⚠️ 成交量口径按**币安** BTCUSDT 现货：实测 5m 量常在 80～250 枚（同一根 K 线 OKX 只有 7～55 枚，差约 10 倍）。80 门禁 / 150 突刺线都是币安口径，别拿 OKX 的柱子对照。

> 计算口径：`涨跌幅 = (收盘价 - 开盘价) / 开盘价 × 100%`。
> 用的是**收盘对开盘**，不是最高价最低价之差（振幅）。同一根 K 线用时间戳去重，只通知一次。
> 规则 1/2 共用同一份冷却与去重，10 分钟内最多推一次，不会重复轰炸；规则 3（突刺）/ 4（大波动）直达不受冷却限制。

## 一、工作原理

```
GitHub Actions 每 5 分钟触发
  → 拉取交易所最近 12 根已收盘 5m K 线（排除正在走的）
  → 过滤出去重时间戳之后的新 K 线
  → 逐根算 (close-open)/open×100%
  → 规则一 abs(涨跌幅) > 0.20% / 规则二 最近3根每根同向（需过 80 BTC 量门禁）
     / 规则三 成交量 > 150 BTC（直达，不受门禁与冷却限制）
     / 规则四 abs(涨跌幅) > 0.30%（免量门槛直达，不受冷却限制）
  → 任一命中就发飞书 + 记录（多个命中则合并文案）
  → state.json 提交回仓库，实现跨次运行去重
```

- **只取已收盘**：K 线 `closeTime <= 当前时间` 才算数。
- **连续同向**：只看每根 K 线的收盘 vs 开盘方向，不要求每根都超阈值；平盘（开=收）打断连续。
- **去重**：以 K 线开盘时间戳为幂等键，写在 `state.json`，每次运行提交回仓库；即使某次 run 失败，下次也能补齐，不会漏、不会重。
- **容错**：网络请求带超时 + 3 次重试 + 异常捕获，单次失败不会让程序崩溃。
- **零依赖**：纯 Python 标准库，Actions 上无需 `pip install`。

## 二、云端部署（GitHub Actions）

### 1. 配置 Secrets（仓库 → Settings → Secrets and variables → Actions → New repository secret）

| Secret 名 | 值 | 说明 |
| --- | --- | --- |
| `FEISHU_WEBHOOK` | 飞书机器人 Webhook 地址 | 必填 |
| `FEISHU_SECRET` | 飞书机器人签名密钥 | 若机器人开启了签名校验则必填，否则留空 |

> 飞书机器人添加方式：飞书群 → 设置 → 群机器人 → 添加自定义机器人 → 复制 Webhook。
> 安全设置建议选「签名校验」，把密钥填到 `FEISHU_SECRET`。

### 2. 配置 Variables（可选，同页面 Variables 标签）

| Variable | 默认值 | 说明 |
| --- | --- | --- |
| `THRESHOLD_PCT` | `0.20` | 单根涨跌幅阈值（%），如 `0.3` |
| `MIN_VOLUME_BTC` | `80` | 成交量门槛（BTC 枚数），低于此量不推；实测日常 6～58 枚，放宽可设 `20` |
| `VOLUME_SPIKE_BTC` | `150` | 成交量突刺线（BTC 枚数），**严格大于**即直接推送；不受量门禁与冷却限制 |
| `BIG_MOVE_PCT` | `0.30` | 大波动线（%），abs 涨跌幅**严格大于**即直接推送；**免成交量门槛**，不受冷却限制 |
| `STREAK_ENABLED` | `1` | 连续同向规则开关：`1` 开 / `0` 关 |
| `STREAK_N` | `3` | 连续同向根数，如 `4` = 连续 4 根同向才触发 |
| `COOLDOWN_SEC` | `600` | 推送冷却（秒），600 = 10 分钟内最多推一次 |
| `NOTIFY_CHANNEL` | `feishu` | 渠道：`feishu` / `telegram` / `dingtalk` |
| `EXCHANGE` | `auto` | 数据源：`auto` / `okx` / `coinbase` / `kraken` / `binance` |

> 不配置就用代码默认值，无需改任何代码。

### 3. 启用 & 验证

代码推送后，/workflows 会自动按 `*/5 * * * *` 每 5 分钟运行。

- **验证推送链路（推荐）**：Actions 页面 → 「BTC 5m 涨跌监控」→ Run workflow → 勾选 **test_notify** → 运行。
  手机会收到一条「云端链路测试」消息，确认配置无误。此模式只发测试消息，不影响去重状态。
- **验证真实触发**：把 Variable `THRESHOLD_PCT` 临时改成 `0.02`，手动触发一次（不勾 test_notify），
  手机收到真实 K 线告警后改回 `0.20`。注意 10 分钟冷却期内只会推一次。

### 4. 关掉电脑也运行

GitHub Actions 在云端服务器执行，本地电脑关机不影响。唯一要求：仓库 60 天内有过活动（我们的定时任务每 5 分钟提交一次 state，天然保持活跃）。

## 三、本地运行（可选）

```bash
# 自检（不联网、不推送）
python main.py selftest

# 逻辑测试
python tests/test_logic.py

# 跑一次（需先设好环境变量）
set THRESHOLD_PCT=0.02 && set DRY_RUN=1 && python main.py once

# 常驻循环（每 5 分钟对齐）
python main.py loop
```

Windows 下临时设环境变量用 `set`，PowerShell 用 `$env:THRESHOLD_PCT="0.02"`。
`DRY_RUN=1` 时只打印通知内容、不真正推送，用于零风险验证。

## 四、修改配置（无需改核心代码）

全部走环境变量 / GitHub Secrets & Variables，见上表。换渠道示例：

- **Telegram**：`NOTIFY_CHANNEL=telegram`，另加 Secrets `TELEGRAM_TOKEN`、`TELEGRAM_CHAT_ID`。
- **钉钉**：`NOTIFY_CHANNEL=dingtalk`，另加 Secrets `DINGTALK_WEBHOOK`、`DINGTALK_SECRET`（可选）。

换交易所：`EXCHANGE` 可选 `auto`（默认，币安镜像→OKX→Coinbase→Kraken 自动降级）/ `binance` / `okx` / `coinbase` / `kraken`，均无需密钥。

> 数据源说明：auto 优先走币安公开镜像 `data-api.binance.vision`（与你币安 App 看盘的量一致）；
> `api.binance.com` 主站在 GitHub Actions 美国 IP 会被 HTTP 451 屏蔽，镜像实测可绕过。
> 镜像若也不可用则自动降级 OKX → Coinbase → Kraken，任何单一接口故障都不会漏报。
> ⚠️ 同一根 K 线各交易所成交量差异极大（币安 236 BTC / OKX 23 BTC），阈值必须按币安口径设定。

## 五、文件说明

| 文件 | 作用 |
| --- | --- |
| `config.py` | 所有可配置项，环境变量覆盖 |
| `fetcher.py` | K 线取数（币安镜像 / OKX / Coinbase / Kraken 自动降级）、已收盘过滤、涨跌幅计算 |
| `notifier.py` | 飞书/Telegram/钉钉推送封装 |
| `state.py` | 去重状态读写 |
| `main.py` | 主入口：once / loop / selftest |
| `.github/workflows/monitor.yml` | 云端定时 + 状态持久化 |
| `state.json` | 去重点（自动维护，勿手改） |
| `logs/monitor.log` | 运行日志 |

## 六、日志与排错

- 云端：Actions 每次运行的输出即日志；`logs/monitor.log` 也会提交回仓库。
- `state.json` 的 `history` 字段记录最近 200 条触发（时间/开收/涨跌幅）。
- 常见问题：
  - 没收到推送 → 检查 Secrets 是否填对、机器人是否被移出群、阈值是否过高。
  - 飞书报签名错误 → `FEISHU_SECRET` 与机器人密钥不一致。
  - Actions 没运行 → Settings → Actions → General 确认允许 workflow 运行。

---

本信号仅为行情预警，不构成投资建议。
