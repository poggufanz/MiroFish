"""
Neo4j Startup Guard + Health Check — T6
========================================
Menyediakan:
1. `check_neo4j_connectivity()` — preflight check sebelum operasi graph kritikal.
2. `ensure_neo4j_ready()` — melempar RuntimeError jika Neo4j tidak tersedia.
3. Integrasi dengan Graphiti build_indices_and_constraints() lewat async bridge.

Dipanggil dari `api/graph.py` sebelum operasi build/search.
"""

from __future__ import annotations

import logging
from typing import Dict, Any

logger = logging.getLogger("mirofish.neo4j_guard")


def check_neo4j_connectivity(timeout: int = 5) -> Dict[str, Any]:
    """
    Cek konektivitas Neo4j.

    Returns:
        {
            "ok": bool,
            "uri": str,
            "message": str,
            "error": str | None
        }
    """
    from ..config import Config

    uri = Config.NEO4J_URI
    user = Config.NEO4J_USER
    password = Config.NEO4J_PASSWORD

    if not password:
        return {
            "ok": False,
            "uri": uri,
            "message": "NEO4J_PASSWORD tidak dikonfigurasi",
            "error": "missing_config",
        }

    try:
        from neo4j import GraphDatabase  # type: ignore

        driver = GraphDatabase.driver(uri, auth=(user, password))
        driver.verify_connectivity()
        driver.close()

        logger.info(f"Neo4j connectivity OK: {uri}")
        return {
            "ok": True,
            "uri": uri,
            "message": f"Neo4j tersedia di {uri}",
            "error": None,
        }

    except Exception as e:
        logger.error(f"Neo4j connectivity FAILED: {uri} — {e}")
        return {
            "ok": False,
            "uri": uri,
            "message": f"Gagal terhubung ke Neo4j: {str(e)}",
            "error": str(e),
        }


def ensure_neo4j_ready() -> None:
    """
    Pastikan Neo4j tersedia, lempar RuntimeError jika tidak.

    Dipanggil sebelum operasi graph kritikal di API layer.
    """
    result = check_neo4j_connectivity()
    if not result["ok"]:
        raise RuntimeError(
            f"Neo4j tidak tersedia: {result['message']}. "
            f"Pastikan Neo4j berjalan di {result['uri']} dan "
            f"variabel NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD sudah dikonfigurasi."
        )
