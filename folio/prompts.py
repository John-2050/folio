"""Authenticated prompt queue for the local Codex CLI. Worker access is limited to draft creation."""

import json
import secrets

from flask import abort, request
from pydantic import ValidationError

from .agent_modules import ModuleDraft
from .models import Layout, Problem
from .sources import digest
from .storage import now, uid


def state(store):
    with store.db(True) as db:
        db.execute(
            "UPDATE prompts SET status='failed',message='The assistant timed out.',prompt='' WHERE status IN ('waiting','running') AND created<?",
            (now() - 210,),
        )
        worker = db.execute(
            "SELECT id,seen FROM prompt_workers ORDER BY seen DESC LIMIT 1"
        ).fetchone()
        job = db.execute(
            "SELECT id,kind,created,status,draft,message FROM prompts ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
    return {
        "online": bool(worker and worker["seen"] and now() - worker["seen"] < 45),
        "job": dict(job) if job else None,
    }


def register(app, store):
    @app.post("/admin/prompts/connect")
    def connect_prompts():
        token = secrets.token_urlsafe(32)
        with store.db(True) as db:
            db.execute("INSERT INTO prompt_workers VALUES(?,?,NULL)", (uid(), digest(token)))
        return {"token": token}

    @app.post("/admin/prompts/disconnect")
    def disconnect_prompts():
        with store.db(True) as db:
            db.execute("DELETE FROM prompt_workers")
            db.execute(
                "UPDATE prompts SET status='failed',message='Codex disconnected.',prompt='' WHERE status IN ('waiting','running')"
            )
        return {"ok": True}

    @app.get("/admin/prompts")
    def prompt_status():
        return state(store)

    @app.post("/admin/prompts")
    def send_prompt():
        kind = request.json.get("kind")
        prompt = request.json.get("prompt")
        if (
            kind not in ("module", "screen")
            or not isinstance(prompt, str)
            or not 1 <= len(prompt.strip()) <= 1400
        ):
            raise Problem("Describe the screen or module in 1–1400 characters.")
        with store.db(True) as db:
            db.execute(
                "UPDATE prompts SET status='failed',message='The assistant timed out.' WHERE status IN ('waiting','running') AND created<?",
                (now() - 210,),
            )
            if db.execute("SELECT 1 FROM prompts WHERE status IN ('waiting','running')").fetchone():
                raise Problem("The assistant is still working on a request.")
            if not db.execute(
                "SELECT 1 FROM prompt_workers WHERE seen>?", (now() - 45,)
            ).fetchone():
                raise Problem("Start the Codex connector on your computer to send this request.")
            key = uid()
            db.execute(
                "INSERT INTO prompts VALUES(?,?,?,?,'waiting',NULL,NULL,NULL)",
                (key, kind, prompt.strip(), now()),
            )
            db.execute("DELETE FROM prompts WHERE created<?", (now() - 86400,))
        return {"id": key}

    @app.post("/assistant")
    def assistant():
        token = request.headers.get("Authorization", "")
        if not token.startswith("Bearer ") or request.headers.get("Origin"):
            abort(403)
        with store.db(True) as db:
            worker = db.execute(
                "UPDATE prompt_workers SET seen=? WHERE token_hash=? RETURNING id",
                (now(), digest(token[7:])),
            ).fetchone()
            if not worker:
                abort(401)
            reply = request.json
            if reply.get("id"):
                job = db.execute(
                    "SELECT * FROM prompts WHERE id=? AND worker=? AND status='running'",
                    (reply["id"], worker[0]),
                ).fetchone()
                if not job:
                    abort(409)
                draft = None
                try:
                    if "result" in reply:
                        draft = save(db, job["kind"], reply["result"])
                except (ValidationError, Problem, TypeError, ValueError):
                    pass
                error = (
                    None
                    if draft
                    else "Codex could not produce a supported draft. Try a simpler request."
                )
                db.execute(
                    "UPDATE prompts SET status=?,draft=?,message=?,prompt='' WHERE id=?",
                    ("ready" if draft else "failed", draft, error, job["id"]),
                )
            job = db.execute(
                "UPDATE prompts SET status='running',worker=? WHERE id=(SELECT id FROM prompts WHERE status='waiting' ORDER BY created LIMIT 1) RETURNING id,kind,prompt",
                (worker[0],),
            ).fetchone()
            if not job:
                return {"job": None}
            item = dict(job)
            if item["kind"] == "screen":
                item["modules"] = [
                    {"id": r["id"], "renderer": json.loads(r["manifest"])["renderer"]}
                    for r in db.execute(
                        "SELECT id,manifest FROM extensions WHERE source IS NOT NULL"
                    )
                ]
                item["sizes"] = [
                    {k: v for k, v in json.loads(r[0]).items() if k in ("width", "height")}
                    for r in db.execute("SELECT config FROM devices")
                ]
            return {"job": item}


def save(db, kind, result):
    key = uid()
    if kind == "module":
        draft = ModuleDraft.model_validate(result)
        draft.compile()
        db.execute(
            "INSERT INTO agent_modules VALUES(?,?,?,?,?)",
            (key, "codex", draft.name, now(), draft.model_dump_json()),
        )
    else:
        layout = Layout.model_validate(result)
        ids = {r[0] for r in db.execute("SELECT id FROM extensions WHERE source IS NOT NULL")}
        if not layout.modules or any(
            m.extension not in ids
            or m.x < 0
            or m.y < 0
            or m.x + m.w > layout.width
            or m.y + m.h > layout.height
            for m in layout.modules
        ):
            raise Problem("Select installed modules within the display bounds.")
        db.execute(
            "INSERT INTO designs(id,name,layout,template,agent) VALUES(?,?,?,0,?)",
            (key, layout.name, layout.model_dump_json(), "codex"),
        )
    return key
