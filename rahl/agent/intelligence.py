"""Ollama-backed intelligence adapter for RAHL."""

from typing import Any
import requests


class IntelligenceError(RuntimeError):
    """Raised when the intelligence engine cannot complete a request."""


class RAHLIntelligence:
    def __init__(
        self,
        model: str = "qwen3.5:4b",
        base_url: str = "http://localhost:11434",
        timeout: int = 240,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def health(self) -> bool:
        try:
            response = self.session.get(
                f"{self.base_url}/api/tags",
                timeout=10,
            )
            response.raise_for_status()

            models = response.json().get("models", [])
            return any(
                item.get("name") == self.model
                or item.get("name", "").startswith(self.model.split(":")[0] + ":")
                for item in models
            )
        except (requests.RequestException, ValueError):
            return False

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.4,
        max_tokens: int = 512,
    ) -> str:
        if not messages:
            raise ValueError("At least one conversation message is required.")

        for message in messages:
            if not isinstance(message, dict):
                raise TypeError("Each message must be a dictionary.")
            if message.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("Unsupported conversation role.")
            if not isinstance(message.get("content"), str):
                raise ValueError("Message content must be text.")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        try:
            response = self.session.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            result = response.json()

        except requests.RequestException as exc:
            raise IntelligenceError(
                f"Could not reach the RAHL intelligence engine: {exc}"
            ) from exc
        except ValueError as exc:
            raise IntelligenceError(
                "The intelligence engine returned invalid JSON."
            ) from exc

        if result.get("error"):
            raise IntelligenceError(str(result["error"]))

        message = result.get("message") or {}
        content = message.get("content", "")

        if not isinstance(content, str) or not content.strip():
            raise IntelligenceError(
                "The intelligence engine returned an empty response."
            )

        return content.strip()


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
