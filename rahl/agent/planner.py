"""RAHL autonomous planning and task management engine."""

import json
import sqlite3
import uuid

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_PLAN_DB = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "agent_memory"
    / "rahl_plans.sqlite3"
)

TASK_STATUSES = {
    "pending",
    "in_progress",
    "verification_pending",
    "completed",
    "failed",
    "blocked",
}

ALLOWED_TRANSITIONS = {
    "pending": {"in_progress", "blocked", "failed"},
    "in_progress": {
        "pending", "verification_pending",
        "completed", "failed", "blocked",
    },
    "verification_pending": {"completed", "failed", "in_progress"},
    "blocked": {"pending", "failed"},
    "failed": {"pending", "blocked"},
    "completed": set(),
}


class PlanningError(RuntimeError):
    """Raised when RAHL cannot create or validate a plan."""


class RAHLPlanner:
    """Creates, validates, persists and tracks autonomous task plans."""

    def __init__(self, intelligence, database=DEFAULT_PLAN_DB):
        if intelligence is None or not callable(
            getattr(intelligence, "chat", None)
        ):
            raise TypeError("A compatible intelligence engine is required.")

        self.intelligence = intelligence
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL,
                    tasks_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

    @staticmethod
    def _extract_json(response):
        if not isinstance(response, str) or not response.strip():
            raise PlanningError("The intelligence engine returned no plan.")

        text = response.strip()

        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start < 0 or end <= start:
                raise PlanningError("The planner returned invalid JSON.")
            try:
                result = json.loads(text[start:end + 1])
            except json.JSONDecodeError as exc:
                raise PlanningError(
                    "The planner returned malformed JSON."
                ) from exc

        if not isinstance(result, dict):
            raise PlanningError("The plan must be a JSON object.")

        return result

    @staticmethod
    def _validate_objective_alignment(data, objective):
        """Reject plans with no meaningful connection to the user's objective."""
        stop_words = {
            "a", "an", "and", "are", "as", "at", "be", "by", "do",
            "for", "from", "how", "i", "in", "is", "it", "me", "my",
            "of", "on", "or", "please", "the", "this", "to", "we",
            "what", "with", "you", "your", "open", "show", "find",
            "get", "make", "create", "use", "help",
            "complete", "manual", "task", "action", "perform"
        }

        def words(value):
            normalized = "".join(
                char.lower() if char.isalnum() else " "
                for char in value
            )
            return {
                word for word in normalized.split()
                if len(word) > 1 and word not in stop_words
            }

        objective_terms = words(objective)
        if not objective_terms:
            return

        task_text = " ".join(
            f"{task.get('title', '')} {task.get('description', '')}"
            for task in data.get("tasks", [])
            if isinstance(task, dict)
        )
        plan_text = " ".join([
            data.get("title", ""),
            data.get("summary", ""),
            task_text,
        ])

        if not objective_terms.intersection(words(plan_text)):
            raise PlanningError(
                "Generated plan does not match the user's objective. "
                "The plan was rejected before it could be saved or executed."
            )

    @staticmethod
    def _validate_plan(data, objective, max_tasks):
        title = data.get("title")
        summary = data.get("summary")
        raw_tasks = data.get("tasks")

        if not isinstance(title, str) or not title.strip():
            raise PlanningError("Plan title is missing.")

        if not isinstance(summary, str) or not summary.strip():
            raise PlanningError("Plan summary is missing.")

        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise PlanningError("The plan must contain at least one task.")

        if len(raw_tasks) > max_tasks:
            raise PlanningError(
                f"Plan exceeds the maximum of {max_tasks} tasks."
            )

        tasks = []
        identifiers = set()

        for index, raw in enumerate(raw_tasks, start=1):
            if not isinstance(raw, dict):
                raise PlanningError("Every task must be an object.")

            task_id = raw.get("id", f"task_{index}")
            task_title = raw.get("title")
            description = raw.get("description")
            dependencies = raw.get("depends_on", [])

            if not isinstance(task_id, str) or not task_id.strip():
                raise PlanningError("Every task needs a valid ID.")

            if task_id in identifiers:
                raise PlanningError(f"Duplicate task ID: {task_id}")

            if not isinstance(task_title, str) or not task_title.strip():
                raise PlanningError(f"Task {task_id} has no title.")

            if not isinstance(description, str) or not description.strip():
                raise PlanningError(
                    f"Task {task_id} has no description."
                )

            if not isinstance(dependencies, list):
                raise PlanningError(
                    f"Dependencies for {task_id} must be a list."
                )

            if any(not isinstance(dep, str) for dep in dependencies):
                raise PlanningError(
                    f"Invalid dependency in task {task_id}."
                )

            if len(dependencies) != len(set(dependencies)):
                raise PlanningError(
                    f"Duplicate dependency in task {task_id}."
                )

            identifiers.add(task_id)

            tasks.append({
                "id": task_id,
                "title": task_title.strip(),
                "description": description.strip(),
                "depends_on": dependencies,
                "status": "pending",
                "result": None,
                "error": None,
                "recovery": [],
            })

        for task in tasks:
            for dependency in task["depends_on"]:
                if dependency not in identifiers:
                    raise PlanningError(
                        f"Unknown dependency {dependency} "
                        f"in task {task['id']}."
                    )

                if dependency == task["id"]:
                    raise PlanningError(
                        f"Task {task['id']} cannot depend on itself."
                    )

        # Reject circular dependencies using depth-first traversal.
        task_map = {task["id"]: task for task in tasks}
        visiting = set()
        visited = set()

        def visit(task_id):
            if task_id in visiting:
                raise PlanningError("Circular task dependencies detected.")

            if task_id in visited:
                return

            visiting.add(task_id)

            for dependency in task_map[task_id]["depends_on"]:
                visit(dependency)

            visiting.remove(task_id)
            visited.add(task_id)

        for task in tasks:
            visit(task["id"])

        RAHLPlanner._validate_objective_alignment(data, objective)

        return {
            "id": str(uuid.uuid4()),
            "objective": objective.strip(),
            "title": title.strip(),
            "summary": summary.strip(),
            "status": "pending",
            "tasks": tasks,
            "created_at": None,
            "updated_at": None,
        }

    def create_plan(self, objective, context=None, max_tasks=5):
        if not isinstance(objective, str) or not objective.strip():
            raise ValueError("Objective cannot be empty.")

        if not isinstance(max_tasks, int) or not 1 <= max_tasks <= 30:
            raise ValueError("max_tasks must be between 1 and 30.")

        if context is not None and not isinstance(context, str):
            raise TypeError("Context must be text.")

        system_prompt = """
You are RAHL's autonomous planning engine.

Convert the user's objective into a practical, ordered task plan.

Return ONLY valid JSON with this exact structure:
{
  "title": "Short plan title",
  "summary": "Brief explanation of the approach",
  "tasks": [
    {
      "id": "task_1",
      "title": "Task title",
      "description": "Specific actionable description",
      "depends_on": []
    }
  ]
}

Rules:
- Create between 1 and the requested maximum number of tasks.
- Use unique task IDs.
- Dependencies must refer to other task IDs.
- A task must only depend on tasks that genuinely need to happen first.
- Never create circular dependencies.
- Order tasks logically.
- Make tasks specific and independently trackable.
- Do not claim to have executed any task.
- Do not invent results, completed actions or permissions.
- Every task must be a specific, independently executable operation.
- Design each task to be achievable by one registered-tool invocation.
- When several files must be inspected, create separate tasks for individual files.
- Do not claim that listing a directory is equivalent to reading its files.
- Do not create a standalone task whose only purpose is writing, summarising,
  synthesising or formatting the final report.
- RAHL's reporting engine automatically analyses completed task evidence
  after all operational tasks have been verified.
- Do not create tasks for operations that the registered tools cannot perform.
- Include verification requirements in task descriptions where appropriate.
- Do not include markdown fences or commentary.
"""

        user_prompt = (
            f"OBJECTIVE:\n{objective.strip()}\n\n"
            f"ADDITIONAL CONTEXT:\n{context or 'None provided'}\n\n"
            f"MAXIMUM TASKS: {max_tasks}\n"
            "Create the plan now."
        )

        try:
            response = self.intelligence.chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=600,
            )
        except Exception as exc:
            raise PlanningError(
                f"Intelligence engine could not create a plan: {exc}"
            ) from exc

        data = self._extract_json(response)
        plan = self._validate_plan(data, objective, max_tasks)

        now = self._now()
        plan["created_at"] = now
        plan["updated_at"] = now

        with self._connect() as db:
            db.execute(
                """
                INSERT INTO plans (
                    id, objective, title, summary, status,
                    tasks_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan["id"],
                    plan["objective"],
                    plan["title"],
                    plan["summary"],
                    plan["status"],
                    json.dumps(plan["tasks"]),
                    now,
                    now,
                ),
            )

        return plan

    def get_plan(self, plan_id):
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM plans WHERE id = ?",
                (plan_id,),
            ).fetchone()

        if row is None:
            return None

        return self._row_to_plan(row)

    @staticmethod
    def _row_to_plan(row):
        return {
            "id": row["id"],
            "objective": row["objective"],
            "title": row["title"],
            "summary": row["summary"],
            "status": row["status"],
            "tasks": json.loads(row["tasks_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_plans(self, limit=50):
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("Limit must be a positive integer.")

        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM plans
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [self._row_to_plan(row) for row in rows]

    def update_task(
        self,
        plan_id,
        task_id,
        status,
        result=None,
        error=None,
        execution=None,
    ):
        if status not in TASK_STATUSES:
            raise ValueError("Unsupported task status.")

        if result is not None and not isinstance(result, str):
            raise TypeError("Task result must be text.")

        if error is not None and not isinstance(error, str):
            raise TypeError("Task error must be text.")

        if execution is not None and not isinstance(execution, dict):
            raise TypeError("Task execution metadata must be an object.")

        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM plans WHERE id = ?",
                (plan_id,),
            ).fetchone()

            if row is None:
                raise ValueError("Plan does not exist.")

            plan = self._row_to_plan(row)
            task = next(
                (item for item in plan["tasks"]
                 if item["id"] == task_id),
                None,
            )

            if task is None:
                raise ValueError("Task does not exist.")

            current = task["status"]

            # Allow idempotent updates when retaining the current state.
            # This preserves verification_pending evidence after timeouts.
            if (
                status != current
                and status not in ALLOWED_TRANSITIONS[current]
            ):
                raise ValueError(
                    f"Invalid task transition: {current} -> {status}"
                )

            if status == "in_progress":
                incomplete = [
                    dependency
                    for dependency in task["depends_on"]
                    if next(
                        item for item in plan["tasks"]
                        if item["id"] == dependency
                    )["status"] != "completed"
                ]

                if incomplete:
                    raise ValueError(
                        "Dependencies must be completed first: "
                        + ", ".join(incomplete)
                    )

            task["status"] = status

            if result is not None:
                task["result"] = result

            if error is not None:
                task["error"] = error

            if execution is not None:
                task["execution"] = execution

            if status in {"failed", "verification_pending"}:
                plan["status"] = "needs_attention"
            elif all(
                item["status"] == "completed"
                for item in plan["tasks"]
            ):
                plan["status"] = "completed"
            elif any(
                item["status"] == "in_progress"
                for item in plan["tasks"]
            ):
                plan["status"] = "in_progress"
            elif plan["status"] != "needs_attention":
                plan["status"] = "pending"

            now = self._now()

            db.execute(
                """
                UPDATE plans
                SET status = ?, tasks_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    plan["status"],
                    json.dumps(plan["tasks"]),
                    now,
                    plan_id,
                ),
            )

        return self.get_plan(plan_id)

    def record_recovery(self, plan_id, task_id, suggestions):
        if not isinstance(suggestions, list) or not suggestions:
            raise ValueError("Recovery suggestions must be a non-empty list.")

        if any(
            not isinstance(item, str) or not item.strip()
            for item in suggestions
        ):
            raise ValueError("Every recovery suggestion must be text.")

        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM plans WHERE id = ?",
                (plan_id,),
            ).fetchone()

            if row is None:
                raise ValueError("Plan does not exist.")

            plan = self._row_to_plan(row)
            task = next(
                (item for item in plan["tasks"]
                 if item["id"] == task_id),
                None,
            )

            if task is None:
                raise ValueError("Task does not exist.")

            task["recovery"] = [item.strip() for item in suggestions]

            db.execute(
                """
                UPDATE plans
                SET tasks_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(plan["tasks"]), self._now(), plan_id),
            )

        return self.get_plan(plan_id)

    def suggest_recovery(self, plan_id, task_id, error):
        if not isinstance(error, str) or not error.strip():
            raise ValueError("A failure description is required.")

        plan = self.get_plan(plan_id)

        if plan is None:
            raise ValueError("Plan does not exist.")

        task = next(
            (item for item in plan["tasks"] if item["id"] == task_id),
            None,
        )

        if task is None:
            raise ValueError("Task does not exist.")

        prompt = f"""
Task: {task['title']}
Description: {task['description']}
Failure: {error}

Suggest up to three safe, practical recovery steps.
Return ONLY JSON:
{{"suggestions": ["step one", "step two"]}}

Do not claim to execute anything.
Do not recommend bypassing security controls or permissions.
"""

        try:
            response = self.intelligence.chat(
                [
                    {
                        "role": "system",
                        "content": "You are RAHL's failure recovery planner.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=500,
            )
        except Exception as exc:
            raise PlanningError(
                f"Recovery planning failed: {exc}"
            ) from exc

        data = self._extract_json(response)
        suggestions = data.get("suggestions")

        if (
            not isinstance(suggestions, list)
            or not suggestions
            or len(suggestions) > 3
            or any(
                not isinstance(item, str) or not item.strip()
                for item in suggestions
            )
        ):
            raise PlanningError("Invalid recovery suggestions.")

        return self.record_recovery(
            plan_id,
            task_id,
            suggestions,
        )
