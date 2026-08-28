#!/usr/bin/env python3
"""READ-ONLY probe of the Erie Connect API write capabilities.

This script never modifies the appliance: it only issues OPTIONS (negotiation)
and GET (read) requests, then reports the HTTP methods the server declares for
each route. The goal is to discover how the mobile application writes
settings, without attempting blind writes.

Usage: python3 tools/erie_probe.py
"""

import sys

# Reuse the diagnostic client (same directory).
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from erie_diag import (
    HTTP_OK,
    PATH_WATER_SOFTENERS,
    ErieDiagClient,
    fail,
    ok,
    resolve_credentials,
    step,
    warn,
)

HTTP_NOT_FOUND = 404
HTTP_METHOD_NOT_ALLOWED = 405
HTTP_UNAUTHORIZED = 401

HEADER_ALLOW = "allow"
HEADER_CORS_METHODS = "access-control-allow-methods"

# Known routes, checked for write support.
KNOWN_ENDPOINTS = ("info", "dashboard", "flow", "settings", "features")

# Candidate action routes, inferred from the `features` the appliance
# advertises (delayed_regen_button, salt_button, holiday_toggle) and from the
# REST conventions of the API. A 404 rules a route out; a 200 or a 405
# confirms it exists.
CANDIDATE_ACTION_PATHS = (
    "",
    "regenerate",
    "regeneration",
    "regenerations",
    "delayed_regeneration",
    "delayed_regen",
    "holiday_mode",
    "holiday",
    "salt",
    "salt_level",
    "salt_refill",
    "notifications",
    "settings/notifications",
    "hardness",
    "language",
    "system_time",
    "graphs",
    "history",
    "water_usage",
    "regeneration_now",
    "start_regeneration",
    "manual_regeneration",
    "delay_regeneration",
    "recharge",
    "vacation",
    "away",
    "salt_alarm",
    "maintenance",
    "maintenance_alarm",
    "service",
    "alarms",
    "warnings",
    "consumption",
    "daily",
    "profile",
    "commands",
    "command",
)


def probe_options(client, path):
    """Issue an OPTIONS request and return the methods the server allows."""
    status, headers, _ = client._request("OPTIONS", path)
    normalized = {key.lower(): value for key, value in headers.items()}
    methods = normalized.get(HEADER_ALLOW) or normalized.get(HEADER_CORS_METHODS)
    return status, methods


def main():
    email, password = resolve_credentials(".env")
    client = ErieDiagClient()

    step("Authentication")
    status, _ = client.login(email, password)
    if status != HTTP_OK:
        fail(f"Cannot sign in (HTTP {status}).")
        return 1
    ok("Signed in.")

    status, _, devices = client.get(PATH_WATER_SOFTENERS)
    if status != HTTP_OK or not devices:
        fail("No appliance found.")
        return 1
    device_id = devices[0]["profile"]["id"]

    findings = {"options": {}, "candidates": {}}

    step("OPTIONS on known routes (any declared write methods?)")
    for endpoint in KNOWN_ENDPOINTS:
        path = f"{PATH_WATER_SOFTENERS}/{device_id}/{endpoint}"
        status, methods = probe_options(client, path)
        findings["options"][endpoint] = {"status": status, "allow": methods}
        label = methods if methods else "(aucun en-tete Allow)"
        print(f"    {endpoint:<12} HTTP {status:<4} -> {label}")

    step("OPTIONS on candidate routes (reveals write methods)")
    for candidate in CANDIDATE_ACTION_PATHS:
        suffix = f"/{candidate}" if candidate else ""
        path = f"{PATH_WATER_SOFTENERS}/{device_id}{suffix}"
        status, methods = probe_options(client, path)
        findings["candidates"][candidate] = {"status": status, "allow": methods}
        if status == HTTP_NOT_FOUND or not methods:
            continue
        writable = any(verb in (methods or "") for verb in ("POST", "PUT", "PATCH", "DELETE"))
        label = candidate or "(device root)"
        print(f"    {label:<22} -> {methods}{'   << WRITABLE' if writable else ''}")

    client.logout()

    existing = [
        name
        for name, result in findings["candidates"].items()
        if result["status"] != HTTP_NOT_FOUND
    ]
    print()
    if existing:
        ok(f"Existing candidate routes: {', '.join(existing)}")
    else:
        warn("No candidate action route found among those tested.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
