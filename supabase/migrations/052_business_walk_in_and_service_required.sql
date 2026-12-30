-- Walk-in policy and service-required booking toggle on businesses.
-- Nullable so legacy rows stay valid. Safe to re-run. Does not backfill names.

ALTER TABLE public.businesses
  ADD COLUMN IF NOT EXISTS walk_in_policy TEXT,
  ADD COLUMN IF NOT EXISTS walk_in_note TEXT,
  ADD COLUMN IF NOT EXISTS service_required BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS default_appointment_minutes INTEGER NOT NULL DEFAULT 30;

COMMENT ON COLUMN public.businesses.walk_in_policy IS
  'Walk-in policy: yes, no, or sometimes. NULL means not configured.';
COMMENT ON COLUMN public.businesses.walk_in_note IS
  'Optional note for walk-in policy, typically used with sometimes.';
COMMENT ON COLUMN public.businesses.service_required IS
  'When true and the business has services, callers must choose a service before booking.';
COMMENT ON COLUMN public.businesses.default_appointment_minutes IS
  'Default appointment length in minutes when no service is selected.';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'businesses_walk_in_policy_check'
      AND conrelid = 'public.businesses'::regclass
  ) THEN
    ALTER TABLE public.businesses
      ADD CONSTRAINT businesses_walk_in_policy_check
      CHECK (
        walk_in_policy IS NULL
        OR walk_in_policy IN ('yes', 'no', 'sometimes')
      );
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'businesses_default_appointment_minutes_check'
      AND conrelid = 'public.businesses'::regclass
  ) THEN
    ALTER TABLE public.businesses
      ADD CONSTRAINT businesses_default_appointment_minutes_check
      CHECK (
        default_appointment_minutes >= 5
        AND default_appointment_minutes <= 480
      );
  END IF;
END $$;
