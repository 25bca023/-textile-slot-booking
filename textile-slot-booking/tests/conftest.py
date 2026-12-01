import pytest
from datetime import time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base
from app.models import Machine, WorkingHours
from app.service import SlotBookingService

@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        machine = Machine(id=1, name="Loom-01", active=True)
        db.add(machine)
        db.flush()
        for weekday in range(7):
            db.add(WorkingHours(machine_id=1, weekday=weekday, opens_at=time(9), closes_at=time(17)))
        db.commit()
        yield db
    engine.dispose()

@pytest.fixture
def service(session):
    return SlotBookingService(session, buffer_before_minutes=10, buffer_after_minutes=10)
