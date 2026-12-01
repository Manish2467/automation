"""Turn technical errors into messages a non-programmer can act on."""

from __future__ import annotations

from config.settings import MissingApiKeyError

# The OpenAI and Anthropic SDKs use the same error class names.
_HINTS = {
    "AuthenticationError": "{provider} rejected the API key. Check {key} is correct.",
    "PermissionDeniedError": "Your {provider} account is not allowed to use this model or tool.",
    "RateLimitError": "{provider} rate limit or billing quota reached. Wait a bit or check billing.",
    "NotFoundError": "The {provider} model was not found. Check the model name in your .env.",
    "APIConnectionError": "Could not reach {provider}. Check your internet connection.",
    "APITimeoutError": "{provider} took too long to answer. Try again.",
    "InternalServerError": "{provider} had a server problem. Try again later.",
}


def _body_message(exc: Exception) -> str:
    """Some providers (e.g. Gemini) put the real reason in the error body."""
    body = getattr(exc, "body", None)
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
    return ""


def friendly_error(exc: Exception, provider: str = "", key: str = "") -> str:
    if isinstance(exc, MissingApiKeyError):
        return str(exc)
    name = type(exc).__name__
    if isinstance(exc, ModuleNotFoundError):
        return (f"The '{exc.name}' Python package is not installed. In your terminal run: "
                "pip install -r requirements.txt  — then restart the app.")
    if name == "AllProvidersFailed":
        return f"Every AI provider failed. {exc}"
    detail = (str(exc).strip() + " " + _body_message(exc)).strip()[:300]
    if name == "BadRequestError" and "api key" in detail.lower():
        return _HINTS["AuthenticationError"].format(provider=provider or "The AI service",
                                                     key=key or "the API key")
    if name == "RateLimitError" and any(
        w in detail.lower() for w in ("credit", "quota", "billing", "insufficient")
    ):
        return (f"{provider or 'The AI service'} account has no credits left. "
                "Add credits on the provider's billing page, then retry.")
    if name in _HINTS:
        return _HINTS[name].format(provider=provider or "The AI service", key=key or "the API key")
    if name == "BadRequestError":
        return f"{provider or 'The AI service'} rejected the request: {detail}"
    return f"{name}: {detail}"
