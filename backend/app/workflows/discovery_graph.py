"""Independent event-driven LangGraph; durable state/jobs live in discovery tables.

Each invocation dispatches a short transaction. Waiting never holds a worker; completion/failure
invokes the graph again under the stable target-vacancy lock. No provider work runs in graph nodes.
"""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END


class DiscoveryState(TypedDict):
    run_id: int
    route: str


def build(nodes):
    graph = StateGraph(DiscoveryState)
    graph.add_node("inspect", nodes["inspect"])
    for name in ("retrieve", "evaluate", "finish", "wait"):
        graph.add_node(name, nodes[name]); graph.add_edge(name, END)
    graph.add_edge(START, "inspect")
    graph.add_conditional_edges("inspect", lambda state: state["route"],
        {name: name for name in ("retrieve", "evaluate", "finish", "wait")})
    return graph.compile()
