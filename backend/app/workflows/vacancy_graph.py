"""Durable vacancy preparation and optional drafting/research stages."""
from langgraph.graph import StateGraph, START, END
from app.workflows.state import RecruitmentState


def build(nodes, saver):
    graph = StateGraph(RecruitmentState)
    graph.add_node("inspect", nodes["inspect"])
    routes = {name: name for name in ("vacancy_draft", "salary", "scorecard", "questions", "interview", "waiting") if name in nodes}
    for name in routes:
        graph.add_node(name, nodes[name])
        graph.add_edge(name, END)
    graph.add_edge(START, "inspect")
    graph.add_conditional_edges("inspect", lambda state: state["route"], routes)
    return graph.compile(checkpointer=saver)
