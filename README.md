# 流藏 StreamVault

面向**抖音 / 快手**的模块化、游客态优先采集与直播归档平台：支持作品（视频 / 图文）单个与大批量采集、一级 / 二级评论（含表情与图片）、多画质直播录制与分类弹幕、按大小/时长自动分段的长直播录制、断点续传下载、账号作品/作品评论/直播开播三类订阅监测、后台多任务与看门狗维护、SQLite 持久化、Hugging Face Bucket 同步，以及带访问密码保护、响应式、明暗主题与骨架屏的现代 Web 前端。

> 版本：`1.0.0`　Python：`>=3.11`（实测 3.12）　技术栈：FastAPI + SQLite(WAL) + httpx/Playwright + ffmpeg + 原生 ES Module 前端（零构建）
> 参考学习：`cv-cat/catbus`、`xhynice/DouyinSpace`、`xhynice/douyin-tool-cloudflare`、`xhynice/DouyinBarrage`、`cnb.cool/xhy66/Douyin-Agent`。功能机制吸收其思路，但协议、签名、接口入参与风控结论均以本机现网多轮实测为准，未直接搬运代码。

![桌面浅色总览（密码登录后）](docs/screenshots/overview-light.png)

![桌面暗色总览](docs/screenshots/overview-dark.png)

## 核心能力

- **平台与规则分层**：`platforms/rules/*.json` 管理端点、画质、限额、错误码、能力位与选择器；`adapter/api/parser/proto/signer` 独立承载签名、协议解码与解析。规则支持 API 热更新、恢复默认与远端同步，更新后自动重建适配器和限流配置。
- **抖音**：游客态引导获取 `ttwid` 等匿名 Cookie 并绑定真实 `webid`；`a_bogus` / `X-Bogus` / `x-secsdk-web-signature` 独立签名模块；作品（视频/图文）、评论、二级回复、评论贴纸、用户作品、直播推荐、直播进房、多画质 FLV/HLS 与 `protobuf` 弹幕解码。
- **快手**：H5 分享页 SSR 状态解析，兼容 `window.INIT_STATE` 与 `window.__INITIAL_STATE__`；作品、评论、二级回复、用户主页作品（保留完整 `shareToken` query）、多画质直播 HLS/FLV、直播推荐与房间解析；短链 ID 自动规范化为真实 `photoId` 数字 ID；直播弹幕使用移动分享页 → `byUser` 游客凭证 → 长连接 WebSocket 的协议实现（`kuaishou/danmaku.py`，纯 Python protobuf 编解码）。
- **评论**：一级 / 二级分页采集，支持 `max_comments`（上限 50,000）、`max_replies_per_comment`（上限 5,000）、评论分页上限、严格截断、表情文本、评论图片、贴纸下载、评论树查询、紧凑 JSON/CSV 导出与补采；大体量采集支持 `reply_concurrency` 并发、逐根评论回复游标与 `collect_checkpoints` 断点续采（中断后从页/回复级恢复）。
- **直播录制**：ffmpeg 分段落盘，支持 `segment_seconds`（2–3600 秒，默认 10）与 `segment_max_mb`（按单文件大小上限主动止损并开启新轮次）；分段命名 `seg_YYYYMMDD_HHMMSS_rNNN_%03d.ts`，大小触发的轮转不累计重连、不退避、不断播；解析主/备流与多档画质；断线重连退避、38 秒无增长重建、在播检查、下播宽限收尾；已录分段不会因断线丢失。
- **弹幕**：抖音与快手游客态 WebSocket 弹幕采集；统一事件模型与分类筛选（`chat / gift / like / viewers / stats / notice / social / system / other` 等），持久化游标、去重入库、SSE 实时推送；快手 `byUser` 游客入口有 IP 级短窗频控，命中后按自适应冷却退避并记录风控事件，不影响直播录制继续。
- **下载与续传**：HTTP `Range`、`If-Range`（ETag / Last-Modified）、`.part` 临时文件 + 原子 `os.replace`、暂停/继续/取消/重试、有限次自动重试、下载队列与任务联动；账号批量支持 `work_concurrency` 并发与每作品断点，重启后跳过已完成作品；CDN 下载不占平台 API 配额。
- **后台任务**：SQLite 任务队列 + 并发调度器；`collect / collect_comments / live_record / subscription_run / storage_sync` 任务类型；支持优先级、重试退避、暂停/恢复/取消/重试；`live_record` 不占普通工作槽位；看门狗恢复超时失联任务（`TASK_STALE_SECONDS`，默认 7200）、小时级维护清理日志/事件/断点/`PRAGMA optimize` + WAL checkpoint，日志按 5MB×5 轮转。
- **订阅监测**：三类订阅——账号主页（新作品）、单条作品（新增一级评论/回复监测）、直播间（开播自动创建录制任务、下播事件收尾）；首次检查建立基线不下载历史；监测事件表去重，支持手动检查、启停、间隔与选项；快手账号/作品/直播分享链保留完整签名 query。
- **访问安全**：访问密码保护（PBKDF2-HMAC-SHA256 20 万次加盐哈希、HttpOnly 签名 Cookie 默认 7 天、修改密码轮换密钥使旧会话立即失效、按 IP 连续失败指数锁定），默认密码 `streamvault`，登录后可在「设置 → 访问安全」修改；除健康检查/登录接口外全部 API 与媒体访问均受保护。
- **身份与风控**：默认 `guest_first`，仅当显式导入登录 Cookie 且游客态能力不足时作为凭证储备；游客 Cookie 浏览器引导 + 缓存 + 失效刷新；按平台令牌桶、请求间隔/抖动、自适应失败退避与风控冷却（冷却状态跨重启持久化，冷却期内其它接口成功不会错误清空风控等级）、并发闸门、响应缓存 single-flight 合并重复上游请求、风控事件记录。
- **Hugging Face Bucket**：基于官方 `huggingface_hub` Bucket API：`bucket_info`、`batch_bucket_files`、`list_bucket_tree`、`download_bucket_files`；支持手动/自动同步已完成资产、远端清单、恢复下载、公共 URL 模板与同步状态追踪。
- **前端**：2026 高级白设计语言与墨白主色（暗夜模式自动反色）、小巧紧凑的操作与配置优先布局；带访问密码登录门（错误反馈、默认密码提示、退出登录）、桌面侧栏 + 移动底部导航、宽窄屏适配、无闪烁主题预加载、骨架屏、抽屉/弹窗/灯箱、Toast、SSE 自动刷新与断线重连；总览内置快捷采集条，作品抽屉标签吸顶并在切换时自动定位内容，任务中心采用紧凑列表；统一按钮与图标的光学垂直居中，提供 `scripts/ui_alignment_audit.py` 回归审计脚本；9 个页面覆盖总览、作品、直播、任务、订阅、规则、身份风控、存储、设置。截图见 `docs/screenshots/`。

![作品库（浅色）](docs/screenshots/works-light.png)

| 桌面作品抽屉 | 直播会话详情 |
| --- | --- |
| ![作品抽屉](docs/screenshots/work-drawer.png) | ![直播详情](docs/screenshots/live-detail.png) |

| 移动端暗色总览 | 移动端作品库 |
| --- | --- |
| ![移动总览](docs/screenshots/mobile-overview-dark.png) | ![移动作品](docs/screenshots/mobile-works.png) |

| 移动端登录门（暗色） | 订阅监测（浅色） |
| --- | --- |
| ![移动登录](docs/screenshots/mobile-login-dark.png) | ![订阅监测](docs/screenshots/subscriptions-light.png) |

| 直播采集（浅色） | 紧凑任务中心 |
| --- | --- |
| ![直播采集](docs/screenshots/live-light.png) | ![任务中心](docs/screenshots/tasks-light.png) |

| 设置（双栏配置） | 规则中心 |
| --- | --- |
| ![设置](docs/screenshots/settings-light.png) | ![规则中心](docs/screenshots/rules-light.png) |

## 快速开始

### 1. 系统依赖

- Python 3.11+（推荐 3.12）
- `ffmpeg` / `ffprobe`（直播录制与片段 MP4 预览必需）
- Chromium / Playwright（抖音游客身份引导必需）：
  - 已安装系统 Chromium（如 `/usr/local/bin/chromium`、`/usr/bin/chromium`）时会自动探测；
  - 也可以执行 `python -m playwright install chromium` 使用 Playwright 自带浏览器。

Debian / Ubuntu 示例：

```bash
sudo apt-get update && sudo apt-get install -y ffmpeg chromium fonts-noto-cjk
```

### 2. 安装与启动

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# 未安装系统 Chromium 时：
python -m playwright install chromium

cp .env.example .env      # 按需修改数据目录、端口、HF Bucket 等
python -m streamkeeper    # 或安装为包后执行 streamkeeper
```

打开 <http://127.0.0.1:8000>，首次使用默认访问密码 `streamvault` 登录，登录后请立即在「设置 → 访问安全」修改。默认数据目录 `./data`（SQLite `streamkeeper.db`、`media/`、`metadata/`、`recordings/`、`exports/`、`logs/`、`tmp/`）。作品媒体与元数据按 `平台/作者_稳定ID/文案摘要_作品ID` 归档，例如 `media/kuaishou/舒克收藏家_4759727276/抽象一下 没想到吧 满级人类 请求官方给我点流量_5255982458694010725/images/01.webp`、`metadata/kuaishou/舒克收藏家_4759727276/同目录名.json`；文案摘要最长 40 字、非法字符转空格、空文案回退 `无标题`，末尾始终保留作品 ID 防冲突；直播录制按 `recordings/平台/作者昵称_稳定ID/直播间room_key/会话目录/seg_*.ts` 保存（例如 `recordings/douyin/农村人_7609539882386261041/262145228438/20261216_083807_87999/seg_*.ts`），同一主播的会话归在同一作者目录下、以房间稳定标识和会话时间分组；旧版平铺目录中已入库的作品继续沿用数据库里的 `local_dir`，历史旧版目录中已存在的录像继续沿用数据库里的 `record_dir`，不会移动或破坏已有文件。

常用环境变量（均为 `STREAMKEEPER_` 前缀，完整见 `.env.example`）：

- `PORT` / `HOST` / `DATA_DIR` / `LOG_LEVEL`
- `COOKIE_MODE`：`guest_first`（默认）、`guest_only`、`login_allowed`
- `AUTH_ENABLED`（默认 `true`）/ `ACCESS_PASSWORD`（首次初始化密码，默认 `streamvault`）/ `AUTH_SESSION_DAYS`（默认 7）
- `MAX_WORKERS` / `PLATFORM_CONCURRENCY` / `DOWNLOAD_CONCURRENCY` / `REQUEST_TIMEOUT` / `PROXY`
- `DEFAULT_QUALITY` / `SEGMENT_SECONDS` / `SEGMENT_MAX_MB` / `LIVE_STALL_SECONDS` / `AUTO_CONVERT`
- `TASK_STALE_SECONDS` / `MAINTENANCE_INTERVAL` / `TASK_LOG_RETENTION_DAYS` / `LOG_FILE`
- `HF_TOKEN` / `HF_BUCKET` / `HF_AUTO_SYNC` / `HF_PUBLIC_BASE_URL`
- `SCHEDULER_INTERVAL` / `RULES_SYNC_URL` / `FFMPEG_BIN` / `FFPROBE_BIN`

### 3. 运行测试与检查环境

```bash
pip install pytest pytest-asyncio
python -m pytest -q                 # 40 个单元/集成测试
python scripts/check_env.py         # 检查 Python、ffmpeg、Chromium、目录与端口
python scripts/smoke_api.py --base http://127.0.0.1:8000 --password streamvault
```

## 界面与操作

- **登录门**：全屏高级白/暗夜密码登录（点阵底纹、错误提示、提交 loading、默认密码提示）；登录后侧栏底部可退出登录，设置页可修改访问密码。
- **总览**：顶部快捷采集条（粘贴作品 / 主页 / 直播间链接回车直接解析）、四张紧凑统计卡、最近作品（2×2 快捷卡片）、直播会话、最近任务、运行环境与风控事件；SSE 实时刷新。
- **作品库**：吸顶搜索与平台/类型/排序工具栏（支持一键清空筛选）、紧凑 5 列响应式卡片（手机 2 列）；作品抽屉封面与统计后为吸顶标签栏（切换标签自动定位到内容区），含媒体资产预览、下载队列控制、评论一二级展开、评论完成/部分完成/失败状态徽章与说明、补充评论、JSON/CSV 导出与删除；采集弹窗支持评论分页、作品/回复并发、大评论量上限与断点续采。
- **直播**：紧凑录制控制台（链接开录 + 推荐房间一键录制）、4 列推荐卡片自适应、8 条推荐无孤行；开录弹窗（画质档位、录制、弹幕、分类、分段时长、单文件大小上限 MB）；录制会话列表支持“活跃/全部”，详情页含片段列表（最新在前）、转封装 MP4 预览、下载、统计、实时弹幕分类筛选与搜索。
- **任务中心**：单行紧凑任务列表（活跃任务优先，进行中显示进度与行内操作），整行点击打开任务抽屉（进度、日志、结果 JSON、暂停/恢复/取消/重试、关联直播入口）。
- **订阅监测**：精简提示条与工具栏；自动识别账号主页 / 单条作品 / 直播间三类链接；新建/编辑/启停/立即检查/删除，展示类型徽章、新增作品/评论/开播事件、最近监测事件与上次检查结果；窄屏卡片严格约束最小宽度不溢出。
- **规则中心**：双列平台规则卡片与限流状态、JSON 编辑器、格式化、保存热应用、恢复默认与远端同步。
- **身份与风控**：游客 / 登录 Cookie 2×2 均衡卡片、游客 Cookie 手动导入与刷新、限流快照（含冷却剩余与持久化等级）、风控事件。
- **云存储**：HF Bucket 配置状态、远端目录、对象清单、手动同步与恢复。
- **设置**：双栏均衡配置（外观与主题 / 访问安全、全宽双列运行参数、Cookie 与身份策略 / 数据与依赖），主题（自动/浅色/暗夜）切换即时生效并标注当前配色。

## 项目结构

```text
streamkeeper/
├── __main__.py / config.py        # 启动入口与配置
├── core/                          # 错误体系、模型、限流、事件总线、认证、缓存
│   ├── errors.py  models.py  rate_limit.py  auth.py  cache.py
├── db/
│   ├── schema.sql                 # SQLite 表结构（WAL、索引、外键）
│   └── database.py                # 异步数据访问层
├── platforms/                     # 平台层：规则/适配器/协议/签名/解析分离
│   ├── base.py  rules.py
│   ├── rules/douyin.json  kuaishou.json
│   ├── douyin/   adapter.py api.py parser.py proto.py signer.py guest_bootstrap.py
│   └── kuaishou/ adapter.py api.py parser.py danmaku.py
├── services/                      # 业务服务：采集、直播、下载、任务、订阅、存储、运行时
│   ├── collector.py downloader.py live.py subscriptions.py storage.py task_engine.py runtime.py
├── api/app.py                     # FastAPI REST + SSE + 静态托管
└── static/                        # 零构建原生前端（index.html / assets/app.css / app.js）
tests/                             # pytest 单元与集成测试
scripts/                           # 环境检查与 API 冒烟脚本
docs/                              # 架构、规则与适配器、API、实测记录
```

## 平台适配与规则热更新

规则 JSON 只描述易变的平台事实（端点、限额、画质顺序、能力位、错误码、选择器），签名与协议代码在独立模块中；规则更新后 `RuleStore` 触发回调，`Runtime` 重建对应适配器并重新配置限流和并发闸门，无需重启进程。

- 查看规则：`GET /api/rules`、`GET /api/rules/{platform}`
- 局部热更新：`PUT /api/rules/douyin?replace=false`（`replace=true` 为整体替换）
- 恢复默认：`POST /api/rules/douyin/reload`
- 远端同步：`POST /api/rules/sync`（或配置 `STREAMKEEPER_RULES_SYNC_URL`）

新增平台的最小步骤与规则字段说明见 [docs/rules-and-adapters.md](docs/rules-and-adapters.md)，整体分层与数据流见 [docs/architecture.md](docs/architecture.md)。

## 游客 Cookie、风控与身份策略

- **游客优先**：默认仅使用匿名/游客态 Cookie；登录 Cookie 是可选储备，不是默认请求凭证。UI 对快手登录 Cookie 的定位也明确标注为“凭证储备”。
- **抖音游客引导**：无头 Chromium 访问页面获取 `ttwid` 等游客 Cookie，缓存到 SQLite；`query/user` 绑定真实 `webid`。遇到空响应、`a_bogus` 校验失败或风控时自动刷新游客身份并有限重试。
- **风控限流**：每平台独立 `AdaptiveRateLimiter`（令牌桶 + 间隔 + 抖动 + 连续失败/风控冷却 + 半开恢复，冷却状态导出/导入持久化到 SQLite，重启不丢冷却；冷却期内其它接口成功不清空风控等级）、`ConcurrencyGate` 并发闸门、`AsyncTTLCache` 响应缓存 + single-flight 合并；CDN 下载独立于 API 限流。`/api/risk` 暴露冷却与事件，`/api/system/status` 返回运行时长、内存/磁盘/DB 大小、任务与限流快照；实时/自适应参数来自规则 `limits`。
- **身份管理**：`/api/identities` 查看摘要、导入/清除登录 Cookie、手动设置或刷新游客 Cookie；登录态不会覆盖游客态默认路径。
- 详细策略与实测边界见 [docs/architecture.md](docs/architecture.md) 与 [docs/field-notes.md](docs/field-notes.md)。

## 存储设计：SQLite + JSON 快照 + HF Bucket

选择 **SQLite（WAL）为主存储**、**JSON/CSV 为导出快照**、**Hugging Face Bucket 为远端归档**：

- 评论、弹幕、任务、下载游标、订阅去重、监测事件、采集断点需要事务、唯一约束与分页查询，纯文本无法原子并发更新；
- SQLite 单文件零运维，WAL 下读写互不阻塞；
- 作品元数据与评论导出 JSON 快照，便于审计、迁移与再导入；
- HF Bucket 通过 `storage_objects` 表追踪远端路径、大小、SHA-256、状态与错误，可只同步缺失文件或恢复下载。

本轮新增 `monitor_events`（`UNIQUE(subscription_id,event_key)` 去重）与 `collect_checkpoints`（评论/批量作品断点）表；`subscriptions.kind` 通过启动时 `PRAGMA table_info` + `ALTER TABLE` 自动兼容旧库（schema_version 2）。表结构见 `streamkeeper/db/schema.sql`，设计说明见 [docs/architecture.md](docs/architecture.md)。Hugging Face 配置与用法见下文及 API 文档。

### Hugging Face Bucket 配置

```bash
STREAMKEEPER_HF_TOKEN=hf_xxx            # 需要写权限令牌（上传/同步）
STREAMKEEPER_HF_BUCKET=your-name/bucket # 命名空间/桶名
STREAMKEEPER_HF_AUTO_SYNC=true          # 可选：下载完成事件触发自动同步
STREAMKEEPER_HF_PUBLIC_BASE_URL=        # 可选：自定义公共访问前缀
```

- 公共 URL 模板：`https://huggingface.co/buckets/{bucket}/resolve/{path}`
- 前端“云存储”页可查看状态、远端目录、对象清单、手动同步与恢复；也可调用 `POST /api/storage/sync`、`POST /api/storage/restore`。
- 当前环境没有真实 HF 写权限令牌：上传/同步/恢复路径已用 `FakeApi` mock 覆盖测试；未配置时接口会返回明确的 `HF_NOT_CONFIGURED` / `HF_TOKEN_REQUIRED` 错误。真实账号下的上传仍需你填入令牌后验证。

## 实测结论摘要（2026-12-16，本机现网）

- **抖音单作品全链路**（作品 `7716965554133877631`，视频）：任务完成，6 个资产下载成功（720p 视频 2.8MB、封面、4 个评论贴纸 GIF，共 7,017,973 字节）；评论入库 19 条（2 个一级 + 回复，平台总数 300）；元数据 JSON 落盘。
- **真实直播录制**（抖音房间 `707064962216`）：画质 `FULL_HD1`（超清/HLS），约 15 秒出首段，2 段共约 8.77MB（1 分钟归档约 9.9MB）；约 20 秒入库 60 条弹幕；弹幕分类实测包含 `chat / enter / like / notice / social / stats / viewers`；片段预览接口返回 `video/mp4` 且浏览器可播放（`readyState=4`）；手动停止后会话 `stopped`、任务 completed。
- **快手图文全链路**（分享链 `https://v.kuaishou.com/JohLVSZp` → 真实作品 ID `5255982458694010725`）：标题 `#抽象一下#没想到吧#满级人类#请求官方给我点流量`、作者 `舒克（收藏家）`，8 张 atlas 原图 `.webp` + 1 张封面全部下载成功（9/9，failed=0），一级评论 6 条全部入库；元数据导出落盘。
- **快手主页与批量采集**（`https://v.kuaishou.com/Jni2pYcb` → 用户 `iiiuuu34666999`，昵称 `艾酪尤!`）：subscription 首次检查拉取 15 条作品并建立基线（不创建历史下载任务）；手动账号批量 `max_works=2, work_concurrency=2` 完成 2/2 作品。
- **订阅三类实测**：作品评论订阅（快手图文）首次建立 6 条一级评论基线；模拟出现 1 条新增评论后检查命中 1 条、写入 `monitor_events` 并更新 `last_cursor`；直播订阅（快手直播间 `3xizjcqjn77cka2`「青帝」）创建成功，检查检测到开播、写入 `live_started` 事件并自动创建 `live_record` 任务（parent_id 指向检查任务），重复轮询不重复建任务。
- **长直播分段实测**（快手在播房间 `3xizjcqjn77cka2`，画质 `STANDARD`）：`segment_seconds=30, segment_max_mb=1` 时约 20 秒内自动轮转 r001→r004，每次达到 1,048,576 字节即切新分段，日志出现“单文件达到大小上限，切换新分段继续录制”，`reconnect_count=0`、无退避；`segment_seconds=5, segment_max_mb=1` 生成 10 段约 4.09MB 连续录制。
- **抖音直播分享链解析**：`https://v.douyin.com/ZQd7kmqqTIU/` 经 `webcast.amemv.com/douyin/webcast/reflow/7719002874805488411` 成功识别为 live 目标；实现了从 reflow 移动页 `webRid` 解析对外直播间号（`511980830409`）的游客链路。
- **快手游客弹幕凭证**：曾以游客 `did` + 移动分享页 `byUser` 成功获取 `result=1`（含 `token / liveStreamId / webSocketAddresses`），确认游客 WS 入口可用；随后高频实测触发 IP 短窗频控 `result=2`（浏览器同样进入滑块），已实现自适应冷却/指数退避与风控事件记录，弹幕失败不阻塞直播录制。当前最终测试环境受该冷却影响，WS 端到端收包以协议单测与历史凭证样本验证。
- **规则热更新**：`PUT /api/rules/douyin?replace=false` 修改 `limits.comment_page_size=33` 立即生效，`/api/rules` 来源变为 `api`；`POST /api/rules/douyin/reload` 恢复默认并回到 `builtin`。
- **前端验收**：真实浏览器打开 `http://127.0.0.1:8011`，未登录展示全屏登录门；错误密码提示“访问密码不正确”；默认密码 `streamvault` 登录成功进入总览（顶部显示“游客态运行中 · 密码保护”，侧栏显示退出登录）；订阅页显示作品评论/账号作品两类订阅卡片与类型徽章；桌面/移动明暗主题截图与交互检查，移动端无横向溢出。凭证/安全接口用 curl 实测：匿名 `/api/auth/status` 200、受保护接口 401、错误密码 401、5 次失败锁定 429 + `Retry-After`、登录后 `/api/overview`、`/api/system/status` 200。
- **本轮真实作品与大批量采集（08:17–08:50）**：抖音视频 `7718642300533259962`（12 秒完成，视频+封面 2/2 下载，评论 22 条：12 一级 + 10 回复，`completed`）；抖音图文 `7718782337811700211`（20 一级 + 44 回复 = 64 条，平台 total 含回复 79/80，其中 1 个根评论声明 1 条回复但平台实际返回 0 条；修复后仅标记一次 `partial`，`partial_reasons=["1 个根评论回复返回不足"]`、`incomplete_replies=1`，终态不遗留断点）；快手真实账号 `https://v.kuaishou.com/Jni2pYcb` 以 `max_works=15, work_concurrency=4` 完成 15/15（约 11 秒，0 失败）；快手图文作品 `5255982458694010725` 下载 9/9。
- **本轮订阅调度实测**：accounts/work/live 三类订阅首次基线（账号 15 作品；作品 6 条一级评论；抖音直播 `262145228438` 检测开播 `live_started`）；模拟新增作品后检查产生 `work:` 事件并创建 `collect` 子任务 #9；模拟新增一级评论后产生 `comment:` 事件并保存 1 条；直播重复检查不重复产生事件；把 `last_checked_at` 改旧后调度器自动创建 `subscription_run`（`trigger=schedule`）任务；离线房间旧游标 `live=true` 检查产生 `live_stopped` 事件。
- **本轮真实直播与弹幕**：抖音房间 `262145228438` 分别以 `SD1`（18 秒 4 段约 2.32MB，17 条弹幕）与 `FULL_HD1`（约 10 秒 2 段 7.64MB，16 条弹幕）录制成功，弹幕分类含 `chat/notice/stats`；快手在播房间 `3xzbrf7vijigxuk`（`STANDARD`，16 秒 3 段约 2.15MB，大小分段正常）录制不受游客弹幕 `result=2` 频控影响。
- **本轮大体量/断点/稳定性压测**：合成 500 根评论 × 12 条回复 = 6,500 条，含回复并发 6、表情/贴纸/图片入队，1.59 秒完成且 DB 计数一致；模拟回复中断后恢复不重复拉取页、不跳过根评论页，根评论 15 × (1+30)=465 条完整入库；账号批量 500 作品（并发 6）1.56 秒完成、0 失败、无残留断点。压测暴露并修复了 4 个边界 bug：回复判定完成条件未停止循环导致重复计数、最大评论数截断时最后一页未保留重拉游标、回复游标检查点滞后一页、评论长任务缺少周期心跳；同时抑制 httpx/httpcore 签名 URL 的 INFO 日志噪声，补充前端评论“部分完成/失败”状态徽章与说明。
- **直播按作者归档（08:38 复验）**：抖音房间 `262145228438` 新会话实际落盘 `recordings/douyin/农村人_7609539882386261041/262145228438/20261216_083807_87999/seg_*.ts`，会话 `record_dir` 与 `live_segments.path` 同步更新；含文件的历史旧版目录保持原样兼容，空旧目录自动迁移到作者分层。
- **自动化测试**：`python -m pytest -q` → `40 passed`（含评论边界回归测试，以及直播作者目录命名、会话目录持久化、历史目录兼容/空目录迁移测试；`node --check streamkeeper/static/assets/app.js` 与 `python -m compileall -q streamkeeper` 通过）。

完整实测过程、接口探测结论与偏差修正记录见 [docs/field-notes.md](docs/field-notes.md)。

## 已知限制

- **快手游客弹幕频控**：移动分享页 `byUser` 游客入口可获取弹幕 token，但存在 IP 级短窗频控（`result=2 操作太快了`，真实浏览器同 IP 也会跳滑块页）。触发后冷却时间取决于上游策略，项目采用指数冷却（最长 120s）、冷却期间禁止其它接口成功清空等级、风控事件记录，并保持直播录制不中断；高频重试同一 IP 会延长受限时间，建议长时间运行时为弹幕网关保留较长退避或在反向代理/多出口场景下分散请求。WS 协议解码以历史凭证样本与合成帧单测验证，当前最终测试 IP 冷却期内未完成一次新的端到端收包。
- **快手用户主页**：游客态直接访问 `/fw/user/{eid}` 可能返回空壳，需使用带 App 分享签名 query（`shareToken` 等）的完整链接；已用 `https://v.kuaishou.com/Jni2pYcb` 完整实测订阅基线与批量采集。
- **Hugging Face 真实上传**：用户提供的 token 经验证为 CNB 访问凭证，不是 HF 写权限令牌，真实账号上传未验证；Bucket 逻辑已用 FakeApi mock 覆盖测试，配置有效 `HF_TOKEN` 后即可启用。
- **快手评论媒体/贴纸**：规则标记 `comment_stickers=false`，以实际返回字段为准。
- **部署安全**：已内置访问密码保护（默认 `streamvault`，务必首次登录后修改）；对外暴露时仍建议在反向代理层启用 HTTPS，并为 SSE 关闭代理缓冲（`proxy_buffering off`）。

## 文档索引

- [docs/architecture.md](docs/architecture.md) — 分层架构、数据流、数据库设计、可靠性机制
- [docs/rules-and-adapters.md](docs/rules-and-adapters.md) — 规则字段、热更新、签名分离与新增平台指南
- [docs/api.md](docs/api.md) — REST/SSE 接口与示例
- [docs/field-notes.md](docs/field-notes.md) — 现网实测记录、踩坑与验证矩阵

## License

MIT