"""Declarative MCP module drafts. Only an authenticated administrator can install one."""

import base64
import re
from typing import Literal

from flask import abort, request
from pydantic import Field, model_validator

from . import library, packages, presets, sources
from .models import Contract, Installation, Name, Path, Problem, Recipe, Source
from .render import render
from .storage import dump, now, uid


class ModuleDraft(Contract):
    name: Name
    renderer: Literal["text", "values", "feed", "home"]
    message: str = Field(default="", max_length=1200)
    values: dict[Path, Name | int | float] = Field(default_factory=dict, max_length=8)
    recipe: Recipe | None = None
    examples: list[Name] = Field(default_factory=list, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def normalize_labels(cls, data):
        if isinstance(data, dict) and isinstance(data.get("values"), dict):
            values = {}
            for label, value in data["values"].items():
                key = re.sub(r"\s+", "_", label.strip())
                if key in values:
                    raise ValueError("Use distinct figure labels.")
                values[key] = value
            return {**data, "values": values}
        return data

    @model_validator(mode="after")
    def check_content(self):
        if self.renderer == "home" and not (
            self.message or self.values or self.recipe or self.examples
        ):
            return self
        if (
            self.renderer == "text"
            and self.message
            and not (self.values or self.recipe or self.examples)
        ):
            return self
        if (
            self.renderer == "values"
            and self.values
            and not (self.message or self.recipe or self.examples)
        ):
            if any("." in key for key in self.values):
                raise ValueError("Use simple keys for figures.")
            return self
        if (
            self.renderer == "feed"
            and self.recipe
            and self.examples
            and not (self.message or self.values)
        ):
            return self
        raise ValueError(
            "Use message for text, values for figures or recipe and examples for a feed."
        )

    def compile(self):
        if self.renderer == "home":
            from . import home, native

            return native.manifest("home"), home.example()
        manifest = packages.builtin(self.renderer, self.name)
        manifest.id = "agent." + uid()
        manifest.author = "AI assistant"
        manifest.sources = ["json"]
        if self.renderer == "values":
            manifest.fields = {
                k: "string" if isinstance(v, str) else "number" for k, v in self.values.items()
            }
            data = self.values
        elif self.renderer == "feed":
            manifest.recipe = self.recipe
            manifest.sources = ["recipe"]
            data = {"items": [{"title": title} for title in self.examples]}
        else:
            data = {"text": self.message}
        manifest = packages.review(manifest.model_dump_json().encode())
        sources.validate(manifest, data)
        return manifest, data


def register(api, store):
    @api.get("/admin/agents/modules/<key>")
    def module_draft(key):
        with store.db() as db:
            row = db.execute("SELECT spec FROM agent_modules WHERE id=?", (key,)).fetchone()
        if not row:
            abort(404)
        return ModuleDraft.model_validate_json(row[0]).model_dump(exclude_defaults=True)

    @api.post("/admin/agents/modules/preview")
    def preview_module():
        spec = ModuleDraft.model_validate(request.json["spec"])
        draft = request.json.get("draft")
        if draft:
            with store.db() as db:
                if not db.execute("SELECT 1 FROM agent_modules WHERE id=?", (draft,)).fetchone():
                    abort(404)
        manifest, data = spec.compile()
        key = uid()
        layout = presets.layouts(key, manifest.renderer)[0]
        layout.modules[0].overflow = "shrink"
        ext = {
            "manifest": manifest.model_dump(),
            "data": data,
            "name": manifest.name,
            "settings": manifest.settings,
            "timezone": "UTC",
        }
        image, warnings = render(layout, {key: ext}, now())
        return {
            "image": base64.b64encode(image).decode(),
            "warnings": warnings,
            "manifest": manifest.model_dump(),
            "ticket": store.ticket(
                "agent-package",
                {
                    "draft": draft,
                    "spec": spec.model_dump(),
                    "manifest": manifest.model_dump(),
                    "data": data,
                },
            ),
        }

    @api.post("/admin/agents/modules/install")
    def install_module():
        with store.db(True) as db:
            import json

            row = library.ticket(db, request.json["ticket"], "agent-package")
            review = json.loads(row["data"])
            db.execute("DELETE FROM tickets WHERE id=?", (row["id"],))
        spec = ModuleDraft.model_validate(review["spec"])
        if spec.renderer == "home":
            raise Problem("Connect Home Assistant from its setup page.")
        initial = (
            None
            if spec.recipe
            else Source(kind="json", name=spec.name, data=dump(review["data"]), interval=86400)
        )
        ticket = store.ticket("package", review["manifest"])
        return {
            "id": library.install(
                store, Installation(ticket=ticket, name=spec.name), initial, review["draft"]
            )
        }

    @api.post("/admin/agents/modules/<key>/discard")
    def discard_module(key):
        with store.db(True) as db:
            if not db.execute("DELETE FROM agent_modules WHERE id=?", (key,)).rowcount:
                raise Problem("This draft is no longer available.")
        return {"ok": True}
