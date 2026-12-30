import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BusinessBookingFields } from "../components/BusinessBookingFields";
import { ServicesEditor } from "../components/ServicesEditor";
import { Banner, ErrorText } from "../components/ui";
import { useData } from "../lib/data";
import type { OnboardingStatus, WalkInPolicy } from "../lib/types";

export function OnboardingPage() {
  const data = useData();
  const [params] = useSearchParams();
  const prefix = data.demo ? "/demo" : "";
  const [status, setStatus] = useState<OnboardingStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [walkInPolicy, setWalkInPolicy] = useState<WalkInPolicy>("");
  const [walkInNote, setWalkInNote] = useState("");
  const [serviceRequired, setServiceRequired] = useState(false);
  const [defaultMinutes, setDefaultMinutes] = useState(30);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (dirty || data.loading) return;
    data
      .loadBusiness()
      .then((business) => {
        setName(business.businessName || data.profile?.businessName || "");
        setAddress(business.businessAddress || data.profile?.businessAddress || "");
        setWalkInPolicy(business.walkInPolicy);
        setWalkInNote(business.walkInNote);
        setServiceRequired(business.serviceRequired);
        setDefaultMinutes(business.defaultAppointmentMinutes || 30);
      })
      .catch(() => {
        if (!data.profile) return;
        setName(data.profile.businessName);
        setAddress(data.profile.businessAddress);
      });
  }, [data, dirty]);

  useEffect(() => {
    let active = true;
    data
      .onboarding()
      .then((next) => {
        if (active) setStatus(next);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load setup.");
      });
    return () => {
      active = false;
    };
  }, [data]);

  async function saveBusiness(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (!name.trim()) throw new Error("Business name is required.");
      if (!walkInPolicy) throw new Error("Choose whether you accept walk-ins.");
      await data.saveBusiness(name.trim(), address.trim(), {
        walkInPolicy,
        walkInNote,
        serviceRequired,
        defaultAppointmentMinutes: defaultMinutes,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the business.");
    } finally {
      setBusy(false);
    }
  }

  async function connectCalendar() {
    setBusy(true);
    setError(null);
    try {
      window.location.assign(await data.calendarConnectUrl());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start calendar connection.");
      setBusy(false);
    }
  }

  async function finish() {
    setBusy(true);
    setError(null);
    try {
      if (!name.trim()) throw new Error("Add a business name before finishing setup.");
      await data.completeOnboarding();
      window.location.assign(`${prefix}/dashboard`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Setup is not complete yet.");
      setBusy(false);
    }
  }

  const steps = [
    ["Business profile", Boolean(name.trim())],
    ["Google Calendar", Boolean(status?.hasCalendar)],
    ["Plan", Boolean(status?.hasActiveSubscription)],
    ["Receptionist", Boolean(status?.hasReceptionist)],
    ["Phone number", Boolean(status?.hasBusinessPhoneNumber)],
  ] as const;

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>Set up EchoDesk</h1>
          <p className="lede">
            Add your business name, connect a calendar, choose a plan, and create the receptionist
            that answers on the assistant number.
          </p>
        </div>
      </header>
      <ErrorText>{error}</ErrorText>
      {params.get("calendar") === "connected" ? (
        <Banner tone="ok">Google Calendar connected.</Banner>
      ) : null}
      <ol className="card stack">
        {steps.map(([label, done]) => (
          <li key={label} className="spread">
            <span>{label}</span>
            <span className={done ? "chip" : "chip muted"}>{done ? "Done" : "Needed"}</span>
          </li>
        ))}
      </ol>
      <form className="card stack" onSubmit={saveBusiness}>
        <h2>Business</h2>
        {data.loading ? <p className="lede">Loading your business…</p> : null}
        <label className="field">
          <span>Business name</span>
          <input
            value={name}
            required
            disabled={data.loading}
            onChange={(event) => {
              setDirty(true);
              setName(event.target.value);
            }}
          />
        </label>
        <label className="field">
          <span>Address</span>
          <input
            value={address}
            disabled={data.loading}
            onChange={(event) => {
              setDirty(true);
              setAddress(event.target.value);
            }}
          />
        </label>
        <BusinessBookingFields
          walkInPolicy={walkInPolicy}
          walkInNote={walkInNote}
          serviceRequired={serviceRequired}
          defaultAppointmentMinutes={defaultMinutes}
          disabled={data.loading}
          onWalkInPolicy={(value) => {
            setDirty(true);
            setWalkInPolicy(value);
          }}
          onWalkInNote={(value) => {
            setDirty(true);
            setWalkInNote(value);
          }}
          onServiceRequired={(value) => {
            setDirty(true);
            setServiceRequired(value);
          }}
          onDefaultAppointmentMinutes={(value) => {
            setDirty(true);
            setDefaultMinutes(value);
          }}
        />
        <button className="btn secondary" type="submit" disabled={busy || data.loading}>
          Save business
        </button>
      </form>
      {status?.receptionistId ? <ServicesEditor receptionistId={status.receptionistId} /> : null}
      <section className="card stack">
        <h2>Next</h2>
        {!status?.hasCalendar ? (
          <button className="btn" type="button" onClick={connectCalendar} disabled={busy}>
            Connect Google Calendar
          </button>
        ) : null}
        {!status?.hasActiveSubscription ? (
          <Link className="btn" to={`${prefix}/plans`}>
            Choose a plan
          </Link>
        ) : null}
        {!status?.hasReceptionist ? (
          <Link className="btn" to={`${prefix}/receptionists/new`}>
            Create receptionist
          </Link>
        ) : null}
        {status?.phoneNumber ? (
          <Banner tone="ok">The assistant number is {status.phoneNumber}.</Banner>
        ) : null}
        <button className="btn secondary" type="button" onClick={finish} disabled={busy}>
          Finish setup
        </button>
      </section>
    </div>
  );
}
