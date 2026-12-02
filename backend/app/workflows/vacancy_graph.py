"""Actual event-driven vacancy StateGraph; worker jobs implement slow stage work."""
from langgraph.graph import StateGraph,START,END
from app.workflows.state import RecruitmentState


def build(nodes,saver):
    graph=StateGraph(RecruitmentState)
    graph.add_node("inspect",nodes["inspect"])
    graph.add_node("scorecard",nodes["scorecard"])
    graph.add_node("questions",nodes["questions"])
    graph.add_node("waiting",nodes["waiting"])
    graph.add_edge(START,"inspect")
    graph.add_conditional_edges("inspect",lambda state:state["route"],{
        "scorecard":"scorecard",
        "questions":"questions",
        "waiting":"waiting",
    })
    graph.add_edge("scorecard",END)
    graph.add_edge("questions",END)
    graph.add_edge("waiting",END)
    return graph.compile(checkpointer=saver)
