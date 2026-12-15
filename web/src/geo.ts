/** Geometry for drawing and two display metrics (overlap, coverage). No business rules. */
import booleanPointInPolygon from "@turf/boolean-point-in-polygon";
import circle from "@turf/circle";
import type { Feature, FeatureCollection, Polygon, Position } from "geojson";
import type { CityFeature, Location } from "./types";

const R = 6_371_008.8;
const RAD = Math.PI / 180;

export function distanceM(aLon: number, aLat: number, bLon: number, bLat: number): number {
  const dLat = (bLat - aLat) * RAD;
  const dLon = (bLon - aLon) * RAD;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(aLat * RAD) * Math.cos(bLat * RAD) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** Ids of locations whose circle contains another selected location's center. */
export function heavyOverlaps(locations: readonly Location[], radiusM: number): Set<string> {
  const out = new Set<string>();
  locations.forEach((a, i) => {
    for (const b of locations.slice(i + 1)) {
      if (distanceM(a.lon, a.lat, b.lon, b.lat) < radiusM) {
        out.add(a.id);
        out.add(b.id);
      }
    }
  });
  return out;
}

export function circles(
  locations: readonly Location[],
  radiusM: number,
  overlapping: Set<string>,
): FeatureCollection<Polygon> {
  return {
    type: "FeatureCollection",
    features: locations.map(
      (loc): Feature<Polygon> => ({
        ...circle([loc.lon, loc.lat], radiusM / 1000, { steps: 64, units: "kilometers" }),
        properties: { id: loc.id, overlap: overlapping.has(loc.id) },
      }),
    ),
  };
}

/** Evenly spaced sample points inside the city, used to estimate coverage. */
export function citySamples(city: CityFeature, spacingM = 120): Position[] {
  const coords =
    city.geometry.type === "Polygon" ? city.geometry.coordinates.flat() : city.geometry.coordinates.flat(2);
  const lons = coords.map((c) => c[0] ?? 0);
  const lats = coords.map((c) => c[1] ?? 0);
  const [minLon, maxLon, minLat, maxLat] = [Math.min(...lons), Math.max(...lons), Math.min(...lats), Math.max(...lats)];
  const dLat = spacingM / (R * RAD);
  const dLon = dLat / Math.cos(((minLat + maxLat) / 2) * RAD);
  const points: Position[] = [];
  for (let lat = minLat + dLat / 2; lat < maxLat; lat += dLat) {
    for (let lon = minLon + dLon / 2; lon < maxLon; lon += dLon) {
      if (booleanPointInPolygon([lon, lat], city)) points.push([lon, lat]);
    }
  }
  return points;
}

/** Share of sample points within radiusM of any location (0..1). */
export function coverage(samples: readonly Position[], locations: readonly Location[], radiusM: number): number {
  if (!samples.length || !locations.length) return 0;
  // Bucket centers by a grid of radius-sized cells so each sample checks only 9 cells.
  const cellLat = radiusM / (R * RAD);
  const cellLon = cellLat / Math.cos(37.76 * RAD);
  const key = (lon: number, lat: number) => `${String(Math.floor(lon / cellLon))}:${String(Math.floor(lat / cellLat))}`;
  const buckets = new Map<string, Location[]>();
  for (const loc of locations) {
    const k = key(loc.lon, loc.lat);
    const bucket = buckets.get(k);
    if (bucket) bucket.push(loc);
    else buckets.set(k, [loc]);
  }
  let covered = 0;
  for (const [lon = 0, lat = 0] of samples) {
    const cx = Math.floor(lon / cellLon);
    const cy = Math.floor(lat / cellLat);
    search: for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        for (const loc of buckets.get(`${String(cx + dx)}:${String(cy + dy)}`) ?? []) {
          if (distanceM(lon, lat, loc.lon, loc.lat) <= radiusM) {
            covered++;
            break search;
          }
        }
      }
    }
  }
  return covered / samples.length;
}

/** A world-sized polygon with the city cut out, to dim everything outside it. */
export function outsideMask(city: CityFeature): Feature<Polygon> {
  const holes =
    city.geometry.type === "Polygon"
      ? [city.geometry.coordinates[0] ?? []]
      : city.geometry.coordinates.map((poly) => poly[0] ?? []);
  const world: Position[] = [
    [-180, -85],
    [180, -85],
    [180, 85],
    [-180, 85],
    [-180, -85],
  ];
  return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [world, ...holes] } };
}

/** Bounding box of the locations, grown by padM so whole circles fit. */
export function bounds(locations: readonly Location[], padM = 0): [number, number, number, number] | null {
  if (!locations.length) return null;
  const lons = locations.map((l) => l.lon);
  const lats = locations.map((l) => l.lat);
  const dLat = padM / (R * RAD);
  const dLon = dLat / Math.cos(((Math.min(...lats) + Math.max(...lats)) / 2) * RAD);
  return [Math.min(...lons) - dLon, Math.min(...lats) - dLat, Math.max(...lons) + dLon, Math.max(...lats) + dLat];
}
