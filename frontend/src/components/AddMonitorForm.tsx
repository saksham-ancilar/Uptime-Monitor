import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "../api";
import { StatusIcon } from "./StatusBadge";

const INTERVALS = [
  { seconds: 30, label: "Every 30 seconds" },
  { seconds: 60, label: "Every minute" },
  { seconds: 300, label: "Every 5 minutes" },
];

export function AddMonitorForm() {
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [intervalSeconds, setIntervalSeconds] = useState(60);

  const create = useMutation({
    mutationFn: api.createMonitor,
    onSuccess: () => {
      setUrl("");
      setName("");
      const refresh = () => queryClient.invalidateQueries({ queryKey: ["monitors"] });
      refresh();
      // The first check is queued on creation; show its result as it lands.
      window.setTimeout(refresh, 1500);
      window.setTimeout(refresh, 4000);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!url.trim() || create.isPending) return;
    create.mutate({ url: url.trim(), name: name.trim() || undefined, interval_seconds: intervalSeconds });
  }

  return (
    <form className="card" onSubmit={submit} aria-label="Add a website">
      <div className="card-header">
        <h2 className="card-title">Add a website</h2>
      </div>
      <div className="add-form">
        <div className="field">
          <label htmlFor="monitor-url">URL</label>
          <input
            id="monitor-url"
            className="input"
            type="text"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            placeholder="https://example.com"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
              if (create.isError) create.reset();
            }}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="monitor-name">Name (optional)</label>
          <input
            id="monitor-name"
            className="input"
            type="text"
            maxLength={200}
            placeholder="Defaults to the site's host"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="monitor-interval">Check</label>
          <select
            id="monitor-interval"
            className="input"
            value={intervalSeconds}
            onChange={(event) => setIntervalSeconds(Number(event.target.value))}
          >
            {INTERVALS.map((option) => (
              <option key={option.seconds} value={option.seconds}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <button className="button primary" style={{ height: 38 }} type="submit" disabled={create.isPending}>
          {create.isPending ? "Adding…" : "Add website"}
        </button>
      </div>
      {create.isError && (
        <p className="form-error" role="alert">
          <StatusIcon name="down" tone="critical" />
          {create.error.message}
        </p>
      )}
    </form>
  );
}
