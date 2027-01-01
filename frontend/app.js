const $ = id => document.getElementById(id);
const API_BASE = "https://tradepilot-ai-uykw.onrender.com";
let busy = false;
let retryTimer = null;
function retryScan(ms){ clearTimeout(retryTimer); retryTimer = setTimeout(scan, ms); }

function fmt(n, d=2){
  const value = Number(n);
  return Number.isFinite(value) ? value.toFixed(d) : "—";
}
function safeText(value){ return String(value ?? ""); }

// Visuell styrkemätare. Använder endast den befintliga score som API:t redan skickar.
function scoreMeter(rawScore){
  const n = Number(rawScore);
  const score = Number.isFinite(n) ? Math.max(0, Math.min(100, n)) : 0;
  const level = score >= 80 ? "Mycket stark" : score >= 60 ? "Stark" : score >= 40 ? "Medel" : "Svag";
  const color = score >= 80 ? "#55dfc2" : score >= 60 ? "#8bdc86" : score >= 40 ? "#e9bd62" : "#e47d7d";
  return `<div class="score-meter" role="meter" aria-label="Signalstyrka ${Math.round(score)} av 100" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(score)}">
    <div class="score-meter-label"><span>Signalstyrka · ${level}</span><b>${Math.round(score)}%</b></div>
    <div class="score-meter-track"><span style="width:${score}%;background:${color}"></span></div>
  </div>`;
}


function agentCard(a){
  const load = Math.min(100, Number(a.load||0)*10);
  return `<div class="agent-card"><div class="agent-line">
    <div class="agent-dot">${safeText(a.id).slice(0,2)}</div>
    <div><b>${safeText(a.id)}</b><small>${safeText(a.role)}</small></div>
    <span class="agent-status">● ${safeText(a.status)}</span></div>
    <div class="load"><span>Aktuell belastning</span><b>${safeText(a.load)}/10</b></div>
    <div class="loadbar"><span style="width:${load}%"></span></div></div>`;
}
function opportunity(x){
  const change = Number(x.change_pct);
  const cls = Number.isFinite(change) && change >= 0 ? "up" : "down";
  const chips = (Array.isArray(x.reasons) ? x.reasons : []).map(r=>`<span class="chip">${safeText(r)}</span>`).join("");
  const inf = x.influencer || {};
  const infScore = Number(inf.influencer_sentiment_score || 0);
  const infText = inf.mentions ? `Influencer/web: ${infScore >= 0 ? "+" : ""}${infScore.toFixed(2)} · ${safeText(inf.mentions)} omnämnande(n)` : "Influencer/web: ingen träff";
  const plan = x.trade_plan || {};
  return `<article class="op-card"><div class="op-top">
    <div><div class="sym">${safeText(x.symbol || "—")}</div><div class="name">${safeText(x.company_name||x.name||"")}</div></div>
    <div class="score">${fmt(x.score,0)}<small>/100</small></div></div>
    ${scoreMeter(x.score)}
    <div class="price">$${fmt(x.price)} <span class="${cls}">${Number.isFinite(change)?(change>=0?"+":"")+fmt(change)+"%":"—"}</span></div>
    <div class="chips"><span class="chip">${infText}</span>${chips}</div>
    <div class="plan"><div><span>ENTRY</span><b>$${fmt(plan.entry)}</b></div>
    <div><span>STOP</span><b>$${fmt(plan.stop_loss)}</b></div>
    <div><span>TARGET 1</span><b>$${fmt(plan.target_1)}</b></div>
    <div><span>R/R</span><b>${fmt(plan.risk_reward)}x</b></div></div></article>`;
}
function discoverySummary(d){
  const x = d.discovery || {};
  const sources = Array.isArray(x.source_stats) ? x.source_stats : [];
  const sourceHtml = sources.map(s => `<div class="discovery-source ${s.status === "ok" ? "ok" : "err"}">
    <span>${safeText(s.source)}</span><b>${safeText(s.signals||0)}</b>
    <small>${s.status === "ok" ? `${safeText(s.articles_scanned||0)} artiklar` : "fel"}</small></div>`).join("");
  return `<div class="discovery-box"><div class="discovery-metrics">
    <div><span>WEBB-TICKERS</span><b>${safeText(x.fresh_web_symbols||0)}</b></div>
    <div><span>NYHETS-TICKERS</span><b>${safeText(x.fresh_news_symbols||0)}</b></div>
    <div><span>SMALL-CAPS</span><b>${safeText(x.small_cap_candidates||0)}</b></div>
    <div><span>WEBB/INFLUENCER</span><b>${safeText(x.influencer_mentions||0)}</b></div></div>
    <div class="discovery-title">Källor som faktiskt lästes</div>
    <div class="discovery-sources">${sourceHtml || "<small>Inga källresultat ännu.</small>"}</div></div>`;
}
function activityRow(x){
  const t = new Date(Number(x.time)*1000).toLocaleTimeString("sv-SE",{hour:"2-digit",minute:"2-digit"});
  return `<div class="activity-row"><div class="activity-top"><b>ATLAS</b><span>→</span><b>${safeText(x.agent)}</b><span class="badge">${safeText(x.status)}</span></div>
    <div class="activity-task">${safeText(x.task)}</div><div class="ticket">${safeText(x.id)} • ${t}</div></div>`;
}
async function getJson(url, options){
  const response = await fetch(url, options);
  const body = await response.text();
  let data;
  try { data = JSON.parse(body); } catch { throw new Error(`HTTP ${response.status}: svaret var inte JSON (${body.slice(0,160)})`); }
  if(!response.ok) throw new Error(data.detail || data.error || `HTTP ${response.status}`);
  return data;
}
async function loadAgents(){
  const d = await getJson(API_BASE + "/api/agents");
  if(d.ok && Array.isArray(d.agents)) $("agents").innerHTML = d.agents.map(agentCard).join("");
}
async function loadActivity(){
  const d = await getJson(API_BASE + "/api/activity");
  if(d.ok && Array.isArray(d.items)) $("activity").innerHTML = d.items.map(activityRow).join("");
}
function scanParams(){
  return new URLSearchParams({limit:25,min_price:.5,max_price:$("maxPrice").value,min_market_cap_m:2,max_market_cap_m:$("maxCap").value,min_score:$("minScore").value});
}
async function scan(){
  if(busy) return;
  busy = true;
  $("message").textContent = "ATLAS samordnar scan…";
  $("progressBar").style.width = "20%"; $("progressText").textContent = "20%";
  try{
    const d = await getJson(API_BASE + "/api/scan?" + scanParams());
    if(d.pending){
      $("message").textContent = "Scanningen körs i bakgrunden. Det kan ta några minuter…";
      retryScan(15000); return;
    }
    if(!d.ok){
      $("message").textContent = d.error || "Scanningen misslyckades.";
      $("results").innerHTML = "";
      if($("discovery")) $("discovery").innerHTML = discoverySummary(d);
      $("dataState").textContent = "SAKNAS"; return;
    }
    const results = Array.isArray(d.results) ? d.results : [];
    const max = results.length ? Math.max(...results.map(x=>Number(x.score)||0)) : 0;
    $("candidateCount").textContent = results.length; $("highestScore").textContent = max || "—";
    $("dataState").textContent = "LIVE";
    $("lastScan").textContent = d.timestamp ? "Senast "+new Date(d.timestamp).toLocaleTimeString("sv-SE",{hour:"2-digit",minute:"2-digit"}) : "Senast —";
    $("results").innerHTML = results.map((x,i)=>{
      try { return opportunity(x); }
      catch(e){ console.error("Kandidatkort fel",i,x,e); return `<article class="op-card"><b>${safeText(x.symbol||"Kandidat")}</b><div class="error">Kortfel: ${safeText(e.message)}</div></article>`; }
    }).join("");
    if($("discovery")) $("discovery").innerHTML = discoverySummary(d);
    $("progressBar").style.width = "100%"; $("progressText").textContent = "100%";
    $("message").textContent = results.length ? `${results.length} kandidater kvalificerade.` : "Ingen kandidat klarade filtret.";
    $("headline").textContent = results.length ? `ATLAS har prioriterat ${results.length} kandidater. Högsta score: ${max}/100.` : "Scanner klar. Inga kandidater passerade dagens filter.";
    const rejected = d.rejected || {};
    const rejectionSummary = Object.entries(rejected).map(([k,v])=>`${k}: ${v}`).join(" · ");
    if(!results.length && rejectionSummary) $("message").textContent += ` Avvisade: ${rejectionSummary}`;
    if(d.last_error) $("message").textContent += ` Senaste försöket misslyckades: ${d.last_error}`;
    if(d.refreshing){ $("message").textContent += " Uppdaterar i bakgrunden…"; retryScan(30000); }
  }catch(e){
    console.error("Scanfel:",e); $("message").textContent = "Backend-/visningsfel: "+e.message+". Försöker igen om 30 s.";
    retryScan(30000);
  }finally{ busy = false; }
}
async function health(){
  try{
    const d = await getJson(API_BASE + "/api/health");
    $("status").textContent = d.market_data ? "LIVE" : "API KEY SAKNAS";
    $("sideStatus").textContent = d.market_data ? "Market data online" : "API key saknas";
    $("dataState").textContent = d.market_data ? "LIVE" : "—";
  }catch(e){ $("status").textContent = "OFFLINE"; $("sideStatus").textContent = "Backend offline"; }
}
$("scanBtn").onclick = scan;
$("refreshBtn").onclick = async()=>{try{await loadAgents();await loadActivity();await health();await scan();}catch(e){$("message").textContent="Uppdateringsfel: "+e.message;}};
$("askBtn").onclick = async()=>{
  const q = $("question").value.trim(); if(!q) return;
  $("answer").textContent = "ATLAS analyserar…";
  try{
    const d = await getJson(API_BASE + "/api/ask?question="+encodeURIComponent(q),{method:"POST"});
    const answerText = d.answer || "Inget svar.";
    const reviewText = d.review ? (typeof d.review==="string"?d.review:JSON.stringify(d.review,null,2)) : "Claude-granskning saknas.";
    $("answer").textContent = "🧠 ATLAS / OpenAI:\n"+answerText+"\n\n🔍 CLAUDE REVIEW:\n"+reviewText;
  }catch(e){$("answer").textContent="AI-fel: "+e.message;}
};
(async()=>{await health();await loadAgents().catch(console.error);await loadActivity().catch(console.error);await scan();setInterval(scan,180000);setInterval(loadActivity,30000);})();
