import { FormEvent, useEffect, useState } from "react";
import { ErrorText } from "./ui";
import { useData } from "../lib/data";
import type { ServiceItem } from "../lib/types";

type Props = {
  receptionistId: string;
};

export function ServicesEditor({ receptionistId }: Props) {
  const data = useData();
  const [services, setServices] = useState<ServiceItem[]>([]);
  const [name, setName] = useState("");
  const [duration, setDuration] = useState("30");
  const [price, setPrice] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function reload() {
    setServices(await data.listServices(receptionistId));
  }

  useEffect(() => {
    let active = true;
    data
      .listServices(receptionistId)
      .then((rows) => {
        if (active) setServices(rows);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load services.");
      });
    return () => {
      active = false;
    };
  }, [data, receptionistId]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const durationMinutes = Number(duration);
      if (!name.trim()) throw new Error("Service name is required.");
      if (!Number.isFinite(durationMinutes) || durationMinutes < 5) {
        throw new Error("Enter how long the service takes, in minutes.");
      }
      const priceCents = price.trim() ? Math.round(Number(price) * 100) : null;
      if (price.trim() && (!Number.isFinite(priceCents) || (priceCents ?? 0) < 0)) {
        throw new Error("Price must be a number, or leave it blank.");
      }
      await data.saveService(receptionistId, {
        id: editingId ?? undefined,
        name: name.trim(),
        durationMinutes,
        priceCents,
      });
      setName("");
      setDuration("30");
      setPrice("");
      setEditingId(null);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the service.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack">
      <h2>Services</h2>
      <p className="lede">
        Each service has a name, how long it takes, and an optional price. The assistant uses the
        chosen service duration for open times.
      </p>
      <ErrorText>{error}</ErrorText>
      {services.length === 0 ? <p className="lede">No services yet.</p> : null}
      {services.map((service) => (
        <div key={service.id} className="spread">
          <span>
            <strong>{service.name}</strong>
            {" · "}
            {service.durationMinutes} min
            {service.priceCents ? ` · $${(service.priceCents / 100).toFixed(2)}` : ""}
          </span>
          <span className="row">
            <button
              className="btn secondary"
              type="button"
              onClick={() => {
                setEditingId(service.id);
                setName(service.name);
                setDuration(String(service.durationMinutes || 30));
                setPrice(service.priceCents ? (service.priceCents / 100).toFixed(2) : "");
              }}
            >
              Edit
            </button>
            <button
              className="btn secondary"
              type="button"
              disabled={busy}
              onClick={() => {
                void data
                  .deleteService(receptionistId, service.id)
                  .then(reload)
                  .catch((err: unknown) => {
                    setError(err instanceof Error ? err.message : "Could not delete the service.");
                  });
              }}
            >
              Delete
            </button>
          </span>
        </div>
      ))}
      <form className="stack" onSubmit={onSubmit}>
        <label className="field">
          <span>Service name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} required />
        </label>
        <label className="field">
          <span>Time to do it (minutes)</span>
          <input
            type="number"
            min={5}
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
            required
          />
        </label>
        <label className="field">
          <span>Price (optional)</span>
          <input
            type="number"
            min={0}
            step="0.01"
            value={price}
            onChange={(event) => setPrice(event.target.value)}
          />
        </label>
        <button className="btn" type="submit" disabled={busy}>
          {editingId ? "Save service" : "Add service"}
        </button>
      </form>
    </section>
  );
}
