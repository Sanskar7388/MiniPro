"""LangGraph workflow builder with conditional edges, max-steps guard, and SqliteSaver."""

import sqlite3
from typing import Optional

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

from app.config import get_settings
from app.graph.nodes import ClaimNodes
from app.graph.state import ClaimState
from app.llm.gateway import LLMClient
from app.rag.retriever import HybridRetriever


def get_checkpointer(db_path: Optional[str] = None) -> SqliteSaver:
    """Create a SqliteSaver checkpointer for persistent HITL workflows."""
    path = db_path or get_settings().checkpoint_db_path
    conn = sqlite3.connect(path, check_same_thread=False)
    return SqliteSaver(conn)


def _route_after_doc_check(state: ClaimState) -> str:
    if state.get("step_count", 0) >= state.get("max_steps", 15):
        return "human_approval"
    return "policy_retriever"


def _route_after_fraud(state: ClaimState) -> str:
    if state.get("step_count", 0) >= state.get("max_steps", 15):
        return "human_approval"
    return "decision_drafter"


def build_claim_graph(
    retriever: HybridRetriever,
    llm_client: LLMClient,
    checkpointer: Optional[SqliteSaver] = None,
    interrupt_for_human: bool = True,
):
    """Compile the ClaimSense LangGraph state machine."""
    nodes = ClaimNodes(retriever=retriever, llm_client=llm_client)
    graph = StateGraph(ClaimState)

    graph.add_node("intake_parser", nodes.intake_parser)
    graph.add_node("document_check", nodes.document_check)
    graph.add_node("policy_retriever", nodes.policy_retriever)
    graph.add_node("coverage_checker", nodes.coverage_checker)
    graph.add_node("fraud_analyzer", nodes.fraud_analyzer)
    graph.add_node("decision_drafter", nodes.decision_drafter)
    graph.add_node("hallucination_verifier", nodes.hallucination_verifier)
    graph.add_node("human_approval", nodes.human_approval)
    graph.add_node("finalizer", nodes.finalizer)

    graph.set_entry_point("intake_parser")
    graph.add_edge("intake_parser", "document_check")
    graph.add_conditional_edges(
        "document_check",
        _route_after_doc_check,
        {"policy_retriever": "policy_retriever", "human_approval": "human_approval"},
    )
    graph.add_edge("policy_retriever", "coverage_checker")
    graph.add_edge("coverage_checker", "fraud_analyzer")
    graph.add_conditional_edges(
        "fraud_analyzer",
        _route_after_fraud,
        {"decision_drafter": "decision_drafter", "human_approval": "human_approval"},
    )
    graph.add_edge("decision_drafter", "hallucination_verifier")
    graph.add_edge("hallucination_verifier", "human_approval")
    graph.add_edge("human_approval", "finalizer")
    graph.add_edge("finalizer", END)

    interrupt_before = ["human_approval"] if interrupt_for_human else None
    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
