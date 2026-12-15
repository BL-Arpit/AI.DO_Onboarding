"""Agent-only application capabilities. External Google login stays explicitly configured."""

import os

NAMES = (
    "FEATURE_AGENT_V2",
    "FEATURE_COMPANY_CONFIG_MD",
    "FEATURE_GOOGLE_LOGIN",
    "FEATURE_SHEET_VIEWER",
    "FEATURE_OFFER_LETTER",
    "FEATURE_UMANG_RND",
)


def enabled(name):
    if name not in NAMES:
        raise ValueError("Unknown feature flag.")
    if name in {
        "FEATURE_AGENT_V2",
        "FEATURE_COMPANY_CONFIG_MD",
        "FEATURE_SHEET_VIEWER",
        "FEATURE_OFFER_LETTER",
    }:
        return True
    if name == "FEATURE_UMANG_RND":
        return False
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes"}


def employment_enabled():
    return enabled("FEATURE_GOOGLE_LOGIN") or enabled("FEATURE_OFFER_LETTER")


def flags():
    return {name: enabled(name) for name in NAMES}
