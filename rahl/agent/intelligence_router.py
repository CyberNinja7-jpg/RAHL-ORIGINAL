
"""Gemini-primary intelligence router with Ollama local fallback."""

import os
from typing import Any

from google import genai
from google.genai import types

from .intelligence import RAHLIntelligence, IntelligenceError


class RAHLIntelligenceRouter:
    """Routes RAHL reasoning through Gemini, falling back to Ollama."""

    def __init__(
        self,
        model="rahl-qwen-base:latest",
        base_url="http://localhost:11434",
        timeout=240,
        gemini_model="gemini-3.5-flash-lite",
        allow_local_fallback=None,
    ):
        self.model = gemini_model
        self.cloud_mode = os.getenv(
            "RAHL_CLOUD_MODE", ""
        ).strip().lower() in {"1", "true", "yes", "on"}
        self.allow_local_fallback = (
            False
            if self.cloud_mode
            else (
                True
                if allow_local_fallback is None
                else bool(allow_local_fallback)
            )
        )
        self.gemini_model = gemini_model
        self.local = RAHLIntelligence(
            model=model,
            base_url=base_url,
            timeout=timeout,
        )
        self.last_provider = "not_started"
        self.last_error = None
        self._client = None

    def _get_client(self):
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            return None
        if self._client is None:
            self._client = genai.Client(api_key=key)
        return self._client

    def health(self):
        """Check configuration without making a billable generation request."""
        if self.cloud_mode:
            return bool(os.getenv("GEMINI_API_KEY"))
        return bool(os.getenv("GEMINI_API_KEY")) or self.local.health()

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

        client = self._get_client()

        if client is not None:
            system_parts = []
            contents = []

            for message in messages:
                role = message["role"]
                content = message["content"]

                if role == "system":
                    system_parts.append(content)
                else:
                    contents.append({
                        "role": "model" if role == "assistant" else "user",
                        "parts": [{"text": content}],
                    })

            try:
                response = client.models.generate_content(
                    model=self.gemini_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction="\n\n".join(system_parts) or None,
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                    ),
                )

                answer = response.text
                if not isinstance(answer, str) or not answer.strip():
                    raise IntelligenceError(
                        "Gemini returned an empty response."
                    )

                self.last_provider = "gemini"
                self.last_error = None
                return answer.strip()

            except Exception as cloud_error:
                self.last_error = (
                    f"Gemini {type(cloud_error).__name__}: {cloud_error}"
                )
                if not self.allow_local_fallback:
                    raise IntelligenceError(
                        "Gemini is unavailable; local Ollama fallback "
                        "is disabled in cloud mode."
                    ) from cloud_error

                print(
                    "[RAHL INTELLIGENCE] Gemini unavailable; "
                    "attempting local Ollama fallback."
                )

                try:
                    answer = self.local.chat(
                        messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    self.last_provider = "ollama_fallback"
                    return answer
                except Exception as local_error:
                    raise IntelligenceError(
                        "Both Gemini and Ollama intelligence providers failed. "
                        f"Gemini: {self.last_error}; "
                        f"Ollama: {type(local_error).__name__}: {local_error}"
                    ) from local_error

        if not self.allow_local_fallback:
            self.last_error = "Gemini API key is not configured."
            raise IntelligenceError(
                "Gemini is not configured; local Ollama fallback "
                "is disabled in cloud mode."
            )

        self.last_provider = "ollama"
        answer = self.local.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return answer

    def analyze_image(
        self,
        image_path: str,
        prompt: str = "Describe this screenshot and identify visible controls.",
        temperature: float = 0.2,
        max_tokens: int = 700,
    ) -> str:
        """Analyze images through the active intelligence provider.

        Gemini is the current primary provider. The provider interface
        remains replaceable when RAHL Native Intelligence is ready.
        """
        client = self._get_client()

        if client is not None:
            try:
                with open(image_path, "rb") as image_file:
                    image_data = image_file.read()

                if not image_data:
                    raise IntelligenceError("Screenshot image is empty.")

                image_part = types.Part.from_bytes(
                    data=image_data,
                    mime_type="image/png",
                )

                response = client.models.generate_content(
                    model=self.gemini_model,
                    contents=[image_part, prompt],
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                    ),
                )

                answer = response.text

                if not isinstance(answer, str) or not answer.strip():
                    raise IntelligenceError(
                        "Gemini Vision returned an empty response."
                    )

                self.last_provider = "gemini"
                self.last_error = None
                return answer.strip()

            except Exception as cloud_error:
                self.last_error = (
                    f"Gemini Vision {type(cloud_error).__name__}: "
                    f"{cloud_error}"
                )

                if not self.allow_local_fallback:
                    raise IntelligenceError(
                        "Gemini Vision is unavailable; local vision "
                        "fallback is disabled in cloud mode."
                    ) from cloud_error

                print(
                    "[RAHL VISION] Gemini unavailable; "
                    "attempting local Ollama vision fallback."
                )

                try:
                    answer = self.local.analyze_image(
                        image_path,
                        prompt=prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    self.last_provider = "ollama_fallback"
                    return answer

                except Exception as local_error:
                    raise IntelligenceError(
                        "Gemini Vision and Ollama vision both failed. "
                        f"Gemini: {self.last_error}; "
                        f"Ollama: {type(local_error).__name__}: {local_error}"
                    ) from local_error

        if not self.allow_local_fallback:
            raise IntelligenceError(
                "Gemini Vision is not configured; local vision "
                "fallback is disabled in cloud mode."
            )

        self.last_provider = "ollama"
        return self.local.analyze_image(
            image_path,
            prompt=prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )
