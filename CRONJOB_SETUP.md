# 外部定时器配置（cron-job.org → GitHub Actions）

GitHub 自带的定时（schedule）在这个账号上不触发，改用 cron-job.org 每 5 分钟请求一次 GitHub 的触发接口。
全程免费、无需信用卡。配好后关电脑也能自动跑。

---

## 第一步：创建专用 token（2 分钟）

不要把账号主 token 填给第三方网站。新建一个只授权这一个仓库的 token：

1. 打开 <https://github.com/settings/personal-access-tokens/new>
2. **Token name**：`btc5m-cron`
3. **Resource owner**：选 `dddeeehhh0-jpg`
4. **Repository access**：选 `Only select repositories` → 勾选 `btc5m-alert`
5. **Repository permissions** → 找到 `Actions` → 设为 **`Read and write`**（其余保持默认 No access）
6. 拉到底点 **Generate token**，复制那串 `github_pat_...`，下一步要用。

> 这个 token 只能触发这一个仓库的 Actions，泄露了也影响不到别的仓库。

---

## 第二步：注册 cron-job.org 并建任务

1. 打开 <https://console.cron-job.org/signup> 注册（邮箱验证，免费）
   > 注意：注册/登录已搬到 `console.cron-job.org` 子域名，旧的 `cron-job.org/en/signup/` 会 404。
   > 已有账号走 <https://console.cron-job.org/login>
2. 登录后点 **Create cronjob**

按下面填：

| 字段 | 值 |
| --- | --- |
| Title | `BTC5m Alert` |
| URL | `https://api.github.com/repos/dddeeehhh0-jpg/btc5m-alert/actions/workflows/monitor.yml/dispatches` |
| Schedule | `Every 5 minutes`（或自定义 `*/5 * * * *`） |
| Request method | `POST` |

展开 **Advanced** / **Headers**，添加 4 个 header：

| Header name | Value |
| --- | --- |
| `Authorization` | `Bearer github_pat_你第一步复制的token` |
| `Accept` | `application/vnd.github+json` |
| `X-GitHub-Api-Version` | `2022-11-28` |
| `Content-Type` | `application/json` |

**POST body**（Request body 框里填）：

```json
{"ref":"main"}
```

保存后用 job 旁边的 **Test run / Execute now** 按钮点一次，去 Actions 页面看是否多了一条 `workflow_dispatch` 运行——有就通了。

---

## 验证方式

- 手机收到行情提醒（超 0.10% 时）
- Actions 页面 <https://github.com/dddeeehhh0-jpg/btc5m-alert/actions> 每 5 分钟多一条运行
- cron-job.org 里该 job 的执行历史显示 HTTP `204`（204 = 触发成功）

---

## 额度说明

- GitHub Actions 私有仓库免费额度 **2000 分钟/月**
- workflow 已瘦身（去掉 setup-python），单次运行约 10 秒
- 每 5 分钟 × 30 天 ≈ 8640 次 × 10 秒 ≈ **1440 分钟/月**，在额度内
- 若某月接近上限，把 cron 改成 `*/10 * * * *`（每 10 分钟）即可减半，代价是可能漏掉个别 5 分钟 K 线

---

## 当前参数（2026-11-23 起）

| 项 | 值 |
| --- | --- |
| 阈值 | abs > **0.10%** |
| 冷却 | **10 分钟**内最多推一次 |
| 数据源 | OKX → Coinbase → Kraken → Binance 自动降级 |
| 通知 | 飞书机器人 |
| K 线 | 只取已收盘 5m K 线，`(收-开)/开`，非振幅 |

---

## ✅ 配置完成记录（2026-11-23 21:15）

外部定时任务已实际创建并验证通过：

- **任务**：cron-job.org → `BTC5m Alert`（job id `89246465`），状态启用
- **触发链路**：每 5 分钟 POST GitHub `workflow_dispatch` → Actions 跑 `main.py once` → 飞书推送
- **TEST RUN 实测**：HTTP **204 No Content**（成功），GitHub Actions 随即多一条 `workflow_dispatch` 运行
- **下次执行**：每 5 分钟（8:10 / 8:15 / 8:20 PM …，Asia/Shanghai）

### 实操踩坑（重要）

1. **注册链接**：旧的 `cron-job.org/en/signup/` 已 404，必须用 `console.cron-job.org/signup`
2. **IMPORT FROM CURL 的坑**：直接粘贴带 `*/5 * * * *` 前缀的 curl 命令，cron-job.org **会把 schedule 错误解析成"每年 1 月 1 日"**（crontab `0 0 1 1 *`）。
   - 正确做法：导入后手动到 COMMON → Execution schedule → 选 **Custom** → 在 Crontab expression 框里填 `*/5 * * * *`，右侧 Next executions 应显示每 5 分钟时间点，再 SAVE。
   - 或者干脆不用 curl 导入，手动逐项填 URL/method/headers/body + 选 `Every 5 minutes`。
3. 若页面元素在屏幕底部够不到，用浏览器 `Ctrl+-` 缩小缩放即可操作。

> 本程序仅为行情预警，不构成投资建议。
