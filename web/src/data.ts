import type { Brand, CityFeature, Dataset, Location, Meta } from "./types";

const BASE = `${import.meta.env.BASE_URL}data/`;

async function getJson<T>(name: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(BASE + name, { signal });
  if (!response.ok) throw new Error(`${name}: HTTP ${String(response.status)}`);
  return (await response.json()) as T;
}

/** Load the prebuilt city data (static files, no API needed). */
export async function loadDataset(signal: AbortSignal): Promise<Dataset> {
  const [meta, brands, places, city] = await Promise.all([
    getJson<Meta>("meta.json", signal),
    getJson<Brand[]>("brands.json", signal),
    getJson<Record<string, unknown[][]>>("places.json", signal),
    getJson<CityFeature>("city.json", signal),
  ]);
  const fields = meta.place_fields;
  const locations = new Map<string, Location[]>();
  for (const [brandId, rows] of Object.entries(places)) {
    locations.set(
      brandId,
      rows.map((row) => Object.fromEntries(fields.map((f, i) => [f, row[i]])) as unknown as Location),
    );
  }
  return { meta, brands, locations, city };
}
