"""Regression tests for refresh stat-guarding and pool close waiter wakeups."""

from __future__ import annotations

import asyncio
import shutil
import threading
from pathlib import Path

import pytest

from orphanet_link.config import OrphanetDataConfig
from orphanet_link.data.repository import OrphanetRepository
from orphanet_link.exceptions import BuildError, DataUnavailableError
from orphanet_link.logging_config import configure_logging
from orphanet_link.mcp import service_adapters
from orphanet_link.services import data_resolver, refresh
from orphanet_link.services.orphanet_service import OrphanetService


async def test_refresh_loop_skips_unchanged_db_and_swaps_without_closing_inflight(
    tmp_path: Path, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work_dir = tmp_path / "refresh_data"
    work_dir.mkdir()
    work_db = work_dir / "orphanet.sqlite"
    shutil.copy2(db_path, work_db)

    saved = service_adapters._service
    service_adapters._service = None
    try:
        r1 = OrphanetRepository(work_db)
        svc1 = OrphanetService(repo=r1)
        service_adapters.set_orphanet_service(svc1)
        cfg = OrphanetDataConfig(
            data_dir=work_dir,
            auto_bootstrap=False,
            refresh_enabled=True,
            refresh_interval_hours=1.0,
            refresh_jitter_seconds=0,
        )

        # Unchanged tick must NOT reset the active service.
        ticks = 0

        async def one_tick_sleep(_delay: float) -> None:
            nonlocal ticks
            ticks += 1
            if ticks == 2:
                raise asyncio.CancelledError

        monkeypatch.setattr(refresh.asyncio, "sleep", one_tick_sleep)
        monkeypatch.setattr(data_resolver, "ensure_database", lambda _c: work_db)
        task1 = asyncio.create_task(refresh._refresh_loop(cfg, configure_logging()))
        with pytest.raises(asyncio.CancelledError):
            await task1

        assert service_adapters._service is svc1
        assert r1._closed is False

        # Replaced DB file resets service with close=False so in-flight callers can finish.
        ticks = 0

        def replace_db(_cfg: OrphanetDataConfig) -> Path:
            tmp_copy = work_dir / "orphanet.sqlite.new"
            shutil.copy2(db_path, tmp_copy)
            tmp_copy.replace(work_db)
            return work_db

        monkeypatch.setattr(data_resolver, "ensure_database", replace_db)
        task2 = asyncio.create_task(refresh._refresh_loop(cfg, configure_logging()))
        with pytest.raises(asyncio.CancelledError):
            await task2

        assert service_adapters._service is None
        assert r1._closed is False
        assert r1.get_disorder("166024") is not None
        r1.close()
    finally:
        service_adapters.reset_orphanet_service()
        service_adapters._service = saved


def test_pool_close_wakes_blocked_waiters_without_hanging(db_path: Path) -> None:
    repo = OrphanetRepository(db_path)
    held = threading.Barrier(4 + 1)
    release_holders = threading.Event()
    waiter_started = threading.Barrier(2 + 1)
    waiter_errors: list[BaseException] = []

    def holder() -> None:
        with repo._connection():
            held.wait(timeout=5)
            release_holders.wait(timeout=5)

    def waiter() -> None:
        waiter_started.wait(timeout=5)
        try:
            with repo._connection():
                pass
        except DataUnavailableError as exc:
            waiter_errors.append(exc)

    holders = [threading.Thread(target=holder) for _ in range(4)]
    waiters = [threading.Thread(target=waiter) for _ in range(2)]
    for t in holders:
        t.start()
    held.wait(timeout=5)
    for t in waiters:
        t.start()
    waiter_started.wait(timeout=5)

    threading.Event().wait(0.05)
    repo.close()

    for t in waiters:
        t.join(timeout=3.0)
        assert not t.is_alive(), "blocked waiter hung after repo.close()"

    release_holders.set()
    for t in holders:
        t.join(timeout=3.0)
        assert not t.is_alive()

    assert len(waiter_errors) == 2


async def test_build_failure_is_non_fatal_to_bootstrap_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A BuildError must neither abort startup nor end the refresh task for good."""
    calls = 0

    def fail(_cfg: OrphanetDataConfig) -> Path:
        nonlocal calls
        calls += 1
        raise BuildError

    monkeypatch.setattr(data_resolver, "ensure_database", fail)
    cfg = OrphanetDataConfig(data_dir=tmp_path, auto_bootstrap=True, refresh_jitter_seconds=0)
    await refresh.bootstrap_data(cfg, configure_logging())

    async def two_ticks(_delay: float) -> None:
        if calls == 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(refresh.asyncio, "sleep", two_ticks)
    with pytest.raises(asyncio.CancelledError):
        await refresh._refresh_loop(cfg, configure_logging())
    assert calls == 3
