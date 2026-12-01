# Textile Slot Booking Service

A timezone-aware machine-slot booking API for a textile manufacturing unit in Surat, Gujarat. It generates availability from machine working hours, holidays, booking duration and setup/cleanup buffers, and rejects overlapping bookings.

## Design note

- **Machine** stores the resource being booked.
- **Working hours** are configured per machine and weekday in local wall-clock time.
- **Holiday** is a date-wide or machine-specific closure.
- **Booking** stores UTC instants for the actual work interval and its buffered occupancy interval.
- **Policy** supplies slot duration, slot step, pre-buffer, post-buffer and IANA timezone (default `Asia/Kolkata`).

All intervals use half-open semantics `[start, end)`: adjacent bookings are allowed when no buffer causes overlap. Candidate slots are generated in the machine's local timezone, then converted to UTC for persistence and comparison. Holidays suppress the entire local date. Both actual work and buffers must fit inside working hours. A booking is checked and inserted in one database transaction. For PostgreSQL, a GiST exclusion constraint on machine plus buffered `tstzrange` is the final concurrency-safe guard; application checks provide readable conflict errors.

### Capacity / 10× design estimate (one-page summary)

This service is stateless at the API layer and can be horizontally scaled behind a load balancer. PostgreSQL is the source of truth. Availability reads can be served by indexed range queries; booking writes are short transactions. The PostgreSQL exclusion constraint prevents races even when multiple API instances receive the same request.

**Illustrative sizing assumptions** (replace with measured production traffic): 10× peak of 100 requests/second, 20% writes (20 booking writes/s), 80% availability reads (80 reads/s), 8-hour operating day, 20 machines, 15-minute slot step. This yields 576,000 API requests per 8-hour day at peak sustained rate, including 115,200 booking-write attempts if the peak persisted all day. This is a deliberately conservative stress envelope, not a benchmark claim.

- Start with 2–4 API replicas (2 vCPU / 2–4 GiB each), autoscale on CPU and request latency.
- PostgreSQL: 4 vCPU / 16 GiB RAM, SSD-backed storage, connection pooling (e.g. PgBouncer), automated backups and point-in-time recovery.
- Index bookings by `(machine_id, start_at)` and `(machine_id, occupied_start, occupied_end)`; use the GiST exclusion constraint for correctness.
- Cache machine schedules and holiday calendars briefly; never cache booking conflict decisions as authoritative.
- Keep availability queries bounded to a date range and paginate machine lists. Monitor p95/p99 latency, DB pool saturation, lock waits, conflict rate and replica lag.
- Load-test at 10× expected peak with realistic machine/date distributions before production sizing. Actual capacity depends on database hardware, query plans, contention and slot density.

## Requirements

- Python 3.11+
- PostgreSQL 14+ for production (SQLite is supported for local development/tests)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
# PostgreSQL driver for production: pip install -r requirements-postgres.txt
cp .env.example .env               # optional; defaults to local SQLite
```

For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/textile_slots` and run the SQL in `migrations/001_booking_exclusion.sql` after creating the tables. The migration enables `btree_gist` and adds the concurrency-safe exclusion constraint.

## Run

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the interactive API. The service creates tables automatically for the demo; use managed migrations in production.

## Tests

```bash
pytest -q
```

Tests cover overlapping bookings, adjacent boundaries, buffer conflicts, holidays, working-hour boundaries and timezone conversion.

## API quick start

Create a machine and schedule using the API's initial seed helper in `app/main.py` or insert records through the SQLAlchemy models. Endpoints:

- `GET /health`
- `GET /machines/{machine_id}/availability?day=2026-12-02&duration_minutes=60`
- `POST /machines/{machine_id}/bookings`

Example booking body:

```json
{
  "start": "2026-12-02T09:00:00+05:30",
  "duration_minutes": 60,
  "request_id": "order-123-machine-1"
}
```

A conflict returns HTTP 409 with a clear message. The same `request_id` is idempotent for a given machine and request payload.
