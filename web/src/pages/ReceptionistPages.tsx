import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ServicesEditor } from "../components/ServicesEditor";
import { Banner, ErrorText } from "../components/ui";
import { useData } from "../lib/data";
import { formatPhone } from "../lib/format";
import {
  bookableHoursError,
  defaultHours,
  VOICE_PRESETS,
  WEEKDAYS,
  type Receptionist,
  type WeeklyHours,
} from "../lib/types";

export function ReceptionistsPage() {
  const data = useData();
  const prefix = data.demo ? "/demo" : "";
  const [items, setItems] = useState<Receptionist[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    data
      .listReceptionists()
      .then((rows) => {
        if (active) setItems(rows);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load receptionists.");
      });
    return () => {
      active = false;
    };
  }, [data]);

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>Receptionists</h1>
          <p className="lede">Each business has one assistant that answers on the assistant number.</p>
        </div>
        <Link className="btn" to={`${prefix}/receptionists/new`}>
          Create receptionist
        </Link>
      </header>
      <ErrorText>{error}</ErrorText>
      <section className="card">
        {!items ? (
          <p className="lede">Loading…</p>
        ) : items.length === 0 ? (
          <p className="lede">No receptionist yet. Create one after your calendar is connected.</p>
        ) : (
          items.map((item) => (
            <Link key={item.id} className="list-link" to={`${prefix}/receptionists/${item.id}`}>
              <strong>{item.name}</strong>
              <span>
                {formatPhone(item.phoneNumber)} · {item.status}
              </span>
            </Link>
          ))
        )}
      </section>
    </div>
  );
}

export function ReceptionistPage() {
  const { id = "" } = useParams();
  const data = useData();
  const prefix = data.demo ? "/demo" : "";
  const [item, setItem] = useState<Receptionist | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [voiceTouched, setVoiceTouched] = useState(false);
  const [loadedCloneId, setLoadedCloneId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    data
      .getReceptionist(id)
      .then((row) => {
        if (!active) return;
        setItem(row);
        setLoadedCloneId(row.voiceCloneId);
        setVoiceTouched(false);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load this receptionist.");
      });
    return () => {
      active = false;
    };
  }, [data, id]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!item) return;
    const hoursError = bookableHoursError(item.bookableHours);
    if (hoursError) {
      setError(hoursError);
      return;
    }
    setBusy(true);
    setSaved(false);
    setError(null);
    try {
      const clearVoiceClone = Boolean(loadedCloneId) && voiceTouched;
      await data.saveReceptionist(item.id, { ...item, clearVoiceClone });
      if (clearVoiceClone) setLoadedCloneId(null);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  if (!item) {
    return (
      <div className="stack">
        <h1>Receptionist</h1>
        <ErrorText>{error}</ErrorText>
        {!error ? <p className="lede">Loading…</p> : null}
      </div>
    );
  }

  return (
    <form className="stack" onSubmit={onSubmit}>
      <header className="page-head">
        <div>
          <h1>{item.name}</h1>
          <p className="lede">
            {formatPhone(item.phoneNumber)} · {item.status}
          </p>
        </div>
        <Link className="btn secondary" to={`${prefix}/calls?receptionist=${item.id}`}>
          Calls
        </Link>
      </header>
      {saved ? <Banner tone="ok">Saved.</Banner> : null}
      <ErrorText>{error}</ErrorText>
      <section className="card stack">
        <h2>Settings</h2>
        <label className="field">
          <span>Name</span>
          <input
            value={item.name}
            onChange={(event) => setItem({ ...item, name: event.target.value })}
            required
          />
        </label>
        <label className="field">
          <span>How they introduce themselves</span>
          <input
            value={item.assistantIdentity}
            onChange={(event) => setItem({ ...item, assistantIdentity: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Greeting</span>
          <textarea
            value={item.greeting}
            onChange={(event) => setItem({ ...item, greeting: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Instructions</span>
          <textarea
            value={item.systemPrompt}
            onChange={(event) => setItem({ ...item, systemPrompt: event.target.value })}
          />
        </label>
        <label className="field">
          <span>Extra notes</span>
          <textarea
            value={item.extraInstructions}
            onChange={(event) => setItem({ ...item, extraInstructions: event.target.value })}
          />
        </label>
        {loadedCloneId && !voiceTouched ? (
          <Banner>
            A custom voice is active on calls. The preset below is not what callers hear until you
            choose one and save.
          </Banner>
        ) : null}
        <label className="field">
          <span>Voice</span>
          <select
            value={item.voicePresetKey}
            onChange={(event) => {
              setVoiceTouched(true);
              setItem({ ...item, voicePresetKey: event.target.value });
            }}
          >
            {VOICE_PRESETS.map((preset) => (
              <option key={preset.key} value={preset.key}>
                {preset.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Mode</span>
          <select
            value={item.mode}
            onChange={(event) => setItem({ ...item, mode: event.target.value })}
          >
            <option value="personal">Personal</option>
            <option value="business">Business</option>
          </select>
        </label>
        <HoursEditor
          hours={item.bookableHours}
          onChange={(bookableHours) => setItem({ ...item, bookableHours })}
        />
        <button className="btn" type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save settings"}
        </button>
      </section>
      <ServicesEditor receptionistId={item.id} />
    </form>
  );
}

export function CreateReceptionistPage() {
  const data = useData();
  const navigate = useNavigate();
  const prefix = data.demo ? "/demo" : "";
  const [name, setName] = useState("");
  const [calendarId, setCalendarId] = useState("primary");
  const [calendars, setCalendars] = useState<{ id: string; summary: string }[]>([]);
  const [voice, setVoice] = useState<string>(VOICE_PRESETS[0].key);
  const [greeting, setGreeting] = useState("");
  const [notes, setNotes] = useState("");
  const [identity, setIdentity] = useState("");
  const [mode, setMode] = useState("business");
  const [areaCode, setAreaCode] = useState("212");
  const [hours, setHours] = useState<WeeklyHours>(defaultHours);
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    data
      .listCalendars()
      .then((rows) => {
        if (!active) return;
        setCalendars(rows);
        const primary = rows.find((row) => row.primary) ?? rows[0];
        if (primary) setCalendarId(primary.id);
      })
      .catch(() => {
        if (active) setCalendars([]);
      });
    return () => {
      active = false;
    };
  }, [data]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!consent) {
      setError("Consent confirmation is required before creating a receptionist.");
      return;
    }
    const hoursError = bookableHoursError(hours);
    if (hoursError) {
      setError(hoursError);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await data.createReceptionist({
        name,
        calendarId,
        voicePresetKey: voice,
        greeting,
        extraInstructions: notes,
        assistantIdentity: identity,
        mode,
        bookableHours: hours,
        consent,
        areaCode,
      });
      navigate(`${prefix}/receptionists/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the receptionist.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={onSubmit}>
      <header className="page-head">
        <div>
          <h1>Create a receptionist</h1>
          <p className="lede">
            This provisions an assistant number on your account. It does not place a call.
          </p>
        </div>
      </header>
      <Banner tone="warn">
        Google Calendar must already be connected, and the account needs an active plan. The live
        request goes to the existing create endpoint.
      </Banner>
      <ErrorText>{error}</ErrorText>
      <section className="card stack">
        <label className="field">
          <span>Name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} required />
        </label>
        <label className="field">
          <span>Calendar</span>
          {calendars.length > 0 ? (
            <select value={calendarId} onChange={(event) => setCalendarId(event.target.value)}>
              {calendars.map((calendar) => (
                <option key={calendar.id} value={calendar.id}>
                  {calendar.summary}
                </option>
              ))}
            </select>
          ) : (
            <input value={calendarId} onChange={(event) => setCalendarId(event.target.value)} required />
          )}
        </label>
        <label className="field">
          <span>Voice</span>
          <select value={voice} onChange={(event) => setVoice(event.target.value)}>
            {VOICE_PRESETS.map((preset) => (
              <option key={preset.key} value={preset.key}>
                {preset.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Greeting</span>
          <textarea value={greeting} onChange={(event) => setGreeting(event.target.value)} />
        </label>
        <label className="field">
          <span>Extra notes</span>
          <textarea value={notes} onChange={(event) => setNotes(event.target.value)} />
        </label>
        <label className="field">
          <span>Introduction</span>
          <input value={identity} onChange={(event) => setIdentity(event.target.value)} />
        </label>
        <label className="field">
          <span>Mode</span>
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="personal">Personal</option>
            <option value="business">Business</option>
          </select>
        </label>
        <label className="field">
          <span>Area code</span>
          <input value={areaCode} onChange={(event) => setAreaCode(event.target.value)} />
        </label>
        <HoursEditor hours={hours} onChange={setHours} />
        <label className="check">
          <input
            type="checkbox"
            checked={consent}
            onChange={(event) => setConsent(event.target.checked)}
          />
          <span>
            I confirm that I have obtained all necessary consents for call recording and AI
            interaction in my jurisdiction.
          </span>
        </label>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? "Creating…" : "Create receptionist"}
        </button>
      </section>
    </form>
  );
}

function HoursEditor({
  hours,
  onChange,
}: {
  hours: WeeklyHours;
  onChange: (hours: WeeklyHours) => void;
}) {
  return (
    <div className="stack">
      <strong>Bookable hours</strong>
      <div className="hours">
        {WEEKDAYS.map(([key, label]) => {
          const day = hours[key] ?? { open: false, start: "09:00", end: "17:00" };
          return (
            <div className="hours-row" key={key}>
              <span>{label}</span>
              <label className="check">
                <input
                  type="checkbox"
                  checked={day.open}
                  onChange={(event) =>
                    onChange({ ...hours, [key]: { ...day, open: event.target.checked } })
                  }
                />
                Open
              </label>
              <input
                type="time"
                value={day.start}
                disabled={!day.open}
                onChange={(event) => onChange({ ...hours, [key]: { ...day, start: event.target.value } })}
              />
              <input
                type="time"
                value={day.end}
                disabled={!day.open}
                onChange={(event) => onChange({ ...hours, [key]: { ...day, end: event.target.value } })}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}
