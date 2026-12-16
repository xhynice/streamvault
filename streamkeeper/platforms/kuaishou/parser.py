"""快手 SSR 状态解析与业务对象归一化（纯函数，便于单测与规则热更新）。"""
from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.parse import urlparse

from streamkeeper.core.models import CommentRecord, LiveRoomRecord, MediaItem, WorkRecord, to_int

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36")
EMOJI_RE = re.compile(r"\[[^\[\]\s]{1,10}\]")


def _https(value: Any) -> str:
    url = str(value or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("http://"):
        url = "https://" + url[7:]
    return url


def _first_url(value: Any) -> str:
    if isinstance(value, str):
        return _https(value)
    if isinstance(value, dict):
        for k in ("url", "src", "coverUrl", "headurl", "headUrl"):
            if value.get(k):
                return _first_url(value[k])
        return ""
    if isinstance(value, list):
        for item in value:
            u = _first_url(item)
            if u:
                return u
    return ""


def _first_str(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        return _first_str(value[0])
    if isinstance(value, dict):
        return _first_str(value.get("name") or value.get("url") or value.get("title") or "")
    return ""


def _js_loads(text: str) -> Any:
    """把 SSR 内嵌的 JS 对象字面量转为 JSON：仅替换字符串外的 undefined/NaN/Infinity。"""
    out: list[str] = []
    i = 0
    in_str = False
    quote = ""
    escaped = False
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_str = False
            i += 1
            continue
        if ch in "\"'":
            in_str = True
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch in "uNI" and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$")):
            m = re.match(r"(undefined|NaN|Infinity)\b", text[i:])
            if m:
                out.append("null")
                i += len(m.group(1))
                continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    # 非字符串键也可能用单引号；json.loads 不支持单引号，但快手的值均为双引号 JSON
    return json.loads(cleaned)


def read_js_state(html: str, markers: list[str] | None = None) -> dict[str, Any] | None:
    """从 HTML 中提取并解析 `window.INIT_STATE` / `window.__INITIAL_STATE__`。

    页面可能先出现一个空壳 `{}`，因此逐个 marker、逐个花括号对象扫描，直到解析出非空对象。
    """
    for marker in markers or ["window.INIT_STATE", "window.__INITIAL_STATE__"]:
        pos = 0
        found = 0
        while found < 4:
            at = html.find(marker, pos)
            if at < 0:
                break
            pos = at + len(marker)
            brace = html.find("{", pos)
            if brace < 0 or brace - pos > 80:
                continue
            found += 1
            depth = 0
            in_str = False
            quote = ""
            escaped = False
            for j in range(brace, len(html)):
                c = html[j]
                if in_str:
                    if escaped:
                        escaped = False
                    elif c == "\\":
                        escaped = True
                    elif c == quote:
                        in_str = False
                    continue
                if c in "\"'":
                    in_str = True
                    quote = c
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        raw = html[brace:j + 1]
                        try:
                            obj = _js_loads(raw)
                        except Exception:
                            obj = None
                        if isinstance(obj, dict) and obj:
                            return obj
                        break
    return None


def find_deep(node: Any, predicate: Callable[[dict[str, Any]], bool], depth: int = 0, max_depth: int = 10) -> dict[str, Any] | None:
    if not node or depth > max_depth:
        return None
    if isinstance(node, list):
        for item in node:
            hit = find_deep(item, predicate, depth + 1, max_depth)
            if hit:
                return hit
        return None
    if isinstance(node, dict):
        if predicate(node):
            return node
        for value in node.values():
            hit = find_deep(value, predicate, depth + 1, max_depth)
            if hit:
                return hit
    return None


def atlas_images(photo: dict[str, Any]) -> list[str]:
    atlas = photo.get("atlas") or (photo.get("ext_params") or {}).get("atlas") or {}
    if not isinstance(atlas, dict):
        return []
    items = atlas.get("list") if isinstance(atlas.get("list"), list) else []
    raw_cdn = atlas.get("cdn")
    if isinstance(raw_cdn, list):
        raw_cdn = (raw_cdn[0].get("cdn") if isinstance(raw_cdn[0], dict) else raw_cdn[0]) if raw_cdn else ""
    base = str(raw_cdn or "").replace("https://", "").replace("http://", "").strip("/")
    urls: list[str] = []
    for item in items:
        path = item if isinstance(item, str) else str((item or {}).get("url") or (item or {}).get("path") or "")
        if not path:
            continue
        if path.startswith("http"):
            urls.append(_https(path))
        elif base:
            urls.append(_https(f"https://{base}{'' if path.startswith('/') else '/'}{path}"))
    return urls


def normalize_photo(photo: dict[str, Any]) -> WorkRecord:
    photo_id = str(photo.get("photoId") or "")
    mv_urls = photo.get("mainMvUrls") if isinstance(photo.get("mainMvUrls"), list) else []
    has_video = bool(mv_urls)
    width = to_int(photo.get("width"))
    height = to_int(photo.get("height"))
    sound = photo.get("soundTrack") or {}
    qualities: list[MediaItem] = []
    if has_video:
        seen_urls: set[str] = set()
        for idx, item in enumerate(mv_urls):
            url = _first_url(item)
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            qualities.append(MediaItem(
                url=url, quality="origin" if not qualities else f"backup{len(qualities)}",
                label="原画" if not qualities else f"备用线路 {len(qualities)}", media_type="video",
                width=width, height=height, codec="H.264",
            ))
    image_urls: list[str] = []
    sizes = photo.get("atlas", {}).get("size") if isinstance(photo.get("atlas"), dict) else None
    if not has_video:
        image_urls = atlas_images(photo)
        if not image_urls:
            cover = _first_url(photo.get("coverUrls"))
            if cover:
                image_urls = [cover]
    images = []
    for idx, url in enumerate(image_urls):
        w, h = width, height
        if isinstance(sizes, list) and idx < len(sizes) and isinstance(sizes[idx], dict):
            w = to_int(sizes[idx].get("w")) or w
            h = to_int(sizes[idx].get("h")) or h
        images.append({"index": idx, "url": url, "download_url": url, "width": w, "height": h})
    cover_url = _first_url(photo.get("coverUrls")) or (image_urls[0] if image_urls else "") or _first_url(photo.get("coverUrl"))
    author_id = str(photo.get("userId") or "")
    author_eid = str(photo.get("userEid") or "")
    media = {
        "qualities": [q.as_dict() for q in qualities],
        "images": images,
        "music": {"title": str(sound.get("name") or ""), "author": str(sound.get("artist") or _first_str((sound.get("user") or {}).get("name")) or ""),
                  "url": _first_url(sound.get("audioUrls") or sound.get("musicUrl")), "cover": _first_url(sound.get("imageUrls"))},
        "video": {"video_id": "", "width": width, "height": height, "ratio": f"{width}:{height}" if width and height else "",
                  "default_url": qualities[0].url if qualities else ""},
    }
    share_url = f"https://www.kuaishou.com/short-video/{photo_id}"
    ext = photo.get("ext_params") or {}
    return WorkRecord(
        platform="kuaishou", work_id=photo_id, work_type="video" if has_video else "image",
        desc=str(photo.get("caption") or ""), author_id=author_id or author_eid, author_name=str(photo.get("userName") or ""),
        author_avatar=_first_url(photo.get("headUrl") or photo.get("headUrls")),
        author_sec_uid="", author_unique_id=author_eid, cover_url=cover_url,
        duration_ms=to_int(photo.get("duration")) or to_int(ext.get("video")), create_time=to_int(photo.get("timestamp")),
        share_url=share_url,
        stats={"digg": to_int(photo.get("likeCount")), "comment": to_int(photo.get("commentCount")),
               "collect": 0, "share": to_int(photo.get("forwardCount")) or to_int(photo.get("shareCount")),
               "play": to_int(photo.get("viewCount"))},
        media=media, raw=photo,
    )


def find_photo(state: dict[str, Any]) -> dict[str, Any] | None:
    return find_deep(state, lambda n: "photoId" in n and isinstance(n.get("mainMvUrls"), list))


def _extract_comment_media(node: dict[str, Any]) -> list[dict[str, Any]]:
    images: list[dict[str, Any]] = []
    seen: set[str] = set()
    keys = ("commentImages", "imageList", "images", "picUrls", "imageUrls", "pics", "attachments", "mediaList")
    for key in keys:
        raw = node.get(key)
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, list):
            continue
        for item in raw:
            if isinstance(item, dict):
                url = _first_url(item)
                w, h = to_int(item.get("width") or item.get("w")), to_int(item.get("height") or item.get("h"))
            else:
                url, w, h = _first_url(item), 0, 0
            if url and url not in seen:
                seen.add(url)
                images.append({"url": url, "thumb": url, "width": w, "height": h})
    return images


def normalize_comment(node: dict[str, Any], work_id: str, *, level: int, root_id: str = "") -> CommentRecord:
    text = str(node.get("content") or "")
    cid = str(node.get("comment_id") or node.get("commentId") or "")
    uid = str(node.get("author_id") or node.get("authorId") or node.get("user_id") or "")
    name = str(node.get("author_name") or node.get("authorName") or node.get("userName") or "快手用户")
    if not re.search(r"[\u4e00-\u9fa5A-Za-z0-9]", name):
        name = "快手用户"
    avatar = _first_url(node.get("headurl") or node.get("headUrl") or node.get("authorHeadUrl") or node.get("headurls") or node.get("authorHeadUrls"))
    images = _extract_comment_media(node)
    sticker_url = _first_url(node.get("stickerUrl") or node.get("sticker") or node.get("emojiUrl"))
    parent_id = str(node.get("replyToCommentId") or node.get("parentId") or "") if level == 2 else ""
    if level == 2 and not parent_id:
        parent_id = root_id
    reply_to = str(node.get("replyToUserName") or "")
    raw = dict(node)
    if reply_to:
        raw["_reply_to_user"] = reply_to
    return CommentRecord(
        comment_id=cid, work_id=work_id, root_id=root_id if level == 2 else cid, parent_id=parent_id, level=level,
        user_id=uid, user_name=name, user_avatar=avatar, text=text, emoji=EMOJI_RE.findall(text),
        sticker_url=sticker_url, images=images, like_count=to_int(node.get("likedCount") or node.get("likeCount")),
        reply_count=to_int(node.get("subCommentCount") or node.get("replyCount")),
        ip_label=str(node.get("authorArea") or ""), is_author=False,
        create_time=int(to_int(node.get("timestamp")) / 1000) if to_int(node.get("timestamp")) > 10_000_000_000 else to_int(node.get("timestamp")),
        raw=raw,
    )


def normalize_feed_item(item: dict[str, Any]) -> WorkRecord:
    photo_type = str(item.get("photoType") or "").upper()
    is_video = "VIDEO" in photo_type or bool(item.get("mainMvUrls"))
    cover = _first_url(item.get("coverUrl") or item.get("coverUrls"))
    work_id = str(item.get("photoId") or "")
    return WorkRecord(
        platform="kuaishou", work_id=work_id, work_type="video" if is_video else "image",
        desc=str(item.get("caption") or ""), author_id=str(item.get("userId") or ""), author_name=str(item.get("userName") or ""),
        author_avatar=_first_url(item.get("headUrl") or item.get("headUrls")),
        author_sec_uid="", author_unique_id=str(item.get("userEid") or ""), cover_url=cover,
        duration_ms=to_int(item.get("duration")), create_time=to_int(item.get("timestamp")),
        share_url=f"https://www.kuaishou.com/short-video/{work_id}",
        stats={"digg": to_int(item.get("likeCount")), "comment": to_int(item.get("commentCount")), "collect": 0,
               "share": to_int(item.get("forwardCount")), "play": to_int(item.get("viewCount"))},
        media={"qualities": [], "images": [{"index": 0, "url": cover, "download_url": cover, "width": to_int(item.get("width")), "height": to_int(item.get("height"))}] if cover else [],
               "music": {}, "video": {}}, raw=item,
    )


def normalize_user_state(state: dict[str, Any], requested_key: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    profile = find_deep(state, lambda n: isinstance(n.get("profile"), dict) and n["profile"].get("eid"))
    prof = profile["profile"] if profile else find_deep(state, lambda n: bool(n.get("eid")) and bool(n.get("user_name")))
    if not prof:
        return {}, []
    feeds_node = find_deep(state, lambda n: isinstance(n.get("feeds"), list))
    feeds = feeds_node["feeds"] if feeds_node else []
    counts = find_deep(state, lambda n: "fan" in n and "photo" in n) or {}
    user = {
        "author_id": str(prof.get("user_id") or ""), "eid": str(prof.get("eid") or requested_key),
        "unique_id": str(prof.get("kwaiId") or ""), "nickname": str(prof.get("user_name") or ""),
        "avatar": _first_url(prof.get("headurl") or prof.get("headurls") or prof.get("bigHeadUrls")),
        "signature": str(prof.get("user_text") or ""),
        "follower_count": to_int(counts.get("fan", prof.get("fan"))),
        "following_count": to_int(counts.get("follow", prof.get("follow"))),
        "aweme_count": to_int(counts.get("photo", prof.get("photo"))),
    }
    posts = [x for x in feeds if isinstance(x, dict) and x.get("photoId")]
    return user, posts


def _reps_from_obj(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        ad = obj.get("adaptationSet")
        if isinstance(ad, dict):
            rep = ad.get("representation")
            if isinstance(rep, list):
                return [x for x in rep if isinstance(x, dict)]
            if isinstance(rep, dict):
                return list(rep.values())
        rep = obj.get("representation")
        if isinstance(rep, list):
            return [x for x in rep if isinstance(x, dict)]
        if obj.get("url"):
            return [obj]
    return []


def extract_live_streams(stream: dict[str, Any], rules: dict[str, Any]) -> list[MediaItem]:
    """兼容桌面版 (playUrls.adaptationSet.representation) 与 H5 版 (playUrls 列表 / multiResolutionHlsPlayUrls)。"""
    qualities_cfg = rules.get("qualities") or {}
    labels: dict[str, str] = qualities_cfg.get("live_labels") or {}
    order: list[str] = qualities_cfg.get("live_order") or []
    collected: dict[str, MediaItem] = {}

    def add(url: str, quality: str, label: str, media_type: str, bitrate: int = 0, width: int = 0, height: int = 0, codec: str = "H.264") -> None:
        url = _https(url)
        if not url:
            return
        quality = str(quality or "origin")
        key = quality
        item = MediaItem(url=url, quality=quality, label=label or labels.get(quality, quality), media_type=media_type,
                         bitrate=bitrate, width=width, height=height, codec=codec,
                         headers={"referer": "https://live.kuaishou.com/", "user-agent": DESKTOP_UA})
        prev = collected.get(key)
        if prev is None or (bitrate and bitrate > prev.bitrate):
            collected[key] = item

    multi = stream.get("multiResolutionHlsPlayUrls")
    if isinstance(multi, list):
        for idx, group in enumerate(multi):
            if not isinstance(group, dict):
                continue
            urls = group.get("urls") if isinstance(group.get("urls"), list) else []
            url = _first_url(urls[0] if urls else "")
            q = str(group.get("type") or group.get("name") or f"q{idx}")
            add(url, q, str(group.get("name") or group.get("shortName") or labels.get(q, "直播")), "hls", to_int(group.get("bitrate")))
    hls_auto = stream.get("hlsPlayUrl")
    if hls_auto:
        add(hls_auto, "AUTO", "自适应 HLS", "hls")

    play = stream.get("playUrls")
    entries: list[dict[str, Any]] = []
    if isinstance(play, dict):
        # h264 优先；hevc 作为没有 h264 时的兜底
        keys = [k for k in ("h264", "hevc", "h265") if k in play]
        for codec_key in keys:
            reps = _reps_from_obj(play.get(codec_key))
            if reps:
                for rep in reps:
                    rep.setdefault("_codec_key", codec_key)
                entries = reps
                break
    elif isinstance(play, list):
        for obj in play:
            if not isinstance(obj, dict):
                continue
            reps = _reps_from_obj(obj)
            if reps:
                entries.extend(reps)
            elif obj.get("url"):
                entries.append(obj)
    for idx, rep in enumerate(entries):
        url = _first_url(rep.get("url"))
        if not url:
            continue
        codec_key = str(rep.get("_codec_key") or "")
        q = str(rep.get("qualityType") or rep.get("quality") or rep.get("id") or f"q{idx}")
        label = str(rep.get("name") or rep.get("shortName") or labels.get(q, q))
        mtype = "hls" if ".m3u8" in url.lower() else "flv"
        codec = "H.265" if codec_key in {"hevc", "h265"} else "H.264"
        add(url, q, label, mtype, to_int(rep.get("bitrate")), to_int(rep.get("width")), to_int(rep.get("height")), codec)

    def sort_key(item: MediaItem) -> tuple[int, int]:
        try:
            rank = order.index(item.quality)
        except ValueError:
            rank = 90 if item.quality == "AUTO" else 99
        return (rank, -item.bitrate)

    return sorted(collected.values(), key=sort_key)


def normalize_live_item(item: dict[str, Any], room_key: str, rules: dict[str, Any], *, from_home: bool = False) -> LiveRoomRecord:
    if isinstance(item.get("liveStream"), dict):
        stream = item["liveStream"]
        author = item.get("author") if isinstance(item.get("author"), dict) else (stream.get("user") or {})
        stream_id = str(stream.get("id") or item.get("liveStreamId") or "")
        caption = str(stream.get("caption") or stream.get("title") or item.get("caption") or item.get("title") or "")
        cover = _first_url(stream.get("poster") or item.get("poster") or stream.get("coverUrl") or item.get("cover"))
        like_count = to_int(stream.get("likeUserCount") or stream.get("likeCount") or item.get("likeCount"))
        watching = item.get("currentWatching") or item.get("watchingCount") or ""
        living_flag = item.get("isLiving") if "isLiving" in item else stream.get("living")
    else:
        stream = item
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        stream_id = str(item.get("id") or item.get("liveStreamId") or "")
        caption = str(item.get("caption") or "")
        cover = _first_url(item.get("poster") or item.get("coverUrl"))
        like_count = to_int(item.get("likeCount"))
        watching = item.get("watchingCount") or item.get("currentWatching") or ""
        living_flag = None if from_home else item.get("living")
    streams = extract_live_streams(stream, rules)
    if from_home:
        is_live = bool(stream_id) and bool(streams)
    elif living_flag is None:
        is_live = bool(stream_id) and bool(streams)
    else:
        is_live = bool(living_flag) and bool(streams)
    if not is_live:
        streams = []
    online = to_int(re.sub(r"[^\d]", "", str(watching))) if watching else 0
    anchor_id = str(author.get("id") or author.get("user_id") or author.get("originUserId") or room_key)
    return LiveRoomRecord(
        platform="kuaishou", room_key=str(room_key), room_id=stream_id, title=caption,
        anchor_id=anchor_id, anchor_name=str(author.get("name") or author.get("user_name") or author.get("nickname") or "快手主播"),
        anchor_avatar=_first_url(author.get("avatar") or author.get("headurl") or author.get("headurls")),
        cover_url=cover, is_live=is_live, status="live" if is_live else "offline",
        online_count=online, like_count=like_count, total_viewers=f"{watching} 人观看" if watching else "",
        streams=streams,
        danmaku_available=bool((rules.get("capabilities") or {}).get("danmaku")) and bool((rules.get("capabilities") or {}).get("danmaku_guest", True)),
        danmaku_note=str(rules.get("danmaku_note") or ""),
        raw={"item": item, "from_home": from_home},
    )


def normalize_live_mobile_item(item: dict[str, Any], room_key: str, rules: dict[str, Any]) -> LiveRoomRecord:
    """H5 livev 页面 playList[0] 形态：liveStream 内含 user/caption/living/playUrls 列表。"""
    ls = item.get("liveStream") if isinstance(item.get("liveStream"), dict) else {}
    merged = dict(ls)
    merged["id"] = merged.get("id") or item.get("liveStreamId") or ""
    merged["user"] = merged.get("user") or item.get("author") or {}
    return normalize_live_item({"liveStream": merged, "author": merged["user"], "isLiving": merged.get("living")}, room_key, rules)


def parse_state_from_html(html: str, *, live_desktop: bool = False) -> dict[str, Any] | None:
    markers = ["window.__INITIAL_STATE__", "window.INIT_STATE"] if live_desktop else ["window.INIT_STATE", "window.__INITIAL_STATE__"]
    return read_js_state(html, markers)