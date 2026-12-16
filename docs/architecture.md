# 架构设计

## 1. 设计目标与原则

流藏 StreamVault 的核心目标是：**平台易变部分与稳定业务部分解耦**，让平台规则、签名、解析可以在不改动业务服务与前端的前提下快速迭代。

- **规则驱动**：端点、限额、画质顺序、错误码、能力位、解析选择器放在 `streamkeeper/platforms/rules/*.json`。
- **签名为独立模块**：抖音 `signer.py`（`a_bogus`、`X-Bogus`、`signed_url`、`x-secsdk-web-signature`）与协议编解码 `proto.py` 不混入业务服务。
- **服务分层**：`api`（入参/出参）→ `services`（编排）→ `platforms`（适配器/协议）→ `db`（持久化）；`core` 提供错误、模型、限流与事件总线。
- **游客态优先**：身份管理与请求默认走匿名/游客态；登录态只作显式储备与能力补充。
- **可恢复**：任务、下载、直播会话、弹幕游标都持久化到 SQLite，可在断网、抖动、卡顿、下播、服务重启后恢复或续传。
- **前端零构建**：原生 ES Module 单页，静态文件由 FastAPI 直接托管；首屏主题预加载防闪烁。

## 2. 模块图与数据流

```text
┌──────────────────────────── 前端 static/ ────────────────────────────┐
│ index.html · app.css · app.js（hash 路由 / API 封装 / SSE / 骨架屏）   │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ REST /api/* + SSE /api/events
┌───────────────────────────────▼─────────────────────────────────────┐
│ api/app.py  FastAPI 路由层（校验、错误映射、静态与媒体响应）            │
└───────────────────────────────┬─────────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────────┐
│ services/runtime.py  Runtime 装配 + PlatformRegistry + 调度循环         │
│  ├─ TaskEngine        任务队列/调度/重试/暂停恢复/子任务                 │
│  ├─ CollectService    作品、评论、元数据导出、下载编排                    │
│  ├─ LiveManager       ffmpeg 录制、重连/卡顿/下播、弹幕轮询与游标         │
│  ├─ ResumableDownloader  Range 续传、暂停/恢复/取消/重试、资产登记        │
│  ├─ SubscriptionService  订阅基线、新作品去重、自动建任务                 │
│  └─ StorageService    HF Bucket 上传/同步/清单/恢复                     │
└──────────────┬────────────────────────────────┬─────────────────────┘
               │                                │
┌──────────────▼────────────────┐  ┌────────────▼─────────────────────┐
│ platforms/ 适配器与规则         │  │ db/ SQLite(WAL) + metadata JSON   │
│ · rule JSON → 热更新回调        │  │ · works/comments/downloads/tasks  │
│ · adapter → api → parser/proto │  │ · live_sessions/segments/danmaku  │
│ · signer（抖音）               │  │ · subscriptions/storage_objects   │
│ · guest_bootstrap（游客引导）   │  │ · platform_identities/rules/risk  │
└──────────────┬────────────────┘  └───────────────────────────────────┘
               │ 平台 HTTP/WS/SSE、CDN、FLV/HLS、protobuf
┌──────────────▼──────────────────────────────────────────────────────┐
│ 抖音 / 快手（后续按同一接口扩展）                                        │
└─────────────────────────────────────────────────────────────────────┘
```

### 关键数据流

1. **单作品采集**：`POST /api/collect` → 解析目标 → 创建 `collect` 任务 → TaskEngine 调度 → `CollectService.collect_work`：适配器抓取 → 规范化真实 `work_id` → `upsert_work` → 采集评论/回复（含媒体入队）→ 下载入队 → 等待下载（可断点续传）→ 写 `metadata/{platform}/{work_id}.json` 与评论 JSON/CSV → 事件总线 SSE 推送进度。
2. **批量采集**：支持最多 100 条链接；单条直接创建任务，多条逐条解析并返回成功/失败明细与 `task_ids`；`/api/collect` 对重复链接去重。
3. **直播录制**：`POST /api/live/start` 创建 `live_record` 任务 → `LiveManager` 进房获取多档流 → 选择画质（按规则 `qualities` 顺序）→ 以 10 秒分段写入 `.ts` 并入库 `live_segments` → 同步轮询弹幕接口，解码事件入库 `danmaku` 并持久化游标 → 前端 2 秒增量同步。
4. **订阅**：`scheduler` 周期（20 秒）检查到期订阅 → `SubscriptionService.run_task` → 拉取用户作品 → 首次仅写 `subscription_works` 基线；之后对新增作品创建子 `collect` 任务。
5. **HF 同步**：下载完成事件或手动 `POST /api/storage/sync` → 收集已完成下载、直播片段、元数据 JSON → `upload_file` 上传并更新 `storage_objects`。

## 3. 目录与职责

| 路径 | 职责 |
| --- | --- |
| `streamkeeper/config.py` | Pydantic Settings，环境变量与数据目录派生 |
| `streamkeeper/core/errors.py` | 统一错误类型、HTTP 状态与错误码 |
| `streamkeeper/core/models.py` | `WorkRecord`、`CommentRecord`、`LiveRoomRecord`、`MediaItem`、`ResolvedTarget`、安全文件名等 |
| `streamkeeper/core/rate_limit.py` | `AdaptiveRateLimiter`、`ConcurrencyGate`、`EventBus` |
| `streamkeeper/db/schema.sql` | 表结构、唯一约束、索引、外键 |
| `streamkeeper/db/database.py` | 异步 SQLite 访问层（写锁、WAL、JSON 字段编解码、业务查询） |
| `streamkeeper/platforms/rules.py` | 规则加载、深合并、校验、热更新、持久化、恢复内置、远端同步 |
| `streamkeeper/platforms/base.py` | 适配器公共分页模型与基类约定 |
| `streamkeeper/platforms/douyin/*` | 抖音游客引导、签名、HTTP 客户端、作品/评论/用户/直播/弹幕协议解析、适配器 |
| `streamkeeper/platforms/kuaishou/*` | 快手 H5 状态解析、评论/直播接口、适配器 |
| `streamkeeper/services/runtime.py` | 运行时装配、规则热更新重建适配器、调度循环、身份 API 支撑 |
| `streamkeeper/services/task_engine.py` | 任务调度、并发槽位、心跳/重试退避、动作请求 |
| `streamkeeper/services/collector.py` | 作品、评论、回复、评论媒体、元数据导出 |
| `streamkeeper/services/live.py` | ffmpeg 分段录制、断线/卡顿/下播恢复、弹幕轮询、片段转封装预览 |
| `streamkeeper/services/downloader.py` | Range 续传下载队列与资产登记 |
| `streamkeeper/services/subscriptions.py` | 订阅创建、检查、基线、新作品建任务 |
| `streamkeeper/services/storage.py` | HF Bucket 适配 |
| `streamkeeper/api/app.py` | REST、SSE、错误处理、媒体响应、静态文件托管 |
| `streamkeeper/static/*` | 原生前端单页 |

## 4. 平台适配层

每个适配器实现统一契约（以 `DouyinAdapter` / `KuaishouAdapter` 为例）：

- 身份与能力：`name`、`label`、`rules`、`capabilities()`；
- URL 解析：`match_url(url)`、`expand_url(url)`、`resolve(url)`；
- 作品：`fetch_work(target)`、`fetch_user_posts(account_key, cursor)`；
- 评论：`fetch_comment_page(work_id, cursor, root_comment_id=...)`；
- 直播：`fetch_live_room(room_key)`、`fetch_live_feed()`、`create_danmaku_poller(room)`（如支持）；
- 通用：`quality_plan(streams, requested)`（规则画质映射）。

**抖音适配器**要点：

- `guest_bootstrap.py`：无头 Chromium 访问页面，抽取 `ttwid`、`UIFID_TEMP`、`msToken` 等游客 Cookie 并缓存；`query/user` 绑定真实 `webid`。
- `api.py`：`DouyinClient` 负责签名 URL、游客/登录 Cookie 注入、身份校验、Argus/空响应时自动刷新游客身份并重试；直播请求注入 ticket-guard 等必要头。
- `signer.py`：纯算签名与工具（`signed_url`、`ABogus`、`XBogus`、`live_signature`、`sv_web_id` 等），与 HTTP 客户端解耦。
- `parser.py` / `proto.py`：作品、评论、用户、直播房间解析；直播弹幕 protobuf 解码为统一事件结构。

**快手适配器**要点：

- 从 H5 分享页 SSR 解析 `window.INIT_STATE` / `window.__INITIAL_STATE__`（容忍裸 `undefined`）。
- 评论走 `https://c.kuaishou.com/rest/wd/photo/comment/list?kpn=KUAISHOU&kpf=PC_WEB`。
- 短链 ID 与真实 `photoId` 不同：`CollectService` 入库前用 `record.work_id` 规范化，评论与本地目录统一使用真实 ID。
- 直播页解析 `liveroom.playList[0]` 的 FLV/HLS 多档流；直播弹幕（`kuaishou/danmaku.py`）实现了纯 Python protobuf 字段编解码、`CSWebEnterRoom` 进房帧、心跳帧、`SCWebFeedPush` 分类解码（chat/combo/like/gift/notice/social/stats/viewers），`KuaishouDanmakuPoller` 复用单条长连接并按窗口批处理事件。
- 快手游客弹幕凭证：移动端分享页（保留 `shareToken`；无分享链时跟随 `/u/{eid}` 跳转到 `livev.m.chenzhongtech.com/fw/live/...`）→ 向最终跳转域名 POST `byUser`（`kpn=GAME_ZONE`，最小 body：source/eid/shareMethod=card/clientType）→ `token / liveStreamId / webSocketAddresses`；`result=2` 表示 IP 短窗频控，抛带冷却的 `RiskControlError` 并记录风控事件。
- 抖音 App 直播分享链：`v.douyin.com` → `webcast.amemv.com/douyin/webcast/reflow/<room_id>`；适配器识别为 live 目标，`fetch_live_room` 解析 reflow 移动页中的 `owner.webRid` 得到对外直播间号后走 `live_enter`。

## 5. 数据库设计

主存储为 SQLite（WAL，`busy_timeout=30000`，外键开启），元数据同时导出 JSON，评论可导出 CSV。

**本地归档目录**

- 作品媒体：`data/media/{platform}/{作者昵称}_{作者稳定ID}/{文案摘要}_{work_id}/`，内含视频、`images/`、`cover.jpg`、`comments/` 等；文案摘要清理非法字符并截断至 40 字，空文案使用 `无标题`，末尾保留稳定 `work_id` 防止同名/同文案冲突；无稳定 ID 时退化为作者昵称，无作者信息时使用 `unknown_author`。
- 作品元数据：`data/metadata/{platform}/{作者昵称}_{作者稳定ID}/{文案摘要}_{work_id}.json`，目录与文件主名和媒体目录完全同构。
- 直播录制：`data/recordings/{platform}/{作者昵称}_{作者稳定ID}/{room_key}/{会话目录}/seg_*.ts`；首次拿到房间真实资料后创建会话目录并写入 `live_sessions.record_dir`，`anchor_id` 优先、缺失时退化到 `room_id`/`room_key`，无昵称时回退昵称到 `anchor_name`/`title`/`room_key`。同一直播间多次开播共享作者下的 `room_key` 目录、按会话时间子目录区分；历史含文件旧目录保持原样兼容，空旧目录自动迁移。
- 兼容策略：`works.local_dir` 已存在时优先沿用，旧版 `media/{platform}/{work_id}/` 与 `metadata/{platform}/{work_id}.json` 不受影响；新作品采用平台/作者/作品分层目录；`live_sessions.record_dir` 已存在旧版平铺录制目录且含录像文件时同样沿用。

| 表 | 作用与关键约束 |
| --- | --- |
| `schema_meta` / `settings` | 结构版本、运行时设置键值 |
| `platform_identities` | 平台 × 类型（guest/login）唯一，保存 Cookie JSON、状态、上次使用与冷却时间 |
| `platform_rules` | 平台规则版本、校验和、内容 JSON、来源（builtin/api/remote） |
| `authors` | 平台 × 作者唯一，账号信息与统计 |
| `works` | 平台 × 作品 ID 唯一；类型、作者、统计 JSON、媒体 JSON、`local_dir`、下载状态、评论状态与计数、来源、时间 |
| `comments` | 平台 × 评论 ID 唯一；`work_id`、`root_id`、`parent_id`、`level`、内容、表情 JSON、贴纸 URL、图片 JSON、点赞/回复数、IP、是否作者、原始 JSON；冲突更新时同步修正 `work_id` |
| `media_assets` | 已保存资产（路径、大小、SHA-256、状态），配合 `/api/media/asset/{id}` |
| `tasks` | 类型、平台、标题、状态、优先级、payload JSON、进度、尝试次数、父任务、调度时间、心跳、错误、结果 JSON、动作请求 |
| `task_logs` | 任务执行日志（级别、消息、数据 JSON） |
| `download_jobs` | 同一来源去重；目标与 `.part` 路径、状态、优先级、请求头 JSON、ETag/Last-Modified、已下载/总字节、校验和、父子任务关联 |
| `live_sessions` | 房间、标题、主播、请求/实际画质、流地址、状态、重连次数、错误、录制目录、弹幕游标与选项 JSON、起止时间 |
| `live_segments` | 会话下分段序号、路径、大小、格式、开始/结束时间 |
| `danmaku` | 会话 × 事件唯一；时间戳、用户、分类、文本、原始载荷 JSON、创建时间 |
| `subscriptions` | 平台 × 账号唯一；`kind`（user 账号作品 / work 作品评论 / live 直播间开播）、URL、头像、间隔、启用、选项 JSON、last_cursor 游标、上次检查/状态/错误、新增计数；旧库启动时自动 ALTER 加 kind |
| `subscription_works` | 订阅 × 作品唯一，记录是否首次基线、发现时间，用于去重与展示 |
| `monitor_events` | 订阅监测事件（开播/下播/新增作品/新增评论）；`UNIQUE(subscription_id,event_key)` 去重，payload JSON |
| `collect_checkpoints` | 采集断点（评论页/回复游标/已见 ID、账号批量已完成作品列表），按平台×对象×类型唯一，定期清理 14 天前 |
| `storage_objects` | 远端桶 × 路径唯一；本地路径、大小、SHA-256、状态（uploading/synced/error）、错误、同步时间 |
| `risk_events` | 平台、类型、消息、详情 JSON、时间 |

**为什么不是纯文本存储**：评论、弹幕需要高频并发写入与唯一去重，任务/下载需要条件更新（claim）、游标与断点；SQLite 用单文件提供事务与索引，同时导出 JSON 快照保证可迁移与可读性。

## 6. 可靠性与恢复机制

### 6.1 下载续传

- 文件名：`target + ".part"`；`existing = part.stat().st_size`；存在时发送 `Range: bytes=existing-` 与 `If-Range`（ETag 或 Last-Modified）。
- 服务端 `206`：校验 `Content-Range` 起点与本地偏移一致，追加写入；`200`：丢弃旧片段重新写入；`416` 且 `existing >= total` 直接完成，否则清理后重试。
- 每 0.45 秒刷新一次进度到 DB 并发布 `download.progress`；每 0.6 秒检查任务状态，支持流中暂停/取消。
- 流结束校验总长度；完成后 `os.replace` 原子落盘、登记 `media_assets`（小文件自动 SHA-256）、刷新作品下载状态。
- 失败策略：403/404/410 不重试；429/5xx/超时/传输异常按 `max_attempts` 退避重试；失败任务可经 `resume`/`retry` 重置尝试次数重新进入队列。
- 服务重启时，`downloader.start()` 将残留 `downloading` 重置为 `pending`，依托 `.part` + Range 自动续传。

### 6.2 直播录制与弹幕

- 分段：ffmpeg `-segment_time`（会话选项 `segment_seconds` 2–3600，默认 10）写入 `.ts`，命名 `seg_YYYYMMDD_HHMMSS_r{round:03d}_%03d.ts`；`LiveManager` 轮询新分段入库并更新大小/结束时间。
- 按大小切段：会话选项 `segment_max_mb`（>0 时换算 bytes）；监听循环约每 0.8s 检查本轮最新分段大小，达到上限优雅终止 ffmpeg 并返回 `rotate`，外层直接开启下一轮（round+1），发布 `live.segment_rotating / live.segment_rotated` 事件；**rotate 不累计重连次数、不进退避**，网络正常时无缝连续录。
- 断线/抖动：流读取或 ffmpeg 异常退出后进入 `reconnecting`，指数退避重连并重新进房获取最新可用流；已录分段保留。
- 卡顿自愈：持续监控分段大小，`live_stall_seconds`（默认 38 秒）无增长时主动重建录制管线。
- 在播检查：约 18 秒检查房间是否仍在播；短暂异常有宽限（平台规则 `live_offline_grace_s`），确认下播后优雅结束会话。
- 弹幕：抖音与快手长连接接收事件并按 `event_id` 去重入库，持久化游标（`live_sessions.options.danmaku_cursor`，每 4 秒落库）；重启后从游标续接；快手弹幕凭证失败时独立指数退避（RiskControl 5s×errors，上限 45s），不中断录制；前端 2 秒增量轮询，按分类与关键词筛选。
- 服务重启恢复：`LiveManager.recover_sessions()` 将未结束会话置为 `reconnecting` 并恢复录制；`TaskEngine.recover_stale_tasks()` 每 60 秒检查 running 且心跳超时（`TASK_STALE_SECONDS` 默认 7200）任务，取消旧协程并回退 pending（scheduled +10s）或达最大尝试置 failed；`live_record` 由直播管理器恢复，不走此路径。
- 维护循环：启动后每小时（`maintenance_interval=3600`，首次延迟 ≤60s）清理 30 天前任务日志、每订阅仅保留最近 200 条监测事件、14 天前采集断点、`metadata/exports` 下超过 1 天的 `.tmp`，执行 `PRAGMA optimize` 与 `wal_checkpoint(PASSIVE)`；结果与最近时间戳通过 `/api/system/status` 暴露。
- 预览：`/api/live/segments/{id}/preview` 通过 ffmpeg 将 `.ts` 转封装为临时 MP4（失败返回 415），供浏览器直接播放。

### 6.3 多任务调度

- 任务状态：`pending → running → completed / failed / cancelled / paused`。
- `TaskEngine` 循环 claim 可运行任务（优先级 + 计划时间），心跳更新；`live_record` 不占普通工作槽位；失败按指数退避重调度，最多 `max_attempts`。
- 大批量采集：`collect_comments` 支持 `reply_concurrency` 并发处理待回复根评论、逐页持久化 `pending/reply_progress/seen/cursor/roots_exhausted` 断点到 `collect_checkpoints`。进入耗时的二级回复处理前就先落盘下一页游标与本页已见根评论，取消/失败续采不会跳过根评论页；回复游标在每页处理后先推进再落盘，断点恢复不重复拉取旧页；`max_comments` 截断当前页时保留本页游标，调大上限续采可找回本页剩余根评论。平台 `total` 在抖音包含二级回复，不用于一级分页完成判定；完成状态以根评论分页走完为准，入库数以 SQLite 唯一计数为准，结果返回 `partial_reasons / incomplete_replies / truncated`。平台声明回复数多于实际返回且接口明确结束时记为 `partial` 终态并清理断点，不在同轮/下次无限重试；用户配置单根回复上限记为截断非可续状态。回复循环显式以 `finished` 结束，避免接口重复返回同一页导致 `got` 虚高；评论/回复采集每 5 秒刷新任务心跳，长任务不被看门狗误回收。`collect` 账号批量支持 `work_concurrency` 并发与已完成作品断点跳过，所有下载最后统一等待并汇总。
- 动作接口：`pause / resume / cancel / retry`；任务暂停/取消会联动下载任务（`cancel_task_jobs`），恢复会重新入队。
- 事件总线 `EventBus` 将进度、日志、完成、直播重连、规则更新、风控事件推给 SSE 订阅者，同时保留近期事件历史。
- 监测订阅：`subscription_run` 按订阅 kind 分派到 `_check_user / _check_work / _check_live`；live 检测离线→在播转换时自动创建 `live_record` 子任务（`parent_id=检查任务`），重复轮询复用进行中任务；work 按已见评论 ID 游标检测新增一级评论并抓取二级回复，事件写入 `monitor_events`。

### 6.4 风控限流

- 每平台 `AdaptiveRateLimiter`：令牌桶（`rate_per_second` / `burst`）+ 最小间隔 + 随机抖动；连续失败达到阈值或收到风控信号时进入指数冷却（上限 120 秒，支持 `retry_after`）；冷却结束后半开恢复。
- 状态持久化：`export_state/import_state` 将冷却剩余秒、等级、最后错误写入 `settings.ratelimit_state`（启动恢复、每 30s 持久化），重启不丢冷却；冷却期内其它接口 `success()` 不会清零风控等级，避免反复最低冷却重试加重上游风控。
- 响应缓存：`AsyncTTLCache` 对作品页 600s、用户页 300s、直播页 12s、短链展开 1800s 做 TTL 缓存与 single-flight 合并，同 key 并发只发一次上游请求，异常传播给等待者并清理 in-flight。
- 并发闸门：`ConcurrencyGate` 按平台限制 API 并发；下载走独立连接池与队列（httpx `max_connections=16, max_keepalive_connections=8`）。
- 平台错误码与风控码映射在规则 `error_codes` 中；风控事件写入 `risk_events` 并在前端展示冷却剩余与统计；`/api/system/status` 提供限流快照与缓存统计。

## 7. 前端设计

- **访问安全**：`app.js` 启动先请求 `/api/auth/status`，未认证渲染全屏登录门（`renderLogin`，支持明暗主题、错误反馈、提交 loading）；所有 API 统一处理 401 `AUTH_REQUIRED` 回退登录门；登录后侧栏底部显示退出登录，设置页“访问安全”卡片支持修改密码；会话 Cookie `sv_session` HttpOnly + SameSite=Lax，默认 7 天。
- **路由**：hash 路由，9 个页面；移动端底部导航 + “更多”面板承载其余页面。
- **主题**：`static/index.html` 内联脚本在首屏前读取 `localStorage['sv-theme']` 并设置 `data-theme`，避免闪白；支持自动（跟随系统）/浅色/暗夜。
- **性能**：零构建、无框架运行时；CSS 变量主题；`loading="lazy"` 图片；骨架屏占位；SSE 增量刷新；列表与详情按需拉取。
- **交互细节**：作品搜索保留输入焦点与光标；抽屉/弹窗 ESC 关闭；通用封面 fallback 分层避免遮挡；自定义开关样式；移动端隐藏重复主题按钮、处理安全区。
- **错误处理**：统一 API 错误解析、Toast 提示、确认弹窗、空态与重试按钮；SSE 断线自动重连。

## 8. 扩展新平台

1. 在 `platforms/rules/` 新增 `<platform>.json`（至少包含 `platform/version/endpoints/limits/capabilities`）。
2. 在 `platforms/<platform>/` 实现 `adapter.py`、`api.py`、`parser.py`（需要签名/协议时独立 `signer.py` / `proto.py`）。
3. 在 `services/runtime.py` 的 `ADAPTER_CLASSES` 注册适配器类。
4. 前端无需改动即可通过规则能力位与通用接口展示；如需平台专属标签，扩展 `PLATFORM_NAME`。
5. 补充规则校验、解析与适配器测试，并用现网样本实测各入口。

详细规则字段与示例见 [rules-and-adapters.md](rules-and-adapters.md)。

## 9. 部署建议

- 单机直接 `python -m streamkeeper` 即可；生产可用 systemd / Docker 托管，数据目录挂载持久卷。
- 已内置访问密码保护（PBKDF2 + HMAC HttpOnly Cookie；默认密码 `streamvault`，首次登录后务必修改；`STREAMKEEPER_AUTH_ENABLED=false` 可关闭）。对外暴露仍建议反向代理（Nginx/Caddy）启用 HTTPS，仅监听内网/本机。
- 反代需关闭 SSE 缓冲：`proxy_buffering off; proxy_read_timeout 3600s;`，并允许大文件响应。
- 直播录制依赖 ffmpeg；容器中需包含 ffmpeg/ffprobe 与中文字体（若需要浏览器引导）；Playwright Chromium 需与系统库匹配。