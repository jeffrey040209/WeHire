"""Independent assessment interpretation status; no edge into screening or recommendations."""
from langgraph.graph import StateGraph,START,END
from app.workflows.state import RecruitmentState

def build(nodes,saver):
    graph=StateGraph(RecruitmentState)
    graph.add_node("inspect",nodes["inspect"])
    graph.add_node("finished",nodes["finished"])
    graph.add_edge(START,"inspect")
    graph.add_edge("inspect","finished")
    graph.add_edge("finished",END)
    return graph.compile(checkpointer=saver)
