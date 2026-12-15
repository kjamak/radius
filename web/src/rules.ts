/**
 * Instant feedback only. Values come from rules.json, generated from api/app/platforms.py;
 * the selection mirrors api/app/rules.py::select_locations. The API re-checks on export.
 */
import rulesJson from "./generated/rules.json";
import type { Location, PlatformRules, Rules, Unit, ViewState } from "./types";

export const RULES = rulesJson as Rules;
const METERS_PER_UNIT: Record<Unit, number> = { mi: 1609.344, km: 1000 };

export function toMeters(value: number, unit: Unit): number {
  return value * METERS_PER_UNIT[unit];
}

export function convert(value: number, from: Unit, to: Unit): number {
  return from === to ? value : (value * METERS_PER_UNIT[from]) / METERS_PER_UNIT[to];
}

export function fmt(value: number, decimals = 2): string {
  return String(Number(value.toFixed(decimals)));
}

/** The locations that will be exported for the current view. */
export function selectLocations(locations: readonly Location[], s: ViewState): Location[] {
  const threshold = toMeters(s.radius, s.unit) * RULES.thin_factor;
  return locations.filter((loc) => {
    if (s.drop.has(loc.id)) return false;
    if (loc.excluded && !s.include.has(loc.excluded)) return false;
    if (s.thin && loc.spread_m !== null && loc.spread_m < threshold) return false;
    return true;
  });
}

export interface Warning {
  rule: "min_radius" | "max_radius" | "max_locations" | "empty";
  message: string;
  source?: string;
}

export function platformWarnings(p: PlatformRules, radius: number, unit: Unit, count: number): Warning[] {
  const out: Warning[] = [];
  const lo = p.min_radius[unit];
  const hi = p.max_radius[unit];
  if (radius < lo) {
    out.push({
      rule: "min_radius",
      message: `${p.label} requires a radius of at least ${fmt(lo)} ${unit}; you chose ${fmt(radius)} ${unit}.`,
      source: p.sources.radius,
    });
  }
  if (hi !== null && radius > hi) {
    out.push({
      rule: "max_radius",
      message: `${p.label} allows a radius of at most ${fmt(hi)} ${unit}; you chose ${fmt(radius)} ${unit}.`,
      source: p.sources.radius,
    });
  }
  if (count > p.max_locations) {
    out.push({
      rule: "max_locations",
      message: `${p.label} allows at most ${String(p.max_locations)} locations per ${p.locations_scope}; you have ${String(count)}.`,
      source: p.sources.max_locations,
    });
  }
  if (count === 0) out.push({ rule: "empty", message: "There are no locations to export." });
  return out;
}
