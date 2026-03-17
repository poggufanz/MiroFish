"""Graphiti Graph Pagination Helpers — T5
=========================================
Menggantikan zep_paging.py yang sebelumnya memakai Zep cursor-pagination.
Menggunakan Graphiti search + Neo4j Cypher untuk mengambil semua node/edge
dari group_id (graph_id) tertentu.

Public contract dipertahankan:
    fetch_all_nodes(graph_id, ...) -> list[dict]
    fetch_all_edges(graph_id, ...) -> list[dict]

Catatan: Graphiti tidak menyediakan "get_all by group_id" secara langsung
via Python SDK; kita gunakan neo4j driver langsung dengan query Cypher.
Ini adalah pendekatan "Graphiti API-first with Neo4j fallback" sesuai T5.
"""

from __future__ import annotations

import time
import logging
from typing import Any

from ..config import Config
from .logger import get_logger

logger = get_logger("mirofish.graphiti_paging")

_DEFAULT_MAX_NODES = 2000
_DEFAULT_MAX_RETRIES = 3
_DEFAULT_RETRY_DELAY = 2.0  # seconds, doubles each retry


def _get_neo4j_driver():
    """Buat neo4j driver baru (caller bertanggung jawab menutupnya)."""
    from neo4j import GraphDatabase  # type: ignore

    return GraphDatabase.driver(
        Config.NEO4J_URI,
        auth=(Config.NEO4J_USER, Config.NEO4J_PASSWORD),
    )


def _with_retry(fn, max_retries: int = _DEFAULT_MAX_RETRIES,
                retry_delay: float = _DEFAULT_RETRY_DELAY,
                description: str = "operation") -> Any:
    """Jalankan fn() dengan exponential-backoff retry untuk error transient."""
    last_exc: Exception | None = None
    delay = retry_delay
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as e:
            last_exc = e
            if attempt < max_retries - 1:
                logger.warning(
                    f"[{description}] attempt {attempt + 1} failed: {str(e)[:100]}, "
                    f"retrying in {delay:.1f}s..."
                )
                time.sleep(delay)
                delay *= 2
            else:
                logger.error(f"[{description}] failed after {max_retries} attempts: {e}")
    raise last_exc  # type: ignore[misc]


def fetch_all_nodes(
    graph_id: str,
    max_items: int = _DEFAULT_MAX_NODES,
    max_retries: int = _DEFAULT_MAX_RETRIES,
    retry_delay: float = _DEFAULT_RETRY_DELAY,
) -> list[dict]:
    """
    Ambil semua EntityNode dengan group_id == graph_id dari Neo4j.

    Returns:
        list of dicts with keys: uuid, name, labels, summary, attributes, created_at
    """

    def _run():
        driver = _get_neo4j_driver()
        try:
            with driver.session() as session:
                result = session.run(
                    """
                    MATCH (n:Entity {group_id: $gid})
                    RETURN
                        n.uuid         AS uuid,
                        n.name         AS name,
                        labels(n)      AS labels,
                        n.summary      AS summary,
                        n.created_at   AS created_at,
                        properties(n)  AS props
                    LIMIT $lim
                    """,
                    gid=graph_id,
                    lim=max_items,
                )
                nodes = []
                for record in result:
                    props = dict(record["props"] or {})
                    # Hilangkan field yang sudah di-unpack
                    for key in ("uuid", "name", "summary", "created_at", "group_id",
                                "name_embedding", "summary_embedding"):
                        props.pop(key, None)

                    raw_labels = record["labels"] or []
                    clean_labels = [
                        lbl for lbl in raw_labels if lbl not in ("__Entity__",)
                    ]

                    nodes.append({
                        "uuid": record["uuid"] or "",
                        "name": record["name"] or "",
                        "labels": clean_labels,
                        "summary": record["summary"] or "",
                        "attributes": props,
                        "created_at": str(record["created_at"]) if record["created_at"] else None,
                    })
                return nodes
        finally:
            driver.close()

    nodes = _with_retry(_run, max_retries=max_retries, retry_delay=retry_delay,
                         description=f"fetch_all_nodes(graph={graph_id})")
    logger.info(f"fetch_all_nodes: {len(nodes)} nodes for graph {graph_id}")
    return nodes


def fetch_all_edges(
    graph_id: str,
    max_retries: int = _DEFAULT_MAX_RETRIES,
    retry_delay: float = _DEFAULT_RETRY_DELAY,
) -> list[dict]:
    """
    Ambil semua EntityEdge dengan group_id == graph_id dari Neo4j.

    Returns:
        list of dicts with keys: uuid, name, fact, source_node_uuid, target_node_uuid,
        fact_type, attributes, created_at, valid_at, invalid_at, expired_at, episodes
    """

    def _run():
        driver = _get_neo4j_driver()
        try:
            with driver.session() as session:
                result = session.run(
                    """
                    MATCH (src:Entity {group_id: $gid})-[r:RELATES_TO {group_id: $gid}]->(tgt:Entity {group_id: $gid})
                    RETURN
                        r.uuid             AS uuid,
                        r.name             AS name,
                        r.fact             AS fact,
                        src.uuid           AS source_node_uuid,
                        tgt.uuid           AS target_node_uuid,
                        r.fact_type        AS fact_type,
                        r.created_at       AS created_at,
                        r.valid_at         AS valid_at,
                        r.invalid_at       AS invalid_at,
                        r.expired_at       AS expired_at,
                        r.episodes         AS episodes,
                        properties(r)      AS props
                    """,
                    gid=graph_id,
                )
                edges = []
                for record in result:
                    props = dict(record["props"] or {})
                    for key in ("uuid", "name", "fact", "fact_type", "created_at",
                                "valid_at", "invalid_at", "expired_at", "episodes",
                                "group_id"):
                        props.pop(key, None)

                    raw_eps = record["episodes"]
                    if raw_eps and not isinstance(raw_eps, list):
                        raw_eps = [str(raw_eps)]
                    elif raw_eps:
                        raw_eps = [str(e) for e in raw_eps]

                    edges.append({
                        "uuid": record["uuid"] or "",
                        "name": record["name"] or "",
                        "fact": record["fact"] or "",
                        "source_node_uuid": record["source_node_uuid"] or "",
                        "target_node_uuid": record["target_node_uuid"] or "",
                        "fact_type": record["fact_type"] or record["name"] or "",
                        "attributes": props,
                        "created_at": str(record["created_at"]) if record["created_at"] else None,
                        "valid_at": str(record["valid_at"]) if record["valid_at"] else None,
                        "invalid_at": str(record["invalid_at"]) if record["invalid_at"] else None,
                        "expired_at": str(record["expired_at"]) if record["expired_at"] else None,
                        "episodes": raw_eps or [],
                    })
                return edges
        finally:
            driver.close()

    edges = _with_retry(_run, max_retries=max_retries, retry_delay=retry_delay,
                         description=f"fetch_all_edges(graph={graph_id})")
    logger.info(f"fetch_all_edges: {len(edges)} edges for graph {graph_id}")
    return edges
