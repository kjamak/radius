import type { PlatformId, Reason, Unit, ViewState } from "./types";

export const DEFAULT_BRAND = "starbucks";
const PLATFORMS: readonly PlatformId[] = ["meta", "google"];
const UNITS: readonly Unit[] = ["mi", "km"];
export const REASONS: readonly Reason[] = [
  "closed",
  "low_confidence",
  "duplicate",
  "name_mismatch",
  "name_only",
];

export const DEFAULTS: Readonly<Omit<ViewState, "include" | "drop">> = {
  brand: DEFAULT_BRAND,
  platform: "meta",
  radius: 0.75,
  unit: "mi",
  thin: false,
};

function list(value: string | null): string[] {
  return value ? value.split(",").filter(Boolean) : [];
}

function oneOf<T extends string>(value: string | null, options: readonly T[], fallback: T): T {
  return options.includes(value as T) ? (value as T) : fallback;
}

/** Read the view from a query string. Unknown values fall back to defaults. */
export function parseState(search: string): ViewState {
  const q = new URLSearchParams(search);
  const radius = Number(q.get("r"));
  return {
    brand: q.get("b") ?? DEFAULTS.brand,
    platform: oneOf(q.get("p"), PLATFORMS, DEFAULTS.platform),
    unit: oneOf(q.get("u"), UNITS, DEFAULTS.unit),
    radius: Number.isFinite(radius) && radius > 0 && radius <= 1000 ? radius : DEFAULTS.radius,
    include: new Set(list(q.get("inc")).filter((r): r is Reason => REASONS.includes(r as Reason))),
    drop: new Set(list(q.get("drop"))),
    thin: q.get("thin") === "1",
  };
}

/** Write the view to a query string; defaults are left out to keep links short. */
export function serializeState(s: ViewState): string {
  const q = new URLSearchParams();
  q.set("b", s.brand);
  q.set("p", s.platform);
  q.set("r", String(s.radius));
  q.set("u", s.unit);
  if (s.include.size) q.set("inc", [...s.include].sort().join(","));
  if (s.drop.size) q.set("drop", [...s.drop].sort().join(","));
  if (s.thin) q.set("thin", "1");
  return `?${q.toString().replaceAll("%2C", ",")}`;
}
