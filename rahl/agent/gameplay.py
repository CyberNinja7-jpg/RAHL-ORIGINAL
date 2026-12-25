"""RAHL Universal Gameplay Engine.

Provides a controlled, genre-independent gameplay session loop.
Observation, reasoning and device interaction are injected by runtime.
"""

import json
import re
import threading
import time
import uuid


class GameplayError(RuntimeError):
    pass


class RAHLGameplayController:
    """Closed-loop gameplay controller with session-scoped authorization."""

    ALLOWED_ACTIONS = {"tap", "swipe"}

    def __init__(
        self,
        observe,
        decide,
        act,
        verify=None,
        interval=1.0,
        confidence_threshold=0.80,
        max_consecutive_errors=3,
    ):
        if not callable(observe):
            raise TypeError("observe must be callable.")
        if not callable(decide):
            raise TypeError("decide must be callable.")
        if not callable(act):
            raise TypeError("act must be callable.")

        if interval < 0.2:
            raise ValueError("Gameplay interval cannot be below 0.2 seconds.")

        if not 0.5 <= confidence_threshold <= 1.0:
            raise ValueError("Invalid confidence threshold.")

        self.observe = observe
        self.decide = decide
        self.act = act
        self.verify = verify

        self.interval = interval
        self.confidence_threshold = confidence_threshold
        self.max_consecutive_errors = max_consecutive_errors

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread = None

        self._session_id = None
        self._status = "idle"
        self._started_at = None
        self._ended_at = None
        self._iterations = 0
        self._actions = 0
        self._errors = 0
        self._consecutive_errors = 0
        self._last_observation = None
        self._last_decision = None
        self._last_error = None
        self._last_event = "No gameplay session started."

    @staticmethod
    def _parse_decision(raw):
        """Parse a JSON decision without executing model-generated code."""

        if isinstance(raw, dict):
            decision = raw
        elif isinstance(raw, str):
            text = raw.strip()

            if text.startswith("```"):
                text = re.sub(
                    r"^```(?:json)?\s*|\s*```$",
                    "",
                    text,
                    flags=re.IGNORECASE,
                )

            start = text.find("{")
            end = text.rfind("}")

            if start < 0 or end <= start:
                raise GameplayError("Planner did not return JSON.")

            decision = json.loads(text[start:end + 1])
        else:
            raise GameplayError("Unsupported planner response.")

        if not isinstance(decision, dict):
            raise GameplayError("Decision must be a JSON object.")

        return decision

    def _validate_decision(self, decision, observation):
        action = decision.get("action", "observe")

        if action == "observe":
            return {"action": "observe"}

        if action not in self.ALLOWED_ACTIONS:
            raise GameplayError("Unsupported gameplay action.")

        confidence = decision.get("confidence")

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not self.confidence_threshold <= confidence <= 1.0
        ):
            raise GameplayError("Action confidence is insufficient.")

        dimensions = observation.get("screen_dimensions")

        if not isinstance(dimensions, dict):
            raise GameplayError("Screen dimensions are unavailable.")

        width = dimensions.get("width")
        height = dimensions.get("height")

        if (
            isinstance(width, bool)
            or isinstance(height, bool)
            or not isinstance(width, int)
            or not isinstance(height, int)
            or width <= 0
            or height <= 0
        ):
            raise GameplayError("Invalid screenshot dimensions.")

        result = {
            "action": action,
            "confidence": float(confidence),
            "reason": str(decision.get("reason", ""))[:500],
        }

        def coordinate(name, maximum):
            value = decision.get(name)

            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value < maximum
            ):
                raise GameplayError(
                    f"Invalid or out-of-screen coordinate: {name}"
                )

            return value

        if action == "tap":
            result["x"] = coordinate("x", width)
            result["y"] = coordinate("y", height)

        elif action == "swipe":
            for name, maximum in (
                ("x1", width),
                ("x2", width),
                ("y1", height),
                ("y2", height),
            ):
                result[name] = coordinate(name, maximum)

            duration = decision.get("duration", 400)

            if (
                isinstance(duration, bool)
                or not isinstance(duration, int)
                or not 50 <= duration <= 2000
            ):
                raise GameplayError("Invalid gameplay swipe duration.")

            result["duration"] = duration

        return result

    def start(self):
        """Start a new session. Calling this is the PLAY authorization."""

        with self._lock:
            if self._status == "running":
                return self.status()

            if self._thread and self._thread.is_alive():
                raise GameplayError("Previous gameplay session is stopping.")

            self._stop_event = threading.Event()
            self._session_id = str(uuid.uuid4())
            self._started_at = time.time()
            self._ended_at = None
            self._iterations = 0
            self._actions = 0
            self._errors = 0
            self._consecutive_errors = 0
            self._last_error = None
            self._last_event = "Gameplay session authorized."

            self._status = "running"

            self._thread = threading.Thread(
                target=self._run,
                name="RAHL-Gameplay",
                daemon=True,
            )
            self._thread.start()

            return self.status()

    def stop(self, wait=True):
        """Stop gameplay and wait for the current operation to finish."""

        with self._lock:
            if self._status not in {"running", "stopping"}:
                return self.status()

            self._status = "stopping"
            self._last_event = "STOP requested."
            self._stop_event.set()
            thread = self._thread

        if wait and thread and thread is not threading.current_thread():
            thread.join(timeout=10)

        return self.status()

    def status(self):
        with self._lock:
            return {
                "session_id": self._session_id,
                "status": self._status,
                "started_at": self._started_at,
                "ended_at": self._ended_at,
                "iterations": self._iterations,
                "actions": self._actions,
                "errors": self._errors,
                "last_observation": self._last_observation,
                "last_decision": self._last_decision,
                "last_error": self._last_error,
                "last_event": self._last_event,
            }

    def _run(self):
        try:
            while not self._stop_event.is_set():

                observation = self.observe()

                if not isinstance(observation, dict):
                    raise GameplayError("Observation must be a dictionary.")

                if observation.get("success") is False:
                    raise GameplayError("Screen observation failed.")

                with self._lock:
                    self._last_observation = {
                        key: value
                        for key, value in observation.items()
                        if key != "screenshot"
                    }
                    self._iterations += 1

                if self._stop_event.is_set():
                    break

                raw_decision = self.decide(observation)

                if self._stop_event.is_set():
                    break

                parsed = self._parse_decision(raw_decision)
                decision = self._validate_decision(
                    parsed,
                    observation,
                )

                with self._lock:
                    self._last_decision = decision

                if decision["action"] == "observe":
                    self._stop_event.wait(self.interval)
                    continue

                # STOP is checked immediately before every device action.
                if self._stop_event.is_set():
                    break

                result = self.act(decision)

                if isinstance(result, dict) and result.get("success") is False:
                    raise GameplayError("Android action was unsuccessful.")

                with self._lock:
                    self._actions += 1

                if self.verify is not None:
                    verification = self.verify(
                        observation,
                        decision,
                        result,
                    )

                    if verification is False:
                        with self._lock:
                            self._last_event = "Action outcome not verified."
                    else:
                        with self._lock:
                            self._last_event = "Action outcome verified."
                else:
                    with self._lock:
                        self._last_event = (
                            "Action executed; outcome verification unavailable."
                        )

                with self._lock:
                    self._consecutive_errors = 0

                self._stop_event.wait(self.interval)

        except Exception as exc:
            with self._lock:
                self._errors += 1
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._last_event = "Gameplay stopped after an error."
                self._status = "error"

        finally:
            with self._lock:
                if self._status != "error":
                    self._status = "stopped"

                self._ended_at = time.time()

                if self._status == "stopped":
                    self._last_event = "Gameplay session stopped."
