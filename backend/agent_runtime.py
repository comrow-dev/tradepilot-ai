"""Process-local runtime state for TradePilot pipeline activity."""
from collections import deque
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

META = [
 ("ATLAS","Chief AI","Samordning","Samordnar scanningen."),
 ("NOVA","Market Scanner","Scanning","Upptäcker och validerar kandidater."),
 ("ORION","Momentum","Teknisk","Analyserar pris, trend och volym."),
 ("SPECTRA","News & Catalyst","Nyheter","Samlar nyheter och catalysts."),
 ("HUNTER","SEC / Filings","SEC","Samlar emissions- och insideruppgifter."),
 ("VECTOR","Fundamentals","Bolagsdata","Kontrollerar bolagsdata."),
 ("SCOUT","Sentiment","Sentiment","Samlar offentliga omnämnanden."),
 ("CLOSER","Risk Manager","Risk","Sammanställer risk och signalpoäng."),
]
lock = RLock()
states = {m[0]: {"status":"VÄNTAR","task":"Väntar på scan","started_at":None,"finished_at":None,"error":None} for m in META}
events = deque(maxlen=150)
scan = {"running":False,"scan_id":None,"started_at":None,"finished_at":None,"last_error":None}

def now():
    return datetime.now(timezone.utc).isoformat()

def event(agent, task, status="INFO", details=None):
    with lock:
        events.appendleft({"id":"EV-"+uuid4().hex[:10].upper(),"agent":agent,"task":task,
            "status":status,"details":details,"time":datetime.now(timezone.utc).timestamp()})

def begin_scan():
    with lock:
        if scan["running"]:
            return None
        sid = "SCAN-"+uuid4().hex[:8].upper()
        scan.update(running=True,scan_id=sid,started_at=now(),finished_at=None,last_error=None)
        for key in states:
            states[key].update(status="VÄNTAR",task="Väntar på pipeline-steg",started_at=None,finished_at=None,error=None)
        states["ATLAS"].update(status="ARBETAR",task="Startar och samordnar marknadsscanning",started_at=now())
        event("ATLAS","Startade marknadsscanning","PÅGÅR",sid)
        return sid

def stage(agent, task, status="ARBETAR", details=None):
    with lock:
        if agent not in states:
            return
        s = states[agent]
        s.update(status=status,task=task,error=None)
        if status == "ARBETAR" and not s.get("started_at"):
            s["started_at"] = now()
        if status in ("KLAR","FEL","HOPPAD"):
            s["finished_at"] = now()
        event(agent,task,status,details)

def finish_scan(error=None, result_count=None):
    with lock:
        stamp = now()
        for key,s in states.items():
            if s["status"] == "ARBETAR":
                s.update(status="FEL" if error else "KLAR",finished_at=stamp,error=str(error) if error else None)
        states["ATLAS"].update(status="FEL" if error else "KLAR",
            task="Scanningen misslyckades" if error else f"Scanningen klar – {result_count or 0} kandidater",
            finished_at=stamp,error=str(error) if error else None)
        scan.update(running=False,finished_at=stamp,last_error=str(error) if error else None)
        event("ATLAS","Scan avslutad" if not error else "Scan avslutad med fel",
              "KLAR" if not error else "FEL",str(result_count or 0) if not error else str(error))

def agents_snapshot():
    with lock:
        return [{"id":m[0],"role":m[1],"label":m[2],"description":m[3],**dict(states[m[0]]),
                 "load":10 if states[m[0]]["status"]=="ARBETAR" else 0} for m in META]

def activity_snapshot(limit=50):
    with lock:
        return list(events)[:limit]

def scan_snapshot():
    with lock:
        return dict(scan)
