"""RAHL universal gameplay runtime integration.

Connects screen observation, Gemini reasoning, validated gameplay
decisions and security-approved Android controls.

A target Android package must be explicitly supplied. Gameplay fails
closed whenever foreground application identity cannot be verified.
"""

from __future__ import annotations

from .gameplay import RAHLGameplayController, GameplayError


class RAHLGameSession:
    """Connects the gameplay controller to an existing RAHL runtime."""

    def __init__(
        self,
        runtime,
        target_package,
        serial=None,
        interval=1.0,
        confidence_threshold=0.80,
    ):
        if runtime is None:
            raise TypeError("An initialized RAHL runtime is required.")

        if (
            not isinstance(target_package, str)
            or "." not in target_package
            or not target_package.strip()
        ):
            raise ValueError("An exact target game package is required.")

        self.runtime = runtime
        self.target_package = target_package.strip()
        self.serial = serial

        self.controller = RAHLGameplayController(
            observe=self._observe,
            decide=self._decide,
            act=self._act,
            verify=None,
            interval=interval,
            confidence_threshold=confidence_threshold,
        )

    def _verify_foreground(self):
        """Require exact Android foreground package identity."""

        foreground = self.runtime.android.foreground_application(
            serial=self.serial
        )

        if not isinstance(foreground, dict):
            raise GameplayError(
                "Android foreground identity returned invalid data."
            )

        if not foreground.get("identified"):
            raise GameplayError(
                "Foreground application identity unavailable. "
                "Gameplay blocked."
            )

        actual_package = foreground.get("package")

        if actual_package != self.target_package:
            raise GameplayError(
                "Foreground application changed. Expected "
                f"{self.target_package}, found {actual_package}."
            )

        return actual_package

    def _observe(self):
        """Capture and understand the current game screen."""

        self._verify_foreground()

        response = self.runtime.executor.execute(
            "android_understand_screen",
            {"serial": self.serial},
        )

        observation = response.get("result")

        if not isinstance(observation, dict):
            raise GameplayError("Screen observation returned invalid data.")

        if observation.get("success") is not True:
            raise GameplayError("Android screen observation failed.")

        # Recheck after Gemini vision analysis. The app may have lost
        # foreground focus while the screenshot was being analyzed.
        self._verify_foreground()

        return observation

    def _decide(self, observation):
        """Ask Gemini to reason about the game and return JSON only."""

        dimensions = observation.get("screen_dimensions", {})
        screen_text = observation.get("screen_understanding", "")
        accessibility = observation.get("accessibility", [])

        system_prompt = """
You are RAHL, an autonomous universal video-game player.

Your job is to understand the current game state and choose a
careful, useful next action.

Think about the actual game genre and situation. Do not assume
that every game is a racing game.

Examples of reasoning:
- Football: identify the controlled team, ball carrier, teammates,
  opponents, open teammates, passing lanes, shooting opportunities
  and defensive threats.
- Racing: identify the road, vehicle, turns, traffic, obstacles
  and steering or acceleration controls.
- Open-world games: identify objectives, vehicles, characters,
  hazards, interaction opportunities and navigation.
- Shooters: identify opponents, cover, objectives, ammunition
  indicators and safe movement opportunities.
- Strategy games: identify units, resources, objectives and threats.
- Puzzle games: identify the rules, current state and legal moves.

Use the visual evidence. Do not invent teammates, opponents,
controls, objects, or game mechanics.

Return exactly one JSON object, with one of these formats:

Observe:
{"action":"observe","reason":"..."}

Tap:
{"action":"tap","x":100,"y":200,"confidence":0.95,"reason":"..."}

Swipe:
{"action":"swipe","x1":100,"y1":200,"x2":300,"y2":400,
 "duration":400,"confidence":0.95,"reason":"..."}

Rules:
- Coordinates must be integer screenshot pixels.
- The origin is the screenshot's top-left corner.
- Respect the exact supplied screen dimensions.
- Never output coordinates outside the screenshot.
- Only choose a control that is visibly supported by evidence.
- If the screen is ambiguous, loading, obscured, or uncertain,
  choose observe instead of guessing.
- Confidence must represent genuine visual certainty.
- Never invent an action or claim an action already happened.
- Never use actions outside tap and swipe.
- Do not navigate outside the identified game.
- Do not perform purchases or other financial actions.
- Do not send messages or interact with external applications.
- Prefer safe, small, reversible actions.
"""

        user_prompt = (
            "TARGET GAME PACKAGE: "
            + self.target_package
            + "\nSCREEN WIDTH: "
            + str(dimensions.get("width"))
            + "\nSCREEN HEIGHT: "
            + str(dimensions.get("height"))
            + "\nSCREEN UNDERSTANDING:\n"
            + str(screen_text)[:14000]
            + "\nACCESSIBILITY DATA:\n"
            + str(accessibility)[:5000]
            + "\nChoose the next action as JSON."
        )

        answer = self.runtime.intelligence.chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.15,
            max_tokens=500,
        )

        if not isinstance(answer, str) or not answer.strip():
            raise GameplayError("Gemini returned an empty decision.")

        return answer

    def _act(self, decision):
        """Execute one validated action through RAHL's security executor."""

        self._verify_foreground()

        action = decision.get("action")

        if action == "tap":
            tool_name = "android_tap"
            arguments = {
                "x": decision["x"],
                "y": decision["y"],
                "serial": self.serial,
            }

        elif action == "swipe":
            tool_name = "android_swipe"
            arguments = {
                "x1": decision["x1"],
                "y1": decision["y1"],
                "x2": decision["x2"],
                "y2": decision["y2"],
                "duration": decision["duration"],
                "serial": self.serial,
            }

        else:
            raise GameplayError("Unsupported Android gameplay action.")

        # This one-action token is created only inside an active
        # gameplay session. It cannot authorize another tool.
        approval_token = self.runtime.permissions.approve(tool_name, arguments)

        try:
            # Recheck immediately before the protected action.
            self._verify_foreground()

            response = self.runtime.executor.execute(
                tool_name,
                arguments,
                approval_token=approval_token,
            )

            if response.get("status") != "completed":
                raise GameplayError("Android action did not complete.")

            return response.get("result")

        finally:
            # If execution failed before consuming the token, revoke it.
            self.runtime.permissions.revoke(approval_token)

    def start(self):
        """Start gameplay. Call only after the user explicitly enters PLAY."""

        self._verify_foreground()
        return self.controller.start()

    def stop(self, wait=True):
        """Stop the session and prevent subsequent gameplay actions."""

        return self.controller.stop(wait=wait)

    def status(self):
        return self.controller.status()
