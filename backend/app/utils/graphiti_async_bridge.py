"""
Graphiti Async Bridge — T3
==========================
Helper untuk menjalankan coroutine Graphiti (yang bersifat async) dari
konteks synchronous / thread Flask, aman tanpa race-condition event loop.

Strategi:
- Satu background event loop yang berjalan di dedicated daemon thread.
- `run_async(coro)` mengirimkan coroutine ke loop tersebut secara thread-safe.
- `get_graphiti_client()` mengembalikan singleton Graphiti terlebih dahulu
  memanggil `graphiti.build_indices_and_constraints()` jika belum pernah.
- `close_graphiti_client()` dipanggil saat aplikasi shutdown untuk membersihkan.
"""

from __future__ import annotations

import asyncio
import threading
import logging
from typing import Any, Coroutine, Optional

logger = logging.getLogger("mirofish.graphiti_bridge")

# ──────────────────────────────────────────────
# 1.  Dedicated event loop  (singleton)
# ──────────────────────────────────────────────

_loop: Optional[asyncio.AbstractEventLoop] = None
_loop_thread: Optional[threading.Thread] = None
_loop_lock = threading.Lock()


def _get_or_create_loop() -> asyncio.AbstractEventLoop:
    """Kembalikan background event loop yang tetap berjalan, buat jika belum ada."""
    global _loop, _loop_thread

    with _loop_lock:
        if _loop is None or not _loop.is_running():
            _loop = asyncio.new_event_loop()
            _loop_thread = threading.Thread(
                target=_loop.run_forever,
                daemon=True,
                name="GraphitiAsyncLoop",
            )
            _loop_thread.start()
            logger.info("Graphiti async bridge: background event loop started.")

    return _loop


def run_async(coro: Coroutine[Any, Any, Any]) -> Any:
    """
    Jalankan coroutine dari thread sync, tunggu hasilnya (blocking).

    Args:
        coro: Coroutine yang dikembalikan oleh fungsi Graphiti async.

    Returns:
        Hasil dari coroutine.

    Raises:
        Exception yang dilempar oleh coroutine.
    """
    loop = _get_or_create_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result()


def shutdown_loop() -> None:
    """Hentikan background event loop secara bersih (dipanggil saat app shutdown)."""
    global _loop, _loop_thread
    with _loop_lock:
        if _loop and _loop.is_running():
            _loop.call_soon_threadsafe(_loop.stop)
            if _loop_thread:
                _loop_thread.join(timeout=10)
            logger.info("Graphiti async bridge: background event loop stopped.")
        _loop = None
        _loop_thread = None


# ──────────────────────────────────────────────
# 2.  Graphiti singleton client
# ──────────────────────────────────────────────

_graphiti_client: Optional[Any] = None  # graphiti_core.Graphiti
_client_lock = threading.Lock()
_client_initialized = False


def get_graphiti_client() -> Any:
    """
    Kembalikan singleton Graphiti client, inisialisasi jika belum ada.

    Import dilakukan lazy agar modul ini bisa diimport bahkan
    sebelum graphiti-core terinstall (untuk keperluan testing).
    """
    global _graphiti_client, _client_initialized

    with _client_lock:
        if _graphiti_client is None:
            from graphiti_core import Graphiti  # type: ignore
            from ..config import Config

            uri = Config.NEO4J_URI
            user = Config.NEO4J_USER
            password = Config.NEO4J_PASSWORD

            if not password:
                raise RuntimeError(
                    "NEO4J_PASSWORD belum dikonfigurasi. "
                    "Set variabel NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD di .env."
                )

            logger.info(f"Membuat Graphiti client: uri={uri}, user={user}")
            _graphiti_client = Graphiti(uri, user, password)

        if not _client_initialized:
            logger.info("Menjalankan build_indices_and_constraints()...")
            run_async(_graphiti_client.build_indices_and_constraints())
            _client_initialized = True
            logger.info("Graphiti indices/constraints siap.")

    return _graphiti_client


def close_graphiti_client() -> None:
    """Tutup koneksi Graphiti client (dipanggil saat app shutdown)."""
    global _graphiti_client, _client_initialized
    with _client_lock:
        if _graphiti_client is not None:
            try:
                run_async(_graphiti_client.close())
                logger.info("Graphiti client ditutup.")
            except Exception as e:
                logger.warning(f"Error saat menutup Graphiti client: {e}")
            finally:
                _graphiti_client = None
                _client_initialized = False
