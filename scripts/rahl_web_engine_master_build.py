from pathlib import Path
from datetime import datetime
import shutil, subprocess, sys, json, traceback

ROOT = Path(__file__).resolve().parents[1]
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP = ROOT / "backups" / f"rahl_web_engine_master_{STAMP}"

FILES = [
    "rahl/agent/browser_tools.py",
    "rahl/agent/web_tools.py",
    "rahl/agent/research.py",
    "rahl/agent/intelligence.py",
    "rahl/agent/runtime.py",
    "rahl/agent/api.py",
    "frontend/src/App.jsx",
    "frontend/src/App.css",
    "frontend/src/components/AutonomousPanel.jsx",
    "rahl/agent/browser_advanced.py",
    "rahl/agent/web_monitor.py",
    "frontend/src/components/WebEnginePanel.jsx",
    "frontend/src/components/WebEnginePanel.css",
]

def say(message):
    print(f"[RAHL WEB ENGINE] {message}", flush=True)

def run(args, cwd=ROOT):
    say("RUN: " + " ".join(map(str, args)))
    result = subprocess.run(args, cwd=cwd)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args}")
    return result

def main():
    say("MASTER BUILD STARTED")
    say("Creating recovery backup...")
    BACKUP.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        source = ROOT / name
        if source.exists():
            target = BACKUP / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    say(f"BACKUP CREATED: {BACKUP}")

    say("Checking required source files...")
    required = [
        "rahl/agent/browser_tools.py",
        "rahl/agent/web_tools.py",
        "rahl/agent/research.py",
        "rahl/agent/runtime.py",
        "rahl/agent/api.py",
        "frontend/src/App.jsx",
    ]
    missing = [x for x in required if not (ROOT / x).is_file()]
    if missing:
        raise RuntimeError("Required files missing: " + ", ".join(missing))

    say("Correcting browser session-close behavior...")
    browser_path = ROOT / "rahl/agent/browser_tools.py"
    source = browser_path.read_text(encoding="utf-8")

    old = '''    def browser_close(self):

        def operation(page):
            return {
                "status": "closed",
                "url": page.url,
                "message": "Persistent browser context closed."
            }

        with self.lock:
            if not self._thread or not self._thread.is_alive():
                return {
                    "status": "already_closed",
                    "message": "No active browser session."
                }

        def close_context(page):
            return {
                "status": "closed",
                "url": page.url,
                "message": "Browser session closed."
            }

        future = Future()
        self._queue.put((future, None, close_context))

        result = future.result(timeout=30)

        # The worker retains Playwright and recreates its context
        # on the next browser operation.
        return result
'''
    new = '''    def browser_close(self):
        with self.lock:
            active = bool(self._thread and self._thread.is_alive())
        if not active:
            return {
                "status": "already_closed",
                "message": "No active browser session."
            }
        self.shutdown()
        return {
            "status": "closed",
            "message": "Browser worker and persistent context were shut down."
        }
'''
    if old not in source:
        raise RuntimeError("Browser close implementation did not match expected source; stopped safely.")
    browser_path.write_text(source.replace(old, new), encoding="utf-8")
    say("Browser close correction: PASS")

    say("Adding advanced browser operations...")
    advanced_path = ROOT / "rahl/agent/browser_advanced.py"
    advanced_path.write_text(r'''"""Additive advanced browser operations for RAHL."""
from pathlib import Path
import time

class RAHLAdvancedBrowser:
    def __init__(self, browser):
        self.browser = browser
        self.download_directory = browser.data_directory / "browser_downloads"
        self.download_directory.mkdir(parents=True, exist_ok=True)

    def tabs(self):
        def op(page):
            return {
                "status": "success",
                "tabs": [
                    {"index": i, "url": p.url, "title": p.title(),
                     "active": p == page}
                    for i, p in enumerate(page.context.pages)
                ]
            }
        return self.browser._run_browser(None, op)

    def new_tab(self, url):
        def op(page):
            target = page.context.new_page()
            target.goto(self.browser._validate_url(url),
                        wait_until="domcontentloaded", timeout=30000)
            return {"status": "opened", "url": target.url,
                    "title": target.title(),
                    "tab_count": len(page.context.pages)}
        return self.browser._run_browser(None, op)

    def navigation(self, direction):
        if direction not in {"back", "forward", "reload"}:
            raise ValueError("Direction must be back, forward or reload.")
        def op(page):
            if direction == "back":
                page.go_back(wait_until="domcontentloaded", timeout=20000)
            elif direction == "forward":
                page.go_forward(wait_until="domcontentloaded", timeout=20000)
            else:
                page.reload(wait_until="domcontentloaded", timeout=30000)
            return {"status": "success", "direction": direction,
                    "url": page.url, "title": page.title()}
        return self.browser._run_browser(None, op)

    def scroll(self, direction="down", amount=700):
        if direction not in {"up", "down", "top", "bottom"}:
            raise ValueError("Invalid scroll direction.")
        amount = max(100, min(int(amount), 3000))
        def op(page):
            if direction == "top":
                page.evaluate("window.scrollTo(0,0)")
            elif direction == "bottom":
                page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
            else:
                delta = amount if direction == "down" else -amount
                page.evaluate("(n) => window.scrollBy(0,n)", delta)
            return {"status": "scrolled", "direction": direction,
                    "url": page.url}
        return self.browser._run_browser(None, op)

    def select(self, selector, value):
        if not selector or not isinstance(value, str):
            raise ValueError("A selector and text value are required.")
        def op(page):
            result = page.locator(selector).first.select_option(
                label=value, timeout=10000)
            return {"status": "selected", "selector": selector,
                    "selected": result, "url": page.url}
        return self.browser._run_browser(None, op)

    def wait_for(self, selector=None, state="visible", timeout=15000):
        if state not in {"visible", "hidden", "attached", "detached"}:
            raise ValueError("Unsupported wait state.")
        timeout = max(1000, min(int(timeout), 30000))
        def op(page):
            if selector:
                page.locator(selector).first.wait_for(
                    state=state, timeout=timeout)
            else:
                page.wait_for_load_state("domcontentloaded", timeout=timeout)
                page.wait_for_timeout(500)
            return {"status": "ready", "url": page.url,
                    "selector": selector, "state": state}
        return self.browser._run_browser(None, op)

    def download(self, selector):
        if not selector:
            raise ValueError("A download link selector is required.")
        def op(page):
            with page.expect_download(timeout=30000) as info:
                page.locator(selector).first.click(timeout=10000)
            download = info.value
            name = Path(download.suggested_filename).name
            if not name or name in {".", ".."}:
                raise ValueError("Unsafe download filename.")
            destination = self.download_directory / name
            if destination.exists():
                destination = self.download_directory / (
                    f"{int(time.time())}_{name}")
            download.save_as(str(destination))
            return {"status": "downloaded", "filename": destination.name,
                    "path": str(destination), "url": page.url}
        return self.browser._run_browser(None, op)

    def upload(self, selector, file_path):
        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError("Upload file does not exist.")
        if path.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("Upload exceeds 20 MB safety limit.")
        def op(page):
            page.locator(selector).first.set_input_files(str(path), timeout=15000)
            return {"status": "file_selected_not_submitted",
                    "filename": path.name, "selector": selector,
                    "message": "The form was not submitted."}
        return self.browser._run_browser(None, op)

def register_advanced_browser_tools(registry, browser):
    advanced = RAHLAdvancedBrowser(browser)
    registrations = [
        ("browser_tabs", "List tabs in the active browser context.", advanced.tabs, "read", False),
        ("browser_new_tab", "Open a validated website in a new browser tab.", advanced.new_tab, "read", False),
        ("browser_back_forward_reload", "Navigate browser history or reload the page.", advanced.navigation, "read", False),
        ("browser_scroll", "Scroll the current browser page.", advanced.scroll, "read", False),
        ("browser_select_option", "Select a dropdown option; requires approval.", advanced.select, "write", True),
        ("browser_wait_for", "Wait for a page or element state.", advanced.wait_for, "read", False),
        ("browser_download", "Download a file from a website; requires approval.", advanced.download, "write", True),
        ("browser_upload", "Select a local file for upload; requires approval.", advanced.upload, "write", True),
    ]
    for name, description, handler, permission, approval in registrations:
        registry.register(name=name, description=description,
                          handler=handler, permission=permission,
                          requires_approval=approval)
    return advanced
''', encoding="utf-8")
    say("Advanced browser module created")

    say("Integrating advanced browser tools into runtime...")
    runtime_path = ROOT / "rahl/agent/runtime.py"
    runtime = runtime_path.read_text(encoding="utf-8")
    import_line = "from .browser_advanced import register_advanced_browser_tools"
    if import_line not in runtime:
        anchor = "from .browser_tools import register_browser_tools"
        if anchor not in runtime:
            raise RuntimeError("Runtime browser import anchor not found.")
        runtime = runtime.replace(anchor, anchor + "\n" + import_line, 1)
    anchor = '''        self.browser = register_browser_tools(
            self.registry,
            self.data_directory,
            self.web_tools,
        )
'''
    if "self.advanced_browser =" not in runtime:
        if anchor not in runtime:
            raise RuntimeError("Runtime browser registration anchor not found.")
        runtime = runtime.replace(
            anchor, anchor + '''
        self.advanced_browser = register_advanced_browser_tools(
            self.registry, self.browser
        )
''', 1)
    runtime_path.write_text(runtime, encoding="utf-8")
    say("Runtime integration: PASS")

    say("Adding persistent website monitoring...")
    monitor_path = ROOT / "rahl/agent/web_monitor.py"
    monitor_path = ROOT / "rahl/agent/web_monitor.py"
    if not monitor_path.is_file():
        raise RuntimeError("Existing website monitor is missing; refusing to overwrite or recreate it.")

    monitor_source = monitor_path.read_text(encoding="utf-8")
    required_monitor_features = (
        "def _connection(self):",
        "from contextlib import contextmanager",
        "finally:",
        "con.close()",
    )
    if not all(feature in monitor_source for feature in required_monitor_features):
        raise RuntimeError("Website monitor connection manager is unsafe or incomplete; refusing to continue.")

    say("Monitoring source preserved and connection manager validated: PASS")

    say("Integrating monitoring into runtime...")
    runtime = runtime_path.read_text(encoding="utf-8")
    if "from .web_monitor import RAHLWebMonitor" not in runtime:
        runtime = runtime.replace(
            "from .browser_advanced import register_advanced_browser_tools",
            "from .browser_advanced import register_advanced_browser_tools\nfrom .web_monitor import RAHLWebMonitor",
            1)
    if "self.web_monitor =" not in runtime:
        anchor = '''        self.research = register_research_tool(
            self.registry,
            self.data_directory,
            web_tools=self.web_tools,
        )
'''
        if anchor not in runtime:
            raise RuntimeError("Research registration anchor not found.")
        runtime = runtime.replace(
            anchor, anchor + '''
        self.web_monitor = RAHLWebMonitor(
            self.data_directory, self.web_tools
        )
''', 1)
    runtime_path.write_text(runtime, encoding="utf-8")
    say("Monitoring integration: PASS")

    say("Adding read-only browser and monitoring API...")
    api_path = ROOT / "rahl/agent/api.py"
    api = api_path.read_text(encoding="utf-8")
    if "RAHL_WEB_ENGINE_API" not in api:
        api += r'''

# RAHL_WEB_ENGINE_API — additive browser and monitoring endpoints.
class WebOpenRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)

class WebMonitorRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    label: str = Field(default="Website", max_length=160)

@app.get("/api/web/status")
async def web_status():
    try:
        runtime = get_runtime()
        browser = await run_in_threadpool(runtime.browser.browser_session_status)
        tabs = await run_in_threadpool(runtime.advanced_browser.tabs)
        return {"status":"online","browser":browser,"tabs":tabs}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Browser unavailable") from exc

@app.post("/api/web/open")
async def web_open(request: WebOpenRequest):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.browser.browser_open, request.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("Web open failed")
        raise HTTPException(status_code=502, detail="Website could not be opened") from exc

@app.post("/api/web/tabs")
async def web_new_tab(request: WebOpenRequest):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.advanced_browser.new_tab, request.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("New tab failed")
        raise HTTPException(status_code=502, detail="New tab could not be opened") from exc

@app.get("/api/web/tabs")
async def web_tabs():
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.advanced_browser.tabs)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Tabs unavailable") from exc

@app.get("/api/web/inspect")
async def web_inspect():
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.browser.browser_inspect)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Page inspection failed") from exc

@app.get("/api/web/screenshot")
async def web_screenshot():
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.browser.browser_screenshot)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Screenshot failed") from exc

@app.post("/api/web/navigation/{direction}")
async def web_navigation(direction: str):
    if direction not in {"back","forward","reload"}:
        raise HTTPException(status_code=400, detail="Invalid navigation direction")
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.advanced_browser.navigation, direction)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Navigation failed") from exc

@app.get("/api/web/monitors")
async def web_monitors():
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.web_monitor.list)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Monitor list unavailable") from exc

@app.post("/api/web/monitors")
async def web_monitor_add(request: WebMonitorRequest):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(
            runtime.web_monitor.add, request.url, request.label)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Monitor could not be added") from exc

@app.post("/api/web/monitors/{monitor_id}/check")
async def web_monitor_check(monitor_id: int):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.web_monitor.check, monitor_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Monitor check failed") from exc

@app.get("/api/web/monitors/{monitor_id}/history")
async def web_monitor_history(monitor_id: int):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.web_monitor.history, monitor_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Monitor history unavailable") from exc
'''
        api_path.write_text(api, encoding="utf-8")
    say("Web API endpoints added")

    say("Adding dedicated Web Engine frontend panel...")
    panel = ROOT / "frontend/src/components/WebEnginePanel.jsx"
    panel.write_text(r'''import { useCallback, useEffect, useState } from "react";
import { Globe, RefreshCw, Camera, Search, ExternalLink } from "lucide-react";
import "./WebEnginePanel.css";

const API = "http://127.0.0.1:8000";
async function call(path, options={}) {
  const response = await fetch(API + path, {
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
''', encoding="utf-8")

    css = ROOT / "frontend/src/components/WebEnginePanel.css"
    css.write_text(r'''.web-engine-panel{width:min(1100px,calc(100% - 40px));margin:18px auto;padding:20px;border:1px solid #1c5796;border-radius:14px;background:linear-gradient(160deg,#0a2247ee,#040f24ee);color:#e9f5ff;box-shadow:0 0 22px #0b4fb044}
.web-engine-panel header{display:flex;justify-content:space-between;gap:12px;align-items:center}
.web-engine-panel h2{display:flex;gap:10px;align-items:center;margin:0;color:#bfefff;font-size:17px;letter-spacing:1px}
.web-engine-panel p,.web-engine-panel small{color:#8fb4da;font-size:12px}
.web-engine-panel label,.web-engine-panel h3{display:block;color:#9bcaff;font-size:11px;letter-spacing:1px;margin:14px 0 8px}
.web-engine-panel input{min-width:0;padding:10px;color:#e9f5ff;border:1px solid #1c5796;border-radius:7px;background:#020d20}
.web-engine-row,.web-engine-actions{display:flex;gap:8px;flex-wrap:wrap}
.web-engine-row input{flex:1}
.web-engine-panel button{padding:9px 13px;color:#e9f5ff;border:1px solid #287cb5;border-radius:8px;background:#082b49;cursor:pointer}
.web-engine-panel button:disabled{opacity:.45;cursor:not-allowed}
.web-engine-actions{margin-top:12px}
.web-engine-section{margin-top:18px;padding:12px;border:1px solid #12365f;border-radius:9px;background:#010a1acc}
.web-engine-section h3{margin-top:0}
.web-engine-tab,.web-engine-section article{display:grid;gap:5px;padding:9px;border-bottom:1px solid #12365f;overflow-wrap:anywhere}
.web-engine-section pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto;font-size:11px}
.web-engine-section form{display:flex;gap:8px;flex-wrap:wrap}
.web-engine-section form input{flex:1}
.web-engine-error{color:#ffaaa5!important}
.web-engine-note{font-size:10px!important}
@media(max-width:640px){.web-engine-panel{width:calc(100% - 24px);padding:12px}.web-engine-panel header{align-items:flex-start}.web-engine-row{flex-direction:column}.web-engine-section form{flex-direction:column}}
''', encoding="utf-8")

    app_path = ROOT / "frontend/src/App.jsx"
    app = app_path.read_text(encoding="utf-8")
    import_line = 'import WebEnginePanel from "./components/WebEnginePanel.jsx";'
    if import_line not in app:
        anchor = 'import AutonomousPanel from "./components/AutonomousPanel.jsx";'
        if anchor not in app:
            raise RuntimeError("Frontend integration anchor not found.")
        app = app.replace(anchor, anchor + "\n" + import_line, 1)
    if "<WebEnginePanel backendStatus={backendStatus} />" not in app:
        app = app.replace(
            "<AutonomousPanel backendStatus={backendStatus} />",
            "<AutonomousPanel backendStatus={backendStatus} />\n\n      <WebEnginePanel backendStatus={backendStatus} />",
            1)
    app_path.write_text(app, encoding="utf-8")
    say("Frontend Web Engine panel integrated")

    say("Adding visual intelligence adapter method...")
    intelligence_path = ROOT / "rahl/agent/intelligence.py"
    intelligence = intelligence_path.read_text(encoding="utf-8")
    if "def analyze_image(" not in intelligence:
        intelligence += r'''

    def analyze_image(
        self, image_path: str, prompt: str = "Describe this screenshot and identify visible controls.",
        temperature: float = 0.2, max_tokens: int = 700,
    ) -> str:
        """Send an image to an Ollama vision-capable chat model."""
        import base64
        from pathlib import Path
        path = Path(image_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError("Image file does not exist.")
        if path.stat().st_size > 12 * 1024 * 1024:
            raise ValueError("Image exceeds the 12 MB limit.")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        payload = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": str(prompt)[:4000],
                "images": [encoded],
            }],
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        try:
            response = self.session.post(
                f"{self.base_url}/api/chat", json=payload, timeout=self.timeout
            )
            response.raise_for_status()
            result = response.json()
        except requests.RequestException as exc:
            raise IntelligenceError(
                f"Vision request failed; the configured model may not support images: {exc}"
            ) from exc
        if result.get("error"):
            raise IntelligenceError(str(result["error"]))
        content = (result.get("message") or {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise IntelligenceError("Vision model returned no description.")
        return content.strip()
'''
        intelligence_path.write_text(intelligence, encoding="utf-8")
    say("Vision adapter method added; actual model support will be tested separately")

    say("Compiling backend...")
    run([sys.executable, "-m", "compileall", "-q", "rahl/agent"])
    say("Running complete regression suite...")
    run([sys.executable, "-m", "pytest", "-q", "tests"])

    say("Building frontend...")
    frontend = ROOT / "frontend"
    if (frontend / "package.json").exists():
        run(["npm.cmd", "run", "build"], cwd=frontend)
    else:
        raise RuntimeError("Frontend package.json not found.")

    say("MASTER BUILD CODE AND REGRESSION TESTS: PASS")
    say("Backup: " + str(BACKUP))
    say("NEXT: Restart backend to load new routes and tools.")
    say("LIMITATIONS: Monitoring is manually triggered; no scheduled alerts.")
    say("LIMITATIONS: Vision requires a model that accepts Ollama image inputs.")
    say("LIMITATIONS: Authenticated login remains user-controlled; MFA/CAPTCHA are not automated.")
    say("LIMITATIONS: Additional search providers require provider credentials.")
    say("LIMITATIONS: Browser worker still uses a single active page for page actions; tab listing/new-tab are additive.")
    say("RAHL WEB ENGINE MASTER BUILD FINISHED")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("\n[RAHL WEB ENGINE] BUILD FAILED:", repr(exc), flush=True)
        traceback.print_exc()
        print("[RAHL WEB ENGINE] Recovery backup, if created, is retained.", flush=True)
        sys.exit(1)
