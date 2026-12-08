"""Deterministic rubric arithmetic. Every new rating is 0-4; legacy "unknown" rows stay unresolved."""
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
            points=(criterion.weight*Decimal(rating.rating)/Decimal(4)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
            earned+=points;assessed+=criterion.weight
        else:unresolved+=criterion.weight
        rows.append({**criterion.model_dump(mode="json"),**rating.model_dump(mode="json"),
            "points":format(points,".2f") if points is not None else None})
    # Legacy unknown criteria (stored before every criterion was rated) still prevent a final result.
    complete=all(r.state=="assessed" for r in output.criteria)
    return {"status":"complete" if complete else "partial","earned_points":format(earned,".2f"),
        "assessed_weight":format(assessed,".2f"),"unresolved_weight":format(unresolved,".2f"),
        "final_total":format(earned,".2f") if complete else None,"criteria":rows}
