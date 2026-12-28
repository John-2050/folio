"""Stateless MCP for screen and module drafts and public module metadata."""

import secrets

from flask import Blueprint, abort, current_app, request
from pydantic import TypeAdapter, ValidationError

from . import agent_modules
from .models import Layout, Name, Problem
from .sources import digest
from .storage import dump, now, uid

TOOLS = [
    {
        "name": "list_modules",
        "description": "List installed modules and display resolutions. No private payloads.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "save_module",
        "description": "Draft a Folio module for administrator review. Use text with message, values with a flat dictionary of figures, or feed with recipe (public HTTPS JSON endpoint, optional list path and columns) plus example row titles. Use renderer home for Home Assistant dashboards and doorbell alerts. Do not include credentials or private data. No code executes and no data is fetched until approval.",
        "inputSchema": agent_modules.ModuleDraft.model_json_schema(),
    },
    {
        "name": "save_design",
        "description": "Create a draft in Folio. Use installed module IDs, integer pixel positions and sizes. The user reviews and publishes the result.",
        "inputSchema": Layout.model_json_schema(),
    },
]


def routes(store):
    api = Blueprint("agents", __name__)
    agent_modules.register(api, store)

    @api.post("/admin/agents")
    def create():
        name = TypeAdapter(Name).validate_python(request.json["name"])
        key = secrets.token_urlsafe(32)
        with store.db(True) as db:
            db.execute("INSERT INTO agents VALUES(?,?,?,?,NULL)", (uid(), name, digest(key), now()))
        return {"token": key}

    @api.post("/admin/agents/check")
    def check():
        token = request.json["token"]
        with current_app.test_client() as client:
            result = client.post(
                "/mcp",
                environ_overrides={"folio.self_test": True},
                headers={"Authorization": "Bearer " + token},
                json={"jsonrpc": "2.0", "method": "tools/list", "id": 1},
            )
        if result.status_code != 200 or "result" not in result.json:
            raise Problem("MCP rejected the key. Check the connection or generate a new key.")
        return {"ok": True, "tools": [t["name"] for t in result.json["result"]["tools"]]}

    @api.post("/admin/agents/<key>/revoke")
    def revoke(key):
        with store.db(True) as db:
            db.execute("DELETE FROM agents WHERE id=?", (key,))
        return {"ok": True}

    @api.post("/mcp")
    def mcp():
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or request.headers.get("Origin"):
            abort(403)
        msg = request.json
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            abort(400)
        with store.db(True) as db:
            token_hash = digest(auth[7:])
            if request.environ.get("folio.self_test"):
                valid = db.execute(
                    "SELECT 1 FROM agents WHERE token_hash=?", (token_hash,)
                ).fetchone()
            else:
                valid = db.execute(
                    "UPDATE agents SET used=? WHERE token_hash=?", (now(), token_hash)
                ).rowcount
            if not valid:
                abort(401)
            method = msg.get("method")
            params = msg.get("params") or {}
            if "id" not in msg:
                return "", 202
            result = {"jsonrpc": "2.0", "id": msg["id"]}
            if method == "initialize":
                protocol = params.get("protocolVersion")
                result["result"] = {
                    "protocolVersion": protocol
                    if protocol in ("2025-03-26", "2025-06-18", "2025-11-25")
                    else "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Folio", "version": "1.0"},
                }
            elif method == "ping":
                result["result"] = {}
            elif method == "tools/list":
                result["result"] = {"tools": TOOLS}
            elif method == "tools/call":
                name = params.get("name")
                if name == "list_modules":
                    import json

                    modules = [
                        {"id": r["id"], "renderer": json.loads(r["manifest"])["renderer"]}
                        for r in db.execute(
                            "SELECT id,manifest FROM extensions WHERE source IS NOT NULL"
                        )
                    ]
                    sizes = [
                        {k: v for k, v in json.loads(r[0]).items() if k in ("width", "height")}
                        for r in db.execute("SELECT config FROM devices")
                    ]
                    content = {"modules": modules, "displays": sizes}
                elif name == "save_module":
                    try:
                        draft = agent_modules.ModuleDraft.model_validate(params.get("arguments"))
                        draft.compile()
                    except (ValidationError, Problem):
                        return {
                            **result,
                            "error": {
                                "code": -32602,
                                "message": "Invalid module. Use the save_module schema and supported fields.",
                            },
                        }
                    key = uid()
                    db.execute(
                        "INSERT INTO agent_modules VALUES(?,?,?,?,?)",
                        (key, token_hash, draft.name, now(), draft.model_dump_json()),
                    )
                    content = {"draft": key, "open": "Folio → AI Designer → Module drafts"}
                elif name == "save_design":
                    try:
                        layout = Layout.model_validate(params.get("arguments"))
                    except ValidationError:
                        return {
                            **result,
                            "error": {
                                "code": -32602,
                                "message": "Invalid layout. Check the tool schema.",
                            },
                        }
                    ids = {
                        r[0]
                        for r in db.execute("SELECT id FROM extensions WHERE source IS NOT NULL")
                    }
                    if not layout.modules or any(
                        m.extension not in ids
                        or m.x < 0
                        or m.y < 0
                        or m.x + m.w > layout.width
                        or m.y + m.h > layout.height
                        for m in layout.modules
                    ):
                        return {
                            **result,
                            "error": {
                                "code": -32602,
                                "message": "Use configured modules inside the display bounds.",
                            },
                        }
                    key = uid()
                    db.execute(
                        "INSERT INTO designs(id,name,layout,template,agent) VALUES(?,?,?,0,?)",
                        (key, layout.name, layout.model_dump_json(), digest(auth[7:])),
                    )
                    content = {"draft": key, "open": "My designs → Drafts & templates"}
                else:
                    return {**result, "error": {"code": -32602, "message": "Unknown tool."}}
                result["result"] = {"content": [{"type": "text", "text": dump(content)}]}
            else:
                result["error"] = {"code": -32601, "message": "Unknown method."}
            return result

    return api
