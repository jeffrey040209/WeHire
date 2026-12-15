from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field

class StartScreening(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_ids: list[Annotated[int, Field(gt=0, strict=True)]] = Field(min_length=1, max_length=20)
