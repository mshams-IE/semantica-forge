"""Run SQL that Semantic Forge itself writes (checks, evaluations) under Helios's data policy.

The caller is the signed-in person. Every dataset the statement touches must belong to the
model's single authorized data source, and the platform authorizer must allow the caller to
query it — exactly the rule Helios applies to ``run_query``. There is no service-identity path.
"""
from __future__ import annotations

import re
from typing import Any

from semantic_forge.security.identity import Identity

PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
TABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")


class GovernedSQLDenied(PermissionError):
    pass


def run(svc, ident: Identity, model_id: str, datasets: list[str], sql: str, limit: int = 1000) -> tuple[list[str], list[list[Any]]]:  # noqa: ANN001
    from helios_cortex.data_authorization import DataAction, DataResource
    from helios_serve.tools import model_connection
    stores = svc.helios.stores
    registered = stores.registry.model(model_id)
    if registered is None:
        raise GovernedSQLDenied(f"model {model_id!r} is not registered")
    connection, conflict = model_connection(stores.settings, stores.registry, registered)
    if conflict:
        raise GovernedSQLDenied(conflict)
    engine = stores.engines(connection)
    if engine is None:
        raise GovernedSQLDenied("no warehouse connection is configured for the model")
    caller = svc.helios.caller(ident)
    for ds in datasets:
        refs = [r for r in registered.data_sources if not r.selected_assets or ds in r.selected_assets]
        if len(refs) != 1:
            raise GovernedSQLDenied(f"dataset {ds!r} is not uniquely authorized by the model")
        decision = stores.data_policy.can_access(caller, DataResource(refs[0].data_source_id, ds, engine.identity_mode), DataAction.QUERY_EXECUTE)
        if not decision.allowed:
            raise GovernedSQLDenied(decision.reason)
    result = engine.query(sql, caller, limit=limit)
    return list(result.columns), [list(r) for r in result.rows]


def read_only(sql: str, dialect: str = "duckdb") -> str | None:
    """None if ``sql`` is a single SELECT; otherwise why it is refused."""
    import sqlglot
    from sqlglot import exp
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
    except sqlglot.errors.ParseError as exc:
        return f"not parseable: {str(exc).splitlines()[0][:200]}"
    if len(trees) != 1:
        return "exactly one statement is allowed"
    tree = trees[0]
    if not isinstance(tree, exp.Select | exp.Union | exp.Intersect | exp.Except | exp.With):
        return f"only SELECT is allowed (got {type(tree).__name__})"
    banned = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command, exp.Merge)
    if any(tree.find(b) for b in banned):
        return "statement modifies data"
    return None


def tables_in(sql: str, dialect: str = "duckdb") -> list[str]:
    import sqlglot
    from sqlglot import exp
    out = []
    for t in sqlglot.parse_one(sql, read=dialect).find_all(exp.Table):
        out.append(t.name)
    return sorted(set(out))
