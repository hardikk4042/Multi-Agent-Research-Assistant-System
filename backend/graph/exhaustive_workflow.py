"""LangGraph graph for the Exhaustive Document Review pipeline.

Graph topology
--------------
exhaustive_extractor → citation_verifier → writer (reused from nodes.py)
                                                ↑
                                     interrupt_before this node
                                     (HITL checkpoint)

Uses the same SQLite database and ``AsyncSqliteSaver`` as the main research
graph, but runs in a completely independent compiled graph so the existing
research / RAG flow is never touched.
"""
from __future__ import annotations

from langgraph.graph import StateGraph, START, END

from .exhaustive_state import ExhaustiveState
from .exhaustive_nodes import exhaustive_extractor_node, citation_verifier_node
from .nodes import writer_node  # reused as-is

# Same DB path as the main research graph
DB_PATH = "backend/checkpoints/state.db"


def build_exhaustive_graph(checkpointer):
    """Build and compile the exhaustive review graph.

    Parameters
    ----------
    checkpointer:
        An ``AsyncSqliteSaver`` (or compatible) instance already open.

    Returns
    -------
    CompiledGraph
        The compiled LangGraph graph with interrupt_before=["writer"].
    """
    builder = StateGraph(ExhaustiveState)

    builder.add_node("exhaustive_extractor", exhaustive_extractor_node)
    builder.add_node("citation_verifier", citation_verifier_node)
    builder.add_node("writer", writer_node)

    builder.add_edge(START, "exhaustive_extractor")
    builder.add_edge("exhaustive_extractor", "citation_verifier")
    builder.add_edge("citation_verifier", "writer")
    builder.add_edge("writer", END)

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=["writer"],
    )


__all__ = ["build_exhaustive_graph", "DB_PATH"]
