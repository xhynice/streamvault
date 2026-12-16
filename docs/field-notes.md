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
| 单元/集成测试 | `python -m pytest -q` | 30 passed |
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
- `python -m pytest -q` → 30 passed；`node --check streamkeeper/static/assets/app.js`、`python -m compileall -q streamkeeper` 通过。

## 9. 后续待办

- 待当前 IP 快手弹幕频控解除后，用真实在播房间补一次 `KuaishouDanmakuPoller` 端到端收包与 `danmaku` 表入库验收（协议与解码已有单测，凭证链路已有历史成功样本）。
- 配置真实 Hugging Face 写权限令牌做一次真实上传/恢复验证（当前仅有 mock 测试；用户提供的 token 经验证为 CNB 访问凭证，HF whoami 返回 401）。
- 持续观察抖音/快手页面结构与风控策略变化，优先通过规则 JSON 热更新端点/限额/能力位，再更新签名与协议模块。
- 对直播长时间录制做 1 小时以上稳定性压测，观察分段轮转、磁盘占用与重连日志。

## 9. 本地目录分层补充

- 新作品落盘目录调整为 `media/{platform}/{作者昵称}_{稳定ID}/{work_id}/`，元数据同步调整为 `metadata/{platform}/{作者昵称}_{稳定ID}/{work_id}.json`。
- 直播录制原本即按 `recordings/{platform}/{room_key}/{会话目录}/` 区分平台与主播稳定标识。
- 已有作品优先沿用 `works.local_dir`，旧版平铺目录可继续读取/下载/导出，不会因升级丢失文件。
- 新增 `test_work_dir_separates_platform_and_author` 覆盖同名作者不同 ID、跨平台隔离与无作者兜底；后追加作品目录名规则：`{文案摘要}_{work_id}`，标点转空格、emoji/路径非法字符清理、摘要限 40 字、空文案回退 `无标题`，元数据目录镜像媒体目录；`test_work_folder_name_uses_safe_title_and_stable_id` 覆盖碰撞与清理；全量测试 31 passed。
