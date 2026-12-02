# 线报小助手 · 转发程序（天翼云 Windows 版）

一句话：这个小程序住在天翼云那台电脑上，负责三件事：

1. 连上 QQ 官方机器人「线报小助手」（AppID 1906574215），保持在线；
2. 定时从线报来源（目前是线报酷）拉新线报，按规则过滤、转链、排版后发到你的 QQ 群；
3. 本机开一个管理台和推送口（http://127.0.0.1:18080/），可以在浏览器里改配置、看日志，外部脚本也能通过 `/push` 推消息进群。

它不登录任何 QQ 号，只用官方机器人接口，AppSecret 只填在这台机器的 config.json 里，不经过聊天、不发给任何人。

## 部署（只做一次）

1. 把整个 `qq-forwarder` 文件夹放到天翼云那台电脑上（桌面就行）。
2. 如果这台电脑还没装 Python：去 https://www.python.org/downloads/ 装最新版，
   安装时务必勾上 **Add python.exe to PATH**。
   （已经在命令行敲 `python --version` 能出版本号的，跳过这步。需要 3.10 或更新版本。）
3. 双击 **install_deps.bat**，等它装完依赖（fastapi、uvicorn、httpx、websockets）。
4. 把 **config.example.json** 复制一份改名为 **config.json**，用记事本打开填好：
   - `qq.app_id` / `qq.app_secret`：QQ 开放平台（q.qq.com）→ 线报小助手 → 开发设置 → 「查看 AppSecret」；
   - `server.push_key`：随便设一串字符，外部脚本调用 `/push` 时要带上；**留空则 /push 拒绝所有请求**；
   - `convert` 下的转链账号可以先空着，启动后在管理台「连接与账号」页填。
   **config.json 只放在这台机器上，不要发到聊天里，也不要提交到 git。**
5. 双击 **start.bat**。看到日志出现「access_token 已刷新」「已上线: 线报小助手」
   就说明机器人活了。这个黑窗口**不要关**，关了程序就停。

## 从 v2（单文件版）升级

直接用新文件覆盖旧文件夹，保留原来的 `config.json` 和 `seen.json`，然后重新双击 install_deps.bat 安装新依赖。
第一次启动时程序会自动：

- 把 config.json 里的 `xianbao_groups`（关键词分组）转换成新的 `rules` 格式，原文件备份为 `config.json.bak`；
- 把 seen.json 里的线报进度搬进 `data.db`，不会重复推送旧线报。

注意：v2 里 `push_key` 有个写死的默认值，v3 去掉了。如果 config.json 里没有写 `push_key`，/push 会拒绝请求，需要补上（现在的位置是 `server.push_key`）。

从 v3 早期版本升级时，config.json 里平铺在最外层的配置项（`app_id`、`ztk_appkey`、`enable_convert`……）会在第一次启动时自动搬进对应分组（见下面「配置文件结构」），原文件备份为 `config.json.bak`，不用手改。

## 让它记住你的群（只做一次）

1. 在 QQ 里把「线报小助手」拉进你的线报群（群设置 → 群机器人 → 添加机器人）；
2. 进群后在群里 **@线报小助手 随便发一句话**；
3. 程序会自动把这个群的 group_openid 写进 config.json（黑窗口里会打印「已捕获并保存」）。

## 管理台

浏览器打开 http://127.0.0.1:18080/ ，按处理顺序分成几页：

- **概览**：机器人和目标群状态、处理流程各环节的条数、最近处理记录（每条为什么发了 / 没发，点开能看发出的消息），右上角「测试推送」；
- **规则**：左边是规则列表（排序、开关），右边编辑选中的那条；右上角「试一试」；
- **AI**：AI 审核、AI 排版（含兜底接口）、各套 AI 接口，分三个标签页；
- **消息处理**：内容过滤、别人的邀请链接、去重、转链和配图、正文清理、文字替换，分标签页；
- **连接与账号**：机器人凭证、线报来源、/push 推送密钥、折淘客账号和测试转链；
- **日志**：可以筛选、只看异常。`forwarder.log` 超过 2 MB 自动改名成 `forwarder.log.1`（最多留 5 个旧文件），日志页只读最新的那个文件末尾；
- **找图**：从线报酷帖子里挑减得多的下单页截图（默认减 50% 以上的日用品），按日期存到 `materials/日期/`，可以看大图、下载、删除，拿去做宣传素材。用智谱免费看图模型（AI 接口里名为 `zhipu` 的那套）判断；扫过的帖子会跳过。不会往群里发东西，`materials/` 不进 git；
- **汇总模式**（设置 › 群和汇总，`send.mode = "digest"`）：不急的线报先攒着，每 30 分钟（按 :00、:30 对齐）往发线报的群发一条汇总，按商品类别分组，每条一行「编号 标题 价格」；羊毛福利和标题带「0点」「限量」这类词的照样马上发。群友在聊天群 @机器人 发编号（如 A07），机器人这时才转链、排版，回复步骤和淘口令 / 链接（缓存 2 小时，转链失败用原链接）。编号每天从 A01 开始，24 小时内有效。代码在 `app/digest.py`；
- **定时推送**（设置 › 定时推送，`schedule`，默认关）：按时段往发线报的群发固定的领券入口，默认早 7:30 早餐和打车、11:00 午饭外卖、17:30 下班晚饭、21:00 夜宵，每段可选星期几、写几个轮换的正文版本。美团（`open_meituan_generateLink.ashx`，actId + linkType）、饿了么（`open_eleme_generateLink.ashx`，activity_id）入口用折淘客按活动 ID 生成，复用淘宝 SID；结果存在 data.db 的 kv 表，每天 `refresh_at`（默认 4:00）重新生成，失败沿用上次的。美团默认发 H5 短链（QQ 里能点），饿了么默认发淘宝口令（QQ 打不开阿里系网页）。滴滴、花小猪没有接口，手填；手填内容和正文里的京东 / 淘宝 / 拼多多链接发送前换成自己的推广链接。汇总模式下照发，不进汇总；每段每天只发一次，重启错过了 `late_minutes` 以内补发。**时段选品**：每段可以选几个场景（`schedule.scenes` 里的词组：早餐咖啡、出行、外卖快餐、下午茶、晚间囤货，可改可加），末尾附上最近 `pick_hours` 小时内发出去或进了汇总、标题命中场景词的线报，按价格从低到高最多 `pick_max` 条，直接给链接（京东 / 拼多多短链，淘宝落地页或口令）；标题重复的只留一条，20 小时内选过的不再选，没命中就不附。分类里加了「餐饮外卖」大类（咖啡茶饮、快餐、外卖红包）和羊毛福利 › 出行打车。代码在 `app/schedule.py`、`app/integrations/locallife.py`；
- **只发自己的推广**（消息处理 › 只发自己的推广，`filter.own`，默认开）：发出去的链接、口令都得是自己转的。转链前（`Attribution`，在取原帖正文之后、进汇总之前）去掉转不了的网站链接（美团、饿了么、抖音、微博、各种中转短链，含省掉了 https:// 的）、平台关了或账号没填全的链接；`allow_domains` 里的银行、运营商、政务网站放行。「美团app搜 222550」「搜【红包88】」「吱口令」这类别人的搜索码整条不发（`search_codes`）；提到扫码、二维码的不用原帖图片（`scan_no_images`）。转链后（`OwnLinksOnly`）转链失败的链接去掉，原帖淘口令用折淘客解析后换成自己的，换不了去掉。去掉后没有入口的不发（处理结果「别人的推广」「别人的搜索码」）。@机器人 取链接时也一样：转不成自己的就回复「取不到」，不发原文；时段选品只用换成自己的链接；
- **微信小程序链接**：原帖里的 `mp://…`、`#小程序://…` 在 QQ 里点不开，整理正文时删掉；链接单独一行的整行去掉，紧挨在这些链接上面、自己没有链接的说明行（「美团外卖🍱随机领28-13」）也去掉。删完一个能用的入口都不剩的线报不发（处理结果「只有微信小程序」），规则允许纯文字也一样；
- **群的用途**：第一次捕获到的群是发报群（`qq.group_openid`），之后机器人被拉进的群记成聊天群（`qq.chat_groups`），线报不往聊天群发。还可以在管理台把群设成**直发群**（`qq.full_groups`，可以有好几个）：每条通过过滤的线报马上单条发（带链接 / 口令），不进汇总；汇总、急单、定时推送只发发报群，不发直发群。汇总模式下有直发群时，不急的线报照样转链排版发给直发群，发报群这边攒进汇总。发报群和直发群各发各的、各写各的日志：发报群失败下一轮重试（已发过的直发群不重发，记在 data.db 的 deliveries 表），直发群失败只写日志不重试。直发群要群主打开主动推送消息。「群和汇总」页列出机器人见过的所有群（群 openid、最近一条 @ 的内容和时间、今天直接发了几条），可以改成「发报群」「直发群」「聊天」「不用」；设成「不用」的群记在 `qq.ignored_groups`，不会再被自动加回来，@ 也不回。分不清哪个 openid 是哪个群时，在群里 @机器人 随便说一句，看每个群下面「最近有人 @」那一行。发送报 40034105 / 40034102（无权限）时日志会附上可能原因；
- **统计**：发出去的线报按商品大类（纸品、个护……）、品类（抽纸、牙膏……）、价格分布、按小时 / 按天统计，可看今天、近 7 天、近 30 天；每个品类有平均价、最低价和标题。分类先查 `app/pipeline/classify.py` 里的关键词表，认不出再问 AI（`classify.ai_profile`，默认 `zhipu`）；升级前发的只按关键词认；
- **数据**：查看 data.db：
  - 处理记录：每条拉到的线报一行，发没发都记。按标题或编号搜、按结果筛选（包括「转链有失败」），点开看命中的规则、跳过原因、每个链接的转链结果、处理过程的日志、发出的消息和原文。默认保留 30 天（`storage.records_days`，在这一页改）；
  - 发送记录（去重比对用，保留 7 天）、各来源的拉取进度、数据库大小。

每页都尽量一屏放下，长列表和长文本在自己的框里滚动。改完点页面底部的「保存」，立即生效（改监听地址、端口和增删来源要重启）。删除规则、删除接口、撤销修改、清空日志都会先弹框确认。密钥输入框留空表示不修改。

## 测试推送

在管理台「概览」页的「测试推送」里发一条，或者在 PowerShell 里运行（把 `你的push_key` 换成 config.json 里的值）：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:18080/push -Headers @{"X-Push-Key"="你的push_key"} -ContentType "application/json" -Body '{"text":"测试线报：转发程序已连通"}'
```

群里收到这条消息 = 全线打通。所有接口的说明和在线调试页面在 http://127.0.0.1:18080/docs 。

## 代码结构

一条线报的处理流程是：**来源 → 流水线（规则 → 过滤 → 转链 → 合集判定 → 排版 → 组装）→ 发送**。

```
forwarder.py            启动入口（start.bat 运行的就是它）
app/
  main.py               组装各部件，启动管理台、QQ 网关和轮询
  settings.py           config.json 的结构定义和读写（所有配置项和默认值都在这里）
  scheduler.py          每个来源一个独立的轮询循环
  store.py              data.db：各来源的拉取进度、发送记录（去重用）、每条线报的处理记录
  qq/                   QQ 机器人：token、发消息、WebSocket 网关
  sources/              线报来源
    base.py             来源的统一接口（Item、PollSource）
    xianbao_fun.py      线报酷
    push.py             /push 推送口
  pipeline/             处理流水线
    runner.py           步骤顺序（DEFAULT_STEPS）
    rules.py            规则匹配
    replace.py          文字替换（变体还原 / 发出前替换）
    text.py             纯文本处理（正文清洗、链接提取等）
    steps/              每个步骤一个文件
  integrations/         外部接口：转链（convert.py 按平台分派到 jd / taobao / pdd，都走折淘客）、AI
  api/admin.py          管理台接口
  static/dist/          管理台页面（web/ 构建出来的，直接提交，服务器上不用装 Node）
web/                    管理台源码（Vite + Vue 3 单文件组件 + Element Plus 组件库，按需引入）
  src/pages/            每个页面一个 .vue；规则页是「左边列表、右边编辑」，AI 和消息处理页分标签页
  src/components/       对 Element Plus 的简单封装（开关带文字、数字输入、分段选择等）
  src/lib/settings.js   后端配置和页面编辑结构的互相转换
  src/store.js          各页面共用的配置、保存、状态轮询
```

### 改管理台页面

只有改 `web/` 里的页面才需要 Node 和 pnpm（运行程序不需要）。PowerShell 里 `pnpm` 可能被执行策略拦住，用 `pnpm.cmd`：

```powershell
cd web
pnpm.cmd install       # 第一次
pnpm.cmd dev           # 开发：打开它打印的地址，接口自动转到 127.0.0.1:18080，需要程序在跑
pnpm.cmd build         # 改完构建到 app/static/dist/，连同 dist 一起提交
```

pnpm 的版本写在 `package.json` 的 `packageManager` 里；`pnpm-workspace.yaml` 里的 `allowBuilds` 允许 esbuild 跑安装脚本，删了会装不上。

构建后刷新管理台就是新页面，不用重启程序。

### 配置文件结构

config.json 按用途分组，每组对应管理台的一块：

| 分组 | 内容 | 管理台位置 |
| --- | --- | --- |
| `qq` | 机器人 `app_id`、`app_secret`，自动捕获的 `group_openid` | 连接与账号 |
| `server` | 管理台和 /push 的 `host`、`port`、`push_key` | 连接与账号 |
| `sources` | 默认拉取间隔 `poll_seconds`，来源列表 `items` | 连接与账号 |
| `rules` | 规则列表（见下面「改规则」） | 规则 |
| `filter` | 纯文字帖、内容单薄、合集帖；`aff` 别人的邀请链接；`noise` 正文清理；`dedupe` 去重 | 消息处理 |
| `convert` | 转链总开关、每条最多链接数；`zhetaoke`、`jd`、`taobao`、`pdd` 各平台的开关和账号 | 连接与账号 |
| `send` | 发送格式、配图开关、图片数量和尺寸 | 消息处理 |
| `ai` | `profiles` 各套接口，`review` 审核，`layout` 排版 | AI |
| `text_replace` | 变体还原 / 发出前替换 | 消息处理 |

### 转链

京东、淘宝、拼多多都走折淘客（`convert.zhetaoke.appkey` 三家共用），每个平台有自己的开关：

```json
"convert": {
  "enabled": true, "max_links": 5,
  "zhetaoke": { "appkey": "..." },
  "jd": { "enabled": true, "union_id": "..." },
  "taobao": { "enabled": true, "sid": "...", "pid": "mm_...", "link_mode": "tpwd" },
  "pdd": { "enabled": true, "app_key": "...", "app_secret": "...", "pid": "..." }
}
```

- 某个平台关掉（`enabled: false`）或账号没填全，它的链接原样发出去，其他平台照常转；
- 淘宝 `link_mode`：`tpwd` 只发淘口令（淘宝链接在 QQ 里打不开），`link` 链接和口令都发；
- 淘宝领券落地页（可选，`convert.taobao.landing`，默认关）：转链成功后在自己的 Cloudflare Worker 上生成短链接，打开是券面额、券后价、倒计时和一键复制淘口令。`where` 选 `reply` 只在 @机器人 取链接的回复里用，`all` 实时发的线报也用；`keep_tpwd` 链接下面照样附淘口令。生成失败照常只发口令。Worker 代码和部署步骤见 [tools/landing/README.md](tools/landing/README.md)；
- 拼多多用的是自己在拼多多开放平台建的应用（`app_key` / `app_secret`）和多多进宝推广位 `pid`。PID 要先在多多进宝备案，**一个 PID 只在一台机器上调用**，换机器跑要重新备案。拼多多没有口令，消息里只有短链，商品图从商品详情接口拿；
- 原帖里省掉了 `https://` 的短链（例如 `m.tb.cn/h.xxx`、`p.pinduoduo.com/xxx`）会先补全再转。

### 改规则

规则在 config.json 的 `rules` 里，按顺序匹配，第一条命中的生效：

```json
{
  "name": "羊毛福利",
  "enabled": true,
  "label": "",
  "allow_text_only": true,
  "match": {
    "scope": "title",
    "any_keywords": ["红包", "立减金"],
    "none_keywords": ["已结束"],
    "categories": [],
    "exclude_categories": ["好单线报"],
    "max_price": null,
    "sources": []
  },
  "ai_review": { "enabled": true, "profile": "", "prompt": "这条规则的审核标准……" }
}
```

- `scope`：关键词在哪里找，`title` 只看标题，`all` 标题加正文（旧规则默认 `all`）；
- `any_keywords`：包含任意一个就命中；留空表示不按关键词筛；
- `none_keywords`：包含任意一个就不命中；
- `categories` / `exclude_categories`：只要 / 排除线报酷的这些分类（如「好单线报」「赚客吧」「微博线报」）；
- `max_price`：标题里的价格不超过这个数才命中，标题没写价格的不命中；
- `sources`：只对这些来源 id 生效，空表示所有来源；
- `label`：消息开头【】里的文字，留空用 `name`；
- `allow_text_only`：没有链接 / 口令的纯文字帖发不发，留空跟随全局「跳过纯文字帖」开关；
- `ai_review`：这条规则要不要 AI 审核、用哪套 AI 接口、审核标准是什么（留空用全局设置）。

这些字段在管理台「规则」页都能改，页面底部的「试一试」可以手写一条线报，看会命中哪条规则、AI 怎么判断。程序运行中直接改 config.json 也会自动生效。

### AI 审核和排版

AI 设置都在 `ai` 里。接口写在 `ai.profiles`，可以有多套，名字随意；`ai.review`（审核）和 `ai.layout`（排版）按名字引用：

```json
"ai": {
  "profiles": {
    "review": { "base_url": "https://api.tokenrouter.com/v1", "model": "...", "api_key": "...", "timeout": 25 },
    "layout": { "base_url": "https://api.runcrate.ai/v1", "model": "...", "api_key": "...", "timeout": 25 }
  },
  "review": { "enabled": true, "profile": "review", "on_error": "pass", "retries": 1, "prompt": "默认审核标准" },
  "layout": { "enabled": false, "profile": "layout", "fallback_profile": "zhipu", "prompt": "排版要求" }
}
```

- 审核总开关是 `ai.review.enabled`，只对规则里 `ai_review.enabled` 为 true 的规则生效；每套接口都有「测试连接」按钮；
- `on_error`：AI 出错、超时、回复格式不对时，`pass` 放行，`skip` 不发；出错会先重试 `retries` 次；
- 被拒的线报会在日志里写明理由，方便调整审核标准。

发出去的消息里，操作步骤（领券、凑单、加购、下单……）统一编号 ①②③、加粗、顶格，每步之间空一行，链接紧跟在自己那一步下面；一帖多个商品时每个商品一行「◆ 商品名 价格」，下面是它的链接；最后一两句商品介绍或注意事项。AI 排版时用「▶」「■」标出步骤和商品，编号和加粗由程序统一做；AI 没开或结果不合格时，程序按原文自己认步骤和商品。

正文从原帖网页读（线报酷列表接口的正文没有换行，链接会和下一行粘在一起）。另外京东 `u.jd.com/` 后 7 位、淘宝 `m.tb.cn/h.` 后 7 位、拼多多 `p.pinduoduo.com/` 后 8 位是固定的，粘了字的短链（`u.jd.com/mazjpJopidan`、`…mDqNRNF9.9`）会按位数切开。折淘客接口繁忙、限流或网络出错时，转链会等一会儿再试，最多再试 2 轮。

AI 排版看到的是原文全文，但链接换成了〔链接1〕、原帖口令换成了〔口令1〕。AI 负责整理文字、按商品分段、把占位符放在对应说明下面；程序再把占位符换回转好的推广链接和口令，所以 AI 改不了链接。结果里出现网址、口令、原文没有的数字、编造的占位符，或者把链接全删了，都不采用。

`fallback_profile` 是兜底接口：主接口出错、超时或结果不合格时，用同样的排版要求再排一次，日志里会写「兜底接口」。留空就不兜底。推荐用智谱的免费模型 `glm-4-flash`（地址 `https://open.bigmodel.cn/api/paas/v4`），实测 1～5 秒出结果。`glm-4.7-flash` 也免费，但测试时经常返回 429「访问量过大」，不适合做兜底。

没开 AI 排版，或者主接口和兜底接口都不行时，按原文顺序排：文字原样，每个链接在原来的位置换成转链结果单独成行。店铺首页链接（前面写着「店铺：」的）不发；原文写了「凑单」的才会出现凑单字样。

### 发送格式

`send.format` 决定一条线报怎么发：

- `markdown`（默认）：标题、正文、可点的链接和所有图片合成**一条** Markdown 消息。图片按原比例缩到 `send.md_image_width` 宽（默认 150px），高度不超过 `send.md_image_max_height`（默认 200px），几张图排在同一行。Markdown 发送失败会自动改用经典格式再发一次；
- `classic`：第一张图和文字合成一条消息，其余每张图各发一条。

QQ 群聊的自定义 Markdown 消息从 2026-04-23 起对所有机器人开放，不用申请模版。

### 配图

线报酷的列表接口不带图片。要发出去的线报（已经过规则、过滤、去重和 AI 审核）会再请求一次原帖页面，取正文里的图：

- 原帖有图就用原帖的图，最多 `send.max_images` 张；原帖没图再用转链拿到的商品主图；
- 经典格式下第一张图和文字合成一条消息，其余每张图单独发一条，所以图越多，一条线报在群里占的消息越多；
- `send.post_images` 设为 false 可以只用转链商品图；取原帖图片失败时照常发送，只是少了图。

### 去重

同一个活动常被好几个人重复发（比如「招行 红包2000份」一小时内能出现五六次）。发送成功的线报会记进 `data.db`，之后标题相似的在一段时间内不再发：

```json
"filter": { "dedupe": { "enabled": true, "window_hours": 12, "similarity": 0.85, "min_chars": 4 } }
```

- 比较前先去掉空格、标点、表情，变体字也已还原；
- 两个标题按顺序对上的字数占较短那个的比例 ≥ `similarity` 算重复；
- 较短标题里的数字必须都在较长标题里出现，所以「云闪付20红包」和「云闪付10元红包」不算重复；
- 较短标题不到 `min_chars` 个字时，只有完全相同才算重复。

被判重复的会在日志里写明和哪条重复。误判多了就调高 `similarity`，漏判多了就调低。

### 别人的邀请链接

原帖带着别人的个人邀请码、推广链接时整条不发（`filter.aff`）。判断看的是链接，不是「邀请」这个词：

- 链接参数里有 `inviteCode`、`inviter`、`aff`、`referral_code` 这类参数且有值（`url_params`）；
- 链接本身是邀请落地页，例如 `…/invited`、`…-fission-…`（`url_patterns`）；
- 正文明确在推自己的码，例如「填我的邀请码 AB12CD」「用我的邀请链接」（`text_patterns`）。

京东、淘宝链接会换成自己的推广链接，不检查。被拦下的在管理台「最近处理记录 › 内容过滤」里能看到原因。

只介绍「邀请好友各得一杯」这类活动玩法、没贴任何人邀请码或链接的照常发。正文里写着邀请码、让大家交换邀请码互相助力的互助帖不一定有链接，靠规则的排除词（互助、助力、砍一刀、互点……）和 AI 审核标准里的这一条来拦。

### 正文清理

线报酷抓来的正文里有些不是原帖内容的套话，比如赚客吧的版规（「1.特别提醒，询价、询问……」）、「智能AI助手为您解析出二维码链接：」这类提示。收进来时按 `filter.noise.patterns`（每条一个正则表达式）删掉，规则匹配、AI 审核和发出的消息都看不到它们；只动正文，不动标题和链接。

```json
"filter": { "noise": { "enabled": true, "patterns": ["智能AI助手为您解析出二维码链接[:：]?", "..."] } }
```

在管理台「消息处理」页可以增删，正则写错了保存时会提示是第几条。

### 文字替换

`text_replace` 里有两张表：

- `normalize_map`：收进来时把原帖里的变体写法还原成本字（如「亓」→「元」），规则和价格识别才认得；
- `obfuscate_map`：发出去前把本字换成变体（如「元」→「亓」「价」→「忦」）。只替换标题和正文，链接、口令所在的行不动。

两张表都可以直接改，`normalize` / `obfuscate` 设为 false 可以分别关闭。

### 加一个新的线报来源

1. 在 `app/sources/` 下新建文件，写一个继承 `PollSource` 的类，实现 `fetch()`，把网站数据转成 `Item`（参考 `xianbao_fun.py`）；
2. 在 `app/sources/__init__.py` 的 `SOURCE_TYPES` 里注册；
3. 在 config.json 的 `sources.items` 里加一项 `{"id": "唯一标识", "type": "注册的类型名", "name": "显示名", "interval": 300}`，重启程序。

### 加一个处理步骤（例如新的 AI 功能）

在 `app/pipeline/steps/` 下新建文件，写一个继承 `Step` 的类，实现 `run(ctx, svc)`：
返回 `None` 继续下一步，返回 `Skip("原因")` 跳过这条，返回 `Halt("原因")` 停下等下一轮重试。
然后把它加进 `app/pipeline/runner.py` 的 `DEFAULT_STEPS`。

## 之后的事

- 如果发送返回错误（比如提示无权限/未上线之类），把 forwarder.log 发给 Muse 看。
- 开机自启、断线守护这些等先跑稳了再加，现在先手动双击 start.bat。
