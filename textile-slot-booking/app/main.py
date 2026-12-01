from datetime import date
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy.orm import Session
from .database import Base, engine, get_session
from .models import Machine, WorkingHours
from .schemas import AvailabilityOut, BookingCreate, BookingOut, SlotOut
from .service import BookingError, SlotBookingService

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Textile Machine Slot Booking", version="1.0.0")

@app.on_event("startup")
def seed_demo_machine():
    with Session(engine) as session:
        if session.get(Machine, 1) is None:
            machine = Machine(id=1, name="Loom-01", active=True)
            session.add(machine)
            session.flush()
            for weekday in range(5):
                session.add(WorkingHours(machine_id=machine.id, weekday=weekday,
                                         opens_at=__import__('datetime').time(9, 0),
                                         closes_at=__import__('datetime').time(18, 0)))
            session.commit()

def service(session: Session = Depends(get_session)):
    return SlotBookingService(session)

@app.exception_handler(BookingError)
def booking_error_handler(request, exc: BookingError):
    return __import__('fastapi').responses.JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/machines/{machine_id}/availability", response_model=AvailabilityOut)
def get_availability(machine_id: int, day: date = Query(...), duration_minutes: int = Query(60, gt=0, le=1440),
                    svc: SlotBookingService = Depends(service)):
    slots = svc.availability(machine_id, day, duration_minutes)
    return AvailabilityOut(machine_id=machine_id, day=day, timezone=svc.timezone_name,
                           slots=[SlotOut(start=s, end=e) for s, e in slots])

@app.post("/machines/{machine_id}/bookings", response_model=BookingOut, status_code=201)
def create_booking(machine_id: int, payload: BookingCreate, svc: SlotBookingService = Depends(service)):
    return svc.create_booking(machine_id, payload.start, payload.duration_minutes, payload.request_id)
