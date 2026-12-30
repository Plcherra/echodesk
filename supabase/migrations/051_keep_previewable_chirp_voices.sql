-- Keep receptionists on Chirp 3 HD voices that have a working in-app preview.
-- Current previewable set: Aoede, Kore, Leda, Zephyr, Charon, Orus, Puck, Fenrir.
-- Idempotent: already-correct rows are skipped. Cloned voices and custom
-- (non-Neural2, non-Chirp, non-legacy-preset) voices stay untouched.
-- Safe to re-run after 050.

UPDATE public.receptionists
SET
  voice_preset_key = mapped.chirp_preset_key,
  voice_id = mapped.chirp_voice_id
FROM (
  SELECT
    r.id,
    CASE
      WHEN r.voice_id = 'en-US-Chirp3-HD-Aoede' THEN 'chirp_hd_aoede'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Kore' THEN 'chirp_hd_kore'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Leda' THEN 'chirp_hd_leda'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Zephyr' THEN 'chirp_hd_zephyr'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Charon' THEN 'chirp_hd_charon'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Orus' THEN 'chirp_hd_orus'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Puck' THEN 'chirp_hd_puck'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Fenrir' THEN 'chirp_hd_fenrir'
      WHEN r.voice_id = 'en-US-Neural2-A' THEN 'chirp_hd_fenrir'
      WHEN r.voice_id = 'en-US-Neural2-D' THEN 'chirp_hd_puck'
      WHEN r.voice_id = 'en-US-Neural2-I' THEN 'chirp_hd_orus'
      WHEN r.voice_id = 'en-US-Neural2-J' THEN 'chirp_hd_charon'
      WHEN r.voice_id = 'en-US-Neural2-C' THEN 'chirp_hd_kore'
      WHEN r.voice_id = 'en-US-Neural2-E' THEN 'chirp_hd_leda'
      WHEN r.voice_id = 'en-US-Neural2-F' THEN 'chirp_hd_aoede'
      WHEN r.voice_id = 'en-US-Neural2-G' THEN 'chirp_hd_zephyr'
      WHEN r.voice_id = 'en-US-Neural2-H' THEN 'chirp_hd_leda'
      WHEN r.voice_id ILIKE '%Neural2%' AND r.voice_id ILIKE '%-A' THEN 'chirp_hd_charon'
      WHEN r.voice_id ILIKE '%Neural2%' AND r.voice_id ILIKE '%-D' THEN 'chirp_hd_charon'
      WHEN r.voice_id ILIKE '%Neural2%' AND r.voice_id ILIKE '%-I' THEN 'chirp_hd_charon'
      WHEN r.voice_id ILIKE '%Neural2%' AND r.voice_id ILIKE '%-J' THEN 'chirp_hd_charon'
      WHEN r.voice_id ILIKE '%Neural2%' THEN 'chirp_hd_kore'
      WHEN r.voice_preset_key IN ('chirp_hd_aoede', 'friendly_warm') THEN 'chirp_hd_aoede'
      WHEN r.voice_preset_key IN ('chirp_hd_kore', 'professional_calm') THEN 'chirp_hd_kore'
      WHEN r.voice_preset_key = 'chirp_hd_leda' THEN 'chirp_hd_leda'
      WHEN r.voice_preset_key = 'chirp_hd_zephyr' THEN 'chirp_hd_zephyr'
      WHEN r.voice_preset_key IN ('chirp_hd_charon', 'premium_concierge') THEN 'chirp_hd_charon'
      WHEN r.voice_preset_key = 'chirp_hd_orus' THEN 'chirp_hd_orus'
      WHEN r.voice_preset_key IN ('chirp_hd_puck', 'energetic_upbeat') THEN 'chirp_hd_puck'
      WHEN r.voice_preset_key IN ('chirp_hd_fenrir', 'confident_clear') THEN 'chirp_hd_fenrir'
      WHEN r.voice_id LIKE 'en-US-Chirp3-HD-%' THEN 'chirp_hd_kore'
      ELSE NULL
    END AS chirp_preset_key,
    CASE
      WHEN r.voice_id = 'en-US-Chirp3-HD-Aoede' THEN 'en-US-Chirp3-HD-Aoede'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Kore' THEN 'en-US-Chirp3-HD-Kore'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Leda' THEN 'en-US-Chirp3-HD-Leda'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Zephyr' THEN 'en-US-Chirp3-HD-Zephyr'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Charon' THEN 'en-US-Chirp3-HD-Charon'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Orus' THEN 'en-US-Chirp3-HD-Orus'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Puck' THEN 'en-US-Chirp3-HD-Puck'
      WHEN r.voice_id = 'en-US-Chirp3-HD-Fenrir' THEN 'en-US-Chirp3-HD-Fenrir'
      WHEN r.voice_id = 'en-US-Neural2-A' THEN 'en-US-Chirp3-HD-Fenrir'
      WHEN r.voice_id = 'en-US-Neural2-D' THEN 'en-US-Chirp3-HD-Puck'
      WHEN r.voice_id = 'en-US-Neural2-I' THEN 'en-US-Chirp3-HD-Orus'
      WHEN r.voice_id = 'en-US-Neural2-J' THEN 'en-US-Chirp3-HD-Charon'
      WHEN r.voice_id = 'en-US-Neural2-C' THEN 'en-US-Chirp3-HD-Kore'
      WHEN r.voice_id = 'en-US-Neural2-E' THEN 'en-US-Chirp3-HD-Leda'
      WHEN r.voice_id = 'en-US-Neural2-F' THEN 'en-US-Chirp3-HD-Aoede'
      WHEN r.voice_id = 'en-US-Neural2-G' THEN 'en-US-Chirp3-HD-Zephyr'
      WHEN r.voice_id = 'en-US-Neural2-H' THEN 'en-US-Chirp3-HD-Leda'
      WHEN r.voice_id ILIKE '%Neural2%' AND (
        r.voice_id ILIKE '%-A' OR r.voice_id ILIKE '%-D' OR r.voice_id ILIKE '%-I' OR r.voice_id ILIKE '%-J'
      ) THEN 'en-US-Chirp3-HD-Charon'
      WHEN r.voice_id ILIKE '%Neural2%' THEN 'en-US-Chirp3-HD-Kore'
      WHEN r.voice_preset_key IN ('chirp_hd_aoede', 'friendly_warm') THEN 'en-US-Chirp3-HD-Aoede'
      WHEN r.voice_preset_key IN ('chirp_hd_kore', 'professional_calm') THEN 'en-US-Chirp3-HD-Kore'
      WHEN r.voice_preset_key = 'chirp_hd_leda' THEN 'en-US-Chirp3-HD-Leda'
      WHEN r.voice_preset_key = 'chirp_hd_zephyr' THEN 'en-US-Chirp3-HD-Zephyr'
      WHEN r.voice_preset_key IN ('chirp_hd_charon', 'premium_concierge') THEN 'en-US-Chirp3-HD-Charon'
      WHEN r.voice_preset_key = 'chirp_hd_orus' THEN 'en-US-Chirp3-HD-Orus'
      WHEN r.voice_preset_key IN ('chirp_hd_puck', 'energetic_upbeat') THEN 'en-US-Chirp3-HD-Puck'
      WHEN r.voice_preset_key IN ('chirp_hd_fenrir', 'confident_clear') THEN 'en-US-Chirp3-HD-Fenrir'
      WHEN r.voice_id LIKE 'en-US-Chirp3-HD-%' THEN 'en-US-Chirp3-HD-Kore'
      ELSE NULL
    END AS chirp_voice_id
  FROM public.receptionists r
  WHERE r.voice_clone_id IS NULL
    AND (
      r.voice_id IS NULL
      OR btrim(r.voice_id) = ''
      OR r.voice_id ILIKE '%Neural2%'
      OR r.voice_id LIKE 'en-US-Chirp3-HD-%'
    )
    AND (
      r.voice_id ILIKE '%Neural2%'
      OR r.voice_preset_key IN (
        'friendly_warm',
        'professional_calm',
        'premium_concierge',
        'energetic_upbeat',
        'confident_clear'
      )
      OR (
        r.voice_id LIKE 'en-US-Chirp3-HD-%'
        AND r.voice_id NOT IN (
          'en-US-Chirp3-HD-Aoede',
          'en-US-Chirp3-HD-Kore',
          'en-US-Chirp3-HD-Leda',
          'en-US-Chirp3-HD-Zephyr',
          'en-US-Chirp3-HD-Charon',
          'en-US-Chirp3-HD-Orus',
          'en-US-Chirp3-HD-Puck',
          'en-US-Chirp3-HD-Fenrir'
        )
      )
      OR (
        r.voice_preset_key LIKE 'chirp_hd_%'
        AND r.voice_preset_key NOT IN (
          'chirp_hd_aoede',
          'chirp_hd_kore',
          'chirp_hd_leda',
          'chirp_hd_zephyr',
          'chirp_hd_charon',
          'chirp_hd_orus',
          'chirp_hd_puck',
          'chirp_hd_fenrir'
        )
      )
      OR (
        r.voice_id IN (
          'en-US-Chirp3-HD-Aoede',
          'en-US-Chirp3-HD-Kore',
          'en-US-Chirp3-HD-Leda',
          'en-US-Chirp3-HD-Zephyr',
          'en-US-Chirp3-HD-Charon',
          'en-US-Chirp3-HD-Orus',
          'en-US-Chirp3-HD-Puck',
          'en-US-Chirp3-HD-Fenrir'
        )
        AND (
          r.voice_preset_key IS NULL
          OR r.voice_preset_key NOT IN (
            'chirp_hd_aoede',
            'chirp_hd_kore',
            'chirp_hd_leda',
            'chirp_hd_zephyr',
            'chirp_hd_charon',
            'chirp_hd_orus',
            'chirp_hd_puck',
            'chirp_hd_fenrir'
          )
        )
      )
    )
) AS mapped
WHERE public.receptionists.id = mapped.id
  AND mapped.chirp_preset_key IS NOT NULL
  AND mapped.chirp_voice_id IS NOT NULL
  AND (
    public.receptionists.voice_id IS DISTINCT FROM mapped.chirp_voice_id
    OR public.receptionists.voice_preset_key IS DISTINCT FROM mapped.chirp_preset_key
  );
