"""Unit tests for configuration loading and secret protection."""

from pydantic import SecretStr

from app.core.config import Settings


def test_default_embedding_model_is_approved_minilm() -> None:
    settings = Settings(_env_file=None)
    assert settings.embedding_model_name == "all-MiniLM-L6-v2"


def test_cors_origin_list_parses_and_trims() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173, http://127.0.0.1:5173 , ",
    )
    assert settings.cors_origin_list == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_gemini_configured_flag_ignores_empty_and_placeholder() -> None:
    assert Settings(_env_file=None, gemini_api_key=None).is_gemini_configured is False
    assert Settings(_env_file=None, gemini_api_key=SecretStr("   ")).is_gemini_configured is False
    assert (
        Settings(
            _env_file=None,
            gemini_api_key=SecretStr("your_gemini_api_key_here"),
        ).is_gemini_configured
        is False
    )
    assert (
        Settings(_env_file=None, gemini_api_key=SecretStr("real-test-value")).is_gemini_configured
        is True
    )


def test_secret_key_is_masked_in_repr() -> None:
    settings = Settings(_env_file=None, gemini_api_key=SecretStr("super-secret-value"))
    assert "super-secret-value" not in repr(settings)
