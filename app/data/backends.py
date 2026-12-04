"""Wires concrete adapters into a Backends bundle. Swap the mock for real adapters here."""

from __future__ import annotations

from app.config import Settings
from app.data.interfaces import Backends
from app.data.mock.policy_store import BM25PolicyStore
from app.data.mock.sqlite_store import MockCommerceStore


async def build_mock_backends(settings: Settings, store: MockCommerceStore | None = None) -> tuple[Backends, MockCommerceStore]:
    store = store or await MockCommerceStore(settings.db_path).connect()
    b = Backends(
        orders=store, courier=store, payments=store, catalog=store, promos=store,
        accounts=store, tickets=store, policies=BM25PolicyStore(), today=store.today,
    )
    return b, store
