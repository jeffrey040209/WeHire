"""Execute the real graph routing without providers or domain mutations."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from app.workflows import vacancy_graph, screening_graph, assessment_graph


@pytest.mark.parametrize(
    "module,routes",
    [
        (
            vacancy_graph,
            (
                "vacancy_draft",
                "salary",
                "scorecard",
                "questions",
                "interview",
                "waiting",
            ),
        ),
        (screening_graph, ("extract", "match", "recommend", "validate", "finished")),
    ],
)
def test_each_route_dispatches_exactly_one_stage_and_persists_reference_state(
    module, routes
):
    saver = InMemorySaver()
    for index, route in enumerate(routes):
        visited = []

        def inspect(state):
            visited.append("inspect")
            return {"route": route}

        def node(name):
            def execute(state):
                visited.append(name)
                return {
                    "status": (
                        "ready" if name in {"waiting", "finished"} else "processing"
                    ),
                    "job_id": 100 + index,
                }

            return execute

        nodes = {"inspect": inspect, **{name: node(name) for name in routes}}
        config = {"configurable": {"thread_id": str(index)}}
        graph = module.build(nodes, saver)
        state = graph.invoke({"run_id": index + 1, "screening_result_id": 12}, config)
        assert visited == ["inspect", route]
        assert state["run_id"] == index + 1 and state["screening_result_id"] == 12
        # A freshly compiled graph reads the checkpoint without re-running a stage.
        rebuilt = module.build(nodes, saver)
        saved = rebuilt.get_state(config)
        assert saved.next == () and saved.values == state
        assert visited == ["inspect", route]


def test_assessment_graph_has_no_screening_or_recommendation_dispatch():
    visited = []

    def node(name):
        def execute(state):
            visited.append(name)
            return {"status": "ready"} if name == "finished" else {}

        return execute

    graph = assessment_graph.build(
        {"inspect": node("inspect"), "finished": node("finished")}, InMemorySaver()
    )
    result = graph.invoke({"run_id": 1}, {"configurable": {"thread_id": "assessment"}})
    assert visited == ["inspect", "finished"] and result["status"] == "ready"
