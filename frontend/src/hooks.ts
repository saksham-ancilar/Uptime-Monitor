import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "./api";

/** How often the status page re-reads the server. */
export const REFRESH_MS = 10_000;

/** The current time, updated on an interval so relative times stay fresh. */
export function useNow(everyMs = 5_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), everyMs);
    return () => window.clearInterval(timer);
  }, [everyMs]);
  return now;
}

/** Pause, resume, re-check and delete, each refreshing the monitor queries. */
export function useMonitorActions() {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["monitors"] });

  const setPaused = useMutation({
    mutationFn: ({ id, paused }: { id: number; paused: boolean }) => api.updateMonitor(id, { paused }),
    onSettled: refresh,
  });
  const checkNow = useMutation({
    mutationFn: (id: number) => api.checkNow(id),
    // The check takes a moment to run; look again shortly after queueing it.
    onSuccess: () => {
      window.setTimeout(refresh, 1500);
      window.setTimeout(refresh, 4000);
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteMonitor(id),
    onSettled: refresh,
  });

  return { setPaused, checkNow, remove };
}
