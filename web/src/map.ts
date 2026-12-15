import { LngLatBounds, Map as MapLibre, NavigationControl, Popup, ScaleControl, setWorkerUrl } from "maplibre-gl";
import type { GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Feature, FeatureCollection, Point, Polygon } from "geojson";
import { outsideMask } from "./geo";
import type { CityFeature, Location } from "./types";

setWorkerUrl(workerUrl);

// No API key needed: https://openfreemap.org/quick_start/
const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
const ACCENT = "#e0482a";
const INK = "#1d232b";
const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

/** How a location is drawn. */
export type PointState = "in" | "out" | "dropped" | "thinned";

export interface MapView {
  setCircles(fc: FeatureCollection<Polygon>): void;
  setPoints(locations: readonly Location[], state: (loc: Location) => PointState): void;
  fitTo(bbox: [number, number, number, number] | null): void;
  showPopup(anchor: [number, number], content: HTMLElement): void;
  closePopup(): void;
}

export interface MapOptions {
  container: HTMLElement;
  city: CityFeature;
  onReady: () => void;
  onError: (message: string) => void;
  onPick: (id: string, anchor: [number, number]) => void;
}

export function createMap(opts: MapOptions): MapView {
  const map = new MapLibre({
    container: opts.container,
    style: STYLE_URL,
    bounds: [-122.53, 37.705, -122.355, 37.835],
    fitBoundsOptions: { padding: 24 },
    attributionControl: { compact: true },
    dragRotate: false,
    pitchWithRotate: false,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new ScaleControl({ unit: "imperial" }), "bottom-right");

  let popup: Popup | null = null;
  let ready = false;
  const pending: (() => void)[] = [];
  const whenReady = (fn: () => void) => {
    if (ready) fn();
    else pending.push(fn);
  };

  map.on("error", (e) => {
    // Tile hiccups are not fatal; only a style that never loads is.
    if (!ready) opts.onError(e.error.message);
  });

  map.on("load", () => {
    map.addSource("mask", { type: "geojson", data: outsideMask(opts.city) });
    map.addSource("city", { type: "geojson", data: opts.city });
    map.addSource("circles", { type: "geojson", data: EMPTY });
    map.addSource("points", { type: "geojson", data: EMPTY, promoteId: "id" });

    map.addLayer({ id: "mask", type: "fill", source: "mask", paint: { "fill-color": "#f4f1ea", "fill-opacity": 0.62 } });
    map.addLayer({
      id: "city-line",
      type: "line",
      source: "city",
      paint: { "line-color": INK, "line-width": 1, "line-opacity": 0.45, "line-dasharray": [3, 2] },
    });
    map.addLayer({
      id: "circle-fill",
      type: "fill",
      source: "circles",
      paint: { "fill-color": ACCENT, "fill-opacity": 0.08 },
    });
    map.addLayer({
      id: "circle-line",
      type: "line",
      source: "circles",
      paint: {
        "line-color": ["case", ["get", "overlap"], "#9c2f16", ACCENT],
        "line-width": ["case", ["get", "overlap"], 1.4, 1],
        "line-opacity": ["case", ["get", "overlap"], 0.7, 0.55],
      },
    });
    map.addLayer({
      id: "points-out",
      type: "circle",
      source: "points",
      filter: ["!=", ["get", "state"], "in"],
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 2.5, 15, 5],
        "circle-color": "#ffffff",
        "circle-stroke-color": "#8a8f96",
        "circle-stroke-width": 1.2,
      },
    });
    map.addLayer({
      id: "points-in",
      type: "circle",
      source: "points",
      filter: ["==", ["get", "state"], "in"],
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 3.5, 15, 6.5],
        "circle-color": ACCENT,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 1.5,
      },
    });

    for (const layer of ["points-in", "points-out"]) {
      map.on("mouseenter", layer, () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", layer, () => {
        map.getCanvas().style.cursor = "";
      });
      map.on("click", layer, (e: MapLayerMouseEvent) => {
        const feature = e.features?.[0];
        const id = feature?.properties["id"] as string | undefined;
        if (feature && id) {
          const [lon = 0, lat = 0] = (feature.geometry as Point).coordinates;
          opts.onPick(id, [lon, lat]);
        }
      });
    }
    ready = true;
    pending.splice(0).forEach((fn) => {
      fn();
    });
    opts.onReady();
  });

  const source = (id: string) => map.getSource<GeoJSONSource>(id);

  return {
    setCircles(fc) {
      whenReady(() => {
        void source("circles")?.setData(fc);
      });
    },
    setPoints(locations, state) {
      const fc: FeatureCollection<Point> = {
        type: "FeatureCollection",
        features: locations.map(
          (loc): Feature<Point> => ({
            type: "Feature",
            properties: { id: loc.id, state: state(loc) },
            geometry: { type: "Point", coordinates: [loc.lon, loc.lat] },
          }),
        ),
      };
      whenReady(() => {
        void source("points")?.setData(fc);
      });
    },
    fitTo(bbox) {
      if (!bbox) return;
      const [w, s, e, n] = bbox;
      whenReady(() => {
        map.fitBounds(new LngLatBounds([w, s], [e, n]), { padding: 56, maxZoom: 14.5, duration: 600 });
      });
    },
    showPopup(anchor, content) {
      popup?.remove();
      popup = new Popup({ maxWidth: "300px", focusAfterOpen: true })
        .setLngLat(anchor)
        .setDOMContent(content)
        .addTo(map);
    },
    closePopup() {
      popup?.remove();
      popup = null;
    },
  };
}
