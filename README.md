# opensource-radar

一个小小的 GitHub 项目雷达：每天跑一次，告诉你 AI 工具、Muse / Grok
技能、交易相关这三个方向里，有哪些开源项目值得看一眼。

Built by Derrick ([@Karl4456](https://x.com/Karl4456) on X,
`haipingmianderc` on GitHub)，跟
[grok-trading-brief](https://github.com/haipingmianderc/grok-trading-brief)
一个路子：小、诚实、能直接跑。不是交易机器人，不是信号服务，
不是投资建议。

## 它怎么找项目

读 `queries.yaml` 里的 12 条查询（分三组），调 GitHub Search API，
按“新 + 活 + 有人用”打分，输出一张按分类排好的 Markdown 表格。

| 组 | 盯什么 |
| --- | --- |
| AI 工具 | agent skill、MCP server、AI agent 框架、LLM 应用合集 |
| Muse / Grok 技能 | Muse 专属技能、Grok 相关 skill、Grok Build 打通工具 |
| 交易相关 | 交易机器人、币圈 bot、量化回测、接币安的工具 |

## 评分规则

满分 100 分，只看四个事实，不看主观好坏：

- **新**：90 天内创建 +30，180 天内 +15，365 天内 +5
- **活**：30 天内有 push +30，90 天内 +15，365 天内 +5
- **有人用**：星数最多 +25（对数刻度）、fork 最多 +10、有简介 +5
- **排除**：0 星、0 fork，或 2 年没更新的，直接不要

标签：

- **老牌**：创建超过 2 年、90 天内还在更新、5,000 星以上——
  老不扣分，`freqtrade`、`ccxt` 这种就是这么留下来的
- **新星**：90 天内创建、100 星以上
- **活跃**：7 天内有更新

## 怎么跑

```bash
pip install -r requirements.txt

python3 radar.py                          # 实跑，无 key 也能跑
python3 radar.py --demo                   # 不调 API，用种子数据出样例
python3 radar.py --output radar.md        # 同时写到文件
python3 radar.py --group trading          # 只跑一组
```

无 key 时 GitHub Search API 每小时 60 次，一次全跑 12 条查询，
够用。想多跑、跑得勤，就设个 token：

```bash
cp .env.example .env   # 然后把 token 填进 .env，或直接 export
export GITHUB_TOKEN=<redacted>
```

token 只放在环境变量或本地 `.env` 里，`.env` 已在 `.gitignore`，
不要提交真实 token。

样例：[`examples/radar-2026-12-05.md`](examples/radar-2026-12-05.md)，
2026-12-05 实跑，74 个项目，数据来源和拉取时间写在文件顶部。

## 诚实说明

- **数字全部来自 GitHub API**（或 `--demo` 时来自 2026-12-05 拉的
  种子数据），没编过一个星数。跑出来的报告顶部会写数据来源和时间。
- **关键词搜索会有噪音**。GitHub 是按关键词全文匹配的，偶尔会混进
  来不相关的项目（比如这次跑出来的 Java 面试指南、飞行规划工具），
  评分只看新、活、有人用，不判断相关性——跑完要人再过一遍，
  改 `queries.yaml` 里的查询就能收紧。
- **交易类只是“值得看”，不是“能放心跑”**。一个 bot 星多、更新勤，
  不等于策略赚钱，更不等于能拿真钱跑。先读代码，先模拟盘。

## 文件

| 文件 | 是什么 |
| --- | --- |
| `radar.py` | CLI：读查询、调 API、打分、输出 Markdown |
| `queries.yaml` | 12 条搜索查询，分三组，每条写了意图 |
| `requirements.txt` | `requests` 一个依赖 |
| `examples/radar-2026-12-05.md` | 2026-12-05 实跑样例，74 个项目 |
| `.env.example` | 空的 token 模板 |

## 免责

输出是公开信息的整理和打分，仅供参考。不是投资建议，
用自己的判断，做自己的研究。
