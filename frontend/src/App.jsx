import { useEffect, useRef, useState } from "react";
import { Mic, BrainCircuit, Volume2, Atom, Check, CircleAlert } from "lucide-react";
import design from "./assets/rahl-design.jpg";
import Effects from "./Effects.jsx";
import { useMicrophone } from "./useMicrophone.js";
import AutonomousPanel from "./components/AutonomousPanel.jsx";
import WebEnginePanel from "./components/WebEnginePanel.jsx";
import { API_BASE, apiFetch, getApiToken, setApiToken } from "./api.js";
import "./App.css";

const TEXT = {
  IDLE: ["STANDING BY", "Ready for your instructions."],
  LISTENING: ["LISTENING", "I'm listening, Lord Rahl..."],
  THINKING: ["THINKING", "Preview: no backend connected yet."],
  SPEAKING: ["SPEAKING", "Preview: no audio is playing."],
  ERROR: ["ATTENTION", "Microphone blocked or unavailable."]
};
const STATES = [["LISTENING", "Listening...", Mic], ["THINKING", "Thinking...", BrainCircuit], ["SPEAKING", "Speaking...", Volume2]];
const BUTTONS = [["LISTENING", "LISTEN", Mic], ["THINKING", "THINK", BrainCircuit], ["SPEAKING", "SPEAK", Volume2]];

// Scales the 1536 x 1024 design to the window. On tall screens it zooms to the centre.
function useFit() {
  const [fit, setFit] = useState({ scale: 1, narrow: false });
  useEffect(() => {
    const update = () => {
      const w = window.innerWidth, h = window.innerHeight;
      const narrow = w / h < 0.9;
      setFit({ narrow, scale: narrow ? w / 920 : Math.min(w / 1536, h / 1024) });
    };
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return fit;
}

function Health({ statsRef }) {
  const [stats, setStats] = useState({});
  useEffect(() => {
    const id = setInterval(() => {
      const m = performance.memory; // Chrome and Edge only
      setStats({ fps: statsRef.current.fps, mem: m && Math.round((m.usedJSHeapSize / m.jsHeapSizeLimit) * 100) });
    }, 1000);
    return () => clearInterval(id);
  }, [statsRef]);

  const threads = navigator.hardwareConcurrency;
  const rows = [
    ["FPS", stats.fps, Math.min(100, ((stats.fps || 0) / 60) * 100), "a"],
    ["MEM", stats.mem != null ? `${stats.mem}%` : "n/a", stats.mem || 0, "b"],
    ["CORES", threads || "n/a", Math.min(100, ((threads || 0) / 16) * 100), "a"],
    ["TEMP", "n/a", 0, "c"]
  ];
  return (
    <section className="card health">
      <h3>SYSTEM HEALTH</h3>
      {rows.map(([name, value, width, tone]) => (
        <div className="meter" key={name}>
          <span>{name}</span><i><b className={tone} style={{ width: `${width}%` }} /></i><em>{value ?? "-"}</em>
        </div>
      ))}
    </section>
  );
}

export default function App() {
  const [mode, setMode] = useState("IDLE");
  const voiceRef = useRef({ level: 0 });
  const statsRef = useRef({});
  const waveRef = useRef(null);
  const worldRef = useRef(null);
  const mic = useMicrophone(mode === "LISTENING", voiceRef, waveRef);
  const shown = mic === "blocked" ? "ERROR" : mode;
  const [title, detail] = TEXT[shown];
  const { scale, narrow } = useFit();
  const [level, setLevel] = useState(0);
  const [backendStatus, setBackendStatus] = useState("checking");
  const [apiToken, setApiTokenState] = useState(() => getApiToken());
  const [tokenInput, setTokenInput] = useState(() => getApiToken());
  const [authMessage, setAuthMessage] = useState("");
  const [activePanel, setActivePanel] = useState(null);

  useEffect(() => {
    let stopped = false;

    async function checkBackend() {
      try {
        const response = await apiFetch(`${API_BASE}/api/health`);
        if (response.status === 401) {
          if (!stopped) setBackendStatus("auth_required");
          return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (!stopped) {
          setBackendStatus(data.api === "online" ? "online" : "offline");
        }
      } catch {
        if (!stopped) setBackendStatus("offline");
      }
    }

    checkBackend();
    const timer = setInterval(checkBackend, 5000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, []);


  useEffect(() => {
    const id = setInterval(() => setLevel(Math.round(voiceRef.current.level * 100)), 200);
    return () => clearInterval(id);
  }, []);

  // the whole artwork drifts very slightly towards the pointer
  useEffect(() => {
    const move = (e) => {
      const el = worldRef.current;
      el.style.setProperty("--dx", `${(e.clientX / window.innerWidth - 0.5) * 8}px`);
      el.style.setProperty("--dy", `${(e.clientY / window.innerHeight - 0.5) * 5}px`);
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, []);

  const Icon = { THINKING: BrainCircuit, SPEAKING: Volume2, ERROR: CircleAlert }[shown] || Mic;

  return (
    <main className={`rahl ${narrow ? "narrow" : ""} ${shown.toLowerCase()}`}>
      <div className="design" style={{ transform: `translate(-50%, -50%) scale(${scale})` }}>
        <div className="world" ref={worldRef}>
          <img src={design} alt="RAHL, a blue holographic woman surrounded by rings of light" />
          <Effects mode={shown} voiceRef={voiceRef} statsRef={statsRef} />
        </div>

        <section className="card neural">
          <h3>NEURAL ACTIVITY</h3>
          <canvas ref={waveRef} width="236" height="72" />
          <strong>{mic === "on" ? `${level}%` : "mic off"}</strong>
        </section>

        <section className="card core">
          <h3>QUANTUM CORE</h3>
          <Atom size={118} strokeWidth={0.8} />
          <strong>{title}</strong>
          <p>Visual state</p>
        </section>

        <Health statsRef={statsRef} />

        <div className="online">
          <i />
          <div>INTERFACE {backendStatus === "online" ? "ONLINE" : "STANDBY"}<small>Backend: {backendStatus.toUpperCase()}</small></div>
        </div>

        <section className="card status">
          <h3>REAL-TIME STATUS</h3>
          {STATES.map(([id, label, StateIcon]) => (
            <p key={id} className={shown === id ? "on" : ""}><StateIcon size={32} /> {label}</p>
          ))}
        </section>

        <section className="card tasks">
          <h3>ACTIVE TASKS</h3>
          <div><Check size={32} /><p>Ready for your instructions.</p></div>
        </section>

        <div className="banner" role="status">
          <Icon size={46} />
          <div><strong>{title}</strong><span>{detail}</span></div>
        </div>

        {BUTTONS.map(([id, label, ButtonIcon]) => (
          <button
            key={id}
            className={`${label.toLowerCase()} ${mode === id ? "active" : ""}`}
            aria-pressed={mode === id}
            onClick={() => setMode(mode === id ? "IDLE" : id)}
          >
            <ButtonIcon size={38} /> {label}
          </button>
        ))}
      </div>

      <nav className="integration-controls" aria-label="RAHL backend panels">
        <span className={`connection-indicator ${backendStatus}`}>
          BACKEND {backendStatus.toUpperCase()}
        </span>
        <form
          className="rahl-auth-form"
          onSubmit={event => {
            event.preventDefault();
            try {
              setApiToken(tokenInput);
              setApiTokenState(tokenInput.trim());
              setAuthMessage(tokenInput.trim() ? "TOKEN SAVED FOR THIS SESSION" : "TOKEN CLEARED");
              setBackendStatus("checking");
            } catch (error) {
              setAuthMessage(error.message);
            }
          }}
        >
          <input
            aria-label="RAHL API token"
            type="password"
            autoComplete="off"
            placeholder="Cloud API token"
            value={tokenInput}
            onChange={event => setTokenInput(event.target.value)}
          />
          <button type="submit">{apiToken ? "UPDATE TOKEN" : "CONNECT"}</button>
          {apiToken && (
            <button
              type="button"
              onClick={() => {
                setApiToken("");
                setApiTokenState("");
                setTokenInput("");
                setAuthMessage("TOKEN CLEARED");
                setBackendStatus("auth_required");
              }}
            >DISCONNECT</button>
          )}
          {authMessage && (
            <span className="rahl-auth-message" role="status">
              {authMessage}
            </span>
          )}
        </form>
        <button onClick={() => setActivePanel(
          activePanel === "autonomous" ? null : "autonomous"
        )}>AUTONOMOUS</button>
        <button onClick={() => setActivePanel(
          activePanel === "web" ? null : "web"
        )}>WEB ENGINE</button>
        {activePanel && (
          <button onClick={() => setActivePanel(null)}>CLOSE</button>
        )}
      </nav>

      {activePanel && (
        <div className="integration-dock">
          {activePanel === "autonomous" && (
            <AutonomousPanel backendStatus={backendStatus} />
          )}
          {activePanel === "web" && (
            <WebEnginePanel backendStatus={backendStatus} />
          )}
        </div>
      )}
    </main>
  );
}
