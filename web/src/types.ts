import type { Feature, MultiPolygon, Polygon } from "geojson";

export type PlatformId = "meta" | "google";
export type Unit = "mi" | "km";
export type Reason = "closed" | "low_confidence" | "duplicate" | "name_mismatch" | "name_only";
export type ExportFormat = "csv" | "paste" | "geojson";

/** One location of a brand, decoded from places.json (fields listed in meta.json). */
export interface Location {
  id: string;
  name: string | null;
  lon: number;
  lat: number;
  address: string | null;
  confidence: number;
  status: string | null;
  match: "brand" | "name";
  excluded: Reason | null;
  duplicate_of: string | null;
  spread_m: number | null;
  sources: string;
}

export interface Brand {
  id: string;
  name: string;
  wikidata: string[];
  variants: string[];
  count: number;
  total: number;
}

export interface Meta {
  release: string;
  schema_version: string;
  city: { name: string; overture_id: string; area_km2: number };
  thresholds: { min_confidence: number; duplicate_m: number; min_brand_locations: number };
  attribution: { places: string; divisions: string };
  place_fields: (keyof Location)[];
}

export type CityFeature = Feature<Polygon | MultiPolygon>;

export interface PlatformRules {
  id: PlatformId;
  label: string;
  min_radius: Record<Unit, number>;
  max_radius: Record<Unit, number | null>;
  max_locations: number;
  locations_scope: string;
  sources: { radius: string; max_locations: string; format: string };
}

export interface Rules {
  platforms: Record<PlatformId, PlatformRules>;
  thin_factor: number;
  coverage_warning_share: number;
}

export interface Dataset {
  meta: Meta;
  brands: Brand[];
  locations: Map<string, Location[]>;
  city: CityFeature;
}

/** Everything the user can change; mirrored in the URL. */
export interface ViewState {
  brand: string;
  platform: PlatformId;
  radius: number;
  unit: Unit;
  include: Set<Reason>;
  drop: Set<string>;
  thin: boolean;
}
