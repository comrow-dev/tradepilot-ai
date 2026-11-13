from pathlib import Path
import ast, shutil
from datetime import datetime

ROOT=Path(__file__).resolve().parent
MAIN=ROOT/"backend"/"main.py"
PIPE=ROOT/"backend"/"engine"/"pipeline.py"

def replace_once(src, old, new, label):
    n=src.count(old)
    if n != 1:
        raise RuntimeError(f"{label}: förväntade 1 kodankare, hittade {n}. Inga filer har ändrats.")
    return src.replace(old,new,1)

def main():
    if not MAIN.exists() or not PIPE.exists():
        raise SystemExit("Kör från projektroten där backend/ finns.")
    m=MAIN.read_text(encoding="utf-8")
    p=PIPE.read_text(encoding="utf-8")

    m=replace_once(m,
        "from backend.engine.pipeline import scan_market as pipeline_scan_market",
        "from backend.engine.pipeline import scan_market as pipeline_scan_market\nfrom backend import agent_runtime",
        "import")
    old_agents='''def agents():
    return {"ok": True, "agents": [{**a, "status": "KÖR" if a["id"] != "ATLAS" else "SAMORDNAR", "load": 8 if a["id"] == "ATLAS" else 3 + (ord(a["id"][0]) % 5), "performance": 90 + (ord(a["id"][-1]) % 10)} for a in AGENTS]}'''
    m=replace_once(m,old_agents,'''def agents():
    return {"ok": True, "agents": agent_runtime.agents_snapshot(), "scan": agent_runtime.scan_snapshot()}''',"agents endpoint")

    old_activity='''def activity():
    now = datetime.now(timezone.utc)
    templates = [("NOVA","Sök nya micro-cap kandidater"),("ORION","Analysera momentum och volym"),("SPECTRA","Kontrollera färska catalysts"),("HUNTER","Kontrollera SEC/insiderdata"),("VECTOR","Komplettera bolagsdata"),("SCOUT","Kvalificera sentiment"),("CLOSER","Beräkna entry, stop-loss och targets")]
    rows = []
    for i, (agent, task) in enumerate(templates):
        rows.append({"id": f"TK-{80210+i}", "agent": agent, "task": task, "status": "KLAR" if i % 3 else "PÅGÅR", "time": now.timestamp() - i * 91})
    return {"ok": True, "items": rows}'''
    m=replace_once(m,old_activity,'''def activity():
    return {"ok": True, "items": agent_runtime.activity_snapshot()}''',"activity endpoint")

    m=replace_once(m,'''    try:
        data = pipeline_scan_market(limit=min(limit, 25))
    except Exception as e:
        return {"ok": False, "error": f"Scanner-fel: {e}", "results": []}''',
'''    scan_id = agent_runtime.begin_scan()
    if scan_id is None:
        return {"ok": False, "error": "En scan pågår redan. Vänta tills den är klar.", "results": [], "scan_running": True}
    try:
        data = pipeline_scan_market(limit=min(limit, 25), progress_callback=agent_runtime.stage)
    except Exception as e:
        agent_runtime.finish_scan(error=f"{type(e).__name__}: {e}")
        return {"ok": False, "error": f"Scanner-fel: {e}", "results": []}''',"scan start")
    m=replace_once(m,'''    if not data.get("ok"):
        return data''','''    if not data.get("ok"):
        agent_runtime.finish_scan(error=data.get("error") or "Pipeline returnerade ok=false")
        return data''',"scan error")
    m=replace_once(m,'''    data["timestamp"] = data.get("scanned_at") or datetime.now(timezone.utc).isoformat()
    return data''','''    data["timestamp"] = data.get("scanned_at") or datetime.now(timezone.utc).isoformat()
    agent_runtime.finish_scan(result_count=len(data["results"]))
    return data''',"scan completion")

    p=replace_once(p,"def scan_market(limit=25, universe_limit=None):",'''def scan_market(limit=25, universe_limit=None, progress_callback=None):
    def report(agent, task, status="ARBETAR", details=None):
        if progress_callback:
            try:
                progress_callback(agent, task, status, details)
            except Exception:
                pass''',"pipeline signature")
    marks=[
('    # 1. Fresh market discovery\n','    report("NOVA", "Söker nya aktier via nyheter och emissionsdata")\n    report("HUNTER", "Samlar emissionskandidater")\n    # 1. Fresh market discovery\n'),
('    # 2. PUBLIC WEB / INFLUENCER DISCOVERY FIRST\n','    report("HUNTER", "Emissionsupptäckt klar", "KLAR", {"issuance_candidates": len(issuance)})\n    report("SPECTRA", "Samlar färska nyhetskatalysatorer")\n    # 2. PUBLIC WEB / INFLUENCER DISCOVERY FIRST\n'),
('    # 3. Small-cap validation\n','    report("SPECTRA", "Nyhetsupptäckt klar", "KLAR", {"news_candidates": len(discovered_news)})\n    report("SCOUT", "Söker offentliga omnämnanden och sentiment")\n    # 3. Small-cap validation\n'),
('    # 4. Second web pass with company names\n','    report("NOVA", "Small-cap-universum validerat", "KLAR", {"candidates": len(filtered)})\n    report("ORION", "Förbereder teknisk analys")\n    report("VECTOR", "Validerar bolagsdata")\n    # 4. Second web pass with company names\n'),
('    # 5. Deep analysis\n','    report("SCOUT", "Offentliga omnämnanden sammanställda", "KLAR", {"mentions": len(influencer_raw)})\n    report("CLOSER", "Risk- och signalpoäng beräknas")\n    # 5. Deep analysis\n'),
('    results.sort(\n','    report("ORION", "Teknisk analys genomförd", "KLAR")\n    report("VECTOR", "Bolagsdata genomgången", "KLAR")\n    report("CLOSER", "Risk- och signalpoäng sammanställda", "KLAR")\n    results.sort(\n'),
('    return {\n        "ok": True,\n        "source": (\n','    report("NOVA", "Marknadsscanningen är färdig", "KLAR", {"analyzed": len(batch), "results": len(results)})\n    return {\n        "ok": True,\n        "source": (\n')]
    for old,new in marks:
        p=replace_once(p,old,new,"pipeline milestone")

    # Validate all Python before writing any source.
    ast.parse(m); ast.parse(p); ast.parse((ROOT/"backend"/"agent_runtime.py").read_text(encoding="utf-8"))
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(MAIN,MAIN.with_suffix(MAIN.suffix+".bak_"+stamp))
    shutil.copy2(PIPE,PIPE.with_suffix(PIPE.suffix+".bak_"+stamp))
    MAIN.write_text(m,encoding="utf-8")
    PIPE.write_text(p,encoding="utf-8")
    print("Mission Control installerat. Backupfiler skapades.")
    print("Testa /api/agents, /api/activity och kör därefter en scan.")
    print("Statuslagret är processlokalt och avsett för en Render-instans/worker.")

if __name__=="__main__":
    main()
