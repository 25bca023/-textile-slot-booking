from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Booking, Holiday, Machine, WorkingHours

class BookingError(Exception):
    status_code = 400

class NotFoundError(BookingError):
    status_code = 404

class ConflictError(BookingError):
    status_code = 409

class ValidationError(BookingError):
    status_code = 422

class SlotBookingService:
    def __init__(self, session: Session, timezone_name: str = "Asia/Kolkata", slot_step_minutes: int = 15,
                 buffer_before_minutes: int = 10, buffer_after_minutes: int = 10):
        self.session = session
        self.zone = ZoneInfo(timezone_name)
        self.timezone_name = timezone_name
        self.step = timedelta(minutes=slot_step_minutes)
        self.before = timedelta(minutes=buffer_before_minutes)
        self.after = timedelta(minutes=buffer_after_minutes)
        if slot_step_minutes <= 0 or buffer_before_minutes < 0 or buffer_after_minutes < 0:
            raise ValueError("Slot step must be positive and buffers cannot be negative")

    @staticmethod
    def _utc(value: datetime) -> datetime:
        return value.astimezone(timezone.utc)

    def _machine_and_hours(self, machine_id: int, day: date):
        machine = self.session.get(Machine, machine_id)
        if machine is None or not machine.active:
            raise NotFoundError(f"Active machine {machine_id} was not found")
        holiday = self.session.scalar(select(Holiday).where(
            Holiday.day == day, (Holiday.machine_id.is_(None) | (Holiday.machine_id == machine_id))))
        if holiday:
            return machine, None
        hours = self.session.scalar(select(WorkingHours).where(
            WorkingHours.machine_id == machine_id, WorkingHours.weekday == day.weekday()))
        return machine, hours

    def availability(self, machine_id: int, day: date, duration_minutes: int) -> list[tuple[datetime, datetime]]:
        if duration_minutes <= 0:
            raise ValidationError("duration_minutes must be greater than zero")
        _, hours = self._machine_and_hours(machine_id, day)
        if hours is None:
            return []
        if hours.closes_at <= hours.opens_at:
            raise ValidationError("Working hours must start before they close; overnight shifts are not supported")
        local_open = datetime.combine(day, hours.opens_at, self.zone)
        local_close = datetime.combine(day, hours.closes_at, self.zone)
        duration = timedelta(minutes=duration_minutes)
        candidates = []
        cursor = local_open
        while cursor + duration <= local_close:
            end = cursor + duration
            occupied_start, occupied_end = self._utc(cursor - self.before), self._utc(end + self.after)
            conflicts = self.session.scalars(select(Booking).where(
                Booking.machine_id == machine_id, Booking.status == "confirmed",
                Booking.occupied_start < occupied_end, Booking.occupied_end > occupied_start)).all()
            if not conflicts and cursor - self.before >= local_open and end + self.after <= local_close:
                candidates.append((cursor, end))
            cursor += self.step
        return candidates

    def create_booking(self, machine_id: int, start: datetime, duration_minutes: int, request_id: str) -> Booking:
        if start.tzinfo is None or start.utcoffset() is None:
            raise ValidationError("start must include a timezone offset, for example +05:30")
        if duration_minutes <= 0:
            raise ValidationError("duration_minutes must be greater than zero")
        existing = self.session.scalar(select(Booking).where(
            Booking.machine_id == machine_id, Booking.request_id == request_id))
        end = start + timedelta(minutes=duration_minutes)
        if existing:
            stored_start = existing.start_at.replace(tzinfo=timezone.utc) if existing.start_at.tzinfo is None else existing.start_at
            stored_end = existing.end_at.replace(tzinfo=timezone.utc) if existing.end_at.tzinfo is None else existing.end_at
            if stored_start == self._utc(start) and stored_end == self._utc(end):
                return existing
            raise ConflictError("request_id was already used for a different booking")
        local_start, local_end = start.astimezone(self.zone), end.astimezone(self.zone)
        if local_start.date() != local_end.date():
            raise ValidationError("Bookings must start and finish on the same local working day")
        available = self.availability(machine_id, local_start.date(), duration_minutes)
        if not any(s == local_start and e == local_end for s, e in available):
            raise ConflictError("Requested slot is unavailable: outside working hours, holiday, buffer restriction, or booking conflict")
        booking = Booking(machine_id=machine_id, start_at=self._utc(start), end_at=self._utc(end),
                          occupied_start=self._utc(start - self.before), occupied_end=self._utc(end + self.after),
                          request_id=request_id, status="confirmed")
        try:
            self.session.add(booking)
            self.session.commit()
            self.session.refresh(booking)
            return booking
        except Exception as exc:
            self.session.rollback()
            # PostgreSQL exclusion/unique violations are the authoritative race guard.
            raise ConflictError("Booking conflicts with another request; refresh availability and choose another slot") from exc
