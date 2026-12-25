import { useCallback, useEffect, useRef, useState } from "react";
import { BrainCircuit, Play, ShieldCheck, RefreshCw } from "lucide-react";
import "./AutonomousPanel.css";

import { API_BASE, apiFetch } from "../api.js";

const API = API_BASE;

async function api(path, options = {}) {
  const response = await apiFetch(API + path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {})
    }
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
  return data;
}

export default function AutonomousPanel({ backendStatus }) {
  const [objective, setObjective] = useState("");
  const [steps, setSteps] = useState(20);
  const [tasks, setTasks] = useState(5);
  const [jobId, setJobId] = useState(null);
  const [job, setJob] = useState(null);
  const [planId, setPlanId] = useState(null);
  const [events, setEvents] = useState([]);
  const [approvals, setApprovals] = useState([]);
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lastId = useRef(0);

  const refresh = useCallback(async id => {
    const [p, a] = await Promise.all([
      api(`/api/agent/plans/${id}/progress?after_id=${lastId.current}`),
      api(`/api/agent/plans/${id}/approvals`)
    ]);

    const incoming = p.events || [];
    if (incoming.length) {
      lastId.current = Math.max(
        lastId.current,
        ...incoming.map(e => Number(e.id) || 0)
      );
      setEvents(old => {
        const ids = new Set(old.map(e => e.id));
        return [...old, ...incoming.filter(e => !ids.has(e.id))];
      });
    }
    setApprovals(a.pending_actions || []);
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let stopped = false;

    async function poll() {
      try {
        const data = await api(`/api/agent/runs/${jobId}`);
        if (stopped) return;
        setJob(data);

        const id = data.plan_id || data.result?.plan_id;
        if (id) {
          setPlanId(id);
          await refresh(id);

          if (["completed", "success"].includes(data.status)) {
            try {
              const r = await api(`/api/agent/plans/${id}/report`);
              if (!stopped) setReport(r);
            } catch {}
          }
        }
      } catch (e) {
        if (!stopped) setError(e.message);
      }
    }

    poll();
    const timer = setInterval(poll, 2000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [jobId, refresh]);

  async function start(e) {
    e.preventDefault();
    if (!objective.trim() || busy || jobId || backendStatus !== "online") return;

    setBusy(true);
    setError("");
    setEvents([]);
    setApprovals([]);
    setReport(null);
    setPlanId(null);
    lastId.current = 0;

    try {
      const result = await api("/api/agent/runs", {
        method: "POST",
        body: JSON.stringify({
          objective: objective.trim(),
          max_steps: Number(steps),
          max_tasks: Number(tasks)
        })
      });
      setJobId(result.job_id);
      setObjective("");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function decide(taskId, approve) {
    if (!planId || busy) return;
    setBusy(true);
    setError("");

    try {
      if (approve) {
        await api(`/api/agent/plans/${planId}/approve/${encodeURIComponent(taskId)}`, {
          method: "POST"
        });
      } else {
        const reason = window.prompt("Reason for rejecting this action?");
        if (reason === null) return;
        await api(`/api/agent/plans/${planId}/reject/${encodeURIComponent(taskId)}`, {
          method: "POST",
          body: JSON.stringify({ reason })
        });
      }
      await refresh(planId);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function resume() {
    if (!planId || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api(`/api/agent/plans/${planId}/resume`, {
        method: "POST"
      });
      setJob(old => ({ ...old, status: result.status || old?.status }));
      await refresh(planId);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const status = job?.status || "standing by";

  return (
    <section className="autonomous-panel">
      <header className="autonomous-heading">
        <div>
          <h2><BrainCircuit /> RAHL AUTONOMOUS OPERATIONS</h2>
          <p>Delegate objectives. Monitor execution. Control approvals.</p>
        </div>
        <strong>{String(status).replaceAll("_", " ").toUpperCase()}</strong>
      </header>

      <form onSubmit={start}>
        <label htmlFor="rahl-objective">AUTONOMOUS OBJECTIVE</label>
        <textarea
          id="rahl-objective"
          value={objective}
          onChange={e => setObjective(e.target.value)}
          maxLength={12000}
          placeholder="Describe what RAHL should accomplish..."
          disabled={Boolean(jobId)}
        />
        <div className="autonomous-options">
          <label>MAX STEPS
            <input type="number" min="1" max="100" value={steps}
              onChange={e => setSteps(e.target.value)} disabled={Boolean(jobId)} />
          </label>
          <label>MAX TASKS
            <input type="number" min="1" max="30" value={tasks}
              onChange={e => setTasks(e.target.value)} disabled={Boolean(jobId)} />
          </label>
          <button disabled={busy || Boolean(jobId) || backendStatus !== "online" || !objective.trim()}>
            <Play size={17}/> {busy ? "WORKING..." : "START AUTONOMOUS RUN"}
          </button>
        </div>
      </form>

      {error && <p className="autonomous-error">{error}</p>}

      {jobId && (
        <div className="autonomous-section">
          <h3>EXECUTION DETAILS</h3>
          <p>Job: {jobId}</p>
          <p>Plan: {planId || "Waiting for planner..."}</p>
          <p>Status: {status}</p>
          {job?.error && <p className="autonomous-error">{job.error}</p>}
        </div>
      )}

      {approvals.length > 0 && (
        <div className="autonomous-section">
          <h3><ShieldCheck/> HUMAN APPROVAL REQUIRED</h3>
          <p>RAHL is waiting for your decision. No automatic approval is performed.</p>
          {approvals.map((item, i) => {
            const id = item.task_id || item.id;
            return (
              <article className="autonomous-card" key={id || i}>
                <pre>{JSON.stringify(item, null, 2)}</pre>
                {id && <div className="autonomous-actions">
                  <button disabled={busy} onClick={() => decide(id, true)}>APPROVE</button>
                  <button disabled={busy} onClick={() => decide(id, false)}>REJECT</button>
                </div>}
              </article>
            );
          })}
        </div>
      )}

      {planId && (
        <div className="autonomous-section">
          <h3>LIVE EXECUTION TIMELINE</h3>
          {events.length === 0 && <p>Waiting for events...</p>}
          {events.map((event, i) => (
            <article className="autonomous-event" key={event.id || i}>
              <strong>{event.event_type}</strong>
              <p>{event.message}</p>
              <small>{event.created_at}</small>
            </article>
          ))}
        </div>
      )}

      {planId && ["paused", "needs_attention"].includes(status) && (
        <button disabled={busy || approvals.length > 0} onClick={resume}>
          <RefreshCw size={16}/> RESUME PLAN
        </button>
      )}

      {report && (
        <div className="autonomous-section">
          <h3>FINAL EXECUTION REPORT</h3>
          <pre>{JSON.stringify(report, null, 2)}</pre>
        </div>
      )}

      {jobId && <button className="autonomous-clear" onClick={() => {
        setJobId(null);
        setJob(null);
        setPlanId(null);
        setEvents([]);
        setApprovals([]);
        setReport(null);
        setError("");
        lastId.current = 0;
      }}>CLEAR VIEW</button>}
    </section>
  );
}
