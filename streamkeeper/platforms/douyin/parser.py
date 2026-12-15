"""抖音原始响应 → 领域模型。所有字段访问都容错，平台新增/缺失字段不会导致采集崩溃。"""
from __future__ import annotations

import re
from typing import Any

from streamkeeper.core.models import CommentRecord, LiveRoomRecord, MediaItem, WorkRecord, to_int

EMOJI_RE = re.compile(r"\[[^\[\]\s]{1,12}\]")
WWW = "https://www.douyin.com"


def pick_url(value: Any) -> str:
    """从抖音常见的 {url_list:[...]} / 字符串 / 列表结构中取最优 URL（优先 https）。"""
    if not value:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("url_list", "urlList", "urls", "download_url_list"):
            if value.get(key):
                return pick_url(value[key])
        return str(value.get("url") or value.get("src") or "")
    if isinstance(value, (list, tuple)):
        urls = [str(x.get("url") if isinstance(x, dict) else x) for x in value if x]
        urls = [u for u in urls if u.startswith("http")]
        if not urls:
            return ""
        https = [u for u in urls if u.startswith("https://")]
        # 优先非 water 标记的地址
        clean = [u for u in (https or urls) if "watermark" not in u.lower()]
        return (clean or https or urls)[0]
    return ""


def pick_video_url(addr: dict[str, Any] | None) -> str:
    if not isinstance(addr, dict):
        return ""
    urls = addr.get("url_list") or []
    good = [u for u in urls if isinstance(u, str) and u.startswith("http")]
    if not good:
        return ""
    # 抖音部分 playwm 地址带水印，优先非 watermark 与 play 地址
    non_wm = [u for u in good if "watermark=1" not in u and "/playwm/" not in u]
    return (non_wm or good)[0]


def _resolution(gear: str = "", addr: dict[str, Any] | None = None) -> int:
    m = re.search(r"(?:normal_|low_)?(\d{3,4})(?:_|$)", str(gear or ""))
    if m:
        return int(m.group(1))
    addr = addr or {}
    w, h = to_int(addr.get("width")), to_int(addr.get("height"))
    return min(w, h) if w and h else 0


def build_qualities(video: dict[str, Any]) -> list[MediaItem]:
    out: list[MediaItem] = []
    seen: set[tuple[str, str]] = set()
    headers = {"referer": f"{WWW}/"}

    def add(url: str, quality: str, label: str, *, bitrate: int = 0, codec: str = "H.264", resolution: int = 0, watermark: bool = False, video_id: str = "") -> None:
        if not url or (url, quality) in seen:
            return
        seen.add((url, quality))
        out.append(MediaItem(url=url, quality=quality, label=label, media_type="video", width=resolution, height=resolution,
                             bitrate=bitrate, codec=codec, watermark=watermark, video_id=video_id, headers=headers))

    base_addr = video.get("play_addr") or {}
    base_res = _resolution("", base_addr) or min(to_int(base_addr.get("width")), to_int(base_addr.get("height"))) or min(to_int(video.get("width")), to_int(video.get("height")))
    add(pick_video_url(base_addr), "origin" if (video.get("play_addr") or {}).get("data_size") else "default",
        f"{base_res}P 默认" if base_res else "默认画质", resolution=base_res, video_id=str(base_addr.get("uri") or ""))
    for item in video.get("bit_rate") or []:
        if not isinstance(item, dict):
            continue
        addr = item.get("play_addr") or {}
        res = _resolution(str(item.get("gear_name") or ""), addr)
        codec = "H.265" if item.get("is_h265") or item.get("is_bytevc1") else "H.264"
        kbps = round(to_int(item.get("bit_rate")) / 1000)
        q = f"{res}p" if res else f"br{kbps or 0}"
        add(pick_video_url(addr), q, f"{res}P {codec}" + (f" · {kbps}kbps" if kbps else ""), bitrate=kbps, codec=codec,
            resolution=res, video_id=str(addr.get("uri") or ""))
    for key, quality, label, codec in (
        ("play_addr_h264", "h264", "H.264 兼容", "H.264"),
        ("play_addr_265", "h265", "H.265 高清", "H.265"),
    ):
        addr = video.get(key) or {}
        add(pick_video_url(addr), quality, label, codec=codec, resolution=_resolution("", addr), video_id=str(addr.get("uri") or ""))
    dl = video.get("download_addr") or {}
    add(pick_video_url(dl), "watermark", "带水印原片（下载地址）", resolution=_resolution("", dl), watermark=True, video_id=str(dl.get("uri") or ""))
    out.sort(key=lambda m: (m.watermark, -(m.width or 0), -(m.bitrate or 0)))
    return out


def normalize_aweme(a: dict[str, Any]) -> WorkRecord:
    video = a.get("video") or {}
    music = a.get("music") or {}
    author = a.get("author") or {}
    stats = a.get("statistics") or {}
    images_raw = a.get("images") or []
    # 图文作品：images 非空或 aweme_type==68（部分新版为 150，仍以 images 为准）
    is_images = bool(images_raw) or to_int(a.get("aweme_type")) == 68
    images: list[dict[str, Any]] = []
    for i, img in enumerate(images_raw):
        if not isinstance(img, dict):
            continue
        url = pick_url(img)
        if not url:
            continue
        dl_url = pick_url(img.get("download_url_list")) or url
        images.append({
            "index": i, "url": url, "download_url": dl_url,
            "width": to_int(img.get("width")), "height": to_int(img.get("height")),
        })
    qualities = [] if is_images else build_qualities(video)
    cover = video.get("cover") or video.get("origin_cover") or {}
    aweme_id = str(a.get("aweme_id") or "")
    desc = str(a.get("desc") or "")
    share_url = str(a.get("share_url") or f"{WWW}/{'note' if is_images else 'video'}/{aweme_id}")
    media = {
        "qualities": [q.as_dict() for q in qualities],
        "images": images,
        "music": {"title": music.get("title") or music.get("music_name") or "", "author": music.get("author") or "",
                  "url": pick_url(music.get("play_url")), "cover": pick_url(music.get("cover_large")) or pick_url(music.get("cover_medium"))},
        "video": {"video_id": str((video.get("play_addr") or {}).get("uri") or ""), "width": to_int(video.get("width")), "height": to_int(video.get("height")), "ratio": video.get("ratio") or ""},
    }
    return WorkRecord(
        platform="douyin", work_id=aweme_id, work_type="image" if is_images else "video", desc=desc,
        author_id=str(author.get("uid") or author.get("sec_uid") or ""), author_name=str(author.get("nickname") or ""),
        author_avatar=pick_url(author.get("avatar_larger")) or pick_url(author.get("avatar_thumb")),
        author_sec_uid=str(author.get("sec_uid") or ""), author_unique_id=str(author.get("unique_id") or author.get("short_id") or ""),
        cover_url=pick_url(cover), duration_ms=to_int(video.get("duration")), create_time=to_int(a.get("create_time")),
        share_url=share_url,
        stats={"digg": to_int(stats.get("digg_count")), "comment": to_int(stats.get("comment_count")),
               "collect": to_int(stats.get("collect_count")), "share": to_int(stats.get("share_count")), "play": to_int(stats.get("play_count"))},
        media=media, raw=a,
    )


def extract_aweme(detail_json: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(detail_json, dict):
        return None
    if isinstance(detail_json.get("aweme_detail"), dict):
        return detail_json["aweme_detail"]
    for key in ("aweme_list", "awemeList", "items"):
        arr = detail_json.get(key)
        if isinstance(arr, list) and arr and isinstance(arr[0], dict):
            return arr[0]
    data = detail_json.get("data")
    if isinstance(data, dict) and isinstance(data.get("aweme_detail"), dict):
        return data["aweme_detail"]
    return None


def normalize_comment(c: dict[str, Any], *, root_comment_id: str = "", work_id: str = "") -> CommentRecord:
    user = c.get("user") or {}
    sticker = c.get("sticker") or {}
    sticker_url = pick_url(sticker.get("static_url")) or pick_url(sticker.get("animate_url")) or pick_url(sticker.get("url"))
    images: list[dict[str, Any]] = []
    for img in c.get("image_list") or []:
        if not isinstance(img, dict):
            continue
        origin = img.get("origin_url") or img.get("crop_url") or {}
        url = pick_url(origin)
        if not url:
            continue
        images.append({"url": url, "thumb": pick_url(img.get("crop_url")) or url, "width": to_int(origin.get("width")), "height": to_int(origin.get("height"))})
    text = str(c.get("text") or "")
    level = 2 if root_comment_id else 1
    cid = str(c.get("cid") or "")
    parent = str(c.get("reply_id") or "") if level == 2 else ""
    root = root_comment_id or str(c.get("reply_comment_id") or "") or cid
    # reply_to_reply_id 才是被回复的二级评论 id；reply_id 在部分响应里指向一级评论
    reply_to = str(c.get("reply_to_reply_id") or "") or (parent if parent and parent != root else "")
    return CommentRecord(
        comment_id=cid, work_id=work_id, root_id=root if level == 2 else cid,
        parent_id=reply_to or (root if level == 2 else ""), level=level,
        user_id=str(user.get("uid") or user.get("sec_uid") or ""), user_name=str(user.get("nickname") or "匿名用户"),
        user_avatar=pick_url(user.get("avatar_thumb")) or pick_url(user.get("avatar_medium")),
        text=text, emoji=EMOJI_RE.findall(text), sticker_url=sticker_url, images=images,
        like_count=to_int(c.get("digg_count")), reply_count=to_int(c.get("reply_comment_total")),
        ip_label=str(c.get("ip_label") or ""), is_author=bool(c.get("is_author")), create_time=to_int(c.get("create_time")), raw=c,
    )


def normalize_user(u: dict[str, Any]) -> dict[str, Any]:
    room = u.get("room_data")
    if isinstance(room, str):
        try:
            import json
            room = json.loads(room)
        except Exception:
            room = None
    room = room or {}
    owner = room.get("owner") or {}
    return {
        "author_id": str(u.get("uid") or ""), "sec_uid": str(u.get("sec_uid") or ""),
        "unique_id": str(u.get("unique_id") or u.get("short_id") or ""), "nickname": str(u.get("nickname") or ""),
        "avatar": pick_url(u.get("avatar_larger")) or pick_url(u.get("avatar_thumb")),
        "signature": str(u.get("signature") or ""), "follower_count": to_int(u.get("follower_count")),
        "following_count": to_int(u.get("following_count")), "work_count": to_int(u.get("aweme_count")),
        "live_status": to_int(u.get("live_status")), "live_room_key": str(room.get("id_str") or owner.get("web_rid") or u.get("room_id") or ""),
        "profile": u,
    }


def _stream_map(room: dict[str, Any], web: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    hls: dict[str, str] = {}
    flv: dict[str, str] = {}
    for src in (room.get("stream_url") or {}, web or {}):
        if not isinstance(src, dict):
            continue
        for k, v in (src.get("hls_pull_url_map") or {}).items():
            if isinstance(v, str) and v.startswith("http"):
                hls.setdefault(str(k), v)
        for k, v in (src.get("flv_pull_url") or {}).items():
            if isinstance(v, str) and v.startswith("http"):
                flv.setdefault(str(k), v)
    for src in (room.get("stream_url") or {}, web or {}):
        if isinstance(src, dict):
            default = src.get("hls_pull_url") or src.get("rtmp_pull_url")
            if isinstance(default, str) and default.startswith("http"):
                hls.setdefault("default", default)
    return hls, flv


def normalize_room(room: dict[str, Any], web_rid: str, web_stream: dict[str, Any] | None = None, live_order: list[str] | None = None, live_labels: dict[str, str] | None = None) -> LiveRoomRecord:
    web_stream = web_stream or {}
    owner = room.get("owner") or {}
    title = str(room.get("title") or "")
    status = to_int(room.get("status"))
    hls, flv = _stream_map(room, web_stream)
    labels = live_labels or {"FULL_HD1": "超清", "HD1": "高清", "SD1": "标清", "SD2": "流畅"}
    order = live_order or ["FULL_HD1", "HD1", "SD1", "SD2", "default"]

    def sort_key(q: str) -> tuple[int, int, int]:
        base = q.rsplit("_", 1)[0] if re.search(r"_\d+$", q) else q
        try:
            idx = order.index(base)
        except ValueError:
            try:
                idx = order.index(q)
            except ValueError:
                idx = 99
        # 同档位 HLS 优先（录制时重连更稳），其次按码率编号大的优先
        num = to_int(q.rsplit("_", 1)[1]) if re.search(r"_\d+$", q) else 0
        return (idx, -num, 0)

    stream_items: list[MediaItem] = []
    for q in sorted(set(hls) | set(flv), key=sort_key):
        base = q.rsplit("_", 1)[0] if re.search(r"_\d+$", q) else q
        label = labels.get(base, labels.get(q, q))
        proto = "hls" if q in hls else "flv"
        url = hls.get(q) or flv.get(q) or ""
        if not url:
            continue
        stream_items.append(MediaItem(url=url, quality=q, label=f"{label}" + (f" · {q}" if q not in labels and q != "default" else ""), media_type=proto, codec="H.264"))
    # 同档位仅保留 HLS；若只有 FLV 则保留 FLV
    dedup: list[MediaItem] = []
    seen_label: set[str] = set()
    for s in stream_items:
        base = s.quality.rsplit("_", 1)[0] if re.search(r"_\d+$", s.quality) else s.quality
        key = base if base in labels else s.quality
        if key in seen_label and s.media_type == "flv":
            continue
        seen_label.add(key)
        dedup.append(s)
    stats = room.get("room_view_stats") or room.get("stats") or {}
    online = to_int(stats.get("display_value")) or to_int(room.get("user_count")) or to_int((room.get("stats") or {}).get("total_user"))
    room_id = str(room.get("id_str") or room.get("id") or "")
    return LiveRoomRecord(
        platform="douyin", room_key=str(web_rid), room_id=room_id, title=title,
        anchor_id=str(owner.get("id_str") or owner.get("id") or ""), anchor_name=str(owner.get("nickname") or ""),
        anchor_avatar=pick_url(owner.get("avatar_thumb")), cover_url=pick_url(room.get("cover")) or pick_url(room.get("room_cover")),
        is_live=(status == 2), status="live" if status == 2 else "offline", online_count=online,
        like_count=to_int((room.get("stats") or {}).get("total_favorited")), total_viewers=str(stats.get("display_value") or ""),
        streams=dedup, danmaku_available=True, raw={"room": room, "web_stream_url": web_stream},
    )