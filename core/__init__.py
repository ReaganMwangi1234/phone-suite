"""Shared phone-suite core package.

Holds validation, lookup, disposition, ingest/export, calling, compliance, and
LLM logic. Imported by both the FastAPI API and the Typer CLI so there is exactly
one implementation. See PLAN.md §4 for the planned module layout.
"""

__version__ = "0.1.0"
