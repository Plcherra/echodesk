import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Banner, ErrorText } from "../components/ui";
import { useData } from "../lib/data";
import { formatDuration, formatPhone, formatWhen } from "../lib/format";
import { isAppleBilled, PUBLIC_PLANS, subscriptionIsEntitled } from "../lib/plans";
import type { DashboardData } from "../lib/types";

export function DashboardPage() {
  const data = useData();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [dash, setDash] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const prefix = data.demo ? "/demo" : "";
  const profile = data.profile;

  useEffect(() => {
    let active = true;
    const sessionId = params.get("session_id");
    async function load() {
      try {
        if (sessionId && !data.demo) {
          await data.syncCheckoutSession(sessionId);
          params.delete("session_id");
          setParams(params, { replace: true });
        }
        const next = await data.loadDashboard();
        if (active) setDash(next);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Could not load the dashboard.");
      }
    }
    if (!data.loading) void load();
    return () => {
      active = false;
    };
    // Reload when the signed-in profile arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.loading, data.demo, profile?.id]);

  useEffect(() => {
    if (data.demo || data.loading || !profile) return;
    if (!profile.onboardingCompletedAt && !params.get("session_id")) {
      const calendar = params.get("calendar");
      navigate(calendar ? `/onboarding?calendar=${encodeURIComponent(calendar)}` : "/onboarding");
    }
  }, [data.demo, data.loading, profile, navigate, params]);

  const entitled = subscriptionIsEntitled(profile?.subscriptionStatus);
  const plan = PUBLIC_PLANS.find((item) => item.id === profile?.planId);
  const included = dash?.includedMinutes ?? profile?.includedMinutes ?? plan?.includedMinutes ?? null;
  const used = dash?.usageMinutes ?? 0;
  const ratio = included && included > 0 ? Math.min(100, Math.round((used / included) * 100)) : 0;

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>{profile?.businessName || "Dashboard"}</h1>
          <p className="lede">
            {plan ? `${plan.name} plan` : "No plan yet"}
            {profile?.subscriptionStatus ? ` · ${profile.subscriptionStatus}` : ""}
          </p>
        </div>
        <Link className="btn" to={`${prefix}/receptionists/new`}>
          New receptionist
        </Link>
      </header>
      <ErrorText>{error || data.error}</ErrorText>
      {!entitled ? (
        <Banner tone="warn">
          Your account does not have an active plan.{" "}
          <Link to={`${prefix}/plans`}>Choose a plan</Link> to answer calls.
        </Banner>
      ) : null}
      {isAppleBilled(profile?.billingSource) ? (
        <Banner>
          This plan is billed through Apple. Manage it in your iPhone's subscription settings.
        </Banner>
      ) : null}
      <section className="grid-3">
        <article className="card">
          <div className="stat-label">Minutes this period</div>
          <div className="stat-value">{Math.round(used)}</div>
          <div className="stat-note">{included != null ? `${included} included` : "Included minutes unavailable"}</div>
          <div className="usage" aria-hidden="true">
            <span style={{ width: `${ratio}%` }} />
          </div>
        </article>
        <article className="card">
          <div className="stat-label">Calls</div>
          <div className="stat-value">{dash?.totalCalls ?? "—"}</div>
          <div className="stat-note">
            {dash ? `${dash.totalMinutes.toFixed(1)} minutes on completed calls` : "Loading"}
          </div>
        </article>
        <article className="card">
          <div className="stat-label">Receptionists</div>
          <div className="stat-value">{dash?.receptionists.length ?? "—"}</div>
          <div className="stat-note">
            {dash?.receptionists.filter((item) => item.status === "active").length ?? 0} active
          </div>
        </article>
      </section>
      <section className="card">
        <div className="spread">
          <h2>Recent calls</h2>
          <Link to={`${prefix}/calls`}>View all</Link>
        </div>
        {!dash?.recentCalls.length ? (
          <p className="lede" style={{ marginTop: 12 }}>
            Calls your receptionist answers will show up here, with the transcript and recording.
          </p>
        ) : (
          <div style={{ marginTop: 8 }}>
            {dash.recentCalls.map((call) => (
              <Link
                key={call.id}
                className="list-link"
                to={`${prefix}/calls/${call.receptionistId}/${call.id}`}
              >
                <strong>{formatPhone(call.fromNumber)}</strong>
                <span>
                  {[call.outcome || call.status, formatWhen(call.startedAt), formatDuration(call.durationSeconds)]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
