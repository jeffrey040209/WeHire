"""Actual event-driven screening StateGraph; worker jobs implement slow stage work."""
from langgraph.graph import StateGraph,START,END
from app.workflows.state import RecruitmentState


def build(nodes,saver):
    graph=StateGraph(RecruitmentState)
    graph.add_node("inspect",nodes["inspect"])
    graph.add_node("extract",nodes["extract"])
    graph.add_node("match",nodes["match"])
    graph.add_node("recommend",nodes["recommend"])
    graph.add_node("validate",nodes["validate"])
    graph.add_node("finished",nodes["finished"])
    graph.add_edge(START,"inspect")
    graph.add_conditional_edges("inspect",lambda state:state["route"],{
        "extract":"extract",
        "match":"match",
        "recommend":"recommend",
        "validate":"validate",
        "finished":"finished",
    })
    graph.add_edge("extract",END)
    graph.add_edge("match",END)
    graph.add_edge("recommend",END)
    graph.add_edge("validate",END)
    graph.add_edge("finished",END)
    return graph.compile(checkpointer=saver)
