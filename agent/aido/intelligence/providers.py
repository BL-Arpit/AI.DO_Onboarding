"""Resolve endpoint settings and issue non-streaming model requests."""

from aido.observability import telemetry as obs


import ipaddress, os, time
from urllib.parse import urlparse
import httpx


def provider_failure(exc, cards, stage="model", provider=None):
    """Convert a provider failure into a user-facing response while preserving existing cards."""
    status = (
        exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
    )
    if isinstance(exc, httpx.TimeoutException):
        code, answer = (
            "model_timeout",
            "The model request timed out. Your pending changes remain available for review.",
        )
    elif status in (401, 403):
        code, answer = (
            "model_auth",
            "The model provider rejected authentication or model access. Check the configured API key and account permissions on Render.",
        )
    elif status == 429:
        code, answer = (
            "model_rate_limit",
            "The model provider rate limit or quota was reached. Check the provider usage before retrying.",
        )
    elif status in (400, 404, 422):
        code, answer = (
            "model_request_rejected",
            "The model provider rejected the model, endpoint or request settings. Check the model diagnostic in the server log.",
        )
    elif status and status >= 500:
        code, answer = (
            "model_provider_unavailable",
            "The model provider is temporarily unavailable. Your pending changes remain available for review.",
        )
    else:
        code, answer = (
            "model_connection",
            "The model provider could not be reached. Check the server network and provider endpoint.",
        )
    if (
        provider == "ollama"
        and stage == "model"
        and isinstance(exc, httpx.TimeoutException)
    ):
        if isinstance(exc, httpx.ConnectTimeout):
            code, answer = (
                "model_connect_timeout",
                "The app server could not connect to Ollama in time. Check the endpoint and network route.",
            )
        else:
            code, answer = (
                "model_inference_timeout",
                "Ollama did not finish the response in time. Check the model PC and its inference speed.",
            )
    if stage == "platform":
        code, answer = (
            "agent_tools_unavailable",
            "The agent could not reach its authenticated workspace tools. Check the platform and agent service connection.",
        )
    obs.annotate(outcome="error", reason=code, provider_http_status=status)
    return {"answer": answer, "cards": cards, "unavailable": True, "error_code": code}


def model_connection(provider, settings):
    """Resolve the selected model, credentials and endpoint from configuration and environment."""
    selected = provider or os.getenv("LLM_PROVIDER", "").strip()
    if selected and selected not in settings.get("providers", {}):
        raise ValueError("Unknown model provider.")
    if selected == "ollama":
        url = os.getenv("OLLAMA_BASE_URL", "").strip().rstrip("/").removesuffix("/chat/completions")
        if url and not urlparse(url).path:
            url += "/v1"
        model = (
            os.getenv("OLLAMA_MODEL")
            or settings["providers"]["ollama"]["default_model"]
        )
        if model not in settings["providers"]["ollama"]["allowed_models"]:
            raise ValueError(
                "Local model is not enabled in the configured Qwen model list."
            )
        key = os.getenv("OLLAMA_API_KEY")
        effort = os.getenv("OLLAMA_REASONING_EFFORT") or settings["providers"][
            "ollama"
        ].get("reasoning_effort")
        if not url:
            raise ValueError("Configure OLLAMA_BASE_URL on the server.")
    else:
        url = (
            os.getenv("LLM_BASE_URL")
            or os.getenv("GROQ_BASE_URL")
            or "https://api.groq.com/openai/v1"
        ).rstrip("/")
        model = os.getenv("LLM_MODEL") or os.getenv("GROQ_MODEL")
        key = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
        effort = (
            os.getenv("LLM_REASONING_EFFORT")
            or os.getenv("GROQ_REASONING_EFFORT")
            or settings.get("model_parameters", {})
            .get(model, {})
            .get("reasoning_effort")
        )
    parsed = urlparse(url)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Invalid configured provider URL.")
    local_http = False
    if selected == "ollama" and os.getenv("OLLAMA_ALLOW_PRIVATE_HTTP") == "1":
        try:
            ip = ipaddress.ip_address(parsed.hostname)
            local_http = any(
                ip in ipaddress.ip_network(net)
                for net in (
                    [
                        "10.0.0.0/8",
                        "172.16.0.0/12",
                        "192.168.0.0/16",
                        "127.0.0.0/8",
                        "100.64.0.0/10",
                    ]
                    if ip.version == 4
                    else ["::1/128", "fc00::/7"]
                )
            )
        except ValueError:
            local_http = parsed.hostname == "localhost"
    loopback = parsed.hostname in ("localhost", "127.0.0.1") and (
        settings["allow_local_http"] or os.getenv("LLM_ALLOW_LOCAL_HTTP") == "1"
    )
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and (local_http or loopback)
    ):
        raise ValueError("Use HTTPS or explicitly allow private Ollama HTTP.")
    return selected, model, key, url, effort


def timeout_seconds(profile, key, fallback):
    """Read a provider timeout and apply the fallback for invalid settings."""
    name = profile.get(key.removesuffix("_seconds") + "_env")
    raw = (os.getenv(name) if name else None) or profile.get(key, fallback)
    value = int(raw)
    if str(value) != str(raw) or not 1 <= value <= 600:
        raise ValueError("Model timeout must be an integer from 1 to 600 seconds.")
    return value


@obs.traced("model.call")
def complete(client, profile, messages, functions, limit, deadline, timeout, metrics):
    """Send a non-streaming inference request within the remaining turn budget."""
    selected, model, key, url, effort = profile
    obs.annotate(provider=selected or "default")
    payload = dict(model=model, messages=messages, temperature=0.1, stream=False)
    if functions:
        payload.update(tools=functions, tool_choice="auto")
    if selected in ("ollama", "gemini", "openrouter"):
        payload["max_tokens"] = limit
    else:
        payload["max_completion_tokens"] = limit
        if functions:
            payload["parallel_tool_calls"] = False
    if effort and model != "qwen2.5:7b":
        payload["reasoning_effort"] = effort
    for attempt in range(2):
        remaining = min(timeout, deadline - time.monotonic())
        if remaining <= 0:
            raise httpx.ReadTimeout("Turn budget exhausted")
        try:
            metrics["attempts"] += 1
            response = client.post(
                url + "/chat/completions",
                headers={"Authorization": "Bearer " + key} if key else {},
                json=payload,
                timeout=httpx.Timeout(remaining, connect=min(10, remaining)),
            )
            if response.is_error:
                obs.annotate(provider_http_status=response.status_code, provider_hint=error_hint(response))
            response.raise_for_status()
            return response.json()
        except httpx.ConnectError:
            if attempt or deadline - time.monotonic() < 1:
                raise
            metrics["retries"] += 1
            time.sleep(0.2)


def fallback_profiles(primary, settings):
    """Offer only explicitly enabled destinations for Groq turns."""
    if primary[0] != "groq":
        return
    enabled = os.getenv("LLM_FALLBACKS", "").lower().replace(" ", "").split(",")
    for name, base in (
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
        ("openrouter", "https://openrouter.ai/api/v1"),
    ):
        key = os.getenv(name.upper() + "_API_KEY", "").strip()
        model = os.getenv(name.upper() + "_MODEL", "").strip()
        if name in enabled and key and model:
            yield name, model, key, base, None
    if "ollama" in enabled and os.getenv("OLLAMA_BASE_URL"):
        try:
            yield model_connection("ollama", settings)
        except (KeyError, ValueError):
            return


def transient(exc):
    """Decide whether an HTTP failure is eligible for another provider attempt."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (404, 408, 429, 500, 502, 503, 504)
    return isinstance(exc, httpx.TransportError)

def error_hint(response):
    """Classify provider errors without recording response text or user content."""
    try:
        body = response.json()
    except ValueError:
        return "non_json_response"
    error = body.get("error", "") if isinstance(body, dict) else ""
    if isinstance(error, dict):
        error = error.get("message", "")
    message = str(error).lower()
    for term, label in (
        ("thought_signature", "tool_signature"), ("thought signature", "tool_signature"),
        ("model", "model_not_found" if response.status_code == 404 else "model_request"),
        ("schema", "tool_schema"), ("tool", "tool_format"),
        ("token", "token_limit"), ("quota", "quota"),
    ):
        if term in message:
            return label
    return "check_endpoint" if response.status_code == 404 else "provider_rejected"
