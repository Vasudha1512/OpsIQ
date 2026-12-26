"""Lazy, backend-only LangChain Gemini client wrapper with safe error mapping."""

import asyncio
import logging
from typing import Any, TypeVar

from fastapi import status
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def _classify_provider_error(exc: Exception, model_name: str) -> AppError:
    """Map provider exceptions to safe, actionable HTTP errors without leaking secrets."""
    raw = str(exc)
    lower = raw.lower()
    err_type = type(exc).__name__

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or any(
        token in lower
        for token in ("timeout", "timed out", "deadline exceeded", "deadlineexceeded")
    ):
        logger.warning("Gemini request timed out (%s) for model '%s'.", err_type, model_name)
        return AppError(
            "Gemini API request timed out. Please retry shortly.",
            code="gemini_timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            details={"model": model_name},
        )

    if any(
        token in lower
        for token in (
            "api_key_invalid",
            "api key not valid",
            "invalid api key",
            "unauthorized",
            "permission denied",
            "permission_denied",
            "unauthenticated",
            "401",
            "403",
        )
    ):
        logger.warning("Gemini authentication error (%s) for model '%s'.", err_type, model_name)
        return AppError(
            "Gemini API authentication failed. Verify GEMINI_API_KEY in backend/.env.",
            code="gemini_auth_error",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"model": model_name},
        )

    if any(
        token in lower
        for token in ("rate limit", "resource_exhausted", "resourceexhausted", "quota", "429")
    ):
        logger.warning("Gemini rate limit / quota error (%s) for model '%s'.", err_type, model_name)
        return AppError(
            "Gemini API rate limit or quota exceeded. Please retry later.",
            code="gemini_rate_limited",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={"model": model_name},
        )

    if any(
        token in lower
        for token in ("503", "unavailable", "high demand", "service unavailable")
    ):
        logger.warning("Gemini service unavailable (%s) for model '%s'.", err_type, model_name)
        return AppError(
            f"Gemini model '{model_name}' is temporarily unavailable due to high demand. "
            "Please retry shortly.",
            code="gemini_unavailable",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"model": model_name},
        )

    logger.error("Gemini provider error (%s) for model '%s'.", err_type, model_name)
    return AppError(
        f"Gemini provider error ({err_type}). Verify model '{model_name}' and API availability.",
        code="gemini_provider_error",
        status_code=status.HTTP_502_BAD_GATEWAY,
        details={"model": model_name, "error_type": err_type},
    )


class GeminiClient:
    """Lazy LangChain ChatGoogleGenerativeAI wrapper (never calls API on startup)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._llm: Any | None = None

    @property
    def model_name(self) -> str:
        return self._settings.gemini_model

    @property
    def is_configured(self) -> bool:
        return self._settings.is_gemini_configured

    def _require_llm(self) -> Any:
        if not self._settings.is_gemini_configured:
            raise AppError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in backend/.env.",
                code="gemini_not_configured",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                details={"model": self._settings.gemini_model},
            )

        if self._llm is None:
            from langchain_google_genai import ChatGoogleGenerativeAI

            secret_key = self._settings.gemini_api_key
            assert secret_key is not None
            llm_kwargs: dict[str, Any] = {
                "model": self._settings.gemini_model,
                "google_api_key": secret_key.get_secret_value().strip(),
                "max_output_tokens": self._settings.gemini_max_output_tokens,
                "timeout": self._settings.gemini_timeout_seconds,
                "max_retries": self._settings.gemini_max_retries,
            }
            # Omit temperature when unset so Gemini 3.x fixed sampling defaults apply cleanly.
            if self._settings.gemini_temperature is not None:
                llm_kwargs["temperature"] = self._settings.gemini_temperature

            self._llm = ChatGoogleGenerativeAI(**llm_kwargs)
        return self._llm

    async def generate_structured(
        self,
        messages: list[tuple[str, str]],
        schema: type[T],
    ) -> T:
        """Invoke Gemini via LangChain structured output with timeout and error mapping."""
        llm = self._require_llm()
        try:
            structured_runnable = llm.with_structured_output(schema)
            result = await asyncio.wait_for(
                structured_runnable.ainvoke(messages),
                timeout=self._settings.gemini_timeout_seconds + 2.0,
            )
        except AppError:
            raise
        except Exception as exc:
            raise _classify_provider_error(exc, self._settings.gemini_model) from exc

        if isinstance(result, schema):
            return result
        if isinstance(result, dict):
            try:
                return schema.model_validate(result)
            except Exception as exc:
                raise AppError(
                    "Gemini returned an invalid structured response schema.",
                    code="gemini_invalid_output",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    details={"model": self._settings.gemini_model},
                ) from exc

        raise AppError(
            "Gemini did not return a structured response matching the required schema.",
            code="gemini_invalid_output",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"model": self._settings.gemini_model},
        )
