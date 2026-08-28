#!/usr/bin/env python3
"""Standalone diagnostic tool for the Erie Connect (Pentair) API.

Checks that an Erie Connect account answers correctly and prints the raw data
the water softener exposes, before anything is integrated into Home Assistant.

No external dependency: standard library only.

Credentials are never passed as arguments. They are read from a local .env
file (untracked) or from the environment, otherwise prompted for.

Usage:
    cp .env.example .env && $EDITOR .env       # fill in your credentials
    python3 tools/erie_diag.py
    python3 tools/erie_diag.py --dump out.json # save the responses
    python3 tools/erie_diag.py --insecure      # skip TLS verification (fallback)

Credential resolution order:
    1. ERIE_EMAIL / ERIE_PASSWORD already exported in the environment
    2. a .env file at the project root (--env-file for another path)
    3. interactive prompt (password hidden)
"""

import argparse
import getpass
import json
import os
import pathlib
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

# --- API constants ------------------------------------------------------------

BASE_URL = "https://connectmysoftenerapi.pentair.eu/api/erieapp"
API_VERSION = "v1"

PATH_SIGN_IN = "auth/sign_in"
PATH_SIGN_OUT = "auth/sign_out"
PATH_WATER_SOFTENERS = "water_softeners"

ENDPOINT_INFO = "info"
ENDPOINT_DASHBOARD = "dashboard"
ENDPOINT_FLOW = "flow"
ENDPOINT_SETTINGS = "settings"
ENDPOINT_FEATURES = "features"

DEVICE_ENDPOINTS = (
    ENDPOINT_INFO,
    ENDPOINT_DASHBOARD,
    ENDPOINT_FLOW,
    ENDPOINT_SETTINGS,
    ENDPOINT_FEATURES,
)

# Headers mimicking the official mobile application: the API rejects clients
# it does not recognise.
APP_VERSION = "3.5.1"
USER_AGENT = f"App/{APP_VERSION} (iPhone; iOS 15.1.1; Scale/2.0.0)"
LANGUAGE = "en"

HEADER_ACCESS_TOKEN = "Access-Token"
HEADER_CLIENT = "Client"
HEADER_UID = "Uid"
HEADER_EXPIRY = "Expiry"
AUTH_HEADERS = (HEADER_ACCESS_TOKEN, HEADER_CLIENT, HEADER_UID, HEADER_EXPIRY)

ENV_EMAIL = "ERIE_EMAIL"
ENV_PASSWORD = "ERIE_PASSWORD"
ENV_FILE_DEFAULT = ".env"
ENV_FILE_MAX_MODE = 0o600

# Directory tolerated for dumps inside the repository: it is git-ignored,
# unlike the rest of the tree.
DUMP_DIR_NAME = "dumps"

# Keys whose value is redacted in the dump file (secrets and personal data),
# so the result can be shared safely.
REDACTED_PLACEHOLDER = "<redacted>"
SENSITIVE_KEYS_EXACT = frozenset(
    {
        "email",
        "uid",
        "client",
        "phone",
        "phone_number",
        "address",
        "street",
        "city",
        "zip",
        "zipcode",
        "postal_code",
        "latitude",
        "longitude",
        "lat",
        "lng",
    }
)
SENSITIVE_KEYS_PARTIAL = ("password", "token", "secret", "api_key", "apikey", "credential")

REQUEST_TIMEOUT_SECONDS = 30
HTTP_OK = 200
HTTP_UNAUTHORIZED = 401

# --- Terminal output ----------------------------------------------------------

GREEN, RED, YELLOW, BLUE, DIM, RESET = (
    "\033[32m",
    "\033[31m",
    "\033[33m",
    "\033[34m",
    "\033[2m",
    "\033[0m",
)


def ok(message):
    print(f"{GREEN}[OK]{RESET} {message}")


def fail(message):
    print(f"{RED}[KO]{RESET} {message}")


def warn(message):
    print(f"{YELLOW}[!] {RESET} {message}")


def step(message):
    print(f"\n{BLUE}==> {message}{RESET}")


def mask(value):
    """Mask a secret, keeping only a readable fingerprint."""
    if not value:
        return "<empty>"
    text = str(value)
    if len(text) <= 8:
        return "*" * len(text)
    return f"{text[:4]}...{text[-4:]} ({len(text)} chars)"


# --- Credentials and redaction ------------------------------------------------


def load_env_file(path):
    """Read a .env file (KEY=VALUE) without overriding the environment."""
    env_path = pathlib.Path(path)
    if not env_path.is_file():
        return {}

    mode = env_path.stat().st_mode & 0o777
    if mode & ~ENV_FILE_MAX_MODE:
        warn(f"{env_path} is readable by other users (mode {mode:o}): chmod 600 {env_path}")

    values = {}
    for number, raw in enumerate(env_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, separator, value = line.partition("=")
        if not separator:
            warn(f"{env_path}:{number} ignored (expected KEY=value)")
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def is_sensitive(key):
    normalised = str(key).lower()
    if normalised in SENSITIVE_KEYS_EXACT:
        return True
    return any(pattern in normalised for pattern in SENSITIVE_KEYS_PARTIAL)


def redact(value):
    """Recursively redact the sensitive values of a JSON structure."""
    if isinstance(value, dict):
        return {
            key: REDACTED_PLACEHOLDER if is_sensitive(key) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def repository_root(start):
    """Root of the git repository holding a path, or None when outside one."""
    for parent in (start, *start.parents):
        if (parent / ".git").exists():
            return parent
    return None


def unsafe_dump_destination(destination):
    """Explain why a dump destination is risky, or None when it is fine.

    A dump holds appliance data: writing it inside the tracked tree exposes it
    to a careless `git add`. Only the git-ignored directory is tolerated
    inside the repository.
    """
    target = pathlib.Path(destination).resolve()
    root = repository_root(pathlib.Path(__file__).resolve())
    if root is None:
        return None
    try:
        relative = target.relative_to(root)
    except ValueError:
        return None  # outside the repository: no risk of an accidental commit
    if DUMP_DIR_NAME in relative.parts:
        return None
    return (
        f"{target} sits inside the git repository and could be committed by "
        f"mistake. Pick a path outside the repository (/tmp/erie.json) or the "
        f"{DUMP_DIR_NAME}/ directory, which is git-ignored."
    )


def resolve_credentials(env_file):
    """Resolve credentials without ever exposing them on the command line."""
    email = os.environ.get(ENV_EMAIL)
    password = os.environ.get(ENV_PASSWORD)

    if email and password:
        ok(f"Credentials read from the environment ({ENV_EMAIL}/{ENV_PASSWORD}).")
        return email, password

    from_file = load_env_file(env_file)
    if from_file:
        email = email or from_file.get(ENV_EMAIL)
        password = password or from_file.get(ENV_PASSWORD)
        if email and password:
            ok(f"Credentials read from {env_file}.")
            return email, password
        warn(f"{env_file} does not provide both {ENV_EMAIL} and {ENV_PASSWORD}.")
    else:
        warn(
            f"No usable {env_file} file "
            f"(cp {ENV_FILE_DEFAULT}.example {ENV_FILE_DEFAULT} to create one)."
        )

    if not email:
        email = input("Erie Connect email: ").strip()
    if not password:
        password = getpass.getpass("Password (hidden): ")

    if not email or not password:
        fail("Missing credentials.")
        sys.exit(2)
    return email, password


# --- Minimal HTTP client ------------------------------------------------------


class ErieDiagClient:
    def __init__(self, verify_tls=True):
        self._auth = {}
        self._context = ssl.create_default_context()
        if not verify_tls:
            self._context.check_hostname = False
            self._context.verify_mode = ssl.CERT_NONE

    def _url(self, path):
        return f"{BASE_URL}/{API_VERSION}/{path.lstrip('/')}"

    def _headers(self, authenticated):
        headers = {
            "User-Agent": USER_AGENT,
            "app_version": APP_VERSION,
            "language": LANGUAGE,
        }
        if authenticated:
            headers.update(
                {
                    HEADER_CLIENT: self._auth.get(HEADER_CLIENT, ""),
                    HEADER_ACCESS_TOKEN: self._auth.get(HEADER_ACCESS_TOKEN, ""),
                    "uid": self._auth.get(HEADER_UID, ""),
                }
            )
        return headers

    def _request(self, method, path, body=None, authenticated=True):
        """Run a request and return (status, headers, payload)."""
        url = self._url(path)
        data = None
        headers = self._headers(authenticated)

        if body is not None:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            headers["Accept"] = "application/x-www-form-urlencoded"
        else:
            headers["Accept"] = "application/json"

        request = urllib.request.Request(url, data=data, headers=headers, method=method)

        try:
            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT_SECONDS, context=self._context
            ) as response:
                raw = response.read().decode(errors="replace")
                return response.status, dict(response.headers), self._parse(raw)
        except urllib.error.HTTPError as error:
            raw = error.read().decode(errors="replace")
            return error.code, dict(error.headers), self._parse(raw)

    @staticmethod
    def _parse(raw):
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw

    def login(self, email, password):
        status, headers, payload = self._request(
            "POST",
            PATH_SIGN_IN,
            body={"email": email, "password": password},
            authenticated=False,
        )
        if status != HTTP_OK:
            return status, payload

        # HTTP headers are case-insensitive, and the server does not echo the
        # spelling used on the way out.
        normalised = {key.lower(): value for key, value in headers.items()}
        for name in AUTH_HEADERS:
            self._auth[name] = normalised.get(name.lower())
        return status, payload

    def get(self, path):
        return self._request("GET", path)

    def logout(self):
        return self._request("DELETE", PATH_SIGN_OUT)

    @property
    def auth(self):
        return self._auth

    @property
    def is_authenticated(self):
        return bool(self._auth.get(HEADER_ACCESS_TOKEN))


# --- Diagnostic run -----------------------------------------------------------


def summarize(payload, indent="    ", reveal=False):
    """Print a readable view of a JSON response, sensitive values redacted."""
    visible = payload if reveal else redact(payload)
    text = json.dumps(visible, indent=2, ensure_ascii=False, sort_keys=True)
    for line in text.splitlines():
        print(f"{indent}{DIM}{line}{RESET}")


def main():
    parser = argparse.ArgumentParser(description="Erie Connect API diagnostic")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="skip TLS certificate verification (as the erie-connect library does)",
    )
    parser.add_argument(
        "--dump",
        metavar="FILE",
        help="write every response to a JSON file (sensitive values redacted)",
    )
    parser.add_argument(
        "--env-file",
        default=ENV_FILE_DEFAULT,
        metavar="FILE",
        help=f"credentials file to load (default: {ENV_FILE_DEFAULT})",
    )
    parser.add_argument(
        "--no-redact",
        action="store_true",
        help="print and keep sensitive values in clear (do not share)",
    )
    args = parser.parse_args()

    # Checked before any request: no point querying the API only to fail on
    # the write.
    if args.dump:
        refusal = unsafe_dump_destination(args.dump)
        if refusal:
            fail(refusal)
            return 2

    email, password = resolve_credentials(args.env_file)
    client = ErieDiagClient(verify_tls=not args.insecure)
    collected = {}

    if args.insecure:
        warn("TLS verification disabled.")

    # 1. Authentication
    step(f"Signing in at {BASE_URL}/{API_VERSION}/{PATH_SIGN_IN}")
    try:
        status, payload = client.login(email, password)
    except urllib.error.URLError as error:
        fail(f"Cannot connect: {error.reason}")
        if not args.insecure and isinstance(error.reason, ssl.SSLError):
            warn("Hint: retry with --insecure (the original library skips TLS checks).")
        return 1

    if status != HTTP_OK or not client.is_authenticated:
        fail(f"Sign-in failed (HTTP {status}).")
        if payload:
            summarize(payload, reveal=args.no_redact)
        return 1

    ok(f"Signed in (HTTP {status}).")
    for name in AUTH_HEADERS:
        print(f"    {name}: {mask(client.auth.get(name))}")
    collected["auth_headers"] = {name: mask(client.auth.get(name)) for name in AUTH_HEADERS}

    # 2. Appliance list
    step(f"Listing appliances: GET /{PATH_WATER_SOFTENERS}")
    status, _, devices = client.get(PATH_WATER_SOFTENERS)
    if status != HTTP_OK or not isinstance(devices, list) or not devices:
        fail(f"No appliance retrieved (HTTP {status}).")
        if devices:
            summarize(devices, reveal=args.no_redact)
        return 1

    collected[PATH_WATER_SOFTENERS] = devices
    ok(f"{len(devices)} appliance(s) found.")
    summarize(devices, reveal=args.no_redact)

    profile = devices[0].get("profile", {})
    device_id = profile.get("id")
    device_name = profile.get("name")
    if device_id is None:
        fail("No device id in the response.")
        return 1
    ok(f"Selected appliance: id={device_id} name={device_name!r}")

    # 3. Query every endpoint
    failures = []
    for endpoint in DEVICE_ENDPOINTS:
        path = f"{PATH_WATER_SOFTENERS}/{device_id}/{endpoint}"
        step(f"GET /{path}")
        status, _, payload = client.get(path)
        collected[endpoint] = {"status": status, "payload": payload}
        if status == HTTP_OK:
            ok(f"HTTP {status}")
            summarize(payload, reveal=args.no_redact)
        else:
            failures.append(endpoint)
            fail(f"HTTP {status}")
            if payload:
                summarize(payload, reveal=args.no_redact)

    # 4. Sign out
    step("Signing out")
    status, _, _ = client.logout()
    (ok if status == HTTP_OK else warn)(f"HTTP {status}")

    if args.dump:
        payload = collected if args.no_redact else redact(collected)
        # The descriptor is opened with restricted permissions from the start:
        # a later chmod would leave the file readable in between.
        descriptor = os.open(args.dump, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, ENV_FILE_MAX_MODE)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False, sort_keys=True)
        if args.no_redact:
            warn(f"{args.dump} holds personal data in clear.")
        else:
            ok(f"Responses written to {args.dump} (sensitive values redacted).")

    print()
    if failures:
        warn(f"Failing endpoints: {', '.join(failures)}")
        return 1
    ok("Every endpoint answers correctly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
