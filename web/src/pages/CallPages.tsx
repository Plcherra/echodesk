import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Banner, ErrorText } from "../components/ui";
import { useData } from "../lib/data";
import { formatDuration, formatPhone, formatWhen } from "../lib/format";
import type { CallDetail, CallSummary } from "../lib/types";

export function CallsPage() {
  const data = useData();
  const [params] = useSearchParams();
  const receptionistId = params.get("receptionist") ?? undefined;
  const prefix = data.demo ? "/demo" : "";
  const [calls, setCalls] = useState<CallSummary[] | null>(null);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setCalls(null);
    setOffset(0);
    data
      .listCalls(receptionistId, 0)
      .then((page) => {
        if (!active) return;
        setCalls(page.calls);
        setHasMore(page.hasMore);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load calls.");
      });
    return () => {
      active = false;
    };
  }, [data, receptionistId]);

  async function loadMore() {
    if (!calls || loadingMore) return;
    const nextOffset = offset + 50;
    setLoadingMore(true);
    setError(null);
    try {
      const page = await data.listCalls(receptionistId, nextOffset);
      setOffset(nextOffset);
      setCalls((current) => [...(current ?? []), ...page.calls]);
      setHasMore(page.hasMore);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load more calls.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>Calls</h1>
          <p className="lede">Transcripts and recordings from your receptionist.</p>
        </div>
      </header>
      <ErrorText>{error}</ErrorText>
      <section className="card">
        {!calls ? (
          <p className="lede">Loading…</p>
        ) : calls.length === 0 ? (
          <p className="lede">No calls yet.</p>
        ) : (
          calls.map((call) => (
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
          ))
        )}
        {hasMore ? (
          <button className="btn secondary" type="button" onClick={() => void loadMore()} disabled={loadingMore}>
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        ) : null}
      </section>
    </div>
  );
}

export function CallDetailPage() {
  const { receptionistId = "", callId = "" } = useParams();
  const data = useData();
  const prefix = data.demo ? "/demo" : "";
  const [call, setCall] = useState<CallDetail | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [audioError, setAudioError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    data
      .getCall(receptionistId, callId)
      .then(async (row) => {
        if (!active) return;
        setCall(row);
        if (row.recordingStatus === "available" || data.demo) {
          try {
            const url = await data.recordingUrl(receptionistId, callId);
            if (active) setAudioUrl(url);
          } catch (err) {
            if (active) {
              setAudioError(err instanceof Error ? err.message : "Recording is not available.");
            }
          }
        }
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Call not found.");
      });
    return () => {
      active = false;
    };
  }, [data, receptionistId, callId]);

  if (!call) {
    return (
      <div className="stack">
        <h1>Call details</h1>
        <ErrorText>{error}</ErrorText>
        {!error ? <p className="lede">Loading…</p> : null}
      </div>
    );
  }

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <p className="chip">{call.outcome || call.status || "Call"}</p>
          <h1 style={{ marginTop: 8 }}>{formatPhone(call.fromNumber)}</h1>
          <p className="lede">
            {[formatWhen(call.startedAt), formatDuration(call.durationSeconds), call.toNumber ? `to ${formatPhone(call.toNumber)}` : ""]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <Link className="btn secondary" to={`${prefix}/calls`}>
          All calls
        </Link>
      </header>
      <section className="grid-2">
        <article className="card stack">
          <h2>Transcript</h2>
          {call.transcript ? (
            <div className="transcript">{call.transcript}</div>
          ) : (
            <p className="lede">No transcript was stored for this call.</p>
          )}
        </article>
        <article className="card stack">
          <h2>Recording</h2>
          {audioUrl ? (
            <audio controls src={audioUrl} style={{ width: "100%" }}>
              <a href={audioUrl}>Download recording</a>
            </audio>
          ) : (
            <p className="lede">
              {audioError ||
                (call.recordingStatus
                  ? `Recording status: ${call.recordingStatus}`
                  : "No recording is available for this call.")}
            </p>
          )}
          {data.demo ? (
            <Banner>Sample audio. A live call uses a short-lived recording link from the API.</Banner>
          ) : null}
        </article>
      </section>
    </div>
  );
}
