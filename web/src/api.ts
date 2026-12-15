/**
 * Client for the export API. The API may be asleep (free hosting spins down when idle),
 * so we ping it as soon as the page loads, and exports wait long enough for a cold start.
 */
import type { ExportFormat, PlatformId, Reason, Unit } from "./types";

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const COLD_START_TIMEOUT_MS = 75_000;

export type ApiStatus = "unknown" | "waking" | "ready" | "down";

export interface ExportRequest {
  brand: string;
  platform: PlatformId;
  radius: number;
  unit: Unit;
  include: Reason[];
  drop: string[];
  thin: boolean;
  format: ExportFormat;
}

export type ExportResult =
  | { ok: true; text: string; filename: string; mediaType: string; count: number }
  | { ok: false; kind: "blocked"; message: string; source?: string }
  | { ok: false; kind: "failed"; message: string };

async function fetchWithTimeout(url: string, init: RequestInit, ms: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => {
    controller.abort();
  }, ms);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/** Wake the API early; report its status as it changes. */
export async function warmUp(onStatus: (s: ApiStatus) => void): Promise<void> {
  const slow = setTimeout(() => {
    onStatus("waking");
  }, 1500);
  try {
    const r = await fetchWithTimeout(`${API_BASE}/healthz`, {}, COLD_START_TIMEOUT_MS);
    // A misrouted request can get the SPA's index.html with a 200, so check the body too.
    const body = (await r.json().catch(() => null)) as { status?: string } | null;
    onStatus(r.ok && body?.status === "ok" ? "ready" : "down");
  } catch {
    onStatus("down");
  } finally {
    clearTimeout(slow);
  }
}

interface BlockedBody {
  message?: string;
  violations?: { message: string; source?: string | null }[];
  detail?: unknown;
}

export async function requestExport(body: ExportRequest): Promise<ExportResult> {
  let response: Response;
  try {
    response = await fetchWithTimeout(
      `${API_BASE}/api/export`,
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
      COLD_START_TIMEOUT_MS,
    );
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === "AbortError";
    return {
      ok: false,
      kind: "failed",
      message: timedOut
        ? "The export service did not answer within 75 seconds."
        : "Could not reach the export service. Check your connection.",
    };
  }

  if (response.status === 422) {
    const data = (await response.json().catch(() => ({}))) as BlockedBody;
    const first = data.violations?.[0];
    if (first) {
      return first.source
        ? { ok: false, kind: "blocked", message: first.message, source: first.source }
        : { ok: false, kind: "blocked", message: first.message };
    }
    return { ok: false, kind: "failed", message: "The export request was not valid." };
  }
  if (!response.ok) {
    return { ok: false, kind: "failed", message: `The export service returned an error (HTTP ${String(response.status)}).` };
  }
  const count = response.headers.get("X-Location-Count");
  if (count === null) {
    // Not our API (e.g. a static host answering with index.html): never hand that over as an export.
    return { ok: false, kind: "failed", message: "Got an unexpected response instead of the export service." };
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  return {
    ok: true,
    text: await response.text(),
    filename: /filename="([^"]+)"/.exec(disposition)?.[1] ?? "radius-export.txt",
    mediaType: response.headers.get("Content-Type") ?? "text/plain",
    count: Number(count),
  };
}
