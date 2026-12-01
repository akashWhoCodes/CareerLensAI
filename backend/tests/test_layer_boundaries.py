# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Architectural boundary checks for the FastAPI and source-service layers."""

import ast
from pathlib import Path


def test_source_routes_do_not_construct_database_queries_or_transactions() -> None:
    """Keep SQL and transaction scopes out of the source HTTP controller."""
    api_path = Path(__file__).parents[1] / "app" / "api" / "sources.py"
    tree = ast.parse(api_path.read_text(encoding="utf-8"))

    forbidden_query_names = {"select", "insert", "update", "delete", "func", "text"}
    query_names = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id in forbidden_query_names
    }
    transaction_calls = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "session"
        and node.func.attr
        in {"begin", "execute", "scalar", "scalars", "flush", "commit"}
    }

    assert not query_names, (
        f"API routes construct SQL expressions: {sorted(query_names)}"
    )
    assert not transaction_calls, (
        f"API routes perform database work: {sorted(transaction_calls)}"
    )


def test_source_lifecycle_has_a_dedicated_service_module() -> None:
    """Keep source lifecycle operations in the source service layer."""
    service_path = Path(__file__).parents[1] / "app" / "services" / "sources.py"

    assert service_path.is_file(), "source lifecycle service module is missing"
