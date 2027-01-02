const $ = id => document.getElementById(id);
const API_BASE = "https://tradepilot-ai-uykw.onrender.com";
let busy = false;
let retryTimer = null;
let lastResults = [];
function retryScan(ms){ clearTimeout(retryTimer); retryTimer = setTimeout(scan, ms); }
function fmt(n,d=2){ if(n===null||n===undefined||n==="") return "—"; const v=Number(n); return Number.isFinite(v)?v.toFixed(d):"—"; }
function safeText(v){ return String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function pct(v){ const n=Math.max(0,Math.min(100,Number(v)||0)); return n; }
function scoreTone(n){ return Number(n)>=75?"strong":Number(n)>=60?"medium":"weak"; }
function agentCard(a){
  const load=Math.min(100,Number(a.load||0)*10);
  return `<article class="agent-card"><div class="agent-line"><div class="agent-dot">${safeText(a.id).slice(0,2)}</div><div class="agent-name"><b>${safeText(a.id)}</b><small>${safeText(a.role)}</small></div><span class="agent-status">${safeText(a.status||"ok")}</span></div><div class="load"><span>Belastning</span><b>${safeText(a.load??0)}/10</b></div><div class="loadbar"><span style="width:${load}%"></span></div></article>`;
}
function insiderSummary(c){
  const i=c?.insider||{};
  const buys=Number(i.purchase_count??i.purchases_count??i.open_market_purchase_count??0);
  const sells=Number(i.sale_count??i.sales_count??0);
  if(i.status==="error") return "Insiderdata kunde inte hämtas";
  if(buys>0) return `${buys} öppna insiderköp${sells?` · ${sells} försäljningar`:""}`;
  if(sells>0) return `Inga köp · ${sells} försäljningar`;
  return i.status==="ok"||i.status==="no_data"?"Inga verifierade öppna köp":"Insiderdata saknas";
}
function contractSummary(c){
  const g=c?.government_contracts||c?.contracts||{};
  const count=Number(g.count??g.award_count??(Array.isArray(g.awards)?g.awards.length:0));
  if(g.status==="error") return "Kontraktsdata kunde inte hämtas";
  return count>0?`${count} offentliga kontrakt`:"Inga matchande kontrakt";
}
function catalystBlock(x){
  const c=x.catalyst_intelligence||{};
  const p=c.political_trading||c.political_monitor||{};
  const political=p.status==="connected"||p.status==="ok"?"Datakälla ansluten":p.provider_configured?"API-nyckel finns · adapter ej verifierad":"Inte ansluten";
  return `<div class="catalyst-grid"><div class="catalyst-item"><span>INSIDER</span><b>${safeText(insiderSummary(c))}</b></div><div class="catalyst-item"><span>MYNDIGHETSKONTRAKT</span><b>${safeText(contractSummary(c))}</b></div><div class="catalyst-item"><span>POLITISK HANDEL</span><b>${safeText(political)}</b></div></div>`;
}
function opportunity(x){
  const change=Number(x.change_pct), cls=Number.isFinite(change)&&change>=0?"up":"down";
  const score=pct(x.score), plan=x.trade_plan||{}, inf=x.influencer||{};
  const chips=(Array.isArray(x.reasons)?x.reasons:[]).slice(0,5).map(r=>`<span class="chip">${safeText(r)}</span>`).join("");
  const tech=x.technical||x.timeframes?.D||{};
  const vol=tech.rvol20??x.rvol??x.rvol20??x.analysis?.rvol;
  const rsi=tech.rsi14??x.rsi14??x.rsi??x.analysis?.rsi14;
  const planValid=[plan.entry,plan.stop_loss,plan.target_1,plan.risk_reward].every(v=>v!==null&&v!==undefined&&Number.isFinite(Number(v)));
  return `<article class="op-card"><div class="op-top"><div><div class="sym">${safeText(x.symbol||"—")}</div><div class="name">${safeText(x.company_name||x.name||"")}</div></div><div class="score-wrap"><div class="score ${scoreTone(score)}">${fmt(score,0)}<small>/100</small></div><div class="score-track"><i style="width:${score}%"></i></div></div></div>
  <div class="price">$${fmt(x.price)} <span class="${cls}">${Number.isFinite(change)?(change>=0?"+":"")+fmt(change)+"%":"—"}</span></div>
  <div class="metrics-strip"><span>REL VOL <b>${vol==null?"—":fmt(vol,2)+"x"}</b></span><span>RSI <b>${rsi==null?"—":fmt(rsi,0)}</b></span><span>WEB <b>${inf.mentions?safeText(inf.mentions):"—"}</b></span></div>
  <div class="chips">${chips||'<span class="chip">Inga förklarande signaler returnerade</span>'}</div>
  ${catalystBlock(x)}
  <div class="plan"><div><span>ENTRY</span><b>${plan.entry==null?"—":"$"+fmt(plan.entry)}</b></div><div><span>STOP</span><b>${plan.stop_loss==null?"—":"$"+fmt(plan.stop_loss)}</b></div><div><span>TARGET 1</span><b>${plan.target_1==null?"—":"$"+fmt(plan.target_1)}</b></div><div><span>R/R</span><b>${plan.risk_reward==null?"—":fmt(plan.risk_reward)+"x"}</b></div></div>${planValid?"":"<div class=\"plan-note\">Handelsplan ej beräknad – tekniska data saknas eller är ofullständiga.</div>"}</article>`;
}
function discoverySummary(d){
  const x=d.discovery||{}, sources=Array.isArray(x.source_stats)?x.source_stats:[];
  const sourceHtml=sources.map(s=>`<div class="discovery-source ${s.status==="ok"?"ok":"err"}"><span>${safeText(s.source)}</span><b>${safeText(s.signals||0)}</b><small>${s.status==="ok"?`${safeText(s.articles_scanned||0)} artiklar`:"fel"}</small></div>`).join("");
  return `<div class="discovery-box"><div class="discovery-head"><b>DISCOVERY RADAR</b><span>Upptäckt före ranking</span></div><div class="discovery-metrics"><div><span>WEBB-TICKERS</span><b>${safeText(x.fresh_web_symbols||0)}</b></div><div><span>NYHETS-TICKERS</span><b>${safeText(x.fresh_news_symbols||0)}</b></div><div><span>SMALL-CAPS</span><b>${safeText(x.small_cap_candidates||0)}</b></div><div><span>WEBB/INFLUENCER</span><b>${safeText(x.influencer_mentions||0)}</b></div></div><div class="discovery-title">Datakvalitet</div><div class="discovery-quality"><span>Teknisk data: <b>${safeText(x.technical_data_available??"—")}</b></span><span>Saknas: <b>${safeText(x.technical_data_missing??"—")}</b></span><span>Giltiga handelsplaner: <b>${safeText(x.valid_trade_plans??"—")}</b></span></div><div class="discovery-title">Källor som faktiskt lästes</div><div class="discovery-sources">${sourceHtml||"<small>Inga källresultat ännu.</small>"}</div></div>`;
}
function activityRow(x){
  const date=new Date(Number(x.time)*1000), t=Number.isNaN(date.getTime())?"—":date.toLocaleTimeString("sv-SE",{hour:"2-digit",minute:"2-digit"});
  return `<div class="activity-row"><div class="activity-top"><b>ATLAS</b><span>→</span><b>${safeText(x.agent)}</b><span class="badge">${safeText(x.status)}</span></div><div class="activity-task">${safeText(x.task)}</div><div class="ticket">${safeText(x.id)} • ${t}</div></div>`;
}
async function getJson(url,options){
  const response=await fetch(url,options), body=await response.text(); let data;
  try{data=JSON.parse(body)}catch{throw new Error(`HTTP ${response.status}: svaret var inte JSON (${body.slice(0,140)})`)}
  if(!response.ok) throw new Error(data.detail||data.error||`HTTP ${response.status}`);
  return data;
}
async function loadAgents(){
  const d=await getJson(API_BASE+"/api/agents");
  if(d.ok&&Array.isArray(d.agents)){
    $("agents").innerHTML=d.agents.map(agentCard).join("");
    $("activeAgents").textContent=`${d.agents.filter(a=>!String(a.status||"").toLowerCase().includes("pause")).length}/${d.agents.length}`;
  }
}
async function loadActivity(){
  const d=await getJson(API_BASE+"/api/activity");
  if(d.ok&&Array.isArray(d.items)) $("activity").innerHTML=d.items.map(activityRow).join("");
}
function scanParams(){
  return new URLSearchParams({limit:25,min_price:.5,max_price:$("maxPrice").value,max_market_cap_m:$("maxCap").value,min_market_cap_m:2,min_score:$("minScore").value});
}
function renderCatalystOverview(results){
  const all=results.map(x=>x.catalyst_intelligence||{}), buys=all.reduce((n,c)=>n+Number(c.insider?.purchase_count??c.insider?.purchases_count??c.insider?.open_market_purchase_count??0),0);
  const awards=all.reduce((n,c)=>{const g=c.government_contracts||c.contracts||{};return n+Number(g.count??g.award_count??(Array.isArray(g.awards)?g.awards.length:0))},0);
  $("catalystOverview").innerHTML=`<div class="catalyst-kpi"><span>VERIFIERADE INSIDERKÖP</span><b>${buys}</b></div><div class="catalyst-kpi"><span>MATCHADE KONTRAKT</span><b>${awards}</b></div><div class="catalyst-kpi"><span>KANDIDATER MED KATALYSATOR-DATA</span><b>${all.filter(c=>Object.keys(c).length).length}</b></div>`;
}
async function scan(){
  if(busy)return; busy=true; $("message").textContent="ATLAS samordnar scan…"; $("progressBar").style.width="18%"; $("progressText").textContent="18%";
  try{
    const d=await getJson(API_BASE+"/api/scan?"+scanParams());
    if(d.pending){$("message").textContent="Scanningen körs i bakgrunden. Väntar på resultat…";retryScan(15000);return}
    if(!d.ok){$("message").textContent=d.error||"Scanningen misslyckades.";$("results").innerHTML="";$("dataState").textContent="SAKNAS";return}
    const results=Array.isArray(d.results)?d.results:[]; lastResults=results;
    const max=results.length?Math.max(...results.map(x=>Number(x.score)||0)):0;
    $("candidateCount").textContent=results.length;$("highestScore").textContent=results.length?max:"—";$("dataState").textContent="LIVE";
    $("lastScan").textContent=d.timestamp?"Senast "+new Date(d.timestamp).toLocaleTimeString("sv-SE",{hour:"2-digit",minute:"2-digit"}):"Senast —";
    $("results").innerHTML=results.map((x,i)=>{try{return opportunity(x)}catch(e){console.error("Kandidatkort",i,e);return `<article class="op-card"><b>${safeText(x.symbol||"Kandidat")}</b><div class="error">${safeText(e.message)}</div></article>`}}).join("");
    if($("discovery"))$("discovery").innerHTML=discoverySummary(d);
    renderCatalystOverview(results);
    $("progressBar").style.width="100%";$("progressText").textContent="100%";
    $("message").textContent=results.length?`${results.length} kandidater kvalificerade.`:"Ingen kandidat klarade filtret.";
    $("headline").textContent=results.length?`ATLAS har prioriterat ${results.length} kandidater. Högsta score: ${max}/100.`:"Scanner klar. Inga kandidater passerade dagens filter.";
    const rejected=d.rejected||{}, summary=Object.entries(rejected).map(([k,v])=>`${k}: ${v}`).join(" · ");
    if(!results.length&&summary)$("message").textContent+=` Avvisade: ${summary}`;
    if(d.last_error)$("message").textContent+=` Senaste försöket misslyckades: ${d.last_error}`;
    if(d.refreshing){$("message").textContent+=" Uppdaterar i bakgrunden…";retryScan(30000)}
  }catch(e){console.error("Scanfel:",e);$("message").textContent="Backend-/visningsfel: "+e.message+". Försöker igen om 30 s.";retryScan(30000)}
  finally{busy=false}
}
async function health(){
  try{const d=await getJson(API_BASE+"/api/health");$("status").textContent=d.market_data?"LIVE":"API KEY SAKNAS";$("sideStatus").textContent=d.market_data?"Market data online":"API key saknas";$("dataState").textContent=d.market_data?"LIVE":"—"}
  catch(e){$("status").textContent="OFFLINE";$("sideStatus").textContent="Backend offline"}
}
$("scanBtn").onclick=scan;
$("refreshBtn").onclick=async()=>{try{await Promise.all([loadAgents(),loadActivity(),health()]);await scan()}catch(e){$("message").textContent="Uppdateringsfel: "+e.message}};
$("askBtn").onclick=async()=>{
  const q=$("question").value.trim();if(!q)return;$("answer").textContent="ATLAS analyserar…";
  try{const d=await getJson(API_BASE+"/api/ask?question="+encodeURIComponent(q),{method:"POST"});const answer=d.answer||"Inget svar.";const review=d.review?(typeof d.review==="string"?d.review:JSON.stringify(d.review,null,2)):"Claude-granskning saknas.";$("answer").textContent="ATLAS / OpenAI:\n"+answer+"\n\nCLAUDE REVIEW:\n"+review}
  catch(e){$("answer").textContent="AI-fel: "+e.message}
};
(async()=>{await health();await loadAgents().catch(console.error);await loadActivity().catch(console.error);await scan();setInterval(scan,180000);setInterval(loadActivity,30000)})();
