# 现网实测与调研记录

日期：2026-12-16　环境：Linux 云主机，Python 3.12，Chromium `/usr/local/bin/chromium`，ffmpeg 4.4.2 / ffprobe，`huggingface_hub 2.7.0`，playwright 无头 Chromium。

原则：参考项目（`cv-cat/catbus`、`xhynice/DouyinSpace`、`xhynice/douyin-tool-cloudflare`、`xhynice/DouyinBarrage`）只作为机制与接口线索；**签名、接口入参、游客态可行性、直播流与弹幕分类均以本机现网多轮探测和最终服务层全链路实测为准**。参考仓库保留在调研目录，不进入交付项目。

## 1. 参考项目吸收与修正结论

- **catbus**：借鉴“规则/签名/协议分离”和抖音 `a_bogus` 纯算签名思路。实测发现仅凭部分项目的参数组合会在现网返回空响应或校验失败，因此本项目通过无头浏览器引导游客身份并缓存 `ttwid` / `UIFID_TEMP` 等 Cookie，对签名请求做真实 `webid` 绑定与空响应自动刷新重试，而不是盲信注释中的参数列表。
- **DouyinSpace / douyin-tool-cloudflare**：借鉴直播多画质选择与游客态请求头（ticket-guard、live Cookie 注入）思路；实际以抖音直播进房与 `im/fetch` 响应验证流列表、画质命名与弹幕 protobuf 方法映射。
- **DouyinBarrage**：借鉴弹幕方法分类与事件归一化；实测发现现网弹幕并不止“聊天/礼物/点赞/进房”，还包含 `viewers / stats / notice / social / control` 等类别，因此弹幕分类表与前端筛选条按实测结果扩展，而不是沿用参考项目的窄分类集合。

## 2. 抖音实测

### 2.1 游客身份与签名

- `guest_bootstrap.py` 用无头 Chromium 打开页面获取游客 Cookie 并写入 SQLite；`query/user` 绑定真实 `webid`。
- 签名请求遇空响应 / 反爬校验失败时自动刷新游客身份并重试。签名器由 `tests/test_signer.py` 覆盖稳定性、URL 规范化与身份标识函数。

### 2.2 单作品全链路（服务层 + API）

样本：作品 `7716965554133877631`（视频，作者“张全蛋。”），通过 `POST /api/collect` 单条采集，开启下载、评论、回复与评论媒体下载。

结果：

- 任务状态 `completed`，进度 100%；日志显示作品入库、评论采集完成、下载阶段结束。
- 下载 6 个资产全部完成，共 `7,017,973` 字节：720p 视频约 2.8MB、封面、4 个评论贴纸 GIF（`/api/media/asset/{id}` 可内联访问，作品抽屉截图可正常显示）。
- 评论入库 19 条（2 个一级评论 + 回复，平台总数 300）；元数据 JSON 落盘。
- 实测发现二级回复未按 `max_replies_per_comment` 截断的 bug，已修复为 `need = min(max_replies, root.reply_count) - got` 并对超额回复切片；随后用快手样本复测 `max_replies_per_comment=1` 生效（每个根评论仅入库 1 条回复）。

### 2.3 直播录制、弹幕与预览

样本：抖音房间 `707064962216`（主播“老班长宝哥”，标题“这多人咋回事”），直播推荐返回 11 个房间，该房间 5 档流（超清/高清/标清/流畅/default）。

执行 `POST /api/live/start`（`quality=best`，`record=true`，`danmaku=true`）：

- 任务创建后约 2 秒创建会话；实际画质 `FULL_HD1`（hls），约 15 秒生成首段，20 秒时 2 段共 `8,871,312` 字节；约 1 分钟归档录像约 9.9MB。
- 原生 `.ts` 片段入库 `live_segments`；`/api/live/segments/{id}/preview` 返回 HTTP 200、`video/mp4`（约 2.79MB），浏览器 `<video>` `readyState=4`、`videoWidth=1080` 正常播放并可拖动。
- 弹幕约 20 秒入库 60 条；分类计数实测：`chat 15, enter 23, like 5, notice 1, social 3, stats 7, viewers 6`（`proto.py` 另支持 `gift`、`control` 等）。
- 手动停止后会话 `stopped`，任务 `completed` 100%，日志包含画质与流类型。
- 依据实测分类扩展了前端 `CATEGORY_ORDER` 与名称映射（分享/在线/数据/公告/控制等），弹幕筛选 chips 与数据一致（最终会话共 63 条，在线分类筛选后 7 条）。

## 3. 快手实测

### 3.1 公开作品与评论

样本：短链 `https://www.kuaishou.com/short-video/3xmy6jghjywn8dq`，H5 SSR 返回真实 `photoId=5259923052565676944`；视频 2 条 CDN 流；直播房间 `xh103052` 有 5 档流，直播首页返回 3 个房间。

适配器层曾实测评论 39 条（平台总数 4559），某根评论回复 3 条（平台总数 325）。

服务层全链路复测（不下载媒体）：

- 任务 `completed`，作品以真实 ID `5259923052565676944` 入库，评论 3 个一级 + 3 条二级回复（`max_replies_per_comment=1`）。
- 实测暴露两个 bug 并已修复：
  1. 采集结果使用短链 ID 入库/查评论，导致作品已入库但元数据阶段报“作品尚未入库”、评论树为空 → `CollectService.collect_work` 改为使用 `record.work_id` 作为规范 ID，后续入库、评论、目录、元数据统一使用真实 ID。
  2. `comments` 表冲突更新未覆盖 `work_id`，旧归属评论冲突时仍留在旧 ID → `ON CONFLICT(platform,comment_id)` 增加 `work_id=excluded.work_id`；复测评论计数 4（2 一级 + 2 回复）与评论树一致。
- 评论接口为 `POST https://c.kuaishou.com/rest/wd/photo/comment/list?kpn=KUAISHOU&kpf=PC_WEB`。

### 3.2 快手限制（实测结论）

- **游客弹幕**：`websocketinfo` 请求被滑块/验证码拦截，无法稳定获取游客弹幕连接；规则显式标注 `capabilities.danmaku=false`、`danmaku_guest=false`、`danmaku_requires_login=true`，`fetch_live_room` 返回 `danmaku_available=false` 与降级说明，前端禁用弹幕开关并展示提示。登录态快手弹幕协议尚未实现，登录 Cookie 目前只作为凭证储备。
- **用户主页**：直接访问纯 `eid`（如 `3x5ki5u6gzhp7nq`）页面为空壳，`/rest/wd/user/profile` 返回 `2001 antispam need captcha`；只有携带 App 分享签名 query（`shareToken` 等）时可能有 SSR。未取得可用的签名分享链接样本，因此快手订阅/用户作品采集未做端到端成功实测；UI 与文档已如实说明必须使用完整 App 分享链接。

## 4. 订阅、规则与存储

### 4.1 订阅（抖音）

- 首次创建时把完整主页 URL 传给用户作品接口，导致上游返回 `status_code 5`。修复：抖音用户作品接口仅接受 `sec_uid`，创建与后续检查均取 `account_key`；快手保留完整分享 URL。
- 复测：创建“张全蛋。”订阅成功，手动检查任务 `completed`，拉取 18 条作品写入基线，结果 `new_ids` 包含 18 个 ID，首次不创建历史下载任务；UI 订阅页显示最近作品与上次检查时间。

### 4.2 规则热更新

- 对运行中的服务执行 `PUT /api/rules/douyin?replace=false` 修改 `limits.comment_page_size=33`：返回 `changed=true`，`GET /api/rules` 中来源从 `builtin` 变为 `api`、校验和变化；适配器与限流在运行时重建。
- 执行 `POST /api/rules/douyin/reload` 后该限额恢复默认值，来源回到 `builtin`。
- 自动化测试另外覆盖：规则深合并、校验失败、持久化覆盖在新实例加载、远端 HTTP 规则同步、无效规则报错与无变化判定。

### 4.3 Hugging Face Bucket

- 当前环境没有真实写权限令牌，无法验证真实账号上传。已实现基于 `huggingface_hub` Bucket API 的 `status / bucket_info / upload_file / sync_paths / sync_all / list_objects / remote_tree / download_file / auto_sync_completed`。
- 未配置桶或令牌时 API 返回明确错误；用 `FakeApi` mock 验证了上传、远端清单、恢复下载、失败状态落库与事件发布；`sync_all` 仅同步缺失文件。

## 5. 下载续传与数据库测试

- 本地支持 Range 的 HTTP 服务 + 真实 `ResumableDownloader` 测试：2MB 文件下载到部分后暂停 → `.part` 文件保留；恢复后服务端收到 `Range: bytes=<暂停时大小>-`，最终文件 SHA-256 与原文件一致，`.part` 被原子替换，`media_assets` 登记为 `saved`。
- 测试过程中观察到暂停状态先落库、流式任务最迟在下一次 0.6 秒状态检查时停止写入，因此暂停瞬间 `.part` 大小可能略大于首次记录值；续传按实际文件大小偏移，数据正确。
- 404 源地址不重试直接 `failed`，`resume` 可重置 `attempts=0` 重新入队。
- 数据库测试覆盖：评论冲突迁移 `work_id`、评论树、下载队列 claim/暂停/恢复、任务 pause/resume/cancel/retry、弹幕去重与分类/搜索查询、订阅作品去重、作品 ID 规范化、评论严格截断。

## 6. 前端验收

最终版本（1440×900 桌面与 390×844 移动、明暗主题）用 Playwright 复验，无 `pageerror` 与 console error，移动端 `scrollWidth - innerWidth = 0`：

- 总览浅色/暗色正常，图表统计卡片、最近内容布局正常。
- 作品库 2 张真实卡片：快手作品显示 17.6万赞 / 4559 评论，抖音作品显示 3341 赞 / 300 评论（修复统计字段映射后复验）；封面图片 `naturalWidth > 0`，fallback 不遮挡。
- 作品抽屉正常加载媒体资产、评论与导出操作。
- 任务中心 8 个任务；任务抽屉标题、状态、进度、日志、结果 JSON 与直播入口正确渲染（此前测试选择器多元素匹配问题已修正）。
- 直播页“全部”筛选显示已停止会话；详情页 2 个片段、63 条弹幕、12 个分类 chips（聊天/礼物/点赞/进房/关注/分享/在线/数据/公告/控制/系统/其他）、分类“在线”筛选 7 条、片段视频预览实际播放。
- 移动端：顶栏操作区隐藏（无重复主题按钮），底部导航显示；直播/采集弹窗自定义开关 `.track` 可见（34×20）；设置页主题选项位于页面主体；暗色与浅色截图正常。
- 订阅页、规则编辑器、身份与风控、云存储、设置页均通过页面加载与交互检查。

## 7. 自动化与验证矩阵

| 项目 | 方式 | 结果 |
| --- | --- | --- |
| 单元/集成测试 | `python -m pytest -q` | 40 passed |
| 签名 | ABogus 固定时钟/随机稳定、URL 参数规范化、身份工具 | 通过 |
| 限流 | 令牌桶 burst、节流等待、风控冷却、成功恢复 | 通过 |
| 规则 | 热更新、持久化、恢复默认、远端同步、校验 | 通过 |
| 下载 | Range 暂停/续传、哈希校验、404 不重试、重试入口 | 通过 |
| 采集 | 评论上限截断、真实 work_id 规范化、元数据 | 通过 |
| HF 存储 | 未配置报错、URL、mock 上传/清单/恢复/失败落库 | 通过（无真实令牌） |
| 抖音现网 | 单作品全链路（含下载/评论/贴纸）、直播多画质录制、弹幕分类、片段预览、订阅基线 | 通过 |
| 快手现网 | 作品、评论/回复、直播房间进入与多档流解析、游客弹幕降级提示；用户主页需分享签名 | 部分通过（见限制） |
| 规则 API 热更新 | 现网服务 PUT/GET/reload | 通过 |
| 前端 | Playwright 桌面/移动、明暗、抽屉/弹窗/筛选/预览 | 通过 |

## 8. 本轮新增实测（2026-12-16 07:25–07:36 CST，测试服务 8011）

### 8.1 访问密码与前端登录门

- 真实浏览器打开 `http://127.0.0.1:8011/`：未登录显示全屏登录页，默认密码提示与明暗主题按钮可见。
- 输入错误密码 → 页面提示“访问密码不正确”；输入默认密码 `streamvault` → 进入工作台 `#/overview`，侧栏底部出现“退出登录”，顶部显示“流藏 StreamVault v1.0 · 密码保护”。
- curl：`/api/auth/status` 匿名 200；`/api/overview` 匿名 401；错误密码 401 `BAD_PASSWORD`；连续失败 5 次返回 429 `AUTH_LOCKED` + `Retry-After`；登录后 `/api/overview`、`/api/settings`、`/api/system/status` 均 200；重启后旧 cookie 仍有效（secret 持久化）。
- 截取登录后浅色桌面总览 `docs/screenshots/overview-light.png` 与订阅监测页 `docs/screenshots/subscriptions-light.png`。

### 8.2 快手真实分享链全链路

- 图文作品 `https://v.kuaishou.com/JohLVSZp` → 真实作品 ID `5255982458694010725`，标题 `#抽象一下#没想到吧#满级人类#请求官方给我点流量`，作者 `舒克（收藏家）`，`work_type=image`。任务 #1 completed：8 张 atlas `.webp` 原图 + 1 张 cover 全部下载（9/9，failed=0），一级评论 6 条全部入库（status=completed，total=6），媒体落盘 `media/kuaishou/5255982458694010725/images/01..08.webp` + `cover.jpg`。
- 用户主页 `https://v.kuaishou.com/Jni2pYcb` → 用户 `iiiuuu34666999` 昵称 `艾酪尤!`（首次解析时页面标题显示 `小笼包^`，订阅检查刷新为作者昵称），保留完整 shareToken query。创建 user 订阅成功，首次检查拉取 15 条作品入 `subscription_works` 并建立基线；手动账号批量 `max_works=2, work_concurrency=2` 任务 #4 completed 2/2，返回作者 22,419 粉丝/88 作品等资料。
- 快手直播分享链 `Jn2lEi2y`（`3xmvqgfihanjr6k`）与 `JTSDAPUX`（`o4131025h`）解析为 live 目标；发现接口返回当前在播房间，录制使用真实在播 `3xizjcqjn77cka2`（青帝）。

### 8.3 多类型订阅

- work 订阅（快手图文作品）：首次检查建立 6 条一级评论基线（`new_count=0`，任务 #3）；直接从 SQLite 删除 `last_cursor.seen` 中 1 个已见评论 ID 模拟新增后触发检查，任务 #12 completed `new_count=1, saved=1`，`monitor_events` 写入事件 `comment:1204179786658`（标题 `冷心绪：关我必回，我是美女收藏家：冷心绪`），`/api/subscriptions/2/events` 可查。
- live 订阅（`https://live.kuaishou.com/u/3xizjcqjn77cka2`）：创建时通过真实房间解析到主播 `青帝`；检查检测到在播，写入 `live_started:9N3JHxgvK-0:...` 事件并自动创建 `live_record` 任务 #9（`parent_id=8`，payload 带 quality=STANDARD、segment_seconds=5、segment_max_mb=1、danmaku=false），任务实际开始录制；第二次轮询任务 #10 返回 `created_task=None, events=[]`，不重复建任务。手动停止旧录制后再次检查（任务 #15，`was_live=true` 且无活跃录制任务），补建录制任务 #16 并正常开录，验证了任务丢失/失败/重启后仍能自动补建；随后手动停止该会话。

### 8.4 长直播分段（大小 + 时长）

- 会话 #4（订阅任务 #9，`segment_seconds=5, segment_max_mb=1, danmaku=false`）：持续录制 10 段约 4.09MB，文件 `seg_20261216_073449_r001_016.ts ...`；手动停止后会话 stopped、reconnect_count=0。
- 会话 #5（手动任务 #11，`segment_seconds=30, segment_max_mb=1, quality=STANDARD`）：约 20 秒内自动轮转 r001→r004（每片达到 1,048,576 字节即结束本轮，日志“单文件达到大小上限，切换新分段继续录制（seg_... 已达 1048576 字节（上限 1048576））”），`reconnect_count=0`，无退避；停止后磁盘文件最终包含尾帧约 1.02–1.16MB。验证了 rotate 不累计重连且不断流。
- 早前不加大小上限、`segment_seconds=5/6` 会话也连续输出 5–10 个 `.ts` 文件（约每 5–6 秒一片），重连计数 0。

### 8.5 抖音直播分享链

- 问题：`https://v.douyin.com/ZQd7kmqqTIU/` 之前报 `UNSUPPORTED_URL`。
- 探测：短链 302 → `https://webcast.amemv.com/douyin/webcast/reflow/7719002874805488411?...`；桌面 UA GET 返回 404，移动 iPhone UA GET 返回 200 HTML（82KB）。页面 RSC 流式 JSON 内含 `"owner":{"nickname":"啵酱（东东电竞）",...}`、`"webRid":"511980830409"`、`"roomIdStr":"7719002874805488411"`。
- 修复：`DouyinAdapter.match_url` 识别 `webcast.amemv.com` 与 `/reflow/<digits>`；新增 `DouyinClient.resolve_live_web_rid()` 移动 UA 获取 reflow 页并正则解析 `webRid`（缓存 TTL live=12s/默认 300s）；`fetch_live_room` 对 reflow URL/长 room_id 自动转换 web_rid 后调用 `live_enter`。修复后 `/api/parse` 返回 `platform=douyin, kind=live, target_id=7719002874805488411`。

### 8.6 快手游客弹幕与频控实测

- 参考 `douyin-tool-cloudflare` README 的结论是旧 `websocketinfo` 游客固定 result 2；`UniBarrage/kuaishou` 与移动 H5 实测显示存在另一条游客路径：移动分享页 `byUser` → token/liveStreamId/webSocketAddresses。
- 此前探测脚本以游客随机 `did` 访问 `https://live.kuaishou.com/u/UU293695300` 跟随跳转，再向最终 host POST `byUser` 成功取得 `result=1`、192 字符 token、`liveStreamId=CY-mpw9-l-c`、`wss://livejs-ws.kuaishou.cn/group4`（样本 `/tmp/ks_byuser.json`，历史房间当时 living=false）。真实移动浏览器抓包显示前端请求为 `livev.m.chenzhongtech.com/rest/k/live/byUser?kpn=GAME_ZONE&kpf=OUTSIDE_IOS_H5&captchaToken=&__NS_hxfalcon=...&caver=2`，body 最小字段 `{source:6,eid,shareMethod:"card",clientType:"WEB_OUTSIDE_SHARE_H5",efid,timestamp,shareObjectId}`，不依赖登录 Cookie（带 JS 生成的 hxfalcon 防刷参数，但历史无签名的最小 POST 也曾成功）。
- 本轮实现并修复：`kuaishou/danmaku.py` 纯 Python protobuf 控制帧/进房帧/心跳/分类解码；`api.py` 对齐最终跳转 host 与最小 body；修复了 `MUA` 未定义导致弹幕循环异常；`parser.py` 按规则 `capabilities.danmaku/danmaku_guest` 输出 `danmaku_available=True`（旧硬编码 false 导致降级不采集）。`AdaptiveRateLimiter.success` 冷却期内不再清零风控等级，避免其它页面请求把弹幕冷却打回 2 秒。
- 频控边界：连续多轮实测后当前 IP 的 byUser 返回 `{"result":2,"error_msg":"操作太快了，请稍微休息一下"}`，且真实移动浏览器打开直播间同样 result 2 并跳 `captcha.zt.kuaishou.com` 滑块页，确认是 IP 短窗频控而非缺签名/缺登录。停止弹幕后当前未恢复；采用指数冷却（2/4/8…最高 120s）+ 直播弹幕循环额外 5s×errors（上限 45s）退避，失败仅告警不中断录制。最终冷却窗口内未完成一次新的 WS 端到端收包；弹幕解码器用合成帧单测覆盖 chat/combo/like/gift/notice/share/stats/viewers 分类与重复统计抑制。

### 8.7 自动化测试

- 新增 `tests/test_auth.py`（PBKDF2 校验、默认密码登录、token 签名/过期/篡改、改密轮换 secret 使旧会话失效、重启恢复、5 次失败锁定与 IP 隔离）；`tests/test_cache.py`（TTL 命中/过期、single-flight 8 并发只调用 1 次 loader、异常传播与清理）；`tests/test_rate_limit_state.py`（冷却期内 success 不清等级、export/import 状态恢复）；`tests/test_danmaku.py`（进房/心跳帧 envelope、feed 分类与 event_id、gift 连击乘数、stats 去重、watching）；`tests/test_monitor_migration.py`（旧 SQLite 无 kind 列自动迁移、创建 work 订阅、monitor_events 去重、collect_checkpoints 存取删、抖音 reflow URL 识别）。
- `python -m pytest -q` → 30 passed（当轮）；后续补充评论边界测试见第 10 节、直播目录测试见第 11 节，当前全量 40 passed；`node --check streamkeeper/static/assets/app.js`、`python -m compileall -q streamkeeper` 通过。

## 9. 后续待办

- 待当前 IP 快手弹幕频控解除后，用真实在播房间补一次 `KuaishouDanmakuPoller` 端到端收包与 `danmaku` 表入库验收（协议与解码已有单测，凭证链路已有历史成功样本）。
- 配置真实 Hugging Face 写权限令牌做一次真实上传/恢复验证（当前仅有 mock 测试；用户提供的 token 经验证为 CNB 访问凭证，HF whoami 返回 401）。
- 持续观察抖音/快手页面结构与风控策略变化，优先通过规则 JSON 热更新端点/限额/能力位，再更新签名与协议模块。
- 对直播长时间录制做 1 小时以上稳定性压测，观察分段轮转、磁盘占用与重连日志。

## 9. 本地目录分层补充

- 新作品落盘目录调整为 `media/{platform}/{作者昵称}_{稳定ID}/{文案摘要}_{work_id}/`，元数据同步调整为 `metadata/{platform}/{作者昵称}_{稳定ID}/{文案摘要}_{work_id}.json`。
- 直播录制目录最初为 `recordings/{platform}/{room_key}/{会话目录}/`；2026-12-16 08:38 起改为与作品一致的作者分层：`recordings/{platform}/{作者昵称}_{稳定作者ID}/{room_key}/{会话目录}/`，已有含录像文件的旧目录继续沿用数据库 `record_dir`，不迁移不破坏文件。
- 已有作品优先沿用 `works.local_dir`，旧版平铺目录可继续读取/下载/导出，不会因升级丢失文件。
- 新增 `test_work_dir_separates_platform_and_author` 覆盖同名作者不同 ID、跨平台隔离与无作者兜底；后追加作品目录名规则：`{文案摘要}_{work_id}`，标点转空格、emoji/路径非法字符清理、摘要限 40 字、空文案回退 `无标题`，元数据目录镜像媒体目录；`test_work_folder_name_uses_safe_title_and_stable_id` 覆盖碰撞与清理；全量测试 31 passed。

## 10. 全面实测 QA 轮：采集/订阅/直播/大批量与边界修复（2026-12-16 08:00–08:55 CST）

测试环境使用全新数据目录 `/tmp/sv_qa2` 与端口 `8012`（前一轮 `/tmp/sv_qa` 的采集/下载/直播录制数据保留），每轮修改后重启进程验证持久化与自动恢复。

### 10.1 真实作品与评论复测

- 抖音视频 `https://v.douyin.com/wJEkLbKg-Ug/`（`7718642300533259962`）：约 12 秒完成，视频+封面 2/2 下载；评论 12 一级 + 10 回复 = 22 条，平台 total=22，修复后 `comments.status=completed`、`partial_reasons=[]`。
- 抖音图文 `https://v.douyin.com/MJ_Uy6BjG6U/`（`7718782337811700211`）：平台 total 实测在 79/80 间变化且包含二级回复；实际入库 20 一级 + 44 回复 = 64 条。根评论 `7719405098073359167` 声明 `reply_count=1`，但接口直接返回无更多回复。初次实现误判 `partial` 且同一轮重复处理该根评论；修复后重跑结果 `{count:64, roots:20, total:80, status:"partial", partial_reasons:["1 个根评论回复返回不足"], incomplete_replies:1, truncated:false}`，日志仅一次“二级回复不足 0/1”，SQLite `collect_checkpoints` 无残留；重复采集幂等仍为 64 条。
- 快手图文 `https://v.kuaishou.com/JohLVSZp`（`5255982458694010725`，作者 `舒克（收藏家）`）：8 图 + 封面下载 9/9，评论 6 条 completed；媒体目录 `media/kuaishou/舒克收藏家_4759727276/抽象一下 没想到吧 满级人类 请求官方给我点流量_5255982458694010725`。
- 快手真实账号 `https://v.kuaishou.com/Jni2pYcb`（页面/作者资料在 `艾酪尤!` 与 `小笼包^` 间变化，`author_id=860335960`，22,419 粉丝/88 作品）：`max_works=15, work_concurrency=4, download=false, include_comments=false` 任务 completed 15/15、0 失败、约 11 秒；未触发额外风控。

### 10.2 三类订阅与调度器

- 三类订阅首次基线均成功：user 检查 15 条作品 `new_count=0`；work 检查 6 条一级评论基线；live 订阅抖音 `https://live.douyin.com/262145228438` 首次检测在播 `live_started`（`new_count=1`，`created_task=null`，`auto_record=false`），重复检查 `new_count=0, events=[]`。
- 模拟账号新增作品（删除 `subscription_works` 一条）：检查 `new_count=1`，写入 `work:5190680268736048421` 事件并自动创建 collect 子任务 #9；子任务 completed，作品以 `小笼包_860335960/..._5190680268736048421` 入库，按订阅选项不采评论/不下载。
- 模拟新增一级评论（移除 `last_cursor.seen` 第一个/最新 ID）：检查 `new_count=1, saved=1`，写入 `comment:1204179786658` 事件并更新游标。注意若移除的是游标末尾的“旧评论”，由于按平台顺序遇到首个已见根评论即停止（只关注最新增量），不会被识别为新增，这是预期性能策略。
- 模拟下播（离线房间 `3xmvqgfihanjr6k` 设置旧游标 `live=true`）：检查返回 `live=false`，写入 `live_stopped` 事件。
- 将 `last_checked_at` 调旧后等待一个调度周期：调度器自动创建 `subscription_run` 任务 #11/#12（`trigger=schedule`），无需手动触发且无重复排队；到期判定与 `active` 去重正常工作。

### 10.3 真实直播录制、画质与弹幕

- 抖音房间 `262145228438`（农村人，标题“老百姓的好日子来了”）：`SD1` 约 18 秒 4 段约 2.32MB，弹幕 17 条（chat=11, notice=1, stats=5）；`FULL_HD1` 约 10 秒 2 段共 7,640,132 字节、弹幕 16 条；日志文案为“开始录制：老百姓的好日子来了 | 画质 超清（FULL_HD1/hls）| 分段 10s / 不限制单文件大小”，停止后会话 stopped。之前空标题会覆盖已有会话标题的问题已修复为 `room.title or session.title`。
- 快手真实在播房间 `3xzbrf7vijigxuk`（暗区雨嫣（虚拟），`room_id=uTsJA8GT9eo`）：`STANDARD` 16 秒 3 段约 2.15MB；游客 `byUser` 返回 `result=2` 频控、弹幕 0 条，录制正常完成、停止正常；不继续频繁触发以免延长 IP 冷却。
- 订阅 live 自动录制（`/tmp/sv_qa` 旧一轮代码）：检查在播后创建 live_record 任务并录出 4 段约 2.09MB，随后自动检测下播，会话 `offline`、事件 `live_started`；首次创建日志误打印“仍在播补建”已改为“已创建直播录制任务 #N”，仅 `was_live is True` 才补建。

### 10.4 大批量合成压测与断点/边界修复

- 评论压测（`/tmp/sv_load_test.py` 临时脚本，FakeAdapter + 真实 SQLite/CollectService）：500 根评论 × 12 条回复 = 6,500 条，回复每页 10 条、并发 6、含表情/贴纸/图片入队，耗时 1.59 秒，状态 completed、`result.count = DB COUNT(*) = 6500`、59 个评论媒体入队。
- 断点压测：15 根评论（每页 5）× 每根 30 回复（每页 10）；在 `r0` 回复页 `c:10` 注入 CancelledError。取消后断点为 `cursor=p:5, seen=5, pending=r0..r4, roots_exhausted=False, r0.reply_progress={cursor:"c:10", got:10}`，库内 25 条；恢复后只请求根评论 `p:5`、`r0` 从 `c:10` 继续（未重拉 `c:0`），最终 465 条 completed。
- 账号批量压测：500 作品并发 6、不下载、不采评论，耗时 1.56 秒，DB 500 条、0 失败、断点清理。
- 压测与真实复测暴露并修复的 bug：
  1. 回复分页循环未把 `finished` 纳入 while 条件：当接口 `has_more=false` 或 `next_cursor` 不再前进时仍重复请求同一页，`got` 随重复条数虚高，可能把短缺回复误判完整。修复为 `while got < limit and rp_pages < 200 and not finished`，并新增测试覆盖“声明 5 条只返回 2 条”终态 partial。
  2. 评论完成判定曾用平台 total（抖音含回复）与一级 seen 数比较导致误判 partial；改为以根评论分页是否走完 + 是否有待续回复/失败/截断为准，入库总数取 SQLite `COUNT(*)`；结果新增 `partial_reasons/incomplete_replies/truncated`。
  3. 平台侧回复短缺根评论被重复调度：弹出 pending 并记 `incomplete_replies`，如无其他可续状态则删除断点不再重试；用户上限触发的 `reply_limit_hit` 单独标记 `truncated`。
  4. 断点保存顺序错误：根评论页在进入耗时回复采集前未推进游标，取消恢复后会以旧游标重取已见页并因 fresh 为空误判走完、漏掉后续根页。改为持久化 `cursor(下一页)+seen+roots_exhausted+pending` 后再处理回复，恢复优先处理 pending 再继续下一页；重复返回已见页且带新游标时有限跳过而不是死循环。
  5. 回复检查点 `reply_progress.cursor` 比实际已拉页滞后一页，恢复重拉旧页导致 got 虚高；改为先算 next_cursor 再落盘。
  6. 最后一页在 `max_comments` 只截取前 N 条根评论时，原逻辑把 `roots_exhausted` 置真且游标停在本页末尾，调大上限续采也无法取回本页剩余根评论；改为 `page_cut` 时保留当前页游标、不置结束标记，复测 `max_comments=2 → 10` 从同页补回 3 条完成 5 条。
  7. `httpx/httpcore` INFO 日志会打印每个签名请求完整 URL，长直播/大批量时日志膨胀；在应用日志初始化中设为 WARNING。
  8. 评论长任务在大量回复处理期间没有任务心跳更新，可能被看门狗视作心跳超时；新增每 5 秒节流 `touch_task()` 更新 `tasks.heartbeat_at`（下载等待与直播录制已有各自心跳）。
  9. 快手直播房间标题/主播名 fallback 增加 `stream.title/item.title/author.nickname`；直播会话更新用 `room.title or session.title` 防止空标题覆盖，录制日志标题使用 `room.title or room.anchor_name or room_key`。
  10. 前端作品抽屉评论页增加 `comments_status` 徽章（已完成/部分完成/采集失败/采集中）与 partial/failed 说明提示，避免用户误以为评论已完整。
- 新增自动化测试（`tests/test_collector.py`）：total 含回复且 DB 唯一计数一致、回复短缺终态无断点且重复运行幂等、用户回复上限截断非可续、页截断保留游标并在调大上限后续采、回复中途取消恢复不漏根评论页且不重拉旧回复页、空评论 completed。全量 `python -m pytest -q` → **37 passed**（当轮）；`python -m compileall -q streamkeeper`、`node --check streamkeeper/static/assets/app.js` 通过。

## 11. 直播录制按作者目录归档（2026-12-16 08:35–08:40 CST）

- 需求补齐：直播录制与作品/元数据一样按平台 + 作者分层。结构为 `recordings/{platform}/{作者昵称}_{稳定作者ID}/{room_key}/{会话目录}/seg_*.ts`，其中稳定作者 ID 优先取房间 `anchor_id`，缺失时退到 `room_id`/`room_key`；昵称优先 `anchor_name`，其次 `title`/`room_key`；直播间目录保持稳定的 `room_key`，同一主播的多次直播按会话子目录归档，便于连续录制与历史浏览。
- 实现：`core/models.py` 抽出共享 `author_dir_name`（采集与直播共用同一命名/去重规则）；`LiveManager.record_dir_for()` 生成目标路径，`_ensure_session_record_dir()` 在首次拿到真实房间资料后创建目录并持久化 `live_sessions.record_dir`；创建会话时不再预建平铺空目录。
- 兼容：`live_sessions.record_dir` 已指向含录像文件的旧版目录时保持原样，不移动 `live_segments.path` 指向的文件、不破坏已有录像；旧版空目录会自动迁移到作者分层目录。录制重启恢复时沿用已保存的作者目录。
- 实测：重启 `/tmp/sv_qa2`（8012）最新服务后开启抖音真实直播 `262145228438`（SD1，约 6 秒）并停止，会话 #2 `record_dir=/tmp/sv_qa2/recordings/douyin/农村人_7609539882386261041/262145228438/20261216_083807_87999`，1 段 633,560 字节；会话 #1（旧版目录）保持原路径不受影响。
- 测试：新增 `tests/test_live_paths.py`（3 项）覆盖抖音/快手作者目录命名、同名作者隔离、跨平台隔离、缺省 fallback、会话目录创建与持久化、重复调用不生成新目录、历史含文件目录保留与空旧目录迁移；全量 `python -m pytest -q` → **40 passed**，`compileall` 通过。


## 12. 全面 UI 重塑：2026 高级白设计语言与逐页验收（2026-12-16 09:00–09:20 CST）

- **设计系统**：重写 `streamkeeper/static/assets/app.css`（约 1200 行）为 2026 高级白 + 墨白主色：浅色画布 `#f6f6f7 / #fff`、近黑 `#141519` 主操作、发丝边框 `#e8e8ec`、圆角收紧至 10–12px；侧栏 212px、顶栏 52px、正文 13px；暗夜模式以近黑底 + 白色主操作自动反色；品牌标志改为跟随主题的墨/白方块，登录页改为点阵底纹 + 轻量柔光 + 无渐变卡片。
- **布局与操作优化**：总览移除大渐变 Hero，改为 54px 快捷采集条（粘贴链接回车直接打开采集弹窗并预填）+ 紧凑 4 统计卡 + 2×2 最近作品；作品库工具栏卡片化、支持一键清空筛选、5 列自适应（手机 2 列）；任务中心从 60 条纵向大卡片（约 7662px）改为紧凑单行列表（约 3826px，体积减半），整行点击打开详情；直播推荐固定 4 列×2 行加载 8 条，控制台与移动端卡片按钮对齐；订阅监测修复长名称撑破卡片导致移动端整页 804px 横向溢出的问题；规则/限流卡片 2 列均衡；身份卡片改 2×2；设置页改双栏均衡布局（运行参数全宽双列，移动端单列），修复标签折行；全站各网格统一 `min-width: 0` 与 `minmax(min(...,100%),1fr)`。
- **交互缺陷修复**：作品抽屉标签栏原为可收缩 flex 子项，加入横向滚动后会被压缩到 1px 并被评论内容遮挡；修复为 `flex: none` + `.drawer-body > * { flex-shrink: 0 }`，同时将吸顶偏移调整到抽屉顶部，切换“评论/详情与导出/媒体”标签自动滚动至标签栏并展示正文；任务抽屉进度条去掉列表项遗留的 38px 左缩进，页头任务图标缩小；空状态双按钮改为横向并排；采集弹窗并发输入加“作品 / 回复”前缀标签；直播详情移动端返回按钮缩为图标并显示 34px 封面，状态徽章类名修正；直播分段序号改为读取后端 `sequence` 并标注“最新片段在前”；统一 `theme-color` 元标签由主题脚本实时更新。
- **自动化验收**：
  - 多断点扫描（1440 / 1280 / 1024 / 820 / 768 / 430 / 390 / 360，共 8 档 × 9 页面）：`scrollWidth == clientWidth`、无组件越界、无控制台错误 / pageerror。
  - 交互走查（桌面浅色/暗色 + 移动浅色/暗色，共 4 套 × 22 个场景 = 88 项）：登录门错误密码提示、总览快捷采集、作品抽屉三标签与二级回复展开（保留“部分完成”徽章）、新建采集弹窗、任务列表与任务抽屉、直播推荐/开录弹窗/会话详情/弹幕分类、新建订阅弹窗、规则编辑器、Cookie 导入弹窗、云存储、设置与修改密码弹窗、移动端“全部功能”底部面板，全部通过且无横向溢出、无 JS 错误。
  - 功能回归：快捷采集回车预填；作品类型/平台筛选 7 条后清空恢复 18 条；无结果空状态正常；设置页切换暗夜/浅色即时更新“当前配色”、`data-theme` 与 `theme-color`；任务失败筛选空状态正常；错误密码 401 文案“访问密码不正确”。
- **交付更新**：重新生成 `docs/screenshots/` 桌面/移动、浅色/暗夜全套截图（新增 live-light / tasks-light / rules-light / settings-light / storage-light / identity-light / mobile-settings / login-light / login-dark 等），README 界面章节同步更新；`node --check streamkeeper/static/assets/app.js`、`python -m compileall -q streamkeeper`、`python -m pytest -q`（40 passed）通过。


## 13. 按钮图标与文字居中对齐专项修复（2026-12-16 下午）

- **问题定位**：设置页「修改访问密码」「退出登录」以及侧栏「退出登录」等按钮虽满足 flex 水平居中，但 `.btn` 设置了 `line-height: 1`，中文字形墨迹中心比按钮几何中心高约 1.6–2.4px；图标为独立 SVG 盒且垂直居中，导致图标与文字上下错位（设置页按钮实测文字比图标高 2.76px，侧栏退出登录高 1.75px），在 27px 紧凑按钮上肉眼可见。
- **全局样式修复**：`.btn` 改为 `line-height: normal; text-align: center`，图标 `display: block`；`.btn-sm` 增加 1px 下内边距做 0.5px 光学补偿；新增 `.btn-icon` 仅图标按钮保持正方形且不受文字补偿影响；`.btn-block` 显式 `justify-content: center; text-align: center`。设置页两组操作按钮、侧栏退出登录清理内联 `style`（`flex:1` / `justify-content:center`），改为 `.settings-actions .btn { flex: 1 1 0; min-width: 0; justify-content: center; text-align: center; padding-inline: 6px }` 与 `.sidebar-logout` 类；直播分段仅图标下载按钮固定 24×24 并几何居中。
- **像素级复验**：DSF=4 截图测量 27px 按钮文字与图标墨迹中心相对按钮中心偏差由 -2.76～+0.5px 收敛到 -0.62～+0.75px，二者差值 ≤1.25px；64px/40px 登录按钮、32px 侧栏/顶栏主按钮偏差 ≤0.75px。导航项（侧栏 16px 图标与 12.5px 文字）、状态胶囊、任务行内按钮与移动端底部导航（图标与文字横向中心均为 0px 偏差）同步复核通过。
- **回归审计**：新增 `scripts/ui_alignment_audit.py`，在 1440 / 1024 / 820 / 390 / 360 五档宽度登录后遍历 9 个路由，并实际打开修改密码弹窗、作品抽屉三个标签、任务抽屉、直播详情（先切到「全部」会话）与移动端全部功能面板；校验居中对齐控件水平中心、横向图标+文字垂直偏差、纵向堆叠入口横向中心，同时检查横向溢出与 pageerror：全部 `issues=0 / overflow=[] / pageerrors=[]`，`RESULT PASS`。`node --check streamkeeper/static/assets/app.js`、`python3 -m compileall -q streamkeeper`、`python3 -m pytest -q`（40 passed）通过；已更新 settings-light、tasks-light、mobile-settings、login-light/dark、mobile-login-light/dark 截图。
