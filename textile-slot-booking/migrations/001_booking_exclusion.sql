-- Run after SQLAlchemy has created the base tables, or translate into your migration tool.
CREATE EXTENSION IF NOT EXISTS btree_gist;
ALTER TABLE bookings
  ADD CONSTRAINT booking_no_buffered_overlap
  EXCLUDE USING gist (
    machine_id WITH =,
    tstzrange(occupied_start, occupied_end, '[)') WITH &&
  ) WHERE (status = 'confirmed');
