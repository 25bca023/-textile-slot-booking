from datetime import date, datetime, timezone
import pytest
from app.models import Booking, Holiday
from app.service import ConflictError, ValidationError

DAY = date(2026, 12, 2)  # Wednesday

def test_timezone_conversion_and_slot_generation(service):
    slots = service.availability(1, DAY, 60)
    assert slots[0][0].isoformat() == "2026-12-02T09:15:00+05:30"
    assert slots[0][1].astimezone(timezone.utc).isoformat() == "2026-12-02T04:45:00+00:00"

def test_overlapping_booking_is_rejected(service):
    service.create_booking(1, datetime.fromisoformat("2026-12-02T09:15:00+05:30"), 60, "job-1")
    with pytest.raises(ConflictError, match="unavailable"):
        service.create_booking(1, datetime.fromisoformat("2026-12-02T09:45:00+05:30"), 60, "job-2")

def test_buffer_prevents_nearby_booking(service):
    service.create_booking(1, datetime.fromisoformat("2026-12-02T09:15:00+05:30"), 60, "job-1")
    with pytest.raises(ConflictError):
        service.create_booking(1, datetime.fromisoformat("2026-12-02T10:30:00+05:30"), 60, "job-2")

def test_adjacent_boundary_allowed_when_no_buffer(session):
    from app.service import SlotBookingService
    svc = SlotBookingService(session, buffer_before_minutes=0, buffer_after_minutes=0)
    svc.create_booking(1, datetime.fromisoformat("2026-12-02T09:00:00+05:30"), 60, "job-1")
    booking = svc.create_booking(1, datetime.fromisoformat("2026-12-02T10:00:00+05:30"), 60, "job-2")
    assert booking.start_at.replace(tzinfo=timezone.utc).isoformat() == "2026-12-02T04:30:00+00:00"

def test_holiday_returns_no_slots(service, session):
    session.add(Holiday(day=DAY, description="Diwali"))
    session.commit()
    assert service.availability(1, DAY, 60) == []

def test_buffer_must_fit_inside_working_hours(service):
    with pytest.raises(ConflictError):
        service.create_booking(1, datetime.fromisoformat("2026-12-02T16:15:00+05:30"), 45, "late")

def test_naive_datetime_rejected(service):
    with pytest.raises(ValidationError, match="timezone offset"):
        service.create_booking(1, datetime(2026, 12, 2, 9), 30, "naive")

def test_same_request_is_idempotent(service):
    start = datetime.fromisoformat("2026-12-02T09:15:00+05:30")
    first = service.create_booking(1, start, 60, "retry-1")
    second = service.create_booking(1, start, 60, "retry-1")
    assert first.id == second.id
