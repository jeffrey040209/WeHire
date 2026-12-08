"""Describe uploaded DISC report results without inferring candidate suitability."""
from app.agents.assessment_common import interpret


def run(context,snapshot,images,reported_provider,*,provider=None):
    if snapshot.kind!="disc":raise ValueError("Assessment kind mismatch")
    return interpret(context,snapshot,images,reported_provider,provider=provider)
