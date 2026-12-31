# 飞书设计需求 AI 预审助手

[打开在线复核台](https://jieshulei.github.io/feishu-design-brief-review/) · [下载单文件离线版](https://raw.githubusercontent.com/jieshulei/feishu-design-brief-review/main/docs/brief-desk.html) · [查看自动化测试](https://github.com/jieshulei/feishu-design-brief-review/actions/workflows/checks.yml)

设计师收到一句「做 5 张背包卖点图，电商详情页用」。模型漏掉渠道，完整需求就多了一轮追问。这个小工具把**原文、两轮提取和人工确定的值**放在一起。确认后才能提交。写入结果有疑问时，先读表再决定是否补写。

**网页用 20 条虚构需求和两轮已保存的 DeepSeek 输出。** 读写在浏览器内模拟，无需登录或密钥，不连接企业、模型或群机器人。

## 一分钟体验

1. 在 **DEMO-14** 点复跑的「未提取」，观察多出来的渠道追问。按原文选回「电商详情页」，确认可排期。
2. 点「再核对 DEMO-04」，选复跑的「App 消息中心」并确认。试着改一次数量，本条会退出待提交清单，改回后须重新确认。
3. 预览写回，选择「最后一条写入失败」，提交。展开第一条查看八项实读值，再点「重查与补写」，清单里只剩失败的一条。重置演示后可尝试原文更新、回执超时和错值。

![模拟表部分成功后，逐字段比较预期和实读，只补写剩余的一条](docs/brief-desk.png)

## 为什么保留人工确认

| 观察 | 对流程的影响 |
| --- | --- |
| 首轮把「App 消息中心」简写为「App」 | 状态没错，设计师仍可能交错版位。界面并列显示候选和原文 |
| 提示词要求保留更多修饰词，渠道精确匹配从 12/20 到 14/20，状态从 20/20 到 19/20 | DEMO-14 的复跑漏掉明确渠道。保留首轮默认提示词，差异交给人判断 |
| DEMO-19 原文写 3 张，本地预录故障给了 2 张 | 正整数校验会放行。规则提示核对数量。两轮真实模型在该条都答了 3 张 |
| 模拟接口报成功，实读数量却从 5 变成 6 | 记录差异，停止覆盖。回执超时但实读相符则跳过重发 |

[两轮模型报告](reports/deepseek_evaluation_20261211.md) · [公开回放字段](data/model_replay.json) · [原文](data/sample_briefs.json) · [标注](data/gold.json)

五个业务字段逐字比较，20 条中有 8 条两轮不同，1 条状态改变。07、08 日期非法或已过期，校验重试后转人工，没有有效抽取，字段评分计为未命中。字面差异也可能只是命名粒度不同。

另有 [12 条合成回归案例](data/probes.json)。候选和参考修正由测试数据预置，未调用新模型。9 个格式合法的字段错误中，规则能提示 8 个，P06 凭空填入「微博」仍会漏报。此组参与过规则调整，只用于回归。提示不会自动修改业务值。

## 哪些环节经过验证

| 版本与输入 | 证据 | 适用范围 |
| --- | --- | --- |
| 当前公开网页 | 两轮历史输出 + 浏览器内存表，支持复核、写入模拟、回读与重试 | 刷新清空。CSV 记录复核选择，不能证明写入成功 |
| 当前 Python 复核流程 | [确认与回读](approval.py)、[接口适配](feishu_client.py)、[故障测试](tests/test_approval.py) | 真实客户端配合模拟 HTTP 验证。**新版尚未在真实租户验收** |
| [旧版联机记录](reports/run_20261211_0121_readback.md) | 测试企业内 20 条虚构需求写回 20/20，分 7、7、6 条回读。11 可排期，7 需补充，2 需人工 | 旧脚本直接写回并通知。当前命令已移除自动群通知 |
| [旧版离线计时](reports/timing_comparison.md) | 单人同批 20 条，手工 16.06 分钟，辅助 7.31 分钟，约少 54.5% | 含模型等待、终端复核及最终检查。未测新复核台、线上协作或同等交付质量，可能受熟悉题目影响 |

## 运行与架构

**直接离线体验**　下载仓库后双击 [docs/brief-desk.html](docs/brief-desk.html)。HTML 包含样例、样式和脚本，无需启动服务。

**Python 3.11+**　在虚拟环境中安装依赖后，可从仓库根目录运行以下本地命令。

```sh
python -m pip install -r requirements.txt
python main.py --demo
python main.py --offline --mock-llm
python evaluate.py
python -m pytest -q
```

- `--demo` 使用预录响应和本机模拟表，从 DEMO-19 开始。只监听 127.0.0.1，Ctrl+C 结束。浏览器版使用历史双轮候选，有更多可选故障。
- `--offline --mock-llm` 用预录响应生成本地 JSON 和报告。**单独用 --offline 或 --dry-run 仍会调用模型**。无参数只显示帮助。
- `--review-online` 会读取飞书并把原文、提交日发给模型，确认并提交后才写入对应表格。仅供获准的独立环境使用。[接入清单与请求示例](docs/飞书接入清单.md) · [空白配置](.env.example)

```text
飞书分页读取或本地样例 → JSON 抽取 → Pydantic 与日期规则 → 人工修改、确认
                                                 ↓
按记录 ID 回读并逐项核对 ← 批量更新空白行 ← 重新读取并核对原文与目标列
```

[校验层](validate.py) 对格式错误反馈重试一次。服务端按确认快照重算状态、缺项和追问，按记录 ID 核对需求编号、原文、提交日。八个目标值已一致就跳过，有冲突就停止。接口未确认时先回读，手动重试仍须再次检查。单机、单复核人、单表串行，写前读取和更新之间仍有并发窗口，不提供跨进程事务或审批身份管理。

## 如何复验

公开版有 **88 项 pytest 检查**。另有 Chrome 浏览器回归，覆盖桌面和手机视口、修改后重新确认、CSV、非法输入、部分失败、原文变更、错值及重置。[CI 配置](.github/workflows/checks.yml)

```sh
# 可选，需安装 Chrome
python -m pip install playwright
python scripts/check_board.py docs/brief-desk.html
python scripts/check_public.py
python scripts/check_board.py --demo
```

[页面生成器](review_board.py) 组合公开输入、历史字段与 [浏览器模拟表](board/simulation.js)。运行 `python -c "from review_board import public_demo; from pathlib import Path; Path('docs/brief-desk.html').write_text(public_demo(), encoding='utf8')"` 可重建网页。测试会比较生成结果和已提交文件。`python scripts/check_public.py --live` 另会核对 Pages 正文和本地版本，再执行交互测试。
