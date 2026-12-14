"""Explicit custom DISC mapping and exact rational scoring; no model involvement."""
import json
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from app.schemas.disc import DiscSubmissionInput

FACTORS = ("D", "I", "S", "C")
NAMES = {"D": "Dominance", "I": "Influence", "S": "Steadiness", "C": "Compliance"}


@lru_cache(maxsize=1)
def mapping():
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "disc_mapping.json").read_text())


def calculate(answers, questionnaire, key=None):
    key = key or mapping()
    validated = DiscSubmissionInput.model_validate({"questionnaire_id": questionnaire["questionnaire_id"], "answers": answers})
    if questionnaire["questionnaire_id"] != key["questionnaire_id"]:
        raise ValueError("DISC questionnaire mapping mismatch")
    groups = {item["group"]: item["statements"] for item in questionnaire["groups"]}
    if len(groups) != 28 or len(key["groups"]) != 28:
        raise ValueError("DISC mapping must contain 28 groups")
    lookup = {}
    counts = {factor: {"most": 0, "least": 0, "opportunities": 0} for factor in FACTORS}
    for group in key["groups"]:
        statements = group["statements"]
        if group["group"] in lookup or len(statements) != 4 or [item["text"] for item in statements] != groups.get(group["group"]):
            raise ValueError("DISC statement mapping mismatch")
        lookup[group["group"]] = [item["factor"] for item in statements]
        if any(factor not in FACTORS for factor in lookup[group["group"]]):
            raise ValueError("Invalid DISC factor")
        # Forced choice is only fair when every group offers each factor exactly once.
        if sorted(lookup[group["group"]]) != sorted(FACTORS):
            raise ValueError("Each DISC group must map one statement to each factor")
        for factor in lookup[group["group"]]:
            counts[factor]["opportunities"] += 1
    for answer in validated.answers:
        counts[lookup[answer.group][answer.most_like]]["most"] += 1
        counts[lookup[answer.group][answer.least_like]]["least"] += 1
    if any(not counts[factor]["opportunities"] for factor in FACTORS):
        raise ValueError("Each DISC factor needs mapped statements")
    # Net preference per opportunity is in [-1,1]; shifting gives nonnegative weights.
    weights = {factor: Fraction(counts[factor]["opportunities"] + counts[factor]["most"] - counts[factor]["least"],
        2 * counts[factor]["opportunities"]) for factor in FACTORS}
    total = sum(weights.values())
    shares = {factor: weights[factor] / total * 10000 for factor in FACTORS}
    units = {factor: shares[factor].numerator // shares[factor].denominator for factor in FACTORS}
    # Largest-remainder rounding guarantees exactly 100.00%, including ties.
    remainder = 10000 - sum(units.values())
    for factor in sorted(FACTORS, key=lambda f: (-(shares[f] - units[f]), FACTORS.index(f)))[:remainder]:
        units[factor] += 1
    ranks = [[factor for factor in FACTORS if weights[factor] == weight] for weight in sorted(set(weights.values()), reverse=True)]
    return {"method_id": key["method_id"], "custom_method": True, "validated": False,
        "factors": [{"factor":factor,"name":NAMES[factor],**counts[factor],
            "net":counts[factor]["most"]-counts[factor]["least"],
            "percentage":f"{units[factor]//100}.{units[factor]%100:02d}"} for factor in FACTORS],
        "rank_groups": ranks, "balanced": len(ranks) == 1,
        "interpretation": "Relative preference shares under a custom assumption-based method; not percentiles, ability scores, or proof of job suitability."}
