import os
import math
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.engine.pipeline import scan_market as pipeline_scan_market
from backend.engine.claude_review import submit_review, build_review_block, is_enabled as claude_enabled

ROOT = Path(__file__).resolve().parent.parent
FINNHUB_KEY = os.getenv("FINNHUB_API_KEY", "").strip()
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip()

log = logging.getLogger("uvicorn.error")

app = FastAPI(title="TradePilot AI", version="4.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

AGENTS = [
    {"id":"ATLAS","role":"Chief AI","label":"Samordning","description":"Prioriterar kandidater och sammanför agenternas fynd."},
    {"id":"NOVA","role":"Market Scanner","label":"Scanning","description":"Letar micro-cap och small-cap kandidater."},
    {"id":"ORION","role":"Momentum","label":"Teknisk","description":"Analyserar prisrörelse, momentum och volym."},
    {"id":"SPECTRA","role":"News & Catalyst","label":"Nyheter","description":"Letar färska nyheter och möjliga catalysts."},
    {"id":"HUNTER","role":"SEC / Filings","label":"SEC","description":"Kontrollerar emissioner, filingar och insiderdata."},
    {"id":"VECTOR","role":"Fundamentals","label":"Bolagsdata","description":"Kompletterar bolags- och värderingsdata."},
    {"id":"SCOUT","role":"Sentiment","label":"Sentiment","description":"Bedömer marknadens ton och signalstyrka."},
    {"id":"CLOSER","role":"Risk Manager","label":"Risk","description":"Beräknar entry, stop-loss, targets och risk/reward."},
]

def num(x, default=0.0):
    try:
        v = float(x)
        return default if math.isnan(v) or math.isinf(v) else v
    except Exception:
        return default

@app.get("/")
def home():
    return FileResponse(ROOT / "frontend" / "index.html")

@app.get("/style.css")
def css():
    return FileResponse(ROOT / "frontend" / "style.css", media_type="text/css")

@app.get("/app.js")
def js():
    return FileResponse(ROOT / "frontend" / "app.js", media_type="application/javascript")

@app.get("/api/health")
def health():
    return {"ok": True, "market_data": bool(FINNHUB_KEY), "ai": bool(OPENAI_KEY), "claude_review": claude_enabled(), "server_time": datetime.now(timezone.utc).isoformat()}

@app.get("/api/agents")
def agents():
    return {"ok": True, "agents": [{**a, "status": "KÖR" if a["id"] != "ATLAS" else "SAMORDNAR", "load": 8 if a["id"] == "ATLAS" else 3 + (ord(a["id"][0]) % 5), "performance": 90 + (ord(a["id"][-1]) % 10)} for a in AGENTS]}

@app.get("/api/activity")
def activity():
    now = datetime.now(timezone.utc)
    templates = [("NOVA","Sök nya micro-cap kandidater"),("ORION","Analysera momentum och volym"),("SPECTRA","Kontrollera färska catalysts"),("HUNTER","Kontrollera SEC/insiderdata"),("VECTOR","Komplettera bolagsdata"),("SCOUT","Kvalificera sentiment"),("CLOSER","Beräkna entry, stop-loss och targets")]
    rows = []
    for i, (agent, task) in enumerate(templates):
        rows.append({"id": f"TK-{80210+i}", "agent": agent, "task": task, "status": "KLAR" if i % 3 else "PÅGÅR", "time": now.timestamp() - i * 91})
    return {"ok": True, "items": rows}

SCAN_INTERVAL = 180
scan_lock = threading.Lock()
scan_state = {"data": None, "error": None, "running": False, "finished": None}

def run_scan():
    data, error = None, None
    try:
        data = pipeline_scan_market(limit=25)
        if not data.get("ok"):
            data, error = None, data.get("error") or "Scanningen misslyckades."
    except Exception as e:
        log.exception("Scanner-fel")
        error = f"Scanner-fel: {e}"
    with scan_lock:
        if data:
            scan_state["data"] = data
        scan_state.update(error=error, running=False, finished=time.monotonic())

def start_scan_if_due():
    """Startar en scan i bakgrunden. Högst en åt gången, tidigast 3 min efter förra."""
    with scan_lock:
        due = scan_state["finished"] is None or time.monotonic() - scan_state["finished"] >= SCAN_INTERVAL
        if due and not scan_state["running"]:
            scan_state["running"] = True
            threading.Thread(target=run_scan, daemon=True).start()
        return dict(scan_state)

@app.get("/api/scan")
def scan(limit: int = Query(25, ge=5, le=50), min_price: float = Query(.5, ge=0), max_price: float = Query(50, ge=0), min_market_cap_m: float = Query(2, ge=0), max_market_cap_m: float = Query(250, ge=0), min_score: int = Query(45, ge=0, le=100)):
    state = start_scan_if_due()
    if state["data"] is None:
        if state["running"]:
            return {"ok": True, "pending": True, "results": []}
        return {"ok": False, "error": state["error"], "results": []}
    data = dict(state["data"])  # kopia, så att filtren inte ändrar det sparade resultatet
    data["refreshing"] = state["running"]
    data["last_error"] = state["error"]
    filtered = []
    for row in data.get("results", []):
        price = num(row.get("price"), -1); cap = num(row.get("market_cap_m"), -1); score = num(row.get("score"), 0)
        if min_price <= price <= max_price and min_market_cap_m <= cap <= max_market_cap_m and score >= min_score:
            filtered.append(row)
    filtered.sort(key=lambda x: (num(x.get("score")), num(x.get("confidence")), -num(x.get("market_cap_m"), 999999)), reverse=True)
    data["results"] = filtered[:limit]
    data["count"] = len(data["results"])
    data["timestamp"] = data.get("scanned_at") or datetime.now(timezone.utc).isoformat()
    data["scan_diagnostics"] = {
        "deep_analyzed": (data.get("discovery") or {}).get("deep_analyzed", len(data.get("results", []))),
        "score_threshold": min_score,
        "returned_after_filters": len(data["results"]),
        "pipeline_deep_limit": (data.get("filters") or {}).get("deep_limit"),
        "small_cap_candidates": (data.get("discovery") or {}).get("small_cap_candidates"),
    }
    return data

@app.get("/api/quote/{symbol}")
def quote(symbol: str):
    try:
        from backend.engine.data import Finnhub
        return {"ok": True, "quote": Finnhub().quote(symbol.upper())}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def openai_text(data):
    # output_text finns i OpenAI:s SDK men inte i det råa REST-svaret.
    if data.get("output_text"):
        return data["output_text"]
    return "\n".join(
        part.get("text", "")
        for item in data.get("output") or []
        if item.get("type") == "message"
        for part in item.get("content") or []
        if part.get("type") == "output_text"
    ).strip()

def ask_openai(prompt):
    """Returnerar (svar, fel). Exakt ett av dem är None."""
    if not OPENAI_KEY:
        return None, "AI-assistenten är inte aktiverad. Lägg in OPENAI_API_KEY i Render → Environment."
    try:
        r = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + OPENAI_KEY, "Content-Type": "application/json"},
            json={"model": OPENAI_MODEL, "input": prompt},
            timeout=30,
        )
        if r.status_code >= 400:
            try:
                err = r.json().get("error") or {}
                code = err.get("code") or err.get("type") or "okänd"
            except Exception:
                code = "okänd"
            log.warning("OpenAI HTTP %s, kod=%s", r.status_code, code)
            return None, f"OpenAI-fel: HTTP {r.status_code} ({code})"
        answer = openai_text(r.json())
        if not answer:
            log.warning("OpenAI svarade utan text")
            return None, "Inget svar från AI."
        return answer, None
    except requests.Timeout:
        log.warning("OpenAI timeout")
        return None, "OpenAI-fel: timeout efter 30 s"
    except Exception as e:
        log.warning("OpenAI-anrop misslyckades: %s", type(e).__name__)
        return None, f"OpenAI-fel: {type(e).__name__}"

@app.post("/api/ask")
def ask(question: str = Query(..., min_length=1, max_length=1000)):
    prompt = (
        "Du är TradePilot AI, en svensk aktieanalytiker. Svara kort och konkret. "
        "Marknadsinformation är inte personlig investeringsrådgivning.\\n\\n"
        + question
    )

    # Starta Claude blind/parallellt före OpenAI-svaret; Claude får inte OpenAI:s analys.
    review_future = submit_review(prompt)

    answer, error = ask_openai(prompt)
    result = {"ok": error is None, "answer": answer if error is None else error}
    if error:
        result["openai_error"] = error

    # Hämtas även när OpenAI misslyckas. Ett Claude-fel får inte fälla OpenAI-svaret.
    try:
        result["review"] = build_review_block(review_future, answer or "", prompt)
    except Exception as e:
        log.warning("Claude-granskning misslyckades: %s: %s", type(e).__name__, e)
        result["review"] = f"Claude-granskningen misslyckades ({type(e).__name__}). Se Render-loggen."

    return result
