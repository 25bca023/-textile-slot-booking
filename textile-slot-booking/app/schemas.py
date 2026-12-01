from datetime import date, datetime
from pydantic import BaseModel, Field

class BookingCreate(BaseModel):
    start: datetime
    duration_minutes: int = Field(gt=0, le=1440)
    request_id: str = Field(min_length=1, max_length=120)

class BookingOut(BaseModel):
    id: int
    machine_id: int
    start_at: datetime
    end_at: datetime
    status: str
    model_config = {"from_attributes": True}

class SlotOut(BaseModel):
    start: datetime
    end: datetime

class AvailabilityOut(BaseModel):
    machine_id: int
    day: date
    timezone: str
    slots: list[SlotOut]
