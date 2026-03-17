"""
图谱构建服务 — Graphiti 实现
=================================
接口2：使用 Graphiti + Neo4j 构建 Knowledge Graph.
Signature publik dipertahankan agar tidak memecahkan API layer.
"""

import uuid
import time
import threading
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass

from ..config import Config
from ..models.task import TaskManager, TaskStatus
from ..utils.zep_paging import fetch_all_nodes, fetch_all_edges
from ..utils.graphiti_async_bridge import get_graphiti_client, run_async
from .text_processor import TextProcessor


@dataclass
class GraphInfo:
    """图谱信息"""
    graph_id: str
    node_count: int
    edge_count: int
    entity_types: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "node_count": self.node_count,
            "edge_count": self.edge_count,
            "entity_types": self.entity_types,
        }


class GraphBuilderService:
    """
    图谱构建服务 (Graphiti + Neo4j 实现)
    """

    def __init__(self, api_key: Optional[str] = None):
        # api_key parameter dipertahankan agar signature kompatibel,
        # tapi sudah tidak dipakai — koneksi diambil dari Config (NEO4J_*)
        self.task_manager = TaskManager()

    # ──────────────────────────────────────────
    # Public API (signature unchanged)
    # ──────────────────────────────────────────

    def build_graph_async(
        self,
        text: str,
        ontology: Dict[str, Any],
        graph_name: str = "MiroFish Graph",
        chunk_size: int = 500,
        chunk_overlap: int = 50,
        batch_size: int = 3
    ) -> str:
        """
        异步构建图谱

        Returns:
            任务ID
        """
        task_id = self.task_manager.create_task(
            task_type="graph_build",
            metadata={
                "graph_name": graph_name,
                "chunk_size": chunk_size,
                "text_length": len(text),
            }
        )

        thread = threading.Thread(
            target=self._build_graph_worker,
            args=(task_id, text, ontology, graph_name, chunk_size, chunk_overlap, batch_size)
        )
        thread.daemon = True
        thread.start()

        return task_id

    def _build_graph_worker(
        self,
        task_id: str,
        text: str,
        ontology: Dict[str, Any],
        graph_name: str,
        chunk_size: int,
        chunk_overlap: int,
        batch_size: int
    ):
        """图谱构建工作线程"""
        try:
            self.task_manager.update_task(
                task_id,
                status=TaskStatus.PROCESSING,
                progress=5,
                message="开始构建图谱..."
            )

            # 1. 生成 graph_id (Graphiti 不需要显式创建图谱)
            graph_id = self.create_graph(graph_name)
            self.task_manager.update_task(
                task_id,
                progress=10,
                message=f"图谱ID已生成: {graph_id}"
            )

            # 2. set_ontology — skip total sesuai keputusan desain
            #    Graphiti melakukan ekstraksi entitas otomatis
            self.task_manager.update_task(
                task_id,
                progress=15,
                message="本体提取由 Graphiti 自动完成，跳过手动配置"
            )

            # 3. 文本分块
            chunks = TextProcessor.split_text(text, chunk_size, chunk_overlap)
            total_chunks = len(chunks)
            self.task_manager.update_task(
                task_id,
                progress=20,
                message=f"文本已分割为 {total_chunks} 个块"
            )

            # 4. 分批发送数据
            self.add_text_batches(
                graph_id, chunks, batch_size,
                lambda msg, prog: self.task_manager.update_task(
                    task_id,
                    progress=20 + int(prog * 0.65),  # 20-85%
                    message=msg
                )
            )

            # 5. 获取图谱信息
            self.task_manager.update_task(
                task_id,
                progress=90,
                message="获取图谱信息..."
            )

            graph_info = self._get_graph_info(graph_id)

            # 完成
            self.task_manager.complete_task(task_id, {
                "graph_id": graph_id,
                "graph_info": graph_info.to_dict(),
                "chunks_processed": total_chunks,
            })

        except Exception as e:
            import traceback
            error_msg = f"{str(e)}\n{traceback.format_exc()}"
            self.task_manager.fail_task(task_id, error_msg)

    def create_graph(self, name: str) -> str:
        """生成图谱ID (Graphiti 不需要显式创建)"""
        # Graphiti menggunakan group_id untuk mengelompokkan episodes;
        # kita pakai graph_id sebagai group_id.
        graph_id = f"mirofish_{uuid.uuid4().hex[:16]}"
        return graph_id

    def set_ontology(self, graph_id: str, ontology: Dict[str, Any]):
        """
        设置图谱本体 — skip total sesuai keputusan desain.
        Graphiti mengekstraksi entitas secara otomatis; tidak perlu manual ontology.
        Method ini dipertahankan agar signature kompatibel dengan API layer.
        """
        # No-op: Graphiti handles entity extraction automatically
        pass

    def add_text_batches(
        self,
        graph_id: str,
        chunks: List[str],
        batch_size: int = 3,
        progress_callback: Optional[Callable] = None
    ) -> List[str]:
        """
        分批添加文本到 Graphiti，返回 episode uuid 列表.
        Error per-batch di-skip (continue-on-error), sesuai behavior sebelumnya.
        """
        from graphiti_core.nodes import EpisodeType  # type: ignore

        episode_uuids: List[str] = []
        total_chunks = len(chunks)

        graphiti = get_graphiti_client()

        for i in range(0, total_chunks, batch_size):
            batch_chunks = chunks[i:i + batch_size]
            batch_num = i // batch_size + 1
            total_batches = (total_chunks + batch_size - 1) // batch_size

            if progress_callback:
                progress = (i + len(batch_chunks)) / total_chunks
                progress_callback(
                    f"发送第 {batch_num}/{total_batches} 批数据 ({len(batch_chunks)} 块)...",
                    progress
                )

            # Proses tiap chunk dalam batch
            for idx, chunk in enumerate(batch_chunks):
                try:
                    ep_id = f"{graph_id}_{uuid.uuid4().hex[:12]}"
                    run_async(
                        graphiti.add_episode(
                            name=ep_id,
                            episode_body=chunk,
                            source=EpisodeType.text,
                            group_id=graph_id,
                        )
                    )
                    episode_uuids.append(ep_id)
                    # Jeda kecil antar chunk untuk tidak membebani Neo4j
                    time.sleep(0.3)

                except Exception as e:
                    if progress_callback:
                        progress_callback(
                            f"批次 {batch_num} chunk {idx + 1} 发送失败, 跳过: {str(e)}",
                            0
                        )
                    # continue-on-error sesuai design plan
                    continue

        return episode_uuids

    def _get_graph_info(self, graph_id: str) -> GraphInfo:
        """获取图谱信息 (menggunakan graphiti search untuk statistik)"""
        nodes, edges = fetch_all_nodes(graph_id), fetch_all_edges(graph_id)

        entity_types = set()
        for node in nodes:
            labels = node.get("labels", [])
            for label in labels:
                if label not in ["Entity", "Node"]:
                    entity_types.add(label)

        return GraphInfo(
            graph_id=graph_id,
            node_count=len(nodes),
            edge_count=len(edges),
            entity_types=list(entity_types)
        )

    def get_graph_data(self, graph_id: str) -> Dict[str, Any]:
        """
        获取完整图谱数据（节点和边）
        """
        nodes = fetch_all_nodes(graph_id)
        edges = fetch_all_edges(graph_id)

        node_map = {n["uuid"]: n.get("name", "") for n in nodes}

        nodes_data = []
        for node in nodes:
            nodes_data.append({
                "uuid": node.get("uuid", ""),
                "name": node.get("name", ""),
                "labels": node.get("labels", []),
                "summary": node.get("summary", ""),
                "attributes": node.get("attributes", {}),
                "created_at": node.get("created_at"),
            })

        edges_data = []
        for edge in edges:
            src = edge.get("source_node_uuid", "")
            tgt = edge.get("target_node_uuid", "")
            edges_data.append({
                "uuid": edge.get("uuid", ""),
                "name": edge.get("name", ""),
                "fact": edge.get("fact", ""),
                "fact_type": edge.get("fact_type", edge.get("name", "")),
                "source_node_uuid": src,
                "target_node_uuid": tgt,
                "source_node_name": node_map.get(src, ""),
                "target_node_name": node_map.get(tgt, ""),
                "attributes": edge.get("attributes", {}),
                "created_at": edge.get("created_at"),
                "valid_at": edge.get("valid_at"),
                "invalid_at": edge.get("invalid_at"),
                "expired_at": edge.get("expired_at"),
                "episodes": edge.get("episodes", []),
            })

        return {
            "graph_id": graph_id,
            "nodes": nodes_data,
            "edges": edges_data,
            "node_count": len(nodes_data),
            "edge_count": len(edges_data),
        }

    def delete_graph(self, graph_id: str):
        """
        Menghapus semua episode/node/edge dengan group_id ini dari Neo4j.
        Graphiti tidak punya delete-graph API, jadi kita jalankan Cypher langsung.
        """
        try:
            graphiti = get_graphiti_client()
            # Hapus episode nodes yang memiliki group_id ini
            run_async(graphiti.delete_episode_nodes(group_id=graph_id))
        except AttributeError:
            # Graphiti versi lama mungkin tidak punya delete_episode_nodes;
            # lakukan delete via neo4j driver langsung
            from neo4j import GraphDatabase  # type: ignore
            driver = GraphDatabase.driver(
                Config.NEO4J_URI,
                auth=(Config.NEO4J_USER, Config.NEO4J_PASSWORD)
            )
            with driver.session() as session:
                session.run(
                    "MATCH (n {group_id: $gid}) DETACH DELETE n",
                    gid=graph_id
                )
            driver.close()
        except Exception as e:
            import logging
            logging.getLogger("mirofish.graph_builder").warning(
                f"delete_graph({graph_id}): {e}"
            )
