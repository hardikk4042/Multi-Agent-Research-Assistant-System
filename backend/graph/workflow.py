"""LangGraph workflow definition for the research pipeline."""
from __future__ import annotations

import sqlite3

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver

from .state import ResearchState
from .nodes import gatherer_node, verifier_node, writer_node

DB_PATH = "backend/checkpoints/state.db"

# Global placeholders; set during app lifespan startup
research_graph = None
_db_conn = None


def build_graph_with_checkpointer(checkpointer):
    """Build and compile the graph with the given checkpointer."""
    graph = StateGraph(ResearchState)
    graph.add_node("gatherer", gatherer_node)
    graph.add_node("verifier", verifier_node)
    graph.add_node("writer", writer_node)

    graph.add_edge(START, "gatherer")
    graph.add_edge("gatherer", "verifier")
    graph.add_edge("verifier", "writer")
    graph.add_edge("writer", END)

    return graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["writer"],
    )


__all__ = ["build_graph_with_checkpointer", "research_graph", "DB_PATH"]
