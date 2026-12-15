from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from streamkeeper.platforms.douyin.signer import (
    ABogus,
    canonical_query,
    quote_plus_none,
    fake_webid,
    random_ms_token,
    signed_url,
)


def test_abogus_is_stable_for_fixed_clock_and_rng():
    kwargs = dict(rng=lambda: 0.42, clock_ms=lambda: 1_760_000_000_000)
    a = ABogus(**kwargs).sign("aweme_id=7716965554133877631&device_platform=webapp", "", "www.douyin.com")
    b = ABogus(**kwargs).sign("aweme_id=7716965554133877631&device_platform=webapp", "", "www.douyin.com")
    assert a == b
    assert len(a) > 40 and re.fullmatch(r"[A-Za-z0-9_\-=/]+", a)
    other = ABogus(**kwargs).sign("aweme_id=7716965554133877632&device_platform=webapp", "", "www.douyin.com")
    assert other != a
    # 同一输入/时钟稳定；时间变化会改变签名
    base = ABogus(**kwargs).sign("a=1")
    newer = ABogus(rng=lambda: 0.42, clock_ms=lambda: 1_760_000_001_000).sign("a=1")
    assert base != newer


def test_signed_url_canonicalizes_and_replaces_generated_params():
    raw = "aweme_id=7716965554133877631&device_platform=webapp&timestamp=1&x-secsdk-web-signature=old"
    url = signed_url("https://www.douyin.com/aweme/v1/web/aweme/detail/", raw, "uifid-abc", now_s=1760000000)
    parsed = urlparse(url)
    q = parse_qs(parsed.query)
    assert parsed.scheme == "https" and parsed.netloc == "www.douyin.com"
    assert q["timestamp"] == ["1760000000"]
    assert q["x-secsdk-web-signature"] != ["old"] and len(q["x-secsdk-web-signature"][0]) == 32
    assert q["uifid"] == ["uifid-abc"]
    assert q["aweme_id"] == ["7716965554133877631"]


def test_query_and_identity_helpers_are_url_safe():
    assert quote_plus_none("中文 a/b?c=1") == "%E4%B8%AD%E6%96%87%20a%2Fb%3Fc%3D1"
    assert canonical_query("a=hello%20world&b=%E4%B8%AD%E6%96%87") .startswith("a=hello%20world&b=")
    assert len(fake_webid(19)) == 19 and fake_webid(19).isdigit()
    assert len(random_ms_token(107)) == 107
