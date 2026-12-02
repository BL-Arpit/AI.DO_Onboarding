"""Explicitly delete unused legacy vector copies, never SQL/Mongo/current context."""

import argparse
import os
import re

import httpx
from dotenv import load_dotenv

from app.core.config import ROOT

load_dotenv(ROOT / ".env")
p = argparse.ArgumentParser()
p.add_argument("--confirm", required=True)
a = p.parse_args()
if a.confirm != "DELETE_LEGACY_VECTOR_INDEXES":
    p.error("Explicit deletion confirmation is required")
url = os.getenv("QDRANT_URL", "").strip().rstrip("/")
if not url:
    p.error("QDRANT_URL is required")
current = os.getenv("QDRANT_CONTEXT_COLLECTION", "aido_business_context_v2")
names = {
    os.getenv("QDRANT_CHAT_COLLECTION", "aido_private_chat_potion64_v1"),
    os.getenv("QDRANT_COLLECTION", "aido_employee_directory_v1"),
}
if current in names or not all(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", n) for n in names):
    p.error("Collection names overlap or are invalid")
headers = {"api-key": os.environ["QDRANT_API_KEY"]} if os.getenv("QDRANT_API_KEY") else {}
with httpx.Client(base_url=url, headers=headers, timeout=20) as client:
    for name in sorted(names):
        result = client.delete("/collections/" + name)
        if result.status_code != 404:
            result.raise_for_status()
        print("Removed legacy index:", name)
