import { useCallback, useEffect, useState } from "react";
import { Globe, RefreshCw, Camera, Search, ExternalLink } from "lucide-react";
import "./WebEnginePanel.css";

import { API_BASE, apiFetch } from "../api.js";

const API = API_BASE;
async function call(path, options={}) {
  const response = await apiFetch(API + path, {
    ...options,
    headers: {"Content-Type":"application/json", ...(options.headers||{})}
  });
  const data = await response.json().catch(()=>({}));
  if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
  return data;
}

export default function WebEnginePanel({backendStatus}) {
  const [url,setUrl] = useState("https://www.python.org/");
  const [status,setStatus] = useState(null);
  const [page,setPage] = useState(null);
  const [tabs,setTabs] = useState([]);
  const [monitors,setMonitors] = useState([]);
  const [label,setLabel] = useState("Website");
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);

  const refresh = useCallback(async()=>{
    try {
      const [s,t,m] = await Promise.all([
        call("/api/web/status"), call("/api/web/tabs"), call("/api/web/monitors")
      ]);
      setStatus(s); setTabs(t.tabs||[]); setMonitors(m||[]);
    } catch(e) { setMessage(e.message); }
  },[]);

  useEffect(()=>{
    if (backendStatus !== "online") return;
    refresh();
    const timer=setInterval(refresh,8000);
    return ()=>clearInterval(timer);
  },[backendStatus,refresh]);

  async function action(fn) {
    setBusy(true); setMessage("");
    try { const result=await fn(); setPage(result); await refresh(); }
    catch(e) { setMessage(e.message); }
    finally { setBusy(false); }
  }

  return <section className="web-engine-panel">
    <header><div><h2><Globe/> RAHL WEB ENGINE</h2>
      <p>Browser control · Research infrastructure · Website monitoring</p></div>
      <strong>{status?.status?.toUpperCase()||"CONNECTING"}</strong></header>
    <form onSubmit={e=>{e.preventDefault();action(()=>call("/api/web/open",{method:"POST",body:JSON.stringify({url})}));}}>
      <label>WEBSITE ADDRESS</label>
      <div className="web-engine-row">
        <input value={url} onChange={e=>setUrl(e.target.value)} type="url" required/>
        <button disabled={busy||backendStatus!=="online"}><Globe size={16}/> OPEN</button>
      </div>
    </form>
    <div className="web-engine-actions">
      <button disabled={busy} onClick={()=>action(()=>call("/api/web/navigation/back",{method:"POST"}))}>BACK</button>
      <button disabled={busy} onClick={()=>action(()=>call("/api/web/navigation/forward",{method:"POST"}))}>FORWARD</button>
      <button disabled={busy} onClick={()=>action(()=>call("/api/web/navigation/reload",{method:"POST"}))}><RefreshCw size={15}/> RELOAD</button>
      <button disabled={busy} onClick={()=>action(()=>call("/api/web/inspect"))}><Search size={15}/> INSPECT</button>
      <button disabled={busy} onClick={()=>action(()=>call("/api/web/screenshot"))}><Camera size={15}/> SCREENSHOT</button>
      <button disabled={busy} onClick={refresh}>REFRESH TABS</button>
    </div>
    <div className="web-engine-section"><h3>BROWSER TABS</h3>
      {tabs.map(tab=><div className="web-engine-tab" key={tab.index}>
        <span>{tab.active?"●":"○"} {tab.title||"Untitled page"}</span>
        <small>{tab.url}</small>
      </div>)}
      {!tabs.length&&<p>No browser tabs are currently open.</p>}
    </div>
    {page&&<div className="web-engine-section"><h3>PAGE RESULT</h3>
      <pre>{JSON.stringify(page,null,2)}</pre>
    </div>}
    <div className="web-engine-section"><h3>WEBSITE MONITORING</h3>
      <form onSubmit={e=>{e.preventDefault();action(()=>call("/api/web/monitors",{method:"POST",body:JSON.stringify({url,label})}));}}>
        <input value={label} onChange={e=>setLabel(e.target.value)} placeholder="Monitor label"/>
        <input value={url} onChange={e=>setUrl(e.target.value)} type="url" required/>
        <button disabled={busy}>ADD MONITOR</button>
      </form>
      {monitors.map(m=><article key={m.id}>
        <strong>{m.label}</strong><small>{m.url}</small>
        <button disabled={busy} onClick={()=>action(()=>call(`/api/web/monitors/${m.id}/check`,{method:"POST"}))}>CHECK NOW</button>
        <small>Last checked: {m.last_checked||"Never"}</small>
      </article>)}
    </div>
    {message&&<p className="web-engine-error">{message}</p>}
    <p className="web-engine-note">Website changes are checked on demand. No background polling or automatic account actions are enabled.</p>
  </section>;
}
