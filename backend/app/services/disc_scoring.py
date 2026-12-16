"""Explicit DISC keys and exact rational scoring; no model involvement."""
import json
import math
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from app.schemas.disc import DiscSubmissionInput

FACTORS = ("D", "I", "S", "C")
CHOICES = FACTORS + ("N",)
GRAPHS = ("most", "least", "difference")
NAMES = {"D": "Dominance", "I": "Influence", "S": "Steadiness", "C": "Compliance"}
DATA = Path(__file__).resolve().parents[1] / "data"


@lru_cache(maxsize=1)
def mapping():
    return json.loads((DATA / "disc_mapping.json").read_text())


def calculate(answers, questionnaire, key=None):
    key = key or mapping()
    validated = DiscSubmissionInput.model_validate({"questionnaire_id": questionnaire["questionnaire_id"], "answers": answers})
    if questionnaire["questionnaire_id"] != key["questionnaire_id"]:
        raise ValueError("DISC questionnaire mapping mismatch")
    groups = {item["group"]: item["statements"] for item in questionnaire["groups"]}
    if len(groups) != 28 or len(key["groups"]) != 28:
        raise ValueError("DISC mapping must contain 28 groups")
    return classic(validated, groups, key)


def position(anchors, raw):
    """Linear interpolation between the norm chart's printed values (0 = chart floor, 7 = top)."""
    points = sorted((int(r), Fraction(str(p))) for r, p in anchors)
    if not points[0][0] <= raw <= points[-1][0]:
        raise ValueError("DISC count outside the norm table")
    for (r0, p0), (r1, p1) in zip(points, points[1:]):
        if r0 <= raw <= r1:
            return p0 + (p1 - p0) * (raw - r0) / (r1 - r0)
    return points[0][1]


def level(value):
    """Band k covers positions above k-1 up to k, so a value on a boundary sits in the band below."""
    return max(1, min(7, math.ceil(value)))


def two_places(value):
    units = math.floor(value * 100 + Fraction(1, 2))
    return f"{units // 100}.{units % 100:02d}"


def classic(validated, groups, key):
    """Separate Most and Least keys (N is not scored), with per-factor norm levels for each graph."""
    lookup, opportunities = {}, {"most": dict.fromkeys(CHOICES, 0), "least": dict.fromkeys(CHOICES, 0)}
    for group in key["groups"]:
        statements = group["statements"]
        if group["group"] in lookup or len(statements) != 4 or [item["text"] for item in statements] != groups.get(group["group"]):
            raise ValueError("DISC statement mapping mismatch")
        if any(item[column] not in CHOICES for item in statements for column in ("most", "least")):
            raise ValueError("Invalid DISC factor")
        lookup[group["group"]] = statements
        for item in statements:
            opportunities["most"][item["most"]] += 1
            opportunities["least"][item["least"]] += 1
    norms = key["norms"]
    for factor in FACTORS:
        # The chart's full range must equal the number of statements that can score for the factor.
        top = {graph: max(int(r) for r, _ in norms[graph][factor]) for graph in GRAPHS}
        floor = min(int(r) for r, _ in norms["difference"][factor])
        if (top["most"], top["least"], top["difference"], floor) != (opportunities["most"][factor],
                opportunities["least"][factor], opportunities["most"][factor], -opportunities["least"][factor]):
            raise ValueError("DISC norm table does not match the key")
    counts = {"most": dict.fromkeys(CHOICES, 0), "least": dict.fromkeys(CHOICES, 0)}
    for answer in validated.answers:
        counts["most"][lookup[answer.group][answer.most_like]["most"]] += 1
        counts["least"][lookup[answer.group][answer.least_like]["least"]] += 1
    raw = {"most": counts["most"], "least": counts["least"],
        "difference": {factor: counts["most"][factor] - counts["least"][factor] for factor in FACTORS}}
    positions = {graph: {factor: position(norms[graph][factor], raw[graph][factor]) for factor in FACTORS} for graph in GRAPHS}
    overall = positions["difference"]
    ranks = [[factor for factor in FACTORS if overall[factor] == value] for value in sorted(set(overall.values()), reverse=True)]
    return {"method_id": key["method_id"], "method": "classic", "custom_method": True, "validated": False,
        "counts": counts,
        "graphs": {graph: [{"factor": factor, "name": NAMES[factor], "raw": raw[graph][factor],
            "position": two_places(positions[graph][factor]), "level": level(positions[graph][factor])}
            for factor in FACTORS] for graph in GRAPHS},
        "factors": [{"factor": factor, "name": NAMES[factor], "most": counts["most"][factor], "least": counts["least"][factor],
            "net": raw["difference"][factor], "most_opportunities": opportunities["most"][factor],
            "least_opportunities": opportunities["least"][factor], "level": level(overall[factor]),
            "position": two_places(overall[factor])} for factor in FACTORS],
        "high_factors": [factor for group in ranks for factor in group if level(overall[factor]) > 4],
        "rank_groups": ranks, "balanced": len(ranks) == 1,
        "interpretation": "Levels 1-7 against provisional norm tables, where 4 is the midline; the overall graph (Most minus Least) is the profile. Not percentiles, ability scores, or proof of job suitability."}
