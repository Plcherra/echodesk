-- Scheduled Apple plan changes (downgrade / crossgrade at next renewal).
-- Immediate upgrades still rewrite apple_product_id and user_plans at once.
-- These columns stay null when no change is pending.

ALTER TABLE public.subscriptions
  ADD COLUMN IF NOT EXISTS apple_pending_product_id TEXT,
  ADD COLUMN IF NOT EXISTS apple_pending_effective_at TIMESTAMPTZ;
