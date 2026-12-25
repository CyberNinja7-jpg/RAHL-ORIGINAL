import os
import threading
import logging
import uuid
from datetime import datetime, timezone
import hmac

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .runtime import RAHLRuntime

logger = logging.getLogger("rahl.api")

_ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
}

_ALLOWED_ORIGINS.update(
    origin.strip().rstrip("/")
    for origin in os.getenv("RAHL_CORS_ORIGINS", "").split(",")
    if origin.strip()
)

app = FastAPI(
    title="RAHL API",
    version="1.1.0",
    docs_url="/api/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],

)

@app.middleware("http")
async def enforce_api_auth(request, call_next):
    path = request.url.path
    protected = path.startswith("/api") or path == "/openapi.json"

    if not protected or request.method == "OPTIONS":
        return await call_next(request)

    expected = os.getenv("RAHL_API_TOKEN")

    # Local development remains usable without a token.
    # Render refuses to start serving protected endpoints without one.
    if not expected:
        if os.getenv("RENDER"):
            return JSONResponse(
                status_code=503,
                content={"detail": "API authentication is not configured."},
            )
        return await call_next(request)

    authorization = request.headers.get("authorization", "")
    scheme, separator, supplied = authorization.partition(" ")

    if (
        scheme.lower() != "bearer"
        or not separator
        or not hmac.compare_digest(supplied, expected)
    ):
        return JSONResponse(
            status_code=401,
            content={"detail": "Valid bearer authentication is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await call_next(request)


_runtime = None
_runtime_lock = threading.Lock()

# Background job state belongs to this API process.
_jobs = {}
_jobs_lock = threading.RLock()

# Serialize mutations to an individual controller plan.
_plan_locks = {}
_plan_locks_guard = threading.Lock()

_executor = ThreadPoolExecutor(
    max_workers=2,
    thread_name_prefix="rahl-agent",
)


def get_runtime():
    global _runtime

    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                data_directory = os.getenv("RAHL_DATA_DIRECTORY")
                if not data_directory and os.getenv("RENDER"):
                    data_directory = "/var/data/rahl"

                cloud_mode = os.getenv(
                    "RAHL_CLOUD_MODE", ""
                ).strip().lower() in {"1", "true", "yes", "on"}

                project_root = os.getenv("RAHL_PROJECT_ROOT")
                if cloud_mode and not project_root:
                    project_root = "/var/data/rahl/workspace"

                if project_root:
                    os.makedirs(project_root, exist_ok=True)

                _runtime = RAHLRuntime(
                    project_root=project_root,
                    model=os.getenv(
                        "RAHL_MODEL",
                        "rahl-qwen-base:latest"
                    ),
                    data_directory=data_directory,
                )

    return _runtime


def _plan_lock(plan_id):
    with _plan_locks_guard:
        if plan_id not in _plan_locks:
            _plan_locks[plan_id] = threading.Lock()

        return _plan_locks[plan_id]


def _record_event(job_id, event):
    with _jobs_lock:
        job = _jobs.get(job_id)

        if job is None:
            return

        event = deepcopy(event)
        event["job_event_id"] = len(job["events"]) + 1

        job["events"].append(event)

        if event.get("plan_id"):
            job["plan_id"] = event["plan_id"]

        job["updated_at"] = event.get("created_at")



def _sync_plan_job(plan_id, result):
    """Synchronize an existing background job after plan continuation."""
    if not isinstance(result, dict):
        return

    now = datetime.now(timezone.utc).isoformat()
    status = str(result.get("status") or "running")

    with _jobs_lock:
        for job in _jobs.values():
            if job.get("plan_id") != plan_id:
                continue

            job["result"] = deepcopy(result)
            job["status"] = status
            job["updated_at"] = now

            if status in {
                "completed", "failed", "rejected",
                "cancelled", "needs_attention"
            }:
                job["finished_at"] = now
            else:
                job["finished_at"] = None

            if result.get("error"):
                job["error"] = str(result["error"])

            return


def _job_worker(job_id, request):
    with _jobs_lock:
        job = _jobs.get(job_id)

        if job is None:
            return

        job["status"] = "running"

    def progress_callback(event):
        _record_event(job_id, event)

    try:
        runtime = get_runtime()

        result = runtime.run(
            objective=request.objective,
            session_id=request.session_id,
            max_steps=request.max_steps,
            max_tasks=request.max_tasks,
            progress_callback=progress_callback,
        )

        with _jobs_lock:
            job = _jobs[job_id]
            job["result"] = result
            job["plan_id"] = (
                result.get("plan_id")
                or job.get("plan_id")
            )
            job["status"] = result.get("status", "completed")
            job["finished_at"] = __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat()

    except Exception as exc:
        logger.exception("Autonomous job %s failed", job_id)

        with _jobs_lock:
            job = _jobs.get(job_id)

            if job is not None:
                job["status"] = "failed"
                job["error"] = str(exc)
                job["finished_at"] = __import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ).isoformat()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    session_id: str | None = Field(default=None, max_length=200)


class RunRequest(BaseModel):
    objective: str = Field(min_length=1, max_length=12000)
    session_id: str | None = Field(default=None, max_length=200)
    max_steps: int = Field(default=20, ge=1, le=100)
    max_tasks: int = Field(default=5, ge=1, le=30)


class RejectRequest(BaseModel):
    reason: str = Field(
        default="Human rejected action.",
        min_length=1,
        max_length=2000
    )


@app.get("/healthz")
async def platform_health():
    return {"status": "ok"}


@app.get("/api/communication/capabilities")
async def communication_capabilities():
    """Read-only live discovery of Android communication intent handlers."""
    try:
        runtime = get_runtime()

        if runtime.android is None:
            raise HTTPException(
                status_code=503,
                detail="Android automation is unavailable in cloud mode.",
            )

        result = await run_in_threadpool(
            runtime.android.communication_capabilities
        )
        return result

    except HTTPException:
        raise
    except Exception:
        logger.exception("Communication capability discovery failed")
        raise HTTPException(
            status_code=503,
            detail="Communication capability discovery failed.",
        )


@app.get("/api/health")
async def health():
    try:
        runtime = get_runtime()
        result = await run_in_threadpool(runtime.health)

        with _jobs_lock:
            active_jobs = sum(
                job["status"] in {"queued", "running"}
                for job in _jobs.values()
            )

        return {
            "api": "online",
            "backend": result,
            "autonomous": {
                "background_workers": 2,
                "active_jobs": active_jobs,
                "job_tracking": "in_memory",
                "controller_storage": "persistent",
            },
        }

    except Exception:
        logger.exception("RAHL health check failed")
        raise HTTPException(
            status_code=503,
            detail="RAHL backend is unavailable"
        )




class ProactiveSettingsRequest(BaseModel):
    enabled: bool | None = None
    mode: str | None = None
    quiet_hours_enabled: bool | None = None
    quiet_start: str | None = None
    quiet_end: str | None = None
    timezone: str | None = None
    cooldown_minutes: int | None = None
    minimum_score: int | None = None
    interruptions_enabled: bool | None = None


class ProactiveOpportunityRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=2000)
    importance: int = Field(default=1, ge=1, le=5)
    urgency: int = Field(default=1, ge=1, le=5)
    active_conversation: bool = False


class ProactiveStatusRequest(BaseModel):
    status: str


@app.get("/api/proactive/settings")
async def get_proactive_settings():
    try:
        runtime = get_runtime()
        return await run_in_threadpool(runtime.proactive.get_settings)
    except Exception:
        logger.exception("Could not read proactive settings")
        raise HTTPException(status_code=503, detail="Could not read proactive settings.")


@app.put("/api/proactive/settings")
async def update_proactive_settings(request: ProactiveSettingsRequest):
    try:
        runtime = get_runtime()
        updates = request.model_dump(exclude_unset=True)
        return await run_in_threadpool(
            runtime.proactive.update_settings, updates
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:
        logger.exception("Could not update proactive settings")
        raise HTTPException(status_code=503, detail="Could not update proactive settings.")


@app.post("/api/proactive/opportunities")
async def evaluate_proactive_opportunity(request: ProactiveOpportunityRequest):
    try:
        runtime = get_runtime()
        return await run_in_threadpool(
            runtime.proactive.evaluate,
            request.title,
            request.message,
            request.importance,
            request.urgency,
            request.active_conversation,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:
        logger.exception("Could not evaluate proactive opportunity")
        raise HTTPException(status_code=503, detail="Could not evaluate proactive opportunity.")


@app.get("/api/proactive/opportunities")
async def list_proactive_opportunities(limit: int = Query(30, ge=1, le=100)):
    try:
        runtime = get_runtime()
        items = await run_in_threadpool(
            runtime.proactive.list_opportunities, limit
        )
        return {"opportunities": items}
    except Exception:
        logger.exception("Could not list proactive opportunities")
        raise HTTPException(status_code=503, detail="Could not list proactive opportunities.")


@app.post("/api/proactive/opportunities/{opportunity_id}/status")
async def update_proactive_opportunity(
    opportunity_id: str,
    request: ProactiveStatusRequest,
):
    try:
        runtime = get_runtime()
        changed = await run_in_threadpool(
            runtime.proactive.update_opportunity_status,
            opportunity_id,
            request.status,
        )
        if not changed:
            raise HTTPException(
                status_code=404,
                detail="Pending proactive opportunity was not found.",
            )
        return {"updated": True, "status": request.status}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/chat")
async def chat(request: ChatRequest):
    try:
        runtime = get_runtime()

        return await run_in_threadpool(
            runtime.chat,
            request.message,
            request.session_id,
        )

    except Exception:
        logger.exception("RAHL chat request failed")

        raise HTTPException(
            status_code=503,
            detail="RAHL could not complete the chat request"
        )


@app.get("/api/chat/history")
async def chat_history(
    session_id: str = Query(..., min_length=1, max_length=200)
):
    """Restore an existing conversational session."""
    try:
        runtime = get_runtime()

        history = await run_in_threadpool(
            runtime.get_history,
            session_id,
            100,
        )

        return {
            "session_id": session_id,
            "messages": history,
        }

    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Conversation session was not found.",
        )

    except Exception:
        logger.exception("RAHL conversation history retrieval failed")
        raise HTTPException(
            status_code=503,
            detail="RAHL could not retrieve conversation history.",
        )


# Original synchronous endpoint retained for compatibility.
@app.post("/api/run")
async def run_objective(request: RunRequest):
    try:
        runtime = get_runtime()

        return await run_in_threadpool(
            runtime.run,
            request.objective,
            request.session_id,
            request.max_steps,
            request.max_tasks,
        )

    except Exception:
        logger.exception("RAHL autonomous run failed")

        raise HTTPException(
            status_code=503,
            detail="RAHL autonomous execution failed"
        )


@app.post("/api/agent/runs")
async def start_agent_run(request: RunRequest):
    job_id = str(uuid.uuid4())

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()

    job = {
        "job_id": job_id,
        "plan_id": None,
        "objective": request.objective,
        "status": "queued",
        "result": None,
        "error": None,
        "events": [],
        "created_at": now,
        "updated_at": now,
        "finished_at": None,
    }

    with _jobs_lock:
        _jobs[job_id] = job

    try:
        _executor.submit(_job_worker, job_id, request)

    except Exception:
        with _jobs_lock:
            _jobs.pop(job_id, None)

        logger.exception("Could not submit autonomous job")

        raise HTTPException(
            status_code=503,
            detail="RAHL could not start the autonomous job"
        )

    return {
        "job_id": job_id,
        "status": "queued",
        "message": "RAHL accepted the autonomous objective.",
        "progress_endpoint": f"/api/agent/runs/{job_id}",
    }


@app.get("/api/agent/runs/{job_id}")
async def get_agent_run(
    job_id: str,
    after_event_id: int = 0,
):
    with _jobs_lock:
        job = _jobs.get(job_id)

        if job is None:
            raise HTTPException(
                status_code=404,
                detail="Background job not found. Job tracking is process-local."
            )

        result = deepcopy(job)

    result["events"] = [
        event
        for event in result["events"]
        if event["job_event_id"] > after_event_id
    ]

    return result


@app.get("/api/agent/plans/{plan_id}/progress")
async def get_plan_progress(
    plan_id: str,
    after_id: int = 0,
    limit: int = 200,
):
    try:
        runtime = get_runtime()

        events = await run_in_threadpool(
            runtime.get_progress_events,
            plan_id,
            after_id,
            limit,
        )

        return {
            "plan_id": plan_id,
            "events": events,
        }

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except Exception:
        logger.exception("Could not retrieve plan progress")

        raise HTTPException(
            status_code=503,
            detail="Progress retrieval failed"
        )


@app.get("/api/agent/plans/{plan_id}/approvals")
async def get_plan_approvals(plan_id: str):
    try:
        runtime = get_runtime()

        actions = await run_in_threadpool(
            runtime.get_pending_actions,
            plan_id,
        )

        return {
            "plan_id": plan_id,
            "pending_actions": actions,
        }

    except Exception:
        logger.exception("Could not retrieve pending approvals")

        raise HTTPException(
            status_code=503,
            detail="Approval retrieval failed"
        )


@app.post("/api/agent/plans/{plan_id}/approve/{task_id}")
async def approve_agent_action(
    plan_id: str,
    task_id: str,
    max_steps: int = Query(default=20, ge=1, le=100),
):
    try:
        runtime = get_runtime()

        def progress_callback(event):
            with _jobs_lock:
                matching = next(
                    (
                        job["job_id"]
                        for job in _jobs.values()
                        if job.get("plan_id") == plan_id
                    ),
                    None,
                )
            if matching:
                _record_event(matching, event)

        with _plan_lock(plan_id):
            result = await run_in_threadpool(
                runtime.approve_action,
                plan_id,
                task_id,
                max_steps,
                progress_callback,
            )

        _sync_plan_job(plan_id, result)
        return result

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except Exception:
        logger.exception("Approval execution failed")

        raise HTTPException(
            status_code=409,
            detail="The requested approval could not be completed"
        )


@app.post("/api/agent/plans/{plan_id}/reject/{task_id}")
async def reject_agent_action(
    plan_id: str,
    task_id: str,
    request: RejectRequest,
):
    try:
        runtime = get_runtime()

        def progress_callback(event):
            with _jobs_lock:
                matching = next(
                    (
                        job["job_id"]
                        for job in _jobs.values()
                        if job.get("plan_id") == plan_id
                    ),
                    None,
                )
            if matching:
                _record_event(matching, event)

        with _plan_lock(plan_id):
            result = await run_in_threadpool(
                runtime.reject_action,
                plan_id,
                task_id,
                request.reason,
                progress_callback,
            )

        _sync_plan_job(plan_id, result)
        return result

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except Exception:
        logger.exception("Action rejection failed")

        raise HTTPException(
            status_code=409,
            detail="The requested rejection could not be completed"
        )


@app.post("/api/agent/plans/{plan_id}/resume")
async def resume_agent_run(
    plan_id: str,
    max_steps: int = Query(default=20, ge=1, le=100),
):
    try:
        runtime = get_runtime()

        def progress_callback(event):
            with _jobs_lock:
                matching = next(
                    (
                        job["job_id"]
                        for job in _jobs.values()
                        if job.get("plan_id") == plan_id
                    ),
                    None,
                )
            if matching:
                _record_event(matching, event)

        with _plan_lock(plan_id):
            result = await run_in_threadpool(
                runtime.resume,
                plan_id,
                max_steps,
                progress_callback,
            )

        _sync_plan_job(plan_id, result)
        return result

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except Exception:
        logger.exception("Autonomous resume failed")

        raise HTTPException(
            status_code=409,
            detail="RAHL could not resume this plan"
        )


@app.get("/api/agent/plans/{plan_id}/report")
async def get_plan_report(plan_id: str):
    try:
        runtime = get_runtime()

        report = await run_in_threadpool(
            runtime.get_report_by_plan,
            plan_id,
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="No final report exists for this plan"
            )

        return report

    except HTTPException:
        raise

    except Exception:
        logger.exception("Plan report retrieval failed")

        raise HTTPException(
            status_code=503,
            detail="Report retrieval failed"
        )


@app.get("/api/agent/reports")
async def list_agent_reports(limit: int = Query(default=50, ge=1, le=200)):
    try:
        runtime = get_runtime()
        reports = await run_in_threadpool(runtime.list_reports, limit)
        return {"reports": reports, "count": len(reports)}
    except Exception:
        logger.exception("Report history retrieval failed")
        raise HTTPException(status_code=503, detail="Report history retrieval failed")


@app.get("/api/agent/reports/{report_id}")
async def get_agent_report(report_id: str):
    try:
        runtime = get_runtime()

        report = await run_in_threadpool(
            runtime.get_report,
            report_id,
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Report not found"
            )

        return report

    except HTTPException:
        raise

    except Exception:
        logger.exception("Report retrieval failed")

        raise HTTPException(
            status_code=503,
            detail="Report retrieval failed"
        )


@app.get("/api")
async def api_root():
    return {
        "name": "RAHL API",
        "status": "online",
        "operations": [
            "/api/health",
            "/api/chat",
            "/api/run",
            "/api/agent/runs",
            "/api/agent/runs/{job_id}",
            "/api/agent/plans/{plan_id}/progress",
            "/api/agent/plans/{plan_id}/approvals",
            "/api/agent/plans/{plan_id}/approve/{task_id}",
            "/api/agent/plans/{plan_id}/reject/{task_id}",
            "/api/agent/plans/{plan_id}/resume",
            "/api/agent/plans/{plan_id}/report",
            "/api/agent/reports/{report_id}",
        ],
    }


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
