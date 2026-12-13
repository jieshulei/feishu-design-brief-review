# 设计需求单 AI 预审

把飞书里的原始设计需求转成可排期清单、待补信息和追问话术，批量写回多维表格并推送群汇总。

**[在线体验复核台](https://jieshulei.github.io/feishu-design-brief-review/)**　[下载离线版](https://raw.githubusercontent.com/jieshulei/feishu-design-brief-review/main/docs/brief-desk.html) 后也可双击打开。两种方式都使用模拟需求，无需登录或调用模型。建议先看 DEMO-14。需求已经写了「电商详情页」，模型复跑却把渠道留空，险些多问一次。点选不同渠道值，观察追问与排期建议如何变化。再看 DEMO-04，两个结果都能排期，但只有一个保留了具体版位。

![设计需求复核台中的字段差异和原文](docs/brief-desk.png)

### 先复核，再交接

这份演示复用 [首轮](reports/run_20261211_0107.md) 和 [调整提示词后复跑](reports/run_20261211_0111.md) 的 DeepSeek 离线结果。20 条虚构需求中，按五个字段逐字比较有 8 条不同，其中 1 条的排期判断变化。差异不一定代表错误，一致也不保证正确。默认保留首轮，蓝色候选可选，原文高亮仅表示字面匹配。第 7、8 条未通过日期校验，保留人工处理。

在工作台确认后可复制汇总，导出带两轮原值、复核值及修改字段的 CSV。未确认的修改不参与导出，刷新会清空本地操作。加载完成后所有复核操作均在浏览器内进行，不会写回飞书；原联机命令仍会直接写回并通知，未接入人工审批。下方节时数据来自旧流程，尚未测量复核台的节时效果。

使用已有离线结果生成自己的复核页（Python 标准库及原项目依赖）：

```powershell
python review_board.py output/first.json --compare output/second.json -o output/review.html
```

将路径换成实际的离线结果文件。单次运行可省略 `--compare`，自有输入用 `--samples` 指定原始 JSON。两轮必须对应同一份输入文件，程序校验文件指纹、编号集合及提交日，拒绝覆盖已有 HTML。生成页包含需求正文和提取结果，不要公开私人数据。使用下方离线模拟命令可得到一次无密钥运行的 JSON。

浏览器验证（另需 Playwright 和 Chrome）运行 `python scripts/check_board.py docs/brief-desk.html`，覆盖 1440 和 390 像素视口、确认与还原、非法日期拦截、差异选择和 CSV 回读。

**实测 16.06 分钟 → 7.31 分钟，总耗时减少约 54.5%。** 2026-12-11，以同一批 20 条虚构需求对照纯人工与 deepseek-flash 辅助流程，工具侧已计入人工复核、纠错和最终检查。 [计时对比](reports/timing_comparison.md)

**工作流**　飞书多维表格或本地样例 → DeepSeek 抽取 → Pydantic 和日期规则校验 → 飞书批量写回及群通知，或输出本地 JSON。

**无密钥演示**（安装依赖后，在项目根目录运行）

```powershell
.\.venv\Scripts\python.exe main.py --offline --mock-llm
```

**真实接入**　创建飞书企业自建应用并授权测试表，复制 `.env.example` 为 `.env`，填写飞书、群 Webhook 和 DeepSeek 配置，再运行 `main.py`。 [完整接入步骤](#接入飞书与-deepseek) · [联机验收](reports/run_20261211_0121_readback.md)

**测量范围**　单人、20 条虚构样例的离线对照，计时未覆盖飞书写回、多人等待或二次回访。 [实测与局限](#实测结果)

| 预审前 | 预审后 |
| --- | --- |
| 「618 会场主视觉先做一张，电商活动页用，6 月 12 日交付。页面还没给像素。」 | 物料、数量、渠道和截止日期写回飞书 · **需补充** · 「请确认 618 会场主视觉的像素宽高。」 |
| 「App 消息中心需要维护公告卡片……下周五交付。」 | 以提交日 2026-06-08 为基准，把「下周五」转为 **2026-06-19**。 |


## 运行路径

```mermaid
flowchart LR
    A["飞书 · 状态为空的设计需求"] --> B["逐条抽取 · DeepSeek + JSON Schema"]
    L["离线 · 本地样例"] --> B
    B --> C["Pydantic + 日期规则"]
    C -->|第一次未通过| B
    C -->|"通过、缺项或第二次未通过"| D["可排期 / 需补充 / 需人工"]
    D --> E["联机 · 批量写回，再推送群汇总"]
    D --> F["离线 · 本地 JSON 与群通知预览"]
    E --> G["计时与逐字段标注对照"]
    F --> G
```

五个业务字段都要求有值才能进入「可排期」。提交人未给的信息使用 `null`，保留已抽取的字段并生成追问，状态为「需补充」。尺寸要求正整数像素宽高，格式为 `1080x1920`。验证层支持以提交日为基准的「今天」「明天」「后天」「本周五」「下周五」等写法。JSON、字段规则或日期校验失败时，将错误反馈给模型重试一次。再次校验失败、缺原始描述或提交日无效时转「需人工」。如果遇到 DeepSeek API 故障，运行中止并生成故障报告。

## 安装与本地运行

需要 Python 3.11 或以上。以下为 PowerShell 命令，已创建虚拟环境时从运行命令开始即可。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe main.py --offline --mock-llm
```

macOS / Linux 将 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`。Windows 已安装 Python Launcher 时，第一条也可用 `py -3 -m venv .venv`。

| 模式 | 命令参数 | 输入与外部调用 |
| --- | --- | --- |
| 无密钥演示 | `--offline --mock-llm` | 本地样例和预录响应，全程本地 |
| 真实模型试跑 | `--offline` 或 `--dry-run` | 本地样例 + DeepSeek，写本地 JSON |
| 联机写回 | 无参数 | 飞书读写、DeepSeek 抽取、飞书群 Webhook |

在离线模式里，`--dry-run` 与 `--offline` 等价。离线 JSON 写入 `output/run_YYYYMMDD_HHMM.json`，联机和离线报告写入 `reports/run_YYYYMMDD_HHMM.md`。同一分钟再次运行时，文件使用递增后缀。

### 1 分钟演示

1. **0–15 秒**　先读 [样例](data/sample_briefs.json) 中的 `DEMO-02` 和 `DEMO-04`，指出前者缺尺寸，后者只写了「下周五」。
2. **15–30 秒**　执行离线 mock 命令，终端会列出三种处理状态、实测耗时和产物路径。
3. **30–45 秒**　打开 JSON，展示 `DEMO-02` 的追问、`DEMO-04` 的标准日期，以及 `DEMO-06` 收到尺寸校验错误后成功重试。群消息样式在 `webhook_preview` 中。
4. **45–60 秒**　看 [运行报告](reports/run_20261210_2355.md)，用 `DEMO-19` 说明格式正确的数字也可能抽错。展示字段分母和测时范围，再说明如何做人工对照。

## 接入飞书与 DeepSeek

逐屏版操作见 [飞书接入清单](docs/飞书接入清单.md)。

1. 在飞书开放平台创建**企业自建应用**，启用机器人能力。权限管理中开通应用身份的 `base:record:retrieve`（根据条件搜索记录）和 `base:record:update`（更新记录），创建版本并按租户要求发布、审批。在「凭证与基础信息」取得 App ID 和 App Secret。[开发者后台](https://open.feishu.cn/app) · [获取访问凭证](https://open.feishu.cn/document/server-docs/api-call-guide/calling-process/get-access-token?lang=zh-CN)
2. 新建独立的飞书多维表格，导入 [样例 CSV](data/sample_briefs.csv) 并把数据表命名为「设计需求」。按下表核对列名、字段类型与状态选项，确认 `DEMO-01` 等编号和 ISO 日期保留原样，20 条样例的状态都为空。
3. **把应用添加为多维表格协作者。** 由表格所有者从右上角「… → 更多 → 添加文档应用」添加已发布的应用并授予写入权限。开启高级权限的表格还需给应用「可管理」权限。开放平台的 API 权限和这张表的资源权限都要配置。[飞书云文档授权说明](https://open.feishu.cn/document/server-docs/docs/docs-overview?lang=zh-CN) · [多维表格权限排查](https://open.feishu.cn/document/docs/bitable-v1/faq?lang=zh-CN)
4. 打开目标数据表，通常可从 `/base/<app_token>?table=<table_id>` 取得两个值。知识库链接需用知识空间节点接口取得 `obj_token` 作为 `app_token`。把它们填到 `FEISHU_APP_TOKEN` 和 `FEISHU_TABLE_ID`。[多维表格查询记录](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/bitable-v1/app-table-record/search)
5. 在你用于演示的飞书群中选择「群机器人 → 添加机器人 → 自定义机器人」。把 Webhook URL 保存为 `FEISHU_WEBHOOK_URL`。如启用了签名校验，填 `FEISHU_WEBHOOK_SECRET`。如启用了自定义关键词，加入 `设计需求单 AI 预审`。[自定义机器人使用指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)

| 字段名 | 类型 | 用途 |
| --- | --- | --- |
| 需求编号 | 文本（可设为主字段） | 唯一编号，用来匹配标注。样例用 `DEMO-01` 到 `DEMO-20`；空值用飞书记录 ID 作为评估键 |
| 提交日 | 文本或日期 | 必填，文本用 `YYYY-MM-DD`。飞书日期字段按北京时间转日历日期，用于相对日期计算 |
| 需求描述 | 文本 | 必填，提交人的原始描述 |
| 状态 | 单选 | 选项设为「可排期」「需补充」「需人工」，新记录留空 |
| 物料类型、尺寸、使用渠道 | 各建一个文本字段 | 结构化输出 |
| 数量 | 数字 | 正整数，缺失时留空 |
| 截止日期 | 文本 | 写回 ISO 日期字符串；如需日历视图，接入时可扩展成飞书日期字段 |
| 缺失信息、追问话术 | 各建一个文本字段 | 跟进所需的缺项及话术 |

```powershell
Copy-Item .env.example .env
# 编辑 .env，填入 App ID、App Secret、表格标识、群 Webhook 和 DeepSeek key。
.\.venv\Scripts\python.exe main.py --offline
.\.venv\Scripts\python.exe main.py
```

默认调用 `https://api.deepseek.com/chat/completions`，模型通过 `DEEPSEEK_MODEL` 配置。DeepSeek 已停用旧别名 `deepseek-chat`，项目默认用 `deepseek-flash` 的非思考模式，在提示里放入 JSON Schema，并用 Pydantic 校验回复。[DeepSeek 旧模型下线公告](https://api-docs.deepseek.com/zh-cn/news/news260424/) · [Chat Completions 参数](https://api-docs.deepseek.com/api/create-chat-completion/)

联机版先读完所有分页再开始写回，刷新过期凭证，遇到接口频率限流时退避重试。所有已处理记录经飞书确认写回后，才向群里发送汇总。无待处理记录时只写本地报告。批量写回中途失败时报告会列出已确认写回数，核对实际表格后可继续处理状态仍为空的记录。若群通知失败而表格已写回，报告会同时记录这两项结果。

## 实测结果

| 日期（北京时间） | 场景 | 模型 | 样本 | 当前证据 |
| --- | --- | --- | ---: | --- |
| 2026-12-10 | 本地全流程回归 | Mock LLM（预录响应） | 20 条 | 11 条可排期、7 条需补充、2 条需人工。总耗时 0.1443 秒，单条平均 0.0072 秒。[离线报告](reports/run_20261210_2355.md) |
| 2026-12-11 | DeepSeek 真实离线评估 · 首跑 | deepseek-flash | 20 条 | 13.9229 秒，单条平均 0.6961 秒。状态匹配 20/20。 [首跑报告](reports/run_20261211_0107.md) |
| 2026-12-11 | DeepSeek 真实离线评估 · 提示词复跑 | deepseek-flash | 同一批 20 条 | 14.3967 秒，单条平均 0.7198 秒。状态匹配 19/20，渠道从 12/20 到 14/20。 [复跑报告](reports/run_20261211_0111.md) |
| 2026-12-11 | 飞书 Webhook 独立验收 | deepseek-flash 的首跑结果 | 20 条汇总 | 已推送到测试群 |
| 2026-12-11 | 飞书表格 API 联机 | deepseek-flash | 20 条 | 测试企业写回 20/20，群通知在桌面端核验。总耗时 22.4070 秒，单条平均 1.1203 秒。 [联机报告](reports/run_20261211_0121.md) · [回读验收](reports/run_20261211_0121_readback.md) |
| 2026-12-11 | 人工与 AI 辅助对照 | deepseek-flash | 20 条虚构需求 | 人工 16.06 分钟，工具 7.31 分钟，含逐条复核、纠错及最终检查。总耗时减少约 54.5%。 [计时对比](reports/timing_comparison.md) |

首跑采用原提示词，复跑提高了渠道描述的细度，但漏掉一条原文明确的渠道，影响了排期状态。当前默认仍采用首跑提示词。逐字段分数和具体差异见 [两轮实测分析](reports/deepseek_evaluation_20261211.md)。

## 如何测准确率和节时

导入的样例可直接使用 [逐条参考标注](data/gold.json)。自己的数据可通过 `GOLD_PATH` 指向同格式的人工标注。报告按唯一编号对齐，列出覆盖率和各字段的「正确数 / 参评数」。追问话术按文本一致单列，实际可用性另行人工核对。

在项目根目录执行下列命令。第二条的 JSON 路径填写真实离线试跑打印的结果路径。

```powershell
.\.venv\Scripts\python.exe scripts/manual_timer.py
.\.venv\Scripts\python.exe scripts/manual_timer.py --review-output output/run_YYYYMMDD_HHMM.json
.\.venv\Scripts\python.exe metrics.py
```

第一轮由本人逐条阅读和整理，完成一条按一次回车，计时写入 `reports/manual_timing.json`。第二轮根据真实输出逐条复核、纠错并汇总，写入 `reports/tool_review_timing.json`。两轮都需完成同样的字段、追问、状态和最终汇总。复核时输入 E 并回车可修改当前条，输入 P 并回车可暂停，再按回车继续。复核字段保存在计时结果中，主动暂停从计时里扣除。可以把两个阶段安排在不同时间，减少熟悉样例带来的偏差。

对照报告 `reports/timing_comparison.md` 核对两轮的样例版本和源模型产物，分别列出纯人工耗时、AI 运行、逐条人工复核、最终检查，以及「人工 X 分钟 vs 工具 Y 分钟（含抽查纠错）」。工具侧总耗时是后三个阶段之和。这里的工具运行基于本地输入与真实 DeepSeek，联机时延以飞书报告为准。逐条计时与归档留在本机。仓库中的计时报告只公开汇总数字。


## 文件与局限

| 文件 | 职责 |
| --- | --- |
| `main.py`, `.env.example` | CLI、配置、联机与离线流程 |
| `feishu_client.py`, `notify.py` | 鉴权、分页、限流、批量写回与群通知 |
| `llm_extract.py`, `schema.py`, `validate.py` | 模型调用与 mock、JSON Schema、规则校验与重试 |
| `metrics.py` | 聚合计时和逐字段对照 |
| `data/`, `tests/`, `reports/` | 模拟数据和标注、测试、实跑报告 |

Demo 按单进程、单表、串行处理设计。同一张表一次运行一个实例，批次运行期间避免并发改动待处理记录。文本尺寸规则只覆盖像素，跨物料/多尺寸拆单、印刷尺寸、附件识别和语义准确率需要另行验证。联机抽取会把需求描述和提交日发送给 DeepSeek，演示建议使用随附样例或获准的脱敏资料。密钥、运行输出、逐条计时与归档由 Git 忽略。公开报告使用虚构样例，其中人工节时为单人同批次测量，可能受样例熟悉程度影响。
