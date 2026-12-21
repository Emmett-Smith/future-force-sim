import { useEffect, useState } from "react";
import type { MCResults } from "../../api/types";
import { useStore } from "../../store";

/** Resolves an MC data source: "latest" (the most recent run, incl. this session's) or a study id. */
export function useMcSource(source: string): { data: MCResults | null; loading: boolean } {
  const latest = useStore((s) => s.mc);
  const cached = useStore((s) => (source === "latest" ? null : s.studyCache[source] ?? null));
  const loadStudy = useStore((s) => s.loadStudy);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (source === "latest" || cached) return;
    let alive = true;
    setLoading(true);
    void loadStudy(source).finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [source, cached, loadStudy]);
  const data = source === "latest" ? latest : cached;
  // (the effect's cleanup can drop the final setLoading(false) once the cache fills: data wins)
  return { data, loading: loading && !data };
}

export function studyLabel(id: string): string {
  if (id === "latest") return "Newest result";
  if (id.startsWith("run:")) return `Saved run ${id.slice(4)}`;
  if (id.startsWith("api_")) return `Session run (${id})`;
  return id.replace(/_/g, " ");
}
