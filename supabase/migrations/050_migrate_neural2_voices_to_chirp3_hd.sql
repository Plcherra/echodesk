-- Move existing receptionist Google voices from Neural2 presets to Chirp 3 HD.
-- Sets both voice_id and voice_preset_key. Leaves cloned voices and custom
-- (non-Neural2, non-legacy-preset) voices untouched.
-- Safe to re-run: already-Chirp rows are skipped unless they still carry a legacy preset key.

-- Cloned / custom rows stay as-is.
-- Neural2 voice_id is the source of truth when present; otherwise map the legacy preset key.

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
      WHEN r.voice_preset_key = 'friendly_warm' THEN 'chirp_hd_aoede'
      WHEN r.voice_preset_key = 'professional_calm' THEN 'chirp_hd_kore'
      WHEN r.voice_preset_key = 'premium_concierge' THEN 'chirp_hd_charon'
      WHEN r.voice_preset_key = 'energetic_upbeat' THEN 'chirp_hd_puck'
      WHEN r.voice_preset_key = 'confident_clear' THEN 'chirp_hd_fenrir'
      ELSE NULL
    END AS chirp_preset_key,
    CASE
      WHEN r.voice_id LIKE 'en-US-Chirp3-HD-%' THEN r.voice_id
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
      WHEN r.voice_preset_key = 'friendly_warm' THEN 'en-US-Chirp3-HD-Aoede'
      WHEN r.voice_preset_key = 'professional_calm' THEN 'en-US-Chirp3-HD-Kore'
      WHEN r.voice_preset_key = 'premium_concierge' THEN 'en-US-Chirp3-HD-Charon'
      WHEN r.voice_preset_key = 'energetic_upbeat' THEN 'en-US-Chirp3-HD-Puck'
      WHEN r.voice_preset_key = 'confident_clear' THEN 'en-US-Chirp3-HD-Fenrir'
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
