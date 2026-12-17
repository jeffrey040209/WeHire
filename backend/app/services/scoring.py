"""Deterministic rubric arithmetic. Ratings are 0-4 in half steps; legacy "unknown" rows stay unresolved."""
from decimal import Decimal, ROUND_HALF_UP
from app.schemas.matching import validate_support


def calculate(snapshot, output):
    validate_support(output,snapshot)
    ratings={r.criterion_id:r for r in output.criteria}
    earned=Decimal(0);assessed=Decimal(0);unresolved=Decimal(0);rows=[]
    for criterion in snapshot.criteria:
        rating=ratings[criterion.criterion_id]
        points=None
        if rating.state=="assessed":
            points=(criterion.weight*Decimal(str(rating.rating))/Decimal(4)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
            earned+=points;assessed+=criterion.weight
        else:unresolved+=criterion.weight
        rows.append({**criterion.model_dump(mode="json"),**rating.model_dump(mode="json"),
            "points":format(points,".2f") if points is not None else None})
    # Legacy unknown criteria (stored before every criterion was rated) still prevent a final result.
    complete=all(r.state=="assessed" for r in output.criteria)
    return {"status":"complete" if complete else "partial","earned_points":format(earned,".2f"),
        "assessed_weight":format(assessed,".2f"),"unresolved_weight":format(unresolved,".2f"),
        "final_total":format(earned,".2f") if complete else None,"criteria":rows}


def rating_meaning(anchors, rating):
    """The approved anchor for a whole rating; for a half rating (x.5), anchor x in full plus part of
    anchor x+1. Half levels are this fixed rule, never separately generated text."""
    if rating is None:
        return None
    text = {anchor.get("rating"): anchor.get("description") for anchor in anchors or []}
    if rating in text:
        return text[rating]
    low = int(rating)
    if rating - low == 0.5 and low in text and low + 1 in text:
        return f"Meets level {low}: {text[low]} Partly level {low + 1}: {text[low + 1]}"
    return None
