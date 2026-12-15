# 规则与适配器开发指南

流藏把“平台易变事实”和“稳定逻辑”分开：

- **规则 JSON**（`streamkeeper/platforms/rules/*.json`）：端点、限额、画质顺序、能力位、错误码、选择器、弹幕分类等，可在运行时热更新。
- **适配器代码**（`streamkeeper/platforms/<platform>/`）：URL 识别、请求构造、分页、解析、协议解码；签名器与解析器各自独立文件。
- **业务服务**（`streamkeeper/services/`）：不包含平台 URL、签名或选择器细节，只通过适配器契约工作。

## 1. 规则文件结构

必需顶层字段：`platform`、`version`、`endpoints`、`limits`、`capabilities`（`validate_rule` 校验）。当前规则还包含：

```jsonc
{
  "schema": 1,
  "platform": "douyin",
  "name": "抖音",
  "version": "2026.12.16.1",        // 非空字符串；每次变更建议递增
  "updated_at": "2026-12-16",
  "notes": "……",
  "enabled": true,
  "hosts": ["douyin.com", "iesdouyin.com", "amemv.com", "..."],
  "capabilities": {
    "work": true,
    "work_types": ["video", "image"],
    "comments": true,
    "comment_replies": true,
    "comment_media": true,
    "comment_stickers": true,
    "user_works": true,
    "live": true,
    "live_multi_quality": true,
    "danmaku": true,
    "danmaku_guest": true,
    "subscription": true
  },
  "endpoints": {
    "ttwid_register": "https://ttwid.bytedance.com/ttwid/union/register/",
    "work_detail": "https://www.douyin.com/aweme/v1/web/aweme/detail/",
    "comment_list": "https://www.douyin.com/aweme/v1/web/comment/list/",
    "comment_replies": "https://www.douyin.com/aweme/v1/web/comment/list/reply/",
    "user_posts": "https://www.douyin.com/aweme/v1/web/aweme/post/",
    "user_profile": "https://www.douyin.com/aweme/v1/web/user/profile/other/",
    "live_enter": "https://live.douyin.com/webcast/room/web/enter/",
    "live_feed": "https://live.douyin.com/webcast/web/feed/",
    "live_im_fetch": "https://live.douyin.com/webcast/im/fetch/",
    "play_redirect": "https://www.iesdouyin.com/aweme/v1/play/"
  },
  "limits": {
    "comment_page_size": 20,
    "reply_page_size": 20,
    "posts_page_size": 18,
    "max_comments": 2000,
    "max_replies_per_comment": 500,
    "max_concurrent_requests": 2,
    "request_interval_ms": 420,
    "request_jitter_ms": 280,
    "live_poll_interval_s": 1.4,
    "live_offline_grace_s": 25
  },
  "qualities": { "…": "画质别名 → 平台流名称 / 优先级" },
  "error_codes": { "…": "平台错误码/文案 → 风控或降级语义" },
  "selectors": { "…": "SSR 页面状态路径等" },
  "danmaku_categories": ["chat", "gift", "like", "..."],
  "signed_query_profile": { "…": "签名查询参数画像" }
}
```

### 各字段如何被使用

- `hosts`：`PlatformRegistry.resolve` 短链/分享口令展开前按域名排序候选适配器。
- `capabilities`：前端直播开录弹窗、身份页提示与后端能力判断（`danmaku` / `danmaku_guest` 决定是否启动游客态弹幕；`parser.py` 生成直播记录时据此设置 `danmaku_available` / `danmaku_note`；关掉 `danmaku` 会降级为仅录制并展示 `danmaku_note`）。
- `limits`：除 `request_interval_ms / jitter_ms / max_concurrent_requests / live_poll_interval_s / live_offline_grace_s` 外，本轮新增 `danmaku_read_window_s`（快手长连接单次 poll 收包窗口）等；`cache_ttl_s` 支持 `work/user/live/short_url` 四类 TTL（作品页 600s、用户页 300s、直播页 12s、短链 1800s），客户端通过 `AsyncTTLCache` + single-flight 使用。
- `endpoints`：快手新增 `live_by_user`（游客弹幕凭证接口；实际请求时对齐分享页最终跳转 host 并带 `kpn=GAME_ZONE`）、`live_ws_fallback`（`wss://livejs-ws.kuaishou.cn/group4`）。平台改版时优先只改规则 JSON。
- `endpoints`：`DouyinClient` / `KuaishouClient` 构造请求路径；替换 CDN 域名或接口路径时优先改规则。
- `limits`：`Runtime._apply_limits` 转为 `AdaptiveRateLimiter` 的 `LimitRule` 与 `ConcurrencyGate` 限额；分页大小与直播轮询间隔由适配器读取。
- `qualities`：`adapter.quality_plan(streams, requested)` 将 `best / 1080 / 720 / 480 / audio` 映射到实际流。
- `error_codes`：客户端判断风控/验证码/限流语义并触发冷却或游客刷新。

## 2. 规则热更新

`RuleStore` 维护内存缓存与 SQLite `platform_rules` 表：

- 启动 `init()`：读取内置 JSON；若 DB 存在非 `builtin` 来源的覆盖规则，则以 `deep_merge(builtin, override)` 补齐内置新增顶层键后加载。
- `apply(platform, patch_or_full, replace=False, source=...)`：
  - `replace=False`：与当前规则深合并（适合局部修改端点或限额）；
  - `replace=True`：整体替换（仍需通过 `validate_rule`）；
  - 内容校验和未变时返回 `changed=false`；
  - 变化时写 DB、更新缓存、依次调用 `on_change` 回调并发布 `rule.updated` 事件。
- `reload_builtin(platform)`：忽略 DB 覆盖，重新读取内置 JSON 并写回 `source=builtin`。
- `sync_remote(url)`：从远端拉取 `{platform: rule}` 或 `{"rules": {...}}` 或单条规则 JSON，逐个 `apply(replace=True)`，来源记为 `remote:<url>`。

运行时注册的回调 `Runtime._on_rule_change` 会用新规则**重建对应适配器实例**、重新配置限流与并发闸门，正在运行的任务下一次获取适配器即可使用新规则，无需重启服务。

### API 示例

```bash
# 局部热更新（推荐）
curl -X PUT 'http://127.0.0.1:8000/api/rules/douyin?replace=false' \
  -H 'content-type: application/json' \
  -d '{"limits":{"comment_page_size":33},"version":"2026.12.16.1-hotfix1"}'

# 整体替换（默认 replace=true，必须是完整规则 JSON）
curl -X PUT 'http://127.0.0.1:8000/api/rules/kuaishou' \
  -H 'content-type: application/json' --data-binary @new-rule.json

# 恢复内置默认
curl -X POST 'http://127.0.0.1:8000/api/rules/douyin/reload'

# 远端同步
curl -X POST 'http://127.0.0.1:8000/api/rules/sync' \
  -H 'content-type: application/json' -d '{"url":"https://example.com/streamvault/rules.json"}'
```

实测（2026-12-16）：将抖音 `limits.comment_page_size` 热更新为 `33` 后 `GET /api/rules` 立即显示新校验和且来源变为 `api`；调用 `reload` 后恢复默认值与 `builtin` 来源。

## 3. 适配器契约

适配器位于 `streamkeeper/platforms/<platform>/adapter.py`，通过 `PlatformRegistry` 暴露给业务服务：

```python
class SomeAdapter:
    name = "some"
    label = "某平台"

    def __init__(self, *, settings, db, limiter, gate, bus, rules):
        self.rules = rules
        self.client = SomeClient(...)

    def capabilities(self) -> dict: ...
    def match_url(self, url: str) -> ResolvedTarget | None: ...
    async def expand_url(self, url: str) -> str: ...
    async def resolve(self, url: str) -> ResolvedTarget: ...
    async def fetch_work(self, target) -> WorkRecord: ...
    async def fetch_comment_page(self, work_id, cursor="", *, root_comment_id="") -> CommentPage: ...
    async def fetch_user_posts(self, account_key, cursor="") -> UserPostsPage: ...
    async def fetch_live_room(self, room_key, *, need_streams=True) -> LiveRoomRecord: ...
    async def fetch_live_feed(self) -> list[LiveRoomRecord]: ...
    def quality_plan(self, streams, requested) -> MediaItem | None: ...
```

约定：

- `ResolvedTarget.kind` 为 `work / user / live`；`target_id` 是平台稳定 ID（抖音作品 `aweme_id`、用户 `sec_uid`、直播房间号；快手短链经适配器解析为真实 `photoId` 或保留完整分享 URL）。
- 评论分页：`fetch_comment_page(work_id, cursor)` 返回一级评论，`root_comment_id` 非空返回该根评论下的二级回复；`CommentRecord.level`/`root_id`/`parent_id` 由适配器或采集器补齐。
- 采集器会把 `record.work_id` 规范化后的 ID 用于入库、评论、下载、目录与元数据，适配器必须返回平台真实 ID。
- 不支持的能力在规则 `capabilities` 标记并在适配器返回降级信息（如 `capabilities.danmaku=false` 时 `danmaku_available=false` 与 `danmaku_note`）；平台侧临时风控/限流不关闭能力位，而是通过 `RiskControlError` 退避与风控事件上报。
- 所有请求通过 `AdaptiveRateLimiter.acquire(platform)` 与 `ConcurrencyGate.semaphore(platform)`；成功调用 `limiter.success(platform)`，风控/限流错误调用 `limiter.failure(platform, ..., risk=True, retry_after=...)` 并记录 `risk_events`。

## 4. 签名与协议代码分离

- **抖音 `signer.py`**：纯函数/纯算法实现 `sm3`、`md5_hex`、`canonical_query`、`signed_url`、`ABogus`、`XBogus`、`live_signature`、`random_ms_token`、`fake_webid`、`sv_web_id` 等，不直接访问网络。客户端 `api.py` 负责拼接参数、注入 Cookie、处理重试。
- **抖音 `proto.py`**：直播 protobuf 解码与弹幕分类，输出统一事件结构（`event_id/category/text/user_name/ts_ms/payload`），不涉及存储与网络。
- **抖音 `guest_bootstrap.py`**：仅负责浏览器引导游客 Cookie，独立于签名。
- **快手 `parser.py`**：SSR 状态提取、作品/评论/用户/直播房间规范化；`api.py` 负责页面/接口请求（含移动分享页 `byUser` 游客弹幕凭证）；`danmaku.py` 独立承载 protobuf 编解码、进房/心跳帧与长连接 `KuaishouDanmakuPoller`。

这样平台签名升级时只需改 `signer.py` / `proto.py` 并补对应测试；接口域名、分页大小、画质顺序变化只需改规则 JSON。

## 5. 新增平台步骤

以新增“某视频平台”为例：

1. **新增规则** `streamkeeper/platforms/rules/example.json`：填写 `platform/version/endpoints/limits/capabilities/hosts/qualities/error_codes`。
2. **实现平台目录** `streamkeeper/platforms/example/`：
   - `api.py`：会话、Cookie 策略（尽量游客态）、限流接入与错误映射；
   - `parser.py`：作品、评论、账号、直播数据规范化；
   - `adapter.py`：实现上述契约并在 `resolve()` 中支持短链/分享口令展开；
   - 可选 `signer.py`、`proto.py`。
3. **注册**：在 `streamkeeper/services/runtime.py` 的 `ADAPTER_CLASSES` 中加入 `"example": ExampleAdapter`。
4. **前端**：通常无需改动；如需中文标签，在 `static/assets/app.js` 的 `PLATFORM_NAME` / 配色映射中补充。
5. **测试**：添加规则校验、解析离线样本测试；用 1 条真实作品、1 个直播间、1 个账号链接做多轮现网实测；将接口变化与结论写入 `docs/field-notes.md`。
6. **订阅与直播**：若平台需要登录态才能使用某些能力，在规则 `capabilities` 如实标记（如 `danmaku_guest=false` / `danmaku=false`），前端会据此给出提示而不是静默失败；能力可用但上游临时频控时保持能力位开启，由限流冷却与风控事件处理。

## 6. 适配平台改版的排查顺序

1. 先看任务日志与 `/api/risk`：区分网络/风控/接口结构变化。
2. 用 `POST /api/parse` 检查 URL 识别。
3. 用浏览器无痕窗口实测页面/接口，确认游客态是否仍可访问、入参是否新增签名字段。
4. 能通过端点/限额/画质/错误码解决的问题 → 改规则并热更新验证。
5. 涉及签名或响应结构 → 改 `signer.py` / `api.py` / `parser.py` / `proto.py`，补测试与解析兜底。
6. 更新 `version`、`updated_at` 与 `notes`，重新保存规则或发布新内置规则；在 `docs/field-notes.md` 记录实测样本与结论。