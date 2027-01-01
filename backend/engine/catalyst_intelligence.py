"""Catalyst Intelligence adapters for TradePilot AI.

USAspending contract search is public and keyless. Insider data is normalized
from Finnhub's existing insider-transactions endpoint. Political disclosures
remain explicitly unavailable until a verified provider/API is configured.
"""
import os
import re
import time
import threading
from datetime import datetime, timezone, timedelta

import requests

USA_BASE = "https://api.usaspending.gov/api/v2"
CACHE_TTL = max(300, int(os.getenv("TRADEPILOT_CATALYST_CACHE_TTL", "21600")))
_TIMEOUT = 15
_cache = {}
_lock = threading.Lock()


def _cached(key):
    item = _cache.get(key)
    if item and time.monotonic() - item[0] < CACHE_TTL:
        return item[1]
    return None


def analyze_insider_transactions(raw, days=90):
    """Normalize Finnhub Form-4-like transactions; P is purchase, S is sale."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, min(int(days), 365)))
    rows = raw.get("data", []) if isinstance(raw, dict) else raw
    rows = rows if isinstance(rows, list) else []
    purchases, sales, ignored = [], [], 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("transactionCode") or row.get("transaction_code") or "").upper()
        raw_date = row.get("transactionDate") or row.get("filingDate") or row.get("date")
        try:
            dt = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            ignored += 1
            continue
        if dt < cutoff:
            continue
        item = {
            "date": dt.date().isoformat(),
            "name": row.get("name") or row.get("insider") or row.get("insiderName"),
            "code": code,
            "shares": row.get("share") or row.get("shares"),
            "value": row.get("value"),
            "source": "Finnhub insider transactions",
        }
        # Only open-market purchase code P is treated as a purchase.
        if code == "P":
            purchases.append(item)
        elif code == "S":
            sales.append(item)
        else:
            ignored += 1
    return {
        "source": "Finnhub",
        "window_days": days,
        "purchase_count": len(purchases),
        "sale_count": len(sales),
        "purchases": purchases[:20],
        "sales": sales[:20],
        "ignored_or_other_count": ignored,
        "verified_open_market_purchase": bool(purchases),
        "status": "ok" if rows else "empty",
    }


def discover_government_contracts(company_name, days=365, limit=8):
    """Search USAspending awards by recipient name; no API key required."""
    name = re.sub(r"\s+", " ", str(company_name or "")).strip()
    if not name:
        return {"status": "skipped", "reason": "company_name_missing", "count": 0, "items": []}
    key = (name.lower(), int(days), int(limit))
    cached = _cached(key)
    if cached is not None:
        return cached
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=max(30, min(int(days), 1095)))
    payload = {
        "filters": {
            "recipient_search_text": name.split()[:8],
            "time_period": [{"start_date": start.isoformat(), "end_date": end.isoformat()}],
            "award_type_codes": ["A", "B", "C", "D"],
        },
        "fields": [
            "Award ID", "Recipient Name", "Award Amount", "Start Date", "End Date",
            "Awarding Agency", "Awarding Sub Agency", "Description",
            "Base Obligation Date", "Recipient UEI",
        ],
        "limit": max(1, min(int(limit), 10)),
        "page": 1,
        "sort": "Award Amount",
        "order": "desc",
    }
    try:
        response = requests.post(
            USA_BASE + "/search/spending_by_award/",
            json=payload,
            headers={"User-Agent": "TradePilotAI/1.0", "Content-Type": "application/json"},
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()
        results = body.get("results", []) if isinstance(body, dict) else []
        # Avoid fuzzy false positives: recipient name must substantially match
        # the company name, not merely share a generic token.
        norm = re.sub(r"[^a-z0-9]", "", name.lower())
        items = []
        for row in results:
            recipient = str(row.get("Recipient Name") or "")
            rnorm = re.sub(r"[^a-z0-9]", "", recipient.lower())
            if not rnorm or (norm not in rnorm and rnorm not in norm):
                continue
            items.append({
                "award_id": row.get("Award ID"),
                "recipient": recipient,
                "amount_usd": row.get("Award Amount"),
                "start_date": row.get("Start Date"),
                "end_date": row.get("End Date"),
                "obligation_date": row.get("Base Obligation Date"),
                "agency": row.get("Awarding Agency"),
                "sub_agency": row.get("Awarding Sub Agency"),
                "description": row.get("Description"),
                "uei": row.get("Recipient UEI"),
                "source": "USAspending.gov",
                "url": "https://www.usaspending.gov/",
            })
        result = {
            "status": "ok",
            "source": "USAspending.gov",
            "window_days": days,
            "count": len(items),
            "items": items,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        result = {
            "status": "error", "source": "USAspending.gov", "count": 0,
            "items": [], "error": type(exc).__name__,
        }
    with _lock:
        _cache[key] = (time.monotonic(), result)
    return result


def political_monitor_status():
    """No unverified/scraped political trades are scored as facts."""
    configured = bool(os.getenv("QUIVER_API_KEY") or os.getenv("QUIVER_QUANT_API_KEY"))
    return {
        "status": "provider_configured" if configured else "not_configured",
        "source": "Quiver Quantitative (optional)",
        "message": (
            "API key found; provider adapter still requires endpoint/account validation."
            if configured else
            "No verified political-trading provider configured; no political signal is scored."
        ),
        "count": 0,
        "items": [],
    }


def build_catalyst_intelligence(symbol, company_name, insider_raw):
    insider = analyze_insider_transactions(insider_raw, days=90)
    contracts = discover_government_contracts(company_name, days=365, limit=8)
    return {
        "symbol": str(symbol or "").upper(),
        "insider": insider,
        "government_contracts": contracts,
        "political_trading": political_monitor_status(),
        "sources": ["Finnhub", "USAspending.gov"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
