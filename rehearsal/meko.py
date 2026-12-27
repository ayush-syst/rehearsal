"""The few Meko calls Rehearsal needs, over Meko's MCP endpoint."""

import base64
import hashlib
import json
import os
from pathlib import Path

import httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

LOCAL = "http://127.0.0.1:7777/mcp"


class MekoError(Exception):
    pass


class Meko:
    def __init__(self, url, token, datapack="rehearsal"):
        self.url, self.token, self.datapack = url, token, datapack
        self.datapack_id = None
        self.review_conversation = None

    @classmethod
    def from_env(cls, datapack=None):
        token = os.environ.get("MEKO_TOKEN", "")
        saved = Path.home() / ".meko" / "client.token"
        if not token and saved.exists():
            token = saved.read_text().strip()
        return cls(
            os.environ.get("MEKO_URL", LOCAL), token,
            datapack or os.environ.get("MEKO_DATAPACK", "rehearsal"),
        )

    async def call(self, tool, **args):
        if self.datapack_id:
            args.setdefault("datapack_id", self.datapack_id)
        for key in ("metadata", "filters"):
            if key in args and not isinstance(args[key], str):
                args[key] = json.dumps(args[key])
        try:
            headers = {"Authorization": f"Bearer {self.token}"}
            async with (
                httpx.AsyncClient(headers=headers, timeout=60) as http,
                Client(streamable_http_client(self.url, http_client=http)) as client,
            ):
                result = await client.call_tool(tool, args)
        except Exception as e:
            raise MekoError(f"Meko did not answer {tool}: {_cause(e)}") from e
        text = result.content[0].text if result.content else ""
        try:
            reply = json.loads(text)
        except ValueError:
            reply = {"error": text}
        if result.is_error or (isinstance(reply, dict) and reply.get("error")):
            raise MekoError(f"Meko refused {tool}: {text[:300]}")
        return reply

    async def open(self):
        """Find our datapack, or make it. An empty name means the account's default one."""
        if self.datapack_id or not self.datapack:
            return
        start = await self.call("conversation_create", title="Rehearsal set-up",
                                session_id="rehearsal-set-up")
        found = await self.call("datapack_list", query=self.datapack, conversation_id=start["id"])
        ids = [d["datapack_id"] for d in found if d["datapack_name"] == self.datapack]
        if not ids:
            made = await self.call("datapack_create", name=self.datapack,
                                   conversation_id=start["id"])
            ids = [made["datapack_id"]]
        self.datapack_id = ids[0]

    async def start_change(self, agent, task):
        await self.open()
        made = await self.call("conversation_create", title=task[:120], agent_id=agent)
        return made["id"]

    def trace_url(self, change):
        """Meko's page for this change, with what was looked up before each draft. The Meko on
        this computer has one we can link to."""
        if self.url == LOCAL:
            return LOCAL.replace("/mcp", f"/datapacks/{self.datapack_id}/conversations/{change}")

    async def look_up(self, agent, change, question):
        """What the team knows about this: approved notes, and passages from its documents."""
        found = await self.call("context_search", query=question, conversation_id=change,
                                agent_id=agent, limit=5)
        notes, passages = [], []
        for hit in found["results"]["knowledge_base"] or []:
            about = hit["metadata_filters"] or {}
            if about.get("source") == "memory":
                notes.append({"id": about["memory_id"], "by": about["agent_id"],
                              "text": hit["chunk_text"]})
            else:
                passages.append(hit["chunk_text"])
        return notes, passages

    async def add_document(self, path):
        """Put a file in the knowledge base. Meko says where to send it, then we send it."""
        body = Path(path).read_bytes()
        change = await self._reviews()
        where = await self.call(
            "knowledgebase_upload_document", filename=Path(path).name, size=len(body),
            content_hash=hashlib.sha256(body).hexdigest(), conversation_id=change,
            content_head_base64=base64.b64encode(body[:3072]).decode(),
        )
        if where["already_uploaded"]:
            return
        async with httpx.AsyncClient(timeout=60) as http:
            sent = await http.post(where["url"], data=where["fields"],
                                   files={"file": (Path(path).name, body)})
        if sent.is_error:
            raise MekoError(f"Meko did not take {path}: {sent.status_code} {sent.text[:200]}")

    async def save_draft(self, agent, change, report, body, verdict_text):
        stored = await self.call(
            "artifact_put", filename=f"run-{report['id']}.json", content_type="application/json",
            content_base64=base64.b64encode(body).decode(), conversation_id=change, agent_id=agent,
        )
        await self.call(
            "conversation_add_message", conversation_id=change, agent_id=agent,
            input=report["sql"], output=verdict_text, reasoning=report["why"] or None,
            plan=[s["sql"].partition("\n")[0][:120] for s in report["statements"][:4]],
            metadata={"run": report["id"], "artifact": stored["content_hash"],
                      "passed": report["verdict"]["passed"]},
        )
        return stored["content_hash"]

    async def save_note(self, agent, change, text, metadata):
        await self.call("memory_add", text=text, conversation_id=change, agent_id=agent,
                        metadata=metadata)

    async def _reviews(self):
        if not self.review_conversation:
            await self.open()
            made = await self.call("conversation_create", title="Reviews", agent_id="reviewer",
                                   session_id="rehearsal-reviews")
            self.review_conversation = made["id"]
        return self.review_conversation

    async def waiting(self):
        found = await self.call("memory_get_all", conversation_id=await self._reviews())
        return [_note(m) for m in found["memories"]]

    async def approved(self):
        found = await self.call("memory_get_all", conversation_id=await self._reviews(),
                                promoted=True)
        return [_note(m) for m in found["promoted_memories"]]

    async def approve(self, note_id):
        done = await self.call("memory_promote", memory_ids=[note_id], agent_id="reviewer",
                               conversation_id=await self._reviews())
        if note_id not in done["inserted_ids"] + done["updated_ids"]:
            raise MekoError("Meko has no such note waiting.")

    async def reject(self, note_id):
        """Meko lets only the agent that wrote a memory delete it."""
        writers = {n["id"]: n["by"] for n in await self.waiting()}
        if note_id not in writers:
            raise MekoError("Meko has no such note waiting.")
        await self.call("memory_delete_by_id", memory_id=note_id, agent_id=writers[note_id],
                        conversation_id=await self._reviews())


def _note(memory):
    return {"id": memory["id"], "by": memory["agent_id"], "text": memory["data"],
            "change": memory["conversation_id"], "at": memory["created_at"]}


def _cause(e):
    while isinstance(e, BaseExceptionGroup):
        e = e.exceptions[0]
    return f"{type(e).__name__}: {e}"
