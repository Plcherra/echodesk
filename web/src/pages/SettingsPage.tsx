import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BusinessBookingFields } from "../components/BusinessBookingFields";
import { ServicesEditor } from "../components/ServicesEditor";
import { Banner, ErrorText, LegalLinks } from "../components/ui";
import { useAuth } from "../lib/auth";
import { useData } from "../lib/data";
import { isAppleBilled, PUBLIC_PLANS } from "../lib/plans";
import type { WalkInPolicy } from "../lib/types";

export function SettingsPage() {
  const data = useData();
  const auth = useAuth();
  const navigate = useNavigate();
  const profile = data.profile;
  const prefix = data.demo ? "/demo" : "";
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [walkInPolicy, setWalkInPolicy] = useState<WalkInPolicy>("");
  const [walkInNote, setWalkInNote] = useState("");
  const [serviceRequired, setServiceRequired] = useState(false);
  const [defaultMinutes, setDefaultMinutes] = useState(30);
  const [receptionistId, setReceptionistId] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (dirty || data.loading || !profile) return;
    data
      .loadBusiness()
      .then((business) => {
        setName(business.businessName || profile.businessName);
        setAddress(business.businessAddress || profile.businessAddress);
        setWalkInPolicy(business.walkInPolicy);
        setWalkInNote(business.walkInNote);
        setServiceRequired(business.serviceRequired);
        setDefaultMinutes(business.defaultAppointmentMinutes || 30);
      })
      .catch(() => {
        setName(profile.businessName);
        setAddress(profile.businessAddress);
      });
    data
      .listReceptionists()
      .then((rows) => setReceptionistId(rows[0]?.id ?? null))
      .catch(() => setReceptionistId(null));
  }, [data, data.loading, profile, dirty]);

  const apple = isAppleBilled(profile?.billingSource);
  const plan = PUBLIC_PLANS.find((item) => item.id === profile?.planId);

  async function saveBusiness(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!name.trim()) throw new Error("Business name is required.");
      await data.saveBusiness(name.trim(), address.trim(), {
        walkInPolicy,
        walkInNote,
        serviceRequired,
        defaultAppointmentMinutes: defaultMinutes,
      });
      setMessage("Business details saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  async function connectCalendar() {
    setBusy(true);
    setError(null);
    try {
      const url = await data.calendarConnectUrl();
      window.location.assign(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect Google Calendar.");
      setBusy(false);
    }
  }

  async function openPortal() {
    setBusy(true);
    setError(null);
    try {
      const url = await data.openBillingPortal();
      window.location.assign(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open the billing portal.");
      setBusy(false);
    }
  }

  async function removeAccount() {
    const confirmed = window.confirm(
      "Delete this EchoDesk account and its receptionist data? This cannot be undone.",
    );
    if (!confirmed) return;
    setBusy(true);
    setError(null);
    try {
      await data.deleteAccount();
      navigate("/login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the account.");
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="lede">{profile?.email}</p>
        </div>
      </header>
      <ErrorText>{error}</ErrorText>
      {message ? <Banner tone="ok">{message}</Banner> : null}
      <form className="card stack" onSubmit={saveBusiness}>
        <h2>Business</h2>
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
        <button className="btn" type="submit" disabled={busy || data.loading}>
          Save business
        </button>
      </form>
      {receptionistId ? <ServicesEditor receptionistId={receptionistId} /> : null}
      <section className="card stack">
        <h2>Billing</h2>
        <p className="lede">
          {plan ? `${plan.name} · ${profile?.subscriptionStatus || "no status"}` : "No active plan"}
        </p>
        {apple ? (
          <Banner>
            This subscription is billed by Apple. Manage it in your iPhone's Settings → Subscriptions.
            There is no Stripe checkout for this account.
          </Banner>
        ) : (
          <div className="row">
            <button className="btn secondary" type="button" onClick={openPortal} disabled={busy}>
              Billing portal
            </button>
            <Link className="btn" to={`${prefix}/plans`}>
              Plans
            </Link>
          </div>
        )}
        {apple ? (
          <Link className="btn secondary" to={`${prefix}/plans`}>
            View plans
          </Link>
        ) : null}
      </section>
      <section className="card stack">
        <h2>Google Calendar</h2>
        <p className="lede">
          {profile?.calendarId ? `Connected as ${profile.calendarId}` : "Not connected"}
        </p>
        <button className="btn secondary" type="button" onClick={connectCalendar} disabled={busy}>
          Connect Google Calendar
        </button>
      </section>
      <section className="card stack">
        <h2>Legal</h2>
        <LegalLinks />
        <div className="row">
          <button
            className="btn secondary"
            type="button"
            onClick={() => {
              void auth.signOut().then(() => navigate("/login"));
            }}
          >
            Sign out
          </button>
          <button className="btn secondary" type="button" onClick={removeAccount} disabled={busy}>
            Delete account
          </button>
        </div>
      </section>
    </div>
  );
}
