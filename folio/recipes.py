"""Compile a limited set of TRMNL packages into native Folio data contracts."""

import hashlib
import json
import re
from urllib.parse import urlsplit

from . import packages
from .models import Problem, Recipe
from .sources import mapped

REPO = r"https://github\.com/[\w.-]+/[\w.-]+(?:/tree/[\w.-]+/[\w./-]+)?"


def repository(item):
    candidates = [
        link.removesuffix("/README.md").removesuffix("/src/full.liquid").rstrip("/")
        for link in re.findall(REPO, json.dumps(item))
    ]
    return next(
        (link for link in candidates if "/tree/" in link), candidates[0] if candidates else ""
    )


def adapted(key):
    if key != "hacker_news":
        raise Problem("Unknown module.")
    return packages.builtin("feed", "Hacker News").model_copy(
        update={
            "id": "folio.hacker-news",
            "repository": "https://github.com/usetrmnl/plugins/tree/main/lib/hacker_news",
            "sources": ["recipe"],
            "recipe": Recipe(
                endpoint="https://hn.algolia.com/api/v1/search", path="hits", columns=["title"]
            ),
        }
    )


def optional(url):
    try:
        return packages.fetch(url).decode("utf8")
    except Problem as exc:
        if "HTTP 404" in str(exc):
            return ""
        raise
    except UnicodeDecodeError as exc:
        raise Problem("Recipe must use UTF-8.") from exc


def translate(url):
    if not re.fullmatch(REPO, url.rstrip("/")):
        raise Problem("Use a public GitHub repository or recipe folder.")
    base = packages.repo_url(url).removesuffix("manifest.json")
    metadata = optional(base + "src/settings.yml")
    markup = optional(base + "src/full.liquid") or optional(base + "markup_full.html")
    if not markup:
        raise Problem(
            "No full-size TRMNL template found. Select the recipe folder containing src/full.liquid or markup_full.html."
        )
    markup = re.sub(r"""\{%-?\s*render\s*["\']titlebar["\'][^%]*%}""", "", markup)
    if re.search(
        r"plugin_merge|oauth|<script|<iframe|<object|<embed|onload\s*=|fetch\(|\{%-?\s*(include|render|raw)\b",
        markup + metadata,
        re.IGNORECASE,
    ):
        raise Problem(
            "This recipe needs scripts, hosted authentication or external templates. It cannot be translated locally."
        )
    if re.search(r"^strategy:\s*(?!polling\b)\w+", metadata, re.MULTILINE | re.IGNORECASE):
        raise Problem("Only public polling recipes can be translated automatically.")
    match = re.search(r"^name:\s*['\"]?([^'\"\n]+)", metadata, re.MULTILINE)
    name = (
        match.group(1).strip()
        if match
        else url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").title()
    )
    if name.lower() == "thisdayinhistory":
        name = "This Day in History"
    if not name or len(name) > 64:
        raise Problem("Use a recipe with a short name.")
    endpoint = re.search(r"^polling_url:\s*['\"]?(https://[^\s'\"]+)", metadata, re.MULTILINE)
    if not endpoint:
        doc = optional(base + "README.md")
        endpoint = re.search(
            r"polling url\s*(?:to)?\s*:\s*\x60?(https://[^\s\x60<>]+)", doc, re.IGNORECASE
        )
    if not endpoint:
        raise Problem(
            "The repository needs a documented public JSON polling URL. This recipe cannot be activated as-is."
        )
    path, columns = compile_rows(markup)
    descriptor = Recipe(endpoint=endpoint.group(1), path=path, columns=columns)
    manifest = packages.builtin("feed", name).model_copy(
        update={
            "id": "recipe." + hashlib.sha256(url.encode()).hexdigest()[:16],
            "author": urlsplit(url).path.split("/")[1],
            "recipe": descriptor,
            "repository": url,
            "sources": ["recipe"],
        }
    )
    return packages.review(manifest.model_dump_json().encode())


def compile_rows(markup):
    match = re.search(
        r"{%-?\s*for\s+(\w+)\s+in\s+([\w.]+)[^%]*%}(.*?){%-?\s*endfor\s*-?%}", markup, re.DOTALL
    )
    if match:
        var, path, body = match.groups()
        fields = re.findall(r"{{-?\s*" + re.escape(var) + r"\.([\w.]+)\s*(?:\|[^}]*)?-?}}", body)
    else:
        path = ""
        fields = re.findall(r"{{-?\s*([\w.]+)\s*(?:\|[^}]*)?-?}}", markup)
    fields = list(dict.fromkeys(f for f in fields if not f.startswith(("trmnl.", "extension."))))
    if not fields or len(fields) > 6:
        raise Problem("The template needs a supported JSON list or up to six scalar fields.")
    return path, fields


def read(recipe):
    if recipe is None:
        raise Problem("The recipe definition is missing.")
    data = json.loads(packages.fetch(recipe.endpoint))
    values = mapped(data, {"rows": recipe.path})["rows"] if recipe.path else [data]
    if not isinstance(values, list) or not values:
        raise Problem("The recipe endpoint has no matching entries.")
    rows = []
    for row in values[:50]:
        if not isinstance(row, dict):
            raise Problem("Expected JSON objects in the recipe list.")
        if recipe.endpoint == "https://hn.algolia.com/api/v1/search" and not row.get("title"):
            continue
        values = mapped(row, {key: key for key in recipe.columns})
        fields = [values[key] for key in recipe.columns]
        if any(type(v) not in (int, float, str) for v in fields):
            raise Problem("Only text and numbers can be translated.")
        rows.append({"title": " · ".join(str(v) for v in fields)[:512]})
    if not rows:
        raise Problem("This feed has no displayable items.")
    return {"items": rows}
