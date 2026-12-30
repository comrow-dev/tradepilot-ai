"""SocialAPIs adapter for public Facebook stock-tip groups."""
import os, re, time
import requests

API_KEY = os.getenv("SOCIALAPIS_KEY", "").strip()
GROUP_URL = os.getenv("TRADEPILOT_FACEBOOK_GROUP_URL", "https://www.facebook.com/groups/1112416478955930/").strip()
CACHE_TTL = max(300, int(os.getenv("SOCIALAPIS_CACHE_TTL_SECONDS", "21600")))
POST_LIMIT = max(3, min(9, int(os.getenv("SOCIALAPIS_POST_LIMIT", "9"))))
ENDPOINT = "https://api.socialapis.io/facebook/groups/posts"
_cache = {"at": 0.0, "posts": None, "error": None}
TICKER_RE = re.compile(r"(?:(?:NASDAQ|NYSE|AMEX|OTC|STO|NGM|XETRA)\s*[:/]\s*|\$)([A-Z][A-Z0-9.-]{1,6})\b", re.I)
POS = {"köp", "köptips", "köpläge", "positiv", "potential", "raket", "stiger", "uppsida", "bullish", "stark"}
NEG = {"sälj", "säljläge", "varning", "risk", "rasar", "svag", "negativ", "undvik", "bearish", "utspädning"}

def _get_posts():
    if not API_KEY:
        return [], "SOCIALAPIS_KEY saknas i Render Environment."
    now = time.monotonic()
    if _cache["posts"] is not None and now - _cache["at"] < CACHE_TTL:
        return _cache["posts"], _cache["error"]
    try:
        response = requests.get(ENDPOINT, headers={"x-api-token": API_KEY},
            params={"link": GROUP_URL, "limit": POST_LIMIT, "timezone": "UTC"}, timeout=30)
        response.raise_for_status()
        posts = (response.json().get("data") or {}).get("posts") or []
        if not isinstance(posts, list):
            raise ValueError("SocialAPIs response missing data.posts list")
        _cache.update(at=now, posts=posts, error=None)
        return posts, None
    except requests.HTTPError as exc:
        error = f"SocialAPIs HTTP {exc.response.status_code if exc.response is not None else 'unknown'}"
    except requests.Timeout:
        error = "SocialAPIs timeout (30 seconds)"
    except Exception as exc:
        error = f"SocialAPIs {type(exc).__name__}: {str(exc)[:160]}"
    if _cache["posts"] is not None:
        return _cache["posts"], error
    _cache.update(at=now, posts=[], error=error)
    return [], error

def _post_text(post):
    values = post.get("values") or {}
    text = values.get("text") if isinstance(values, dict) else ""
    return str(text or post.get("text") or post.get("message") or post.get("content") or "").strip()

def _sentiment(text):
    words = re.findall(r"[a-zåäö]+", text.lower())
    p, n = sum(w in POS for w in words), sum(w in NEG for w in words)
    return round((p-n)/(p+n), 3) if p+n else 0.0

def discover_facebook_tickers():
    """Return unique explicit tickers, signal objects, and source stats."""
    posts, error = _get_posts()
    tickers, signals, seen = [], [], set()
    for post in posts:
        text = _post_text(post)
        details = post.get("details") or {}
        post_url = str(details.get("post_link") or GROUP_URL)
        sentiment = _sentiment(text)
        for match in TICKER_RE.finditer(text):
            ticker = match.group(1).upper().strip()
            key = (ticker, post_url)
            if key in seen:
                continue
            seen.add(key)
            if ticker not in tickers:
                tickers.append(ticker)
            context = text[max(0, match.start()-300):min(len(text), match.end()+300)]
            signals.append({
                "ticker": ticker, "source": "Facebook – Aktietips (SocialAPIs)",
                "source_kind": "facebook_group", "source_weight": 0.9,
                "url": post_url, "title": text[:300] or "Facebook group post",
                "sentiment_score": sentiment,
                "signal_type": "public_web_influencer_mention",
                "context": context[:800], "collected_at": int(time.time()),
            })
    source = {"source": "Facebook – Aktietips (SocialAPIs)", "url": GROUP_URL,
        "kind": "facebook_group", "articles_scanned": len(posts), "signals": len(signals),
        "status": "error" if error else "ok", "cache_ttl_seconds": CACHE_TTL}
    if error: source["error"] = error
    stats = {"sources": [source], "errors": [{"source": source["source"], "error": error}] if error else [],
        "posts_returned": len(posts), "tickers_found": len(tickers)}
    return tickers, signals, stats
