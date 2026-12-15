"""抖音 Web 端纯算签名（仅用于公开游客态只读接口）。

模块职责严格限定为“签名算法”，不包含 HTTP、Cookie 或业务解析：
- ``ABogus``：a_bogus（作品/评论/用户/直播 im 接口）
- ``XBogus`` / ``live_signature``：直播长连接签名（备用）
- ``signed_url``：x-secsdk-web-signature 规范化 URL
- ``sm3``：国密散列（a_bogus 内部使用）

算法行为以 2026-12 现网接口实测为准；平台升级签名版本时，只需替换本文件并同步规则版本号。
"""
from __future__ import annotations

import hashlib
import random
import struct
import time
from typing import Callable, Iterable
from urllib.parse import quote, unquote_plus

PROFILE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
)
PROFILE_GEO = (2560, 1215, 2560, 1392, 2560, 1392, 2560, 1440)
PROFILE_PLATFORM = "Win32"

# ---------------------------------------------------------------- SM3
_SM3_IV = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600, 0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]
_MASK32 = 0xFFFFFFFF


def _rotl(x: int, n: int) -> int:
    n &= 31
    x &= _MASK32
    return ((x << n) | (x >> (32 - n))) & _MASK32 if n else x


def _p0(x: int) -> int:
    return (x ^ _rotl(x, 9) ^ _rotl(x, 17)) & _MASK32


def _p1(x: int) -> int:
    return (x ^ _rotl(x, 15) ^ _rotl(x, 23)) & _MASK32


def _sm3_block(v: list[int], block: bytes, offset: int) -> list[int]:
    w = [0] * 68
    for i in range(16):
        o = offset + i * 4
        w[i] = (block[o] << 24) | (block[o + 1] << 16) | (block[o + 2] << 8) | block[o + 3]
    for j in range(16, 68):
        w[j] = (_p1(w[j - 16] ^ w[j - 9] ^ _rotl(w[j - 3], 15)) ^ _rotl(w[j - 13], 7) ^ w[j - 6]) & _MASK32
    a, b, c, d, e, f, g, h = v
    for j in range(64):
        tj = 0x79CC4519 if j < 16 else 0x7A879D8A
        ss1 = _rotl(((_rotl(a, 12) + e + _rotl(tj, j)) & _MASK32), 7)
        ss2 = (ss1 ^ _rotl(a, 12)) & _MASK32
        ff = (a ^ b ^ c) if j < 16 else ((a & b) | (a & c) | (b & c))
        gg = (e ^ f ^ g) if j < 16 else ((e & f) | ((~e & _MASK32) & g))
        tt1 = (ff + d + ss2 + (w[j] ^ w[j + 4])) & _MASK32
        tt2 = (gg + h + ss1 + w[j]) & _MASK32
        d = c
        c = _rotl(b, 9)
        b = a
        a = tt1
        h = g
        g = _rotl(f, 19)
        f = e
        e = _p0(tt2)
    return [x ^ y for x, y in zip((a, b, c, d, e, f, g, h), v)]


def sm3(message: bytes | str) -> bytes:
    msg = message.encode("utf-8") if isinstance(message, str) else bytes(message)
    bit_len = len(msg) * 8
    pad_len = ((len(msg) + 9 + 63) >> 6) << 6
    buf = bytearray(pad_len)
    buf[: len(msg)] = msg
    buf[len(msg)] = 0x80
    buf[-8:] = struct.pack(">Q", bit_len)
    v = _SM3_IV
    for i in range(0, pad_len, 64):
        v = _sm3_block(v, bytes(buf), i)
    return b"".join(struct.pack(">I", x & _MASK32) for x in v)


# ---------------------------------------------------------------- primitives
def b64_custom(data: Iterable[int], alphabet: str) -> str:
    arr = [int(x) & 0xFF for x in data]
    out: list[str] = []
    for i in range(0, len(arr), 3):
        n = min(3, len(arr) - i)
        v = (arr[i] << 16) | ((arr[i + 1] if n > 1 else 0) << 8) | (arr[i + 2] if n > 2 else 0)
        out.append(alphabet[(v >> 18) & 63])
        out.append(alphabet[(v >> 12) & 63])
        out.append(alphabet[(v >> 6) & 63] if n > 1 else "=")
        out.append(alphabet[v & 63] if n > 2 else "=")
    return "".join(out)


def rc4(key: list[int], data: Iterable[int]) -> list[int]:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    out: list[int] = []
    i = 0
    j = 0
    for b in data:
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out.append((int(b) & 255) ^ s[(s[i] + s[j]) & 255])
    return out


def md5_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.md5(data).hexdigest()


def quote_plus_none(value: object) -> str:
    """等价于 JS encodeURIComponent：仅保留 A-Z a-z 0-9 - _ . ! ~ * ' ( )。"""
    return quote(str(value), safe="-_.!~*'()")


def canonical_query(query: str) -> str:
    parts: list[str] = []
    for pair in query.split("&"):
        if not pair:
            continue
        k, _, v = pair.partition("=")
        parts.append(f"{unquote_plus(k)}={quote_plus_none(unquote_plus(v))}")
    return "&".join(parts)


def signed_url(base: str, raw_query: str, uifid: str = "", *, now_s: int | None = None) -> str:
    kept = [
        p for p in raw_query.split("&")
        if p and p.split("=", 1)[0] not in {"timestamp", "x-secsdk-web-signature"}
    ]
    canon = canonical_query("&".join(kept))
    names = [p.split("=", 1)[0] for p in canon.split("&") if p]
    if "uifid" not in names and uifid:
        canon = f"{canon}&uifid={quote_plus_none(uifid)}" if canon else f"uifid={quote_plus_none(uifid)}"
    ts = int(now_s if now_s is not None else time.time())
    signed = f"{canon}&timestamp={ts}" if canon else f"timestamp={ts}"
    uifid_value = ""
    for pair in signed.split("&"):
        if pair.startswith("uifid="):
            uifid_value = unquote_plus(pair[6:])
            break
    if not uifid_value and uifid:
        uifid_value = uifid
    signature = md5_hex(f"{uifid_value}_{ts}_A96D855A08C0A9707F8BEF0D9A527E4E_{signed}")
    return f"{base}?{signed}&x-secsdk-web-signature={signature}"


# ---------------------------------------------------------------- a_bogus
_SALT = "dhzx"
_SDK_VERSION_CODE = 1
_SDK_MINOR_CODE = 12
_HOST_ABOGUS = {
    "www.douyin.com": (8, 132, 1, 1),
    "login.douyin.com": (14, 0, 0, 0),
}
_HOST_APP_IDS = {
    "www.douyin.com": (6383, 11881),
    "live.douyin.com": (6383, 7571),
    "creator.douyin.com": (2906, 33638),
    "login.douyin.com": (6383, 6241),
}
_FORTNIGHT_EPOCH = 1721836800000
_COUNTER_INIT = 2
_RC4_KEY_BYTE = 211
_ALPHABET_S3 = "ckdp1h4ZKsUB80/Mfvw36XIgR25+WQAlEi7NLboqYTOPuzmFjJnryx9HVGDaStCe"
_ALPHABET_S4 = "Dkdpgh2ZmsQB80/MfvV36XI1R45-WUAlEixNLwoqYTOPuzKFjJnry79HbGcaStCe"
_BROWSER_OFFSET = {"Chrome": 0, "Firefox": 40, "Safari": 81, "Edge": 125, "Huawei": 170}
_A98_PERM = [
    34, 44, 56, 61, 73, 29, 70, 45, 35, 49, 38, 66, 51, 68, 28, 48, 64, 47, 30, 71, 26, 55, 31, 69, 59, 40, 62, 63, 27,
    72, 41, 74, 57, 52, 42, 39, 33, 67, 53, 43, 65, 46, 36, 24, 60, 32, 79, 80, 84, 85,
]
_CHK_FIELDS = [
    24, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 51, 52, 53,
    55, 56, 57, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 79, 80, 84, 85,
]


def browser_name(ua: str) -> str:
    import re

    table = [
        ("Huawei", [r"\bhuawei\b"]),
        ("Chrome", [r"(chrome)\/([\w.]+)(?!.*chromium)"]),
        ("Edge", [r"(edg|edge)\/([\w.]+)"]),
        ("Firefox", [r"\bfocus\/([\w.]+)", r"fxios\/([-\w.]+)", r"mobile vr; rv:([\w.]+)\).+firefox", r"(firefox)\/([\w.]+)"]),
        ("IE", [r"(msie |trident.*rv:)([\w.]+)"]),
        ("Opera", [r"(opera|opr)\/([\w.]+)"]),
        ("Safari", [r"(safari)\/([\w.]+)(?!.*chrome)"]),
    ]
    for name, regs in table:
        if any(re.search(r, ua, re.I) for r in regs):
            return name
    return "Other"


def _rc4_variant(key: list[int], data: list[int]) -> list[int]:
    s = [255 - i for i in range(256)]
    j = 0
    for i in range(256):
        j = (j * s[i] + j + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out: list[int] = []
    i = 0
    j = 0
    for b in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) % 256])
    return out


def _str_to_bytes(s: str) -> list[int]:
    out: list[int] = []
    for ch in s:
        c = ord(ch)
        if c & 0xFF00:
            out.extend([(c >> 8) & 255, c & 255])
        else:
            out.append(c)
    return out


def _le(value: int, count: int) -> list[int]:
    return [(int(value) // (2 ** (8 * i))) & 255 for i in range(count)]


def _blend(c0: int, c1: int, r0: int, r1: int) -> list[int]:
    return [(r0 & 170) | (c0 & 85), (r0 & 85) | (c0 & 170), (r1 & 170) | (c1 & 85), (r1 & 85) | (c1 & 170)]


def _expand(arr: list[int], next_rand: Callable[[], float]) -> list[int]:
    out: list[int] = []
    i = 0
    while i < len(arr):
        if i + 2 < len(arr):
            r = int(next_rand() * 1000) & 255
            out.append((r & 145) | (arr[i] & 110))
            out.append((r & 66) | (arr[i + 1] & 189))
            out.append((r & 44) | (arr[i + 2] & 211))
            out.append((arr[i] & 145) | (arr[i + 1] & 66) | (arr[i + 2] & 44))
        else:
            out.append(arr[i])
            if i + 1 < len(arr) and arr[i + 1]:
                out.append(arr[i + 1])
        i += 3
    return out


def _escape_digest(digest: bytes, idx: int, reserved: int, fallback: int, force: bool) -> int:
    v = digest[idx] if idx < len(digest) else fallback
    while v == reserved:
        idx += 1
        v = digest[idx] if idx < len(digest) else fallback
    return reserved if force else v


def _counter_bucket(c: int) -> int:
    return 3 if c > 10745 else 4 if c > 1283 else 5 if c > 139 else 6


class ABogus:
    """a_bogus 纯算签名器。每次调用自增计数器，与浏览器会话行为一致。"""

    def __init__(
        self,
        *,
        ua: str = PROFILE_UA,
        rng: Callable[[], float] | None = None,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        self.counter = _COUNTER_INIT
        self.ua = ua
        self.offset_name = browser_name(ua)
        self._rng = rng or random.random
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    def sign(self, query: str, body: str = "", host: str = "www.douyin.com") -> str:
        aid, page_id = _HOST_APP_IDS.get(host, _HOST_APP_IDS["www.douyin.com"])
        cfg = _HOST_ABOGUS.get(host)
        sdk_minor = cfg[0] if cfg else _SDK_MINOR_CODE
        l40, l41, l42 = (cfg[1], cfg[2], cfg[3]) if cfg else (0, 0, 0)
        L: dict[int, object] = {}
        self.counter += 1
        L[12] = 3
        t = int(self._clock_ms())
        L[14] = t
        v129 = _SDK_VERSION_CODE
        v14 = sdk_minor
        h1 = sm3(sm3(query + _SALT))
        h2 = sm3(sm3(body + _SALT))
        ua_cipher = _rc4_variant(
            [v129 // 256, v129 % 256, v14 % 256],
            [ord(c) for c in self.ua.strip()],
        )
        h_ua = sm3(b64_custom(ua_cipher, _ALPHABET_S3))
        ink = t - 1
        L[24] = 41
        L[25] = [1, 0, 1, 0, 1]
        L[26] = int((t - _FORTNIGHT_EPOCH) / 1000 / 60 / 60 / 24 / 14)
        L[27] = _counter_bucket(self.counter)
        L[28] = 3
        for i, b in enumerate(_le(t, 6)):
            L[29 + i] = b
        L[35], L[36] = _le(v129, 2)
        flags = 1 | (int(browser_name(self.ua) == "Firefox") << 5)
        L[38], L[39] = _le(flags, 2)
        L[40], L[41], L[42], L[43] = l40, l41, l42, 0
        for i, b in enumerate(_le(v14, 4)):
            L[44 + i] = b
        L[48], L[49] = h1[9], h1[18]
        L[51] = _escape_digest(h1, 3, 11, 12, bool(flags & 2))
        L[52], L[53] = h2[10], h2[19]
        L[55] = _escape_digest(h2, 4, 8, 9, bool(flags & 4))
        L[56], L[57] = h_ua[11], h_ua[21]
        L[59] = _escape_digest(h_ua, 5, 12, 13, bool(flags & 8))
        for i, b in enumerate(_le(ink, 6)):
            L[60 + i] = b
        L[66] = L[12]
        for i, b in enumerate(_le(page_id, 4)):
            L[67 + i] = b
        for i, b in enumerate(_le(aid, 4)):
            L[71 + i] = b
        L[77] = _str_to_bytes("|".join([*(str(x) for x in PROFILE_GEO), PROFILE_PLATFORM]))
        L[78] = len(L[77])  # type: ignore[arg-type]
        L[79], L[80] = _le(L[78], 2)  # type: ignore[arg-type]
        L[81] = f"{(t + 3) & 255},"
        L[82] = _str_to_bytes(L[81])  # type: ignore[arg-type]
        L[83] = len(L[82])  # type: ignore[arg-type]
        L[84], L[85] = _le(L[83], 2)  # type: ignore[arg-type]

        v6 = self._rng() * 65535
        a8 = _blend(L[25][0], L[25][1], int(v6) & 255, (int(v6) >> 8) & 255)  # type: ignore[index]
        self._rng()  # 与浏览器端随机消耗顺序保持一致
        r144 = self._rng()
        if flags & 64:
            r = int(r144 * 109)
            check = r + 110 + (r % 2)
        else:
            r = int(r144 * 240)
            check = r + (r % 2) + 1 if r > 109 else r
        perm = (int(self._rng() * 255) & 77) | 2 | 16 | 32 | 128
        a8.extend(_blend(L[25][2], L[25][3], check, perm))  # type: ignore[index]
        chk = 0
        for b in [*a8, *(_CHK_FIELDS_ENSURE(L, s) for s in _CHK_FIELDS)]:
            chk ^= b
        L[87] = chk
        a98 = [*(L[s] for s in _A98_PERM), *L[77], *L[82], L[87]]  # type: ignore[index, misc]
        hr0 = int(self._rng() * 65535) & 255
        offset = int(self._rng() * 40) + _BROWSER_OFFSET.get(self.offset_name, 210)
        L[89] = _blend(3, 82, hr0, offset)
        plain = [*a8, *_expand([int(x) for x in a98], self._rng)]
        cipher = _rc4_variant([_RC4_KEY_BYTE], [x & 0xFFFF for x in plain])
        return b64_custom([*L[89], *(c & 255 for c in cipher)], _ALPHABET_S4)  # type: ignore[index, misc]


def _CHK_FIELDS_ENSURE(table: dict[int, object], key: int) -> int:
    v = table.get(key, 0)
    return int(v) if isinstance(v, (int, float)) else 0


# ---------------------------------------------------------------- X-Bogus / 直播长连接签名
_XB_ALPHABET = "Dkdpgh4ZKsQB80/Mfvw36XI1R25+WUAlEi7NLboqYTOPuzmFjJnryx9HVGcaStCe"
_XB_ENV_FLAGS = 1 | (1 << 3)
_XB_V14 = 4 | 8


class XBogus:
    def __init__(self, *, rng: Callable[[], float] | None = None) -> None:
        self.counter = 0
        self._rng = rng or random.random

    def sign(self, stub_hex: str, payload: str = "") -> str:
        r1, r2, r3 = self._rng(), self._rng(), self._rng()
        h1 = hashlib.md5(hashlib.md5(payload.encode("utf-8")).digest()).digest()
        h2 = hashlib.md5(bytes.fromhex(stub_hex)).digest()
        counter = self.counter + 1
        self.counter += 1
        plain = [
            counter & 0x3F, (counter >> 8) & 255, _XB_ENV_FLAGS, _XB_V14,
            h1[14], h1[15], h2[14], h2[15], int(255 * r2) & 255,
        ]
        chk = 0
        for b in plain:
            chk ^= b
        key_byte = int(255 * r3) & 255
        cipher = rc4([key_byte], [*plain, chk])
        eef = (1 << 6) | ((int(100 * r1) & 1) << 4)
        return b64_custom([eef, key_byte, *cipher], _XB_ALPHABET)


def live_signature(xb: XBogus, room_id: str, user_unique_id: str) -> str:
    raw = (
        "live_id=1,aid=6383,version_code=180800,webcast_sdk_version=1.0.15,"
        f"room_id={room_id},sub_room_id=,sub_channel_id=,did_rule=3,"
        f"user_unique_id={user_unique_id},device_platform=web,device_type=,ac=,identity=audience"
    )
    return xb.sign(md5_hex(raw))


# ---------------------------------------------------------------- 游客标识
_MSTOKEN_BASE = "ABCDEFGHIGKLMNOPQRSTUVWXYZabcdefghigklmnoqrstuvwxyz0123456789="
# 上游字符集保留原始顺序（含重复 i，这是历史行为）；仅用于生成随机 msToken。
_MSTOKEN_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789="
_SV_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def random_ms_token(length: int = 107) -> str:
    rng = random.SystemRandom()
    return "".join(rng.choice(_MSTOKEN_CHARS) for _ in range(length))


def fake_webid(length: int = 19) -> str:
    rng = random.SystemRandom()
    return "".join(str(rng.randint(0, 9)) for _ in range(length))


def sv_web_id(now_ms: int | None = None) -> str:
    rng = random.SystemRandom()
    ts = int((now_ms if now_ms is not None else time.time() * 1000) / 1000)
    # JS Number.toString(36)
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    n = ts
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    out = out or "0"
    r = lambda k: "".join(rng.choice(_SV_CHARSET) for _ in range(k))  # noqa: E731
    groups = [r(8), r(4), "4" + r(3), rng.choice("89ab") + r(3), r(12)]
    return f"verify_{out}_{'_'.join(groups)}"


def encode_strdata(plaintext: str, nonce: int) -> str:
    return b64_custom([0x41, nonce, *rc4([nonce], plaintext.encode("utf-8"))], _XB_ALPHABET)