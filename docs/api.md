# API 参考

默认地址：`http://127.0.0.1:8000`。所有接口返回 JSON（媒体/导出/SSE 除外）。默认启用访问密码保护（默认密码 `streamvault`，`STREAMKEEPER_AUTH_ENABLED=false` 可关闭）；除 `/api/health`、`/api/auth/status`、`/api/auth/login`、`/api/auth/logout` 外，全部 `/api/*`、页面 API 与 SSE 请求都需要携带 `sv_session` 会话 Cookie。可用 `curl -c cookies.txt -b cookies.txt ...` 保存登录态。

## 错误格式

```json
{
  "error": {
    "code": "BAD_INPUT",
    "message": "请输入至少一个链接或作品 ID",
    "detail": {}
  }
}
```

常见 HTTP 状态：400/422 入参问题，401 `AUTH_REQUIRED`（未登录）/`BAD_PASSWORD`（密码错误），404 资源不存在，415 片段无法转封装预览，429 `AUTH_LOCKED`（连续登录失败锁定，带 `Retry-After`），502 远端规则拉取失败，500 未知错误。SSE 推送事件示例：

```text
event: task.progress
data: {"event":"task.progress","ts":1797374970000,"task_id":1,"progress":60.0}

: ping
```

主要事件：`task.started / task.progress / task.log / task.finished / task.retry`、`work.collected`、`comments.collected`、`download.progress / download.completed / download.failed`、`live.reconnecting`、`rule.updated`、`subscription.updated`、`identity.updated`、`storage.synced`。
`GET /api/events` 会先发送最近 15 条历史事件，随后实时推送；每 15 秒无事件发送 `: ping` 注释保活，`retry: 3000`。

## 基础与总览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（公开）：应用版本、平台能力与规则、限流快照、ffmpeg 路径、HF 状态、Cookie 模式、`auth_enabled`、数据目录、Playwright 是否可用 |
| GET | `/api/auth/status` | 公开：`{enabled, password_is_default, session_days, authenticated}` |
| POST | `/api/auth/login` | 公开：`{"password": "..."}`，成功 Set-Cookie `sv_session`（HttpOnly, SameSite=Lax, 7 天）；失败 401 `BAD_PASSWORD`；锁定 429 `AUTH_LOCKED` + `Retry-After` |
| POST | `/api/auth/logout` | 清除会话 Cookie |
| POST | `/api/auth/password` | 登录后修改密码：`{"current_password": "...", "new_password": "..."}`（≥6 位；成功后轮换 secret，其它旧会话立即失效） |
| GET | `/api/system/status` | 登录后：版本、运行时长、内存 RSS、磁盘、DB/WAL 大小、任务统计、活跃直播/下载、限流快照、响应缓存统计、看门狗/维护时间戳 |
| GET | `/api/overview` | 总览统计、活跃直播会话、最近任务/作品/风控事件、限流与存储状态 |
| GET | `/api/events` | SSE 实时事件流 |
| GET | `/api/settings` | 运行参数与依赖状态（只读摘要） |

## 解析与采集

### `POST /api/parse`

```json
{"url": "https://www.douyin.com/video/7716965554133877631"}
```

返回 `{"target": {"platform": "douyin", "kind": "work", "target_id": "...", "url": "...", "extra": {}}}`。支持作品、账号主页、直播间链接、短链与分享口令（按平台规则展开）。

### `POST /api/collect`

字段：`url` 或 `urls`（最多 100 条）或 `platform + work_id`，`options` 字典，`priority`（默认 5）。

```bash
curl -X POST http://127.0.0.1:8000/api/collect \
  -H 'content-type: application/json' \
  -d '{
    "url": "https://www.douyin.com/video/7716965554133877631",
    "options": {
      "download": true,
      "quality": "best",
      "include_comments": true,
      "include_replies": true,
      "max_comments": 200,
      "max_replies_per_comment": 50,
      "comment_pages": 20,
      "reply_concurrency": 2,
      "work_concurrency": 2,
      "resume": true,
      "comment_checkpoint": true,
      "download_comment_media": true,
      "download_cover": true,
      "download_music": false,
      "wait_downloads": true
    }
  }'
```

- 单条：返回 `task_id`、`target`、`task`。
- 多条：返回 `items`（逐条 `ok/error` 与任务信息）、`task_ids`、`created`、`failed`。
- `options` 默认值见 `streamkeeper/services/collector.py` 的 `DEFAULT_OPTIONS`；上限提高为 `max_works=500 / max_comments=50000 / max_replies_per_comment=5000 / comment_pages=2000`，并发 1–6；账号主页链接会创建批量采集任务（支持作品并发、断点跳过已完成作品）；评论采集逐页/逐回复持久化断点，任务中断或部分失败后再次采集可续传。
- 直播间链接会自动转为 `live_record` 任务。

## 任务

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/tasks?status=&type=&limit=&offset=` | 任务列表 |
| GET | `/api/tasks/{task_id}` | 任务详情，含日志与结果 |
| POST | `/api/tasks/{task_id}/action` | `{"action": "pause" \| "resume" \| "cancel" \| "retry"}` |

暂停/取消会联动该任务关联的下载任务与直播会话；恢复会重新入队暂停的下载。示例：

```bash
curl -X POST http://127.0.0.1:8000/api/tasks/1/action \
  -H 'content-type: application/json' -d '{"action":"pause"}'
```

## 作品、评论与导出

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/works?platform=&work_type=&search=&download_status=&limit=&offset=&order=` | 作品分页列表（含统计与评论计数） |
| GET | `/api/works/{platform}/{work_id}` | 作品详情：资产、下载队列、评论树（前 12 个一级 / 前 3 条回复）、元数据文件路径与是否存在 |
| DELETE | `/api/works/{platform}/{work_id}` | 删除作品及其关联数据 |
| GET | `/api/works/{platform}/{work_id}/comments?root_limit=&root_offset=&reply_limit=` | 评论树分页 |
| GET | `/api/works/{platform}/{work_id}/comments?root_id={comment_id}&limit=` | 某条一级评论下的全部二级回复（`limit` 最大 1000） |
| POST | `/api/works/{platform}/{work_id}/collect-comments` | 补充采集评论，body `{"options": {...}}`，创建 `collect_comments` 任务 |
| GET | `/api/works/{platform}/{work_id}/export?format=json\|csv` | 下载作品元数据 JSON（含完整评论树）或评论 CSV |

评论采集任务结果字段：`count`（SQLite 实际唯一评论数，含一级+二级）、`roots`（已处理一级评论数）、`total`（平台声明总数，抖音通常含二级回复）、`status`（`completed / partial / failed`）、`partial_reasons`（中文原因数组）、`incomplete_replies`（平台声明回复数多于实际返回的根评论数）、`truncated`（是否达到一级数量/页数或单根回复上限）。作品详情中的 `work.comments_status` 同步为 `collecting / completed / partial / failed`；`partial` 可能保留断点供下一次「补充采集」续采，纯平台侧回复短缺为终态不再重复挂起。

## 下载

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/downloads?task_id=&status=&work_id=&limit=` | 下载任务列表与状态汇总 |
| POST | `/api/downloads/{job_id}/action` | `{"action": "pause" \| "resume" \| "retry" \| "cancel"}` |

下载状态：`pending / downloading / paused / completed / failed / cancelled`。`resume` 与 `retry` 均会重置尝试次数并以 `.part` 文件偏移发起 Range 续传。

## 直播与弹幕

### 发现与开录

```bash
# 直播推荐（可选 platform=douyin|kuaishou、limit）
curl 'http://127.0.0.1:8000/api/live/discover?platform=douyin&limit=12'

# 开始录制
curl -X POST http://127.0.0.1:8000/api/live/start \
  -H 'content-type: application/json' \
  -d '{
    "platform": "douyin",
    "room_key": "707064962216",
    "quality": "best",
    "record": true,
    "danmaku": true,
    "danmaku_categories": [],
    "options": {"segment_seconds": 10, "segment_max_mb": 0}
  }'
```

也支持直接传 `url`（直播间链接，含快手/抖音 App 直播分享链）；`quality` 可取 `best / 1080 / 720 / 480 / audio` 等别名（按规则 `qualities` 映射）；`danmaku_categories` 为空表示接收全部分类；`options.segment_seconds` 2–3600（默认 10），`options.segment_max_mb` >0 时单文件达到该 MB 上限即主动切换新分段（不累计重连、不退避）。

### 会话管理

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/live/sessions?active_only=&limit=` | 会话列表（含分段大小合计、片段数、分类计数） |
| GET | `/api/live/sessions/{session_id}` | 会话详情：`session`、`segments`、`categories`、`total_bytes` |
| GET | `/api/live/sessions/{session_id}/danmaku?categories=&after_id=&search=&limit=` | 弹幕分类/游标/搜索查询 |
| POST | `/api/live/sessions/{session_id}/stop` | 手动停止录制并收尾 |

### 本地媒体

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/media/asset/{asset_id}` | 内联返回已保存的作品媒体/封面/贴纸 |
| GET | `/api/live/segments/{segment_id}/file?download=true` | 下载原始 `.ts` 片段 |
| GET | `/api/live/segments/{segment_id}/preview` | ffmpeg 转封装为临时 MP4 供浏览器预览；无片段或转封装失败返回 415 |

## 订阅监测

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/subscriptions` | 订阅列表（含 `kind`、最近作品、最近 4 条 `recent_events`、状态） |
| POST | `/api/subscriptions` | 创建：`{"url": "...", "interval_sec": 900, "options": {...}}`，按链接自动识别 kind：user/work/live |
| PATCH | `/api/subscriptions/{id}` | 修改 `enabled / interval_sec / options` |
| DELETE | `/api/subscriptions/{id}` | 删除订阅 |
| POST | `/api/subscriptions/{id}/check` | 手动检查（创建 `subscription_run` 任务） |
| GET | `/api/subscriptions/{id}/works?limit=` | 订阅发现/基线作品列表 |
| GET | `/api/subscriptions/{id}/events?limit=50` | 订阅监测事件（开播/下播/新增作品/新增评论） |

- 间隔限制 60–86400 秒（默认 900）。
- 三类订阅：
  - `user` 账号作品：首次检查建立基线，不自动下载历史作品；之后只对新增作品创建子采集任务并尊重订阅 `options`（`max_works/download/include_comments/quality`）。
  - `work` 作品评论：首次检查建立已见评论基线；之后检测新增一级评论并抓取二级回复，写入 `monitor_events`（事件 key `comment:<id>`）；选项 `include_replies/max_replies/max_new_comments/max_pages/collect_existing`。
  - `live` 直播间开播：轮询房间在播状态；离线→在播时写 `live_started` 事件并按 `auto_record` 自动创建 `live_record` 子任务（复用进行中任务），在播→离线写 `live_stopped`；选项 `auto_record/quality/record/danmaku/danmaku_categories/segment_seconds/segment_max_mb`。
- 抖音账号使用完整主页链接；快手账号/作品/直播分享链保留 `shareToken` 等 query；抖音 App 直播分享链经 `webcast.amemv.com/.../reflow/<room_id>` 识别为 live 并自动解析 `webRid`。

## 规则

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/rules` | 规则摘要、当前限流快照、远端同步 URL |
| GET | `/api/rules/{platform}` | 完整规则 JSON |
| PUT | `/api/rules/{platform}?replace=false` | 更新规则；`replace=true`（默认）整体替换，`false` 深合并局部更新；保存后立即热生效 |
| POST | `/api/rules/{platform}/reload` | 恢复内置默认 |
| POST | `/api/rules/sync` | 从 `{"url": "..."}` 或默认 `STREAMKEEPER_RULES_SYNC_URL` 拉取远端规则 |

## 身份与风控

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/identities` | 身份摘要与 Cookie 配置状态（不回显完整 Cookie） |
| POST | `/api/identities` | `{"platform": "douyin", "kind": "login"\|"guest", "cookie": "k=v; ...", "label": "..."}` |
| DELETE | `/api/identities/{platform}/{kind}` | 清除游客或登录 Cookie |
| POST | `/api/identities/{platform}/refresh` | 刷新游客身份（抖音触发浏览器引导；快手重建设备标识） |
| GET | `/api/risk` | 限流快照与风控事件 |

Cookie 字符串支持 `k=v; k2=v2` 形式；游客 Cookie 手动设置会持久化并优先使用，失效后可删除或刷新。

## Hugging Face Bucket

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/storage/status` | 配置状态、公共 URL 模板、对象统计 |
| GET | `/api/storage/objects?limit=` | 本地追踪的远端对象清单 |
| GET | `/api/storage/bucket` | 远端 Bucket 信息（未配置返回明确错误） |
| GET | `/api/storage/remote?prefix=` | 远端目录树 |
| POST | `/api/storage/sync` | `{"only_missing": true, "paths": []}` 创建同步任务；未配置桶或令牌返回 `HF_NOT_CONFIGURED` |
| POST | `/api/storage/restore` | `{"remote_path": "media/..."}` 从远端恢复到本地 `data/restored/` |

## 静态资源

- `GET /`：前端单页
- `GET /static/*`：CSS/JS/图标
- `GET /favicon.ico`：返回 SVG 图标

## SSE 订阅示例

```bash
curl -N http://127.0.0.1:8000/api/events
```

前端使用 `EventSource` 订阅，断开后按浏览器重试策略自动重连；反向代理需关闭响应缓冲。