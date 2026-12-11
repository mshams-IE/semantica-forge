"""The governed MCP surface: Helios semantic tools plus data-product and Ask tools.

Every call runs as a verified identity (an agent token's owner, or a verified JWT), checks the
person's role, the token's tool and model restrictions and the governance policy, and is audited.
The protocol layer (JSON-RPC over Streamable HTTP) lives in ``api/mcp.py``; this module is
transport-independent so the UI tester and the endpoint share one code path.
"""
from __future__ import annotations

import json
import time
from typing import Any

from semantic_forge import __version__
from semantic_forge.security.identity import Identity, Role
from semantic_forge.security.redaction import scrub_text

SERVER_INFO = {"name": "semantic-forge", "title": "Semantic Forge", "version": __version__}
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "Governed enterprise semantics. Prefer ask_question for business questions: it resolves approved metrics, runs "
    "as the user and returns evidence. Use list_data_products / describe_data_product to find curated scopes, "
    "search_semantics and describe to explore, and compile_query before run_query when you build queries yourself. "
    "Never invent metric or dimension names: use names returned by these tools.")

_EXTRA: dict[str, dict[str, Any]] = {
    "list_data_products": {
        "description": "Published data products you can use: name, purpose, owner, model revision, metrics and datasets.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string", "description": "Optional text filter."}}},
        "effect": "read"},
    "describe_data_product": {
        "description": "One published data product with its ODCS data contract (schema, quality checks, SLA, roles).",
        "input_schema": {"type": "object", "properties": {"product": {"type": "string"}}, "required": ["product"]},
        "effect": "read"},
    "search_documents": {
        "description": "Search enterprise documents you are allowed to read. Each result lists identifiers found in the text and "
                       "whether they were verified against warehouse data you can see (equipment numbers, tags, model numbers).",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
        "effect": "read"},
    "ask_question": {
        "description": "Answer a business question from approved semantics only: plans approved metrics and dimensions, "
                       "compiles with Helios, runs as you, and returns rows, the answer, the SQL and evidence. Refuses "
                       "instead of guessing when the approved semantics cannot answer.",
        "input_schema": {"type": "object", "properties": {
            "question": {"type": "string"}, "model": {"type": "string"}, "product": {"type": "string"}}, "required": ["question"]},
        "effect": "query"},
}


class ToolDenied(Exception):
    pass


class McpService:
    def __init__(self, svc):  # noqa: ANN001
        from helios_serve import load_registry
        self.svc = svc
        self.helios = load_registry()

    # ------------------------------------------------------------------ catalog
    def catalog(self) -> list[dict[str, Any]]:
        out = [{"name": t.name, "description": t.description, "input_schema": t.input_schema, "effect": t.effect.value, "source": "helios"}
               for t in self.helios.tools()]
        out += [{"name": n, **d, "source": "semantic-forge"} for n, d in _EXTRA.items()]
        return out

    def tools_for(self, token: dict | None) -> list[dict[str, Any]]:
        allow_query = bool(self.svc.config.policy("policy.mcp.allow_query"))
        out = []
        for t in self.catalog():
            if t["effect"] != "read" and not allow_query:
                continue
            if token and token.get("tools") and t["name"] not in token["tools"]:
                continue
            out.append(t)
        return out

    @staticmethod
    def as_mcp(t: dict) -> dict:
        return {"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"],
                "annotations": {"readOnlyHint": True, "openWorldHint": False, "title": t["name"].replace("_", " ").capitalize()}}

    # ------------------------------------------------------------------ calls
    def call(self, ident: Identity, name: str, args: dict[str, Any], *, token: dict | None = None, channel: str = "mcp") -> dict[str, Any]:
        """Run one tool. Returns {"ok": bool, "result": dict}. Raises ToolDenied for policy refusals."""
        started = time.monotonic()
        target = f"{name}" + (f" via token {token['id']}" if token else "")
        try:
            self._authorize(ident, name, args, token)
            result = self._dispatch(ident, name, args, token, channel)
            ok = "error" not in result and result.get("status") not in ("error", "denied")
            self.svc.audit.record(ident.username, f"mcp.call.{name}", target=target, outcome="ok" if ok else "error",
                                  details={"channel": channel, "token": token["id"] if token else None, "ms": int((time.monotonic() - started) * 1000),
                                           "model": args.get("model"), "error": result.get("error") if not ok else None})
            return {"ok": ok, "result": result}
        except ToolDenied as exc:
            self.svc.audit.record(ident.username, f"mcp.call.{name}", target=target, outcome="denied",
                                  details={"channel": channel, "token": token["id"] if token else None, "reason": str(exc)})
            raise

    def _authorize(self, ident: Identity, name: str, args: dict, token: dict | None) -> None:
        if not bool(self.svc.config.policy("policy.mcp.enabled")) and token is not None:
            raise ToolDenied("the agent endpoint is disabled by governance policy")
        if not ident.has(Role.CONSUMER, Role.MODELER, Role.REVIEWER):
            raise ToolDenied(f"{ident.username} has no Semantic Forge role")
        tool = next((t for t in self.catalog() if t["name"] == name), None)
        if tool is None:
            raise ToolDenied(f"unknown tool {name!r}")
        if tool not in self.tools_for(token):
            raise ToolDenied(f"tool {name!r} is not allowed for this token or by governance policy")
        props = tool["input_schema"].get("properties", {})
        unknown = sorted(set(args) - set(props))
        if unknown:
            raise ToolDenied(f"unknown argument(s) {unknown} for {name}; identity always comes from authentication")
        missing = [k for k in tool["input_schema"].get("required", []) if k not in args]
        if missing:
            raise ToolDenied(f"missing required argument(s) {missing} for {name}")
        models = token.get("models") if token else None
        if models:
            if args.get("model") and args["model"] not in models:
                raise ToolDenied(f"model {args['model']!r} is not allowed for this token")
            if name in ("describe_data_product",) or args.get("product"):
                pass  # checked against the product's model in _dispatch
            elif name not in ("list_models", "list_data_products") and not args.get("model"):
                if len(models) == 1:
                    args["model"] = models[0]
                else:
                    raise ToolDenied("this token is limited to some models: pass the model argument")

    def _dispatch(self, ident: Identity, name: str, args: dict, token: dict | None, channel: str) -> dict[str, Any]:
        from semantic_forge.services.ask import AskService
        from semantic_forge.services.products import ProductError, ProductService

        models = token.get("models") if token else None
        caller = self.svc.helios.caller(ident)
        if name == "list_data_products":
            items = ProductService(self.svc).catalog(args.get("query"))
            return {"products": [p for p in items if not models or p["model_id"] in models]}
        if name == "describe_data_product":
            ps = ProductService(self.svc)
            entry = next((p for p in ps.catalog() if p["id"] == args.get("product")), None)
            if entry is None or (models and entry["model_id"] not in models):
                return {"error": "not_found", "message": f"no published data product {args.get('product')!r} you can use"}
            try:
                full = ps.get(entry["id"])
            except ProductError as exc:
                return {"error": "not_found", "message": str(exc)}
            return {"product": entry, "contract": full.get("contract")}
        if name == "search_documents":
            from semantic_forge.services.documents import DocumentError, DocumentService
            try:
                return DocumentService(self.svc).search(ident, str(args.get("query", "")), min(int(args.get("limit") or 10), 25))
            except DocumentError as exc:
                return {"error": "unavailable", "message": str(exc)}
        if name == "ask_question":
            if args.get("product") and models:
                entry = next((p for p in ProductService(self.svc).catalog() if p["id"] == args["product"]), None)
                if entry and entry["model_id"] not in models:
                    raise ToolDenied("that product's model is not allowed for this token")
            r = AskService(self.svc).ask(ident, str(args.get("question", "")), model=args.get("model"), product=args.get("product"), channel=channel)
            if len(r.get("rows") or []) > 200:
                r["rows"], r["truncated_for_agent"] = r["rows"][:200], True
            r.pop("chart", None)
            return r
        if name == "run_query":
            limit = int(self.svc.config.policy("policy.query.row_limit"))
            args["limit"] = min(int(args.get("limit") or limit), limit)
        result = self.helios.call(name, caller, self.svc.helios.stores, **args)
        if name == "list_models" and models:
            result["models"] = [m for m in result.get("models", []) if m.get("name") in models]
        return result


def content(result: dict, is_error: bool) -> dict:
    """An MCP tools/call result: JSON text plus structuredContent."""
    text = json.dumps(result, default=str, indent=1)
    if is_error:
        text = scrub_text(text)
    return {"content": [{"type": "text", "text": text}], "structuredContent": result, "isError": is_error}
