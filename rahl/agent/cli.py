"""Interactive terminal interface for RAHL."""

import argparse
import json

from .runtime import RAHLRuntime


BANNER = r"""
=========================================================
                 RAHL NATIVE INTELLIGENCE
             POWER THROUGH KNOWLEDGE. CONTROL THROUGH CODE.
=========================================================
"""


def display(value):
    print(
        json.dumps(
            value,
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


def display_progress(event):
    """Display progress as soon as the controller emits it."""
    timestamp = event.get("created_at", "")
    event_type = event.get("event_type", "progress").upper()
    task_id = event.get("task_id")
    message = event.get("message", "")

    print(
        f"\n[{timestamp}] [{event_type}]"
        + (f" [TASK {task_id}]" if task_id else "")
        + f" {message}",
        flush=True,
    )

    details = event.get("details") or {}
    for key in ("tool", "title", "task_count", "completed_tasks", "reason", "error"):
        if key in details:
            print(f"    {key}: {details[key]}", flush=True)


def handle_result(runtime, result, max_steps, progress_callback=None):
    """Display results and request explicit approval when needed."""

    while True:
        display(result)

        status = result.get("status")

        if status != "awaiting_approval":
            return result

        pending = result.get("pending_actions", [])

        if not pending and result.get("task_id"):
            pending = [{
                "task_id": result["task_id"],
                "tool_name": result.get("tool"),
                "arguments": result.get("arguments", {}),
            }]

        if not pending:
            print("No actionable approval record was returned.")
            return result

        for action in pending:
            print("\nSENSITIVE OPERATION REQUIRES YOUR APPROVAL")
            print("Tool:", action["tool_name"])
            print("Task:", action["task_id"])
            print("Arguments:")
            display(action["arguments"])

            answer = input(
                "\nApprove this operation? [y/N]: "
            ).strip().lower()

            if answer in {"y", "yes"}:
                result = runtime.approve_action(
                    result["plan_id"],
                    action["task_id"],
                    max_steps=max_steps,
                    progress_callback=progress_callback,
                )
            else:
                result = runtime.reject_action(
                    result["plan_id"],
                    action["task_id"],
                    "Rejected by the human operator.",
                    progress_callback=progress_callback,
                )

            display(result)

            if result.get("status") != "awaiting_approval":
                return result


def _is_browser_request(message):
    """Identify explicit browser requests for autonomous tool execution."""

    text = str(message).strip().lower()

    targets = (
        "whatsapp",
        "chrome",
        "google chrome",
        "microsoft edge",
        "browser",
        "website",
        "web page",
        "webpage",
    )

    actions = (
        "open",
        "launch",
        "navigate",
        "visit",
        "go to",
        "inspect",
        "interact",
        "browse",
        "load",
    )

    return (
        any(target in text for target in targets)
        and any(action in text for action in actions)
    )


def interactive(runtime, max_steps, max_tasks):
    print(BANNER)

    health = runtime.health()
    display(health)

    if health["status"] != "online":
        print("\nRAHL intelligence engine is unavailable.")
        return 1

    print("\nRAHL is ready.")
    print("Talk normally to chat. Use /run <objective> for autonomous execution.")
    print("Commands: /health, /tools, /memory, /run <objective>, /quit")

    session_id = None

    while True:
        try:
            objective = input("\nLORD RAHL > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nRAHL session ended.")
            return 0

        if not objective:
            continue

        command = objective.lower()

        if command in {"/quit", "/exit"}:
            print("RAHL session ended.")
            return 0

        if command == "/health":
            display(runtime.health())
            continue

        if command == "/tools":
            display(runtime.registry.list_tools())
            continue

        if command == "/memory":
            display({
                "session_id": session_id,
                "active_instructions": runtime.memory.list_instructions(
                    limit=100, status="active"
                ),
                "recent_memories": runtime.memory.list_memories(limit=30),
            })
            continue

        if command.startswith("/run "):
            task_objective = objective[5:].strip()
            if not task_objective:
                print("Usage: /run <objective>")
                continue

            try:
                result = runtime.run(
                    task_objective,
                    session_id=session_id,
                    max_steps=max_steps,
                    max_tasks=max_tasks,
                    progress_callback=display_progress,
                )

                handle_result(
                    runtime,
                    result,
                    max_steps,
                    progress_callback=display_progress,
                )
            except Exception as exc:
                print(f"\nRAHL ERROR: {exc}")
            continue

        if command == "/run":
            print("Usage: /run <objective>")
            continue

        if _is_browser_request(objective):
            print("\nRAHL: Browser request detected.")
            print("Starting autonomous browser execution...")

            try:
                result = runtime.run(
                    objective,
                    session_id=session_id,
                    max_steps=max_steps,
                    max_tasks=max_tasks,
                    progress_callback=display_progress,
                )

                handle_result(
                    runtime,
                    result,
                    max_steps,
                    progress_callback=display_progress,
                )
            except Exception as exc:
                print(f"\nRAHL BROWSER ERROR: {exc}")

            continue

        try:
            result = runtime.chat(
                objective,
                session_id=session_id,
            )
            session_id = result["session_id"]

            print("\nRAHL:")
            print(result["response"])
            print("\n[M​​EMORY PREFLIGHT]")
            display(result["memory_preflight"])

        except Exception as exc:
            print(f"\nRAHL ERROR: {exc}")



def main(argv=None):
    parser = argparse.ArgumentParser(
        description="RAHL Autonomous Intelligence Runtime"
    )

    parser.add_argument(
        "--model",
        default="rahl-qwen-base:latest",
    )

    parser.add_argument(
        "--root",
        default=None,
    )

    parser.add_argument(
        "--data",
        default=None,
    )

    parser.add_argument(
        "--max-steps",
        type=int,
        default=20,
    )

    parser.add_argument(
        "--max-tasks",
        type=int,
        default=5,
    )

    parser.add_argument(
        "--health",
        action="store_true",
    )

    args = parser.parse_args(argv)

    runtime = RAHLRuntime(
        project_root=args.root,
        data_directory=args.data,
        model=args.model,
    )

    if args.health:
        result = runtime.health()
        display(result)
        return 0 if result["status"] == "online" else 1

    return interactive(
        runtime,
        args.max_steps,
        args.max_tasks,
    )


if __name__ == "__main__":
    raise SystemExit(main())
