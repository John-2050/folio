import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
from io import BytesIO
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from pydantic import ValidationError

from .models import Manifest, Problem

LIMIT = 1_000_000
REQUIRED = {
    "calendar": {"events": "events"},
    "month": {"week_start": "number"},
    "weather": {"location": "string", "temperature": "number"},
    "usage": {"used": "number", "limit": "number"},
    "feed": {"items": "items"},
    "text": {"text": "string"},
    "values": {},
    "photos": {"photos": "photos"},
}
KINDS = {
    "calendar": {"ics", "sample"},
    "month": set(),
    "weather": set(),
    "feed": {"feed", "news", "recipe"},
    "photos": {"photos"},
    "usage": {"sample", "openai"},
    "text": set(),
    "values": set(),
}
COMMON = {"http", "json", "webhook", "connector"}


def builtin(renderer, name, **options):
    return Manifest(
        format=1,
        id="folio." + renderer,
        name=name,
        author="Folio",
        version="1.0.0",
        license="MIT",
        renderer=renderer,
        fields=REQUIRED[renderer],
        sources=sorted((KINDS[renderer] | COMMON) - {"recipe"})
        if renderer != "photos"
        else ["photos"],
        **options,
    )


GALLERY = [
    builtin("calendar", "Calendar"),
    builtin("usage", "Token usage", settings={"unit": "tokens"}),
    builtin("feed", "News feed"),
    builtin("values", "Key figures").model_copy(update={"fields": {"count": "number"}}),
    builtin("text", "Text block"),
    builtin("photos", "iCloud Photos"),
]


def review(raw):
    if len(raw) > LIMIT:
        raise Problem("Package exceeds 1 MB.")
    if raw.startswith(b"PK"):
        try:
            with ZipFile(BytesIO(raw)) as package:
                if package.namelist() != ["manifest.json"]:
                    raise Problem(
                        "Use a ZIP containing only manifest.json. Code and templates cannot run here."
                    )
                entry = package.getinfo("manifest.json")
                if entry.file_size > LIMIT:
                    raise Problem("Manifest exceeds 1 MB.")
                raw = package.read(entry)
        except (BadZipFile, RuntimeError, NotImplementedError, ValueError) as exc:
            raise Problem("Cannot read this ZIP. Export a plain, unencrypted package.") from exc
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise Problem("Expected a JSON manifest or a ZIP containing manifest.json.") from None
    if not isinstance(data, dict):
        raise Problem("The manifest must be a JSON object.")
    data.pop("license", None)
    flags = re.findall(
        r"plugin_merge|oauth|hosted|core[-_ ]only|liquid|javascript",
        json.dumps({k: v for k, v in data.items() if k != "compatibility" or v != "self-hosted"}),
        re.IGNORECASE,
    )
    if flags:
        raise Problem(
            "Incompatible package. Hosted OAuth, Core features, plugin_merge and executable templates are unavailable. Map the original data into a native renderer instead."
        )
    try:
        manifest = Manifest.model_validate(data)
    except ValidationError as exc:
        field = exc.errors()[0]["loc"][0]
        raise Problem(
            f"Unsupported or invalid {field}. Use the Folio v1 manifest format."
        ) from None
    if "native" in manifest.sources or manifest.renderer in ("weather", "month"):
        raise Problem("Install this module from the built-in library.")
    required = REQUIRED[manifest.renderer]
    if (
        manifest.renderer != "values"
        and manifest.fields != required
        or (
            manifest.renderer == "values"
            and any(v not in ("string", "number") for v in manifest.fields.values())
        )
    ):
        raise Problem("The field contract does not match the selected renderer. Check the SDK.")
    if manifest.credentials:
        supported = {
            "private_url": {"ics", "http", "feed"},
            "bearer": {"ics", "http", "feed"},
            "webhook_key": {"webhook"},
        }
        if any(not set(manifest.sources) <= supported[c] for c in manifest.credentials):
            raise Problem("Credential requirements are incompatible with the declared sources.")
    if ("recipe" in manifest.sources) != bool(manifest.recipe) or (
        manifest.recipe and manifest.sources != ["recipe"]
    ):
        raise Problem("A translated recipe requires a public feed and a row specification.")
    if not manifest.fields:
        raise Problem("Declare at least one display field.")
    if manifest.renderer == "photos" and manifest.sources != ["photos"]:
        raise Problem("Photos require a local album.")
    if manifest.capabilities or set(manifest.sources) - KINDS[manifest.renderer] - COMMON:
        raise Problem("This renderer cannot use the requested source or permissions.")
    if set(manifest.settings) - ({"unit", "title"} if manifest.renderer == "usage" else {"title"}):
        raise Problem("Only title and unit settings are supported.")
    return manifest


def repo_url(raw):
    github = re.fullmatch(
        r"https://github.com/([\w.-]+)/([\w.-]+)/(?:tree|blob)/([\w.-]+)/([\w./-]+)",
        raw.rstrip("/"),
    )
    if github:
        owner, repo, ref, path = github.groups()
        if ".." in path.split("/") or ref in (".", ".."):
            raise Problem("Use a valid GitHub repository path.")
        if not path.endswith(".json"):
            path += "/manifest.json"
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
    match = re.fullmatch(r"https://(github.com|gitlab.com)/([\w.-]+)/([\w.-]+?)(?:\.git)?/?", raw)
    if not match:
        raise Problem("Use a public GitHub or GitLab repository, or supply a direct manifest URL.")
    site, owner, repo = match.groups()
    if site == "github.com":
        return f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/manifest.json"
    return f"https://gitlab.com/{owner}/{repo}/-/raw/HEAD/manifest.json"


def from_repository(raw):
    url = repo_url(raw)
    try:
        return fetch(url)
    except Problem as exc:
        if "HTTP 404" not in str(exc):
            raise
        if url.endswith("/manifest.json"):
            try:
                return fetch(url.removesuffix("manifest.json") + "folio.json")
            except Problem as fallback:
                if "HTTP 404" not in str(fallback):
                    raise
        raise Problem(
            "No Folio module manifest was found. Check the repository or paste the GitHub link to a module folder or JSON file. Third-party scripts and hosted templates need a native module definition."
        ) from exc


def fetch(url, token="", source=False, accept=None):
    """Pin the checked IP for the entire connection, retaining hostname verification."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        private = source and host in os.getenv("FOLIO_ALLOW_HOSTS", "").split(",")
        if (
            not host
            or parts.username
            or parts.fragment
            or parts.scheme not in (("https", "http") if private else ("https",))
        ):
            raise Problem(
                "Use HTTPS without embedded credentials. LAN endpoints require an operator allowlist."
            )
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if not private and port != 443:
            raise Problem("Public sources must use HTTPS port 443.")
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ip = next(
            (entry[4][0] for entry in addresses if entry[0] == socket.AF_INET), addresses[0][4][0]
        )
        addr = ipaddress.ip_address(ip)
        if not private and (not addr.is_global or addr.is_multicast or addr.is_reserved):
            raise Problem("Private and reserved network addresses are blocked.")
        conn = (
            http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        )(host, port, timeout=6)
        with socket.create_connection((ip, port), timeout=6) as sock:
            conn.sock = (
                ssl.create_default_context().wrap_socket(sock, server_hostname=host)
                if parts.scheme == "https"
                else sock
            )
            headers = {"User-Agent": "Folio/1.0", "Accept-Encoding": "identity"}
            if accept:
                headers["Accept"] = accept
            if token:
                headers["Authorization"] = "Bearer " + token
            conn.request(
                "GET",
                (parts.path or "/") + ("?" + parts.query if parts.query else ""),
                headers=headers,
            )
            response = conn.getresponse()
            if 300 <= response.status < 400:
                raise Problem("Redirect blocked. Use the final URL directly.")
            if response.status != 200:
                raise Problem(
                    f"Endpoint returned HTTP {response.status}. Check the URL, permissions and credentials."
                )
            body = response.read(LIMIT + 1)
            if len(body) > LIMIT:
                raise Problem("Response exceeds 1 MB. Reduce the feed size.")
            return body
    except (OSError, ValueError, UnicodeError, http.client.HTTPException) as exc:
        raise Problem(
            "Connection failed. Check the hostname, TLS certificate and network access."
        ) from exc
