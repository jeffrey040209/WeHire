from app.prompts.recommendation import synthetic_example
from app.schemas.review import Recommendation, Strength

CITE = {"evidence_id": 1, "source_id": 1, "quote": "Built SQL reports."}


def test_strength_title_is_optional_for_older_results():
    assert Strength.model_validate({"explanation": "SQL work.", "citations": [CITE]}).title is None


def test_strength_title_is_a_plain_label():
    strength = Strength.model_validate({"title": "**End-to-end prototype on AWS**.", "explanation": "x", "citations": [CITE]})
    assert strength.title == "End-to-end prototype on AWS"
    assert Strength.model_validate({"title": " ** ", "explanation": "x", "citations": [CITE]}).title is None


def test_synthetic_example_carries_strength_titles():
    output = Recommendation.model_validate(synthetic_example())
    assert all(strength.title for strength in output.strengths)
