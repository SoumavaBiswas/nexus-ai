#!/usr/bin/env python3
"""Provision the restricted LiteLLM virtual key for the Nexus AI backend.

This script uses LITELLM_MASTER_KEY (only available to the gateway & init container,
never to the backend or frontend) to ensure LITELLM_VIRTUAL_KEY exists in LiteLLM
with access restricted strictly to the allowed internal model aliases.
"""

from __future__ import annotations

import os
import sys
import time
import httpx

LITELLM_ADMIN_URL = os.environ.get("LITELLM_ADMIN_URL", "http://litellm:4000").rstrip("/")
MASTER_KEY = os.environ.get("LITELLM_MASTER_KEY", "")
VIRTUAL_KEY = os.environ.get("LITELLM_VIRTUAL_KEY", "")
ALLOWED_MODELS = ["nexus-chat", "nexus-fast", "nexus-reasoning"]


def wait_for_litellm(client: httpx.Client, timeout_seconds: int = 90) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            resp = client.get(f"{LITELLM_ADMIN_URL}/health/liveliness", timeout=5.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise RuntimeError(f"LiteLLM did not become ready at {LITELLM_ADMIN_URL} within {timeout_seconds}s")


def ensure_virtual_key() -> None:
    if not MASTER_KEY or not VIRTUAL_KEY:
        print("ERROR: LITELLM_MASTER_KEY and LITELLM_VIRTUAL_KEY must be set.", file=sys.stderr)
        sys.exit(1)

    headers = {"Authorization": f"Bearer {MASTER_KEY}", "Content-Type": "application/json"}
    with httpx.Client(headers=headers, timeout=15.0) as client:
        wait_for_litellm(client)

        # Check if virtual key already exists
        info_resp = client.get(f"{LITELLM_ADMIN_URL}/key/info", params={"key": VIRTUAL_KEY})
        if info_resp.status_code == 200:
            print("Restricted LiteLLM virtual key already provisioned.")
            return

        payload = {
            "key": VIRTUAL_KEY,
            "key_alias": "nexus-backend-app",
            "models": ALLOWED_MODELS,
            "rpm_limit": 120,
            "metadata": {"service": "nexus-ai-backend", "scope": "restricted-app"},
        }
        gen_resp = client.post(f"{LITELLM_ADMIN_URL}/key/generate", json=payload)
        if gen_resp.status_code in (200, 201):
            print("Successfully provisioned restricted LiteLLM virtual key for models:", ALLOWED_MODELS)
            return

        print(
            f"ERROR: Failed to provision LiteLLM virtual key (status={gen_resp.status_code}): {gen_resp.text}",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    ensure_virtual_key()
