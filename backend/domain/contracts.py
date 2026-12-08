"""Typed bag consignments, timed hatch windows and terminal acceptance."""
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Code = Annotated[str, Field(min_length=2, max_length=54, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")]


class StopRole(StrEnum):
    MIDDLE = "intermediate"
    TERMINAL = "terminal"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Booking(Input):
    code: Code
    trip: Code
    bay: Code
    middle_stop: Code
    terminal_stop: Code
    declared_bags: int = Field(ge=1, le=100)
    folio_ref: Code
    bag_tags: list[Code] = Field(min_length=1, max_length=100)


class HistoryInput(Input):
    sample_ref: Code
    bay: Code
    bag_count: int = Field(ge=1, le=100)
    seconds_at_risk: int = Field(ge=30, le=360, multiple_of=30)
    completed: bool


class HatchInput(Input):
    job_id: int = Field(gt=0)
    plate: Code
    bay: Code
    stop: Code
    opened_at: AwareDatetime
    sealed_at: AwareDatetime
    hatch_ref: Code
    checked_tags: list[Code] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def duration(self):
        if self.opened_at >= self.sealed_at:
            raise ValueError("Hatch chronology must end after it starts")
        return self


class ReceiptInput(Input):
    plate: Code
    bay: Code
    stop: Code
    accepted_at: AwareDatetime
    terminal_ref: Code
    carrier_plate: Code
    accepted_tags: list[Code] = Field(min_length=1, max_length=100)
