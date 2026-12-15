import "@fontsource/instrument-sans/latin-400.css";
import "@fontsource/instrument-sans/latin-500.css";
import "@fontsource/instrument-sans/latin-600.css";
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "./styles.css";

import type { Position } from "geojson";
import { requestExport, warmUp, type ApiStatus, type ExportResult } from "./api";
import { createCombobox } from "./combobox";
import { loadDataset } from "./data";
import { bounds, circles, citySamples, coverage, heavyOverlaps } from "./geo";
import { createMap, type MapView, type PointState } from "./map";
import { convert, fmt, platformWarnings, RULES, selectLocations, toMeters } from "./rules";
import { DEFAULT_BRAND, parseState, REASONS, serializeState } from "./state";
import type { Brand, Dataset, ExportFormat, Location, Meta, Reason, Unit, ViewState } from "./types";

function $(id: string): HTMLElement;
function $<T extends HTMLElement>(id: string, type: new () => T): T;
function $(id: string, type: new () => HTMLElement = HTMLElement): HTMLElement {
  const node = document.getElementById(id);
  if (!(node instanceof type)) throw new Error(`#${id} is missing or not a ${type.name}`);
  return node;
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function link(href: string, text: string): HTMLAnchorElement {
  const a = el("a", undefined, text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener";
  return a;
}

const REASON_COPY: Record<Reason, { label: string; describe: (m: Meta) => string }> = {
  closed: { label: "Closed", describe: () => "Marked permanently or temporarily closed in Overture." },
  low_confidence: {
    label: "Low confidence",
    describe: (m) => `Overture confidence below ${String(m.thresholds.min_confidence)}; may not exist.`,
  },
  duplicate: {
    label: "Likely duplicate",
    describe: (m) => `Within ${String(m.thresholds.duplicate_m)} m of a better record of this brand.`,
  },
  name_mismatch: {
    label: "Tag doesn’t match name",
    describe: () => "Tagged as this brand but named something else.",
  },
  name_only: {
    label: "Found by name only",
    describe: () => "Right name, no brand tag. Mostly stale in our store-locator check.",
  },
};

const RADIUS_RANGE: Record<Unit, { min: number; max: number; step: number }> = {
  mi: { min: 0.25, max: 5, step: 0.05 },
  km: { min: 0.4, max: 8, step: 0.05 },
};

const SERVICE_TEXT: Record<ApiStatus, string> = {
  unknown: "Export service: checking…",
  waking: "Export service: waking up. Free hosting sleeps when idle; this takes up to a minute.",
  ready: "Export service: ready",
  down: "Export service: not reachable right now. The map still works; export will try again.",
};

function sourceLabel(sources: string): string {
  const names: Record<string, string> = { meta: "Meta", Microsoft: "Microsoft", Foursquare: "Foursquare" };
  const shown = sources.split("+").filter((s) => s && !s.startsWith("Overture"));
  return shown.map((s) => names[s] ?? s).join(", ") || "Overture";
}

class App {
  private state: ViewState;
  private samples: Position[] | null = null;
  private readonly map: MapView;
  private readonly combo: { setValue(b: Brand | undefined): void };
  private frame = 0;
  private exporting = false;

  constructor(private readonly data: Dataset) {
    this.state = parseState(window.location.search);
    if (!data.locations.has(this.state.brand)) {
      if (new URLSearchParams(window.location.search).has("b")) {
        $("brand-hint").textContent = "That link’s brand isn’t in this city’s data; showing the default.";
      }
      this.state.brand = data.locations.has(DEFAULT_BRAND) ? DEFAULT_BRAND : (data.brands[0]?.id ?? "");
      this.state.drop.clear();
    }

    this.map = createMap({
      container: $("map"),
      city: data.city,
      onReady: () => {
        document.body.classList.add("map-ready");
      },
      onError: () => {
        $("map").dataset["failed"] = "true";
      },
      onPick: (id, anchor) => {
        this.showLocation(id, anchor);
      },
    });
    this.combo = createCombobox({
      input: $("brand-input", HTMLInputElement),
      list: $("brand-list", HTMLUListElement),
      brands: data.brands,
      onSelect: (brand) => {
        this.state.brand = brand.id;
        this.state.drop.clear();
        $("brand-hint").textContent = this.brandHint(brand);
        this.map.closePopup();
        this.update({ fit: true });
      },
    });
    this.combo.setValue(this.brand());
    const hint = $("brand-hint");
    if (!hint.textContent.trim()) hint.textContent = this.brandHint(this.brand());
    $("city-name").textContent = data.meta.city.name;
    $("attribution").textContent = `${data.meta.attribution.places} ${data.meta.attribution.divisions}`;
    $("release").textContent = data.meta.release;
    this.bindControls();
    this.update({ fit: true });

    // Coverage needs ~10k sample points; build them after the first paint.
    setTimeout(() => {
      this.samples = citySamples(data.city);
      this.update();
    }, 50);
    void warmUp((status) => {
      this.setService(status);
    });
  }

  private brand(): Brand | undefined {
    return this.data.brands.find((b) => b.id === this.state.brand);
  }

  private brandHint(brand: Brand | undefined): string {
    const n = this.data.brands.length;
    return brand?.wikidata.length
      ? `Matched by Wikidata ${brand.wikidata.join(", ")} · ${String(n)} chains in ${this.data.meta.city.name}`
      : `${String(n)} chains in ${this.data.meta.city.name}, most locations first`;
  }

  private bindControls(): void {
    $("platform").addEventListener("change", (e) => {
      this.state.platform = (e.target as HTMLInputElement).value as ViewState["platform"];
      this.update();
    });
    $("unit").addEventListener("change", (e) => {
      const unit = (e.target as HTMLInputElement).value as Unit;
      this.state.radius = Number(fmt(convert(this.state.radius, this.state.unit, unit)));
      this.state.unit = unit;
      this.update();
    });
    const setRadius = (raw: string, source: HTMLInputElement) => {
      const value = Number(raw);
      const valid = Number.isFinite(value) && value > 0 && value <= 1000;
      source.setAttribute("aria-invalid", String(!valid));
      if (!valid) return;
      this.state.radius = value;
      this.scheduleUpdate();
    };
    const range = $("radius-range", HTMLInputElement);
    const input = $("radius-input", HTMLInputElement);
    range.addEventListener("input", () => {
      setRadius(range.value, range);
    });
    input.addEventListener("input", () => {
      setRadius(input.value, input);
    });
    input.addEventListener("blur", () => {
      input.value = fmt(this.state.radius);
      input.removeAttribute("aria-invalid");
    });
    $("thin", HTMLInputElement).addEventListener("change", (e) => {
      this.state.thin = (e.target as HTMLInputElement).checked;
      this.update();
    });
    $("reasons").addEventListener("change", (e) => {
      const box = e.target as HTMLInputElement;
      const reason = box.value as Reason;
      if (box.checked) this.state.include.add(reason);
      else this.state.include.delete(reason);
      this.update();
    });
    $("dropped").addEventListener("click", (e) => {
      if ((e.target as HTMLElement).closest("button")) {
        this.state.drop.clear();
        this.update();
      }
    });
    $("btn-csv").addEventListener("click", () => void this.runExport("csv"));
    $("btn-geojson").addEventListener("click", () => void this.runExport("geojson"));
    $("btn-copy").addEventListener("click", () => void this.runExport("paste"));
    $("btn-share").addEventListener("click", () => void this.copyLink());
  }

  private scheduleUpdate(): void {
    cancelAnimationFrame(this.frame);
    this.frame = requestAnimationFrame(() => {
      this.update();
    });
  }

  private update(opts: { fit?: boolean } = {}): void {
    const s = this.state;
    const all = this.data.locations.get(s.brand) ?? [];
    const platform = RULES.platforms[s.platform];
    const radiusM = toMeters(s.radius, s.unit);
    const selected = selectLocations(all, s);
    // The other side of the thinning switch, to show what it costs or saves.
    const alternative = selectLocations(all, { ...s, thin: !s.thin });
    const thinned = s.thin ? selected : alternative;
    const unthinned = s.thin ? alternative : selected;
    const thinnable = unthinned.length - thinned.length;
    const overlapping = heavyOverlaps(selected, radiusM);
    const selectedIds = new Set(selected.map((l) => l.id));

    // Map
    this.map.setCircles(circles(selected, radiusM, overlapping));
    this.map.setPoints(all, (loc): PointState => {
      if (s.drop.has(loc.id)) return "dropped";
      if (selectedIds.has(loc.id)) return "in";
      return loc.excluded && !s.include.has(loc.excluded) ? "out" : "thinned";
    });
    if (opts.fit) this.map.fitTo(bounds(selected.length ? selected : all));

    // Tally
    $("count").textContent = String(selected.length);
    const left = all.length - selected.length;
    $("count-detail").textContent = `${String(all.length)} found in Overture · ${String(left)} left out`;
    this.renderReasons(all);
    const dropped = $("dropped");
    dropped.hidden = s.drop.size === 0;
    if (s.drop.size) {
      dropped.replaceChildren(
        `${String(s.drop.size)} removed by hand on the map · `,
        Object.assign(el("button", "linklike", "Restore"), { type: "button" }),
      );
    }

    // Platform + radius
    for (const radio of document.querySelectorAll<HTMLInputElement>("input[name=platform]")) {
      radio.checked = radio.value === s.platform;
    }
    for (const radio of document.querySelectorAll<HTMLInputElement>("input[name=unit]")) {
      radio.checked = radio.value === s.unit;
    }
    const lo = platform.min_radius[s.unit];
    const hi = platform.max_radius[s.unit];
    const ruleLine = $("rule-line");
    ruleLine.replaceChildren(
      `${platform.label}: radius ${fmt(lo)}${hi === null ? "+" : `–${fmt(hi)}`} ${s.unit} · up to ${String(platform.max_locations)} locations per ${platform.locations_scope} · `,
      link(platform.sources.radius, "source"),
    );
    const range = $("radius-range", HTMLInputElement);
    const r = RADIUS_RANGE[s.unit];
    Object.assign(range, { min: String(r.min), max: String(r.max), step: String(r.step) });
    range.value = String(s.radius);
    range.setAttribute("aria-valuetext", `${fmt(s.radius)} ${s.unit}`);
    const input = $("radius-input", HTMLInputElement);
    if (document.activeElement !== input) input.value = fmt(s.radius);
    Object.assign(input, { min: "0", step: String(r.step) });

    // Reach
    const share = this.samples ? coverage(this.samples, selected, radiusM) : null;
    const high = share !== null && share >= RULES.coverage_warning_share;
    $("coverage-value").textContent = share === null ? "…" : `${String(Math.round(share * 100))}%`;
    $("coverage-fill").style.width = `${String(Math.round((share ?? 0) * 100))}%`;
    $("coverage").classList.toggle("is-high", high);
    $("coverage-tick").style.left = `${String(RULES.coverage_warning_share * 100)}%`;
    const coverageWarning = $("coverage-warning");
    coverageWarning.hidden = !high;
    coverageWarning.textContent = high
      ? `This is close to targeting all of ${this.data.meta.city.name}. Consider a smaller radius, fewer locations, or plain city-level targeting.`
      : "";
    $("thin", HTMLInputElement).checked = s.thin;
    $("thin-detail").textContent = this.thinText(s.thin, thinnable, overlapping.size, () =>
      this.samples ? [coverage(this.samples, unthinned, radiusM), coverage(this.samples, thinned, radiusM)] : null,
    );

    // Platform rules
    const warnings = platformWarnings(platform, s.radius, s.unit, selected.length);
    const alerts = $("alerts");
    alerts.replaceChildren(
      ...warnings.map((w) => {
        const p = el("p", "callout is-blocking", w.message + " ");
        if (w.source) p.append(link(w.source, "Source"));
        return p;
      }),
    );
    for (const id of ["btn-csv", "btn-copy", "btn-geojson"]) {
      $(id, HTMLButtonElement).disabled = warnings.length > 0 || this.exporting;
    }
    const google = s.platform === "google";
    $("btn-csv").textContent = google ? "Download Ads Editor CSV" : "Download CSV for Meta";
    $("btn-copy").textContent = google ? "Copy locations" : "Copy JSON";
    $("format-note").textContent = google
      ? "One row per radius target, e.g. (1mi:37.78:-122.41), in Google Ads Editor’s Location column. Import, then set the campaign name."
      : "Fields match Meta’s custom_locations targeting (latitude, longitude, radius, distance_unit). Copy gives the JSON for a targeting spec.";

    window.history.replaceState(null, "", serializeState(s));
  }

  private thinText(on: boolean, removed: number, overlapping: number, reach: () => [number, number] | null): string {
    const pct = (x: number) => `${String(Math.round(x * 100))}%`;
    const r = removed ? reach() : null;
    const reachText = r ? `; reach ${pct(r[0])} → ${pct(r[1])}` : "";
    if (on) return `Dropped ${String(removed)} circle${removed === 1 ? "" : "s"} within one radius of a kept one${reachText}.`;
    if (!removed) return "No circles overlap heavily at this radius.";
    return `${String(overlapping)} circles overlap heavily (dark outline). Thinning drops ${String(removed)}${reachText}.`;
  }

  private renderReasons(all: readonly Location[]): void {
    const counts = new Map<Reason, number>();
    for (const loc of all) if (loc.excluded) counts.set(loc.excluded, (counts.get(loc.excluded) ?? 0) + 1);
    const items = REASONS.filter((r) => counts.get(r)).map((reason) => {
      const copy = REASON_COPY[reason];
      const li = el("li");
      const label = el("label", "switch");
      const box = el("input");
      Object.assign(box, { type: "checkbox", value: reason, checked: this.state.include.has(reason) });
      const text = el("span", "switch-text");
      const head = el("span", "reason-head");
      head.append(el("span", undefined, copy.label), el("span", "reason-count", String(counts.get(reason) ?? 0)));
      text.append(head, el("small", undefined, copy.describe(this.data.meta)));
      label.append(box, el("span", "switch-ui"), text);
      li.append(label);
      return li;
    });
    $("reasons").replaceChildren(...items);
    $("excluded-section").hidden = items.length === 0;
  }

  private showLocation(id: string, anchor: [number, number]): void {
    const loc = this.data.locations.get(this.state.brand)?.find((l) => l.id === id);
    if (!loc) return;
    const s = this.state;
    const box = el("div", "pop");
    box.append(el("strong", undefined, loc.name ?? "Unnamed place"));
    if (loc.address) box.append(el("p", "pop-address", loc.address));
    const facts = el("dl");
    const fact = (k: string, v: string) => {
      facts.append(el("dt", undefined, k), el("dd", undefined, v));
    };
    fact("Status", loc.status?.replace("_", " ") ?? "not set");
    fact("Confidence", loc.confidence.toFixed(2));
    fact("Matched by", loc.match === "brand" ? "brand tag" : "name only");
    fact("Sources", sourceLabel(loc.sources));
    box.append(facts);

    const included = selectLocations([loc], s).length === 1;
    if (s.drop.has(loc.id) || included) {
      const dropped = s.drop.has(loc.id);
      const button = el("button", "btn small", dropped ? "Add back to the list" : "Remove from the list");
      button.type = "button";
      button.addEventListener("click", () => {
        if (dropped) s.drop.delete(loc.id);
        else s.drop.add(loc.id);
        this.map.closePopup();
        this.update();
      });
      box.append(button);
    } else if (loc.excluded && !s.include.has(loc.excluded)) {
      box.append(el("p", "pop-note", `Left out: ${REASON_COPY[loc.excluded].describe(this.data.meta)}`));
    } else {
      box.append(el("p", "pop-note", "Thinned out: its center is within one radius of a kept location."));
    }
    this.map.showPopup(anchor, box);
  }

  private setService(status: ApiStatus): void {
    const node = $("service");
    node.dataset["status"] = status;
    $("service-text").textContent = SERVICE_TEXT[status];
  }

  private setStatus(text: string, tone: "info" | "ok" | "error" = "info", extra?: Node): void {
    const status = $("export-status");
    status.dataset["tone"] = tone;
    status.replaceChildren(text);
    if (extra) status.append(" ", extra);
  }

  private async runExport(format: ExportFormat): Promise<void> {
    if (this.exporting) return;
    const s = this.state;
    this.exporting = true;
    this.update();
    this.setStatus("Preparing export…");
    const slow = setTimeout(() => {
      this.setService("waking");
      this.setStatus("Waking up the export service. Free hosting sleeps when idle, so the first export can take up to a minute.");
    }, 1500);
    let result: ExportResult;
    try {
      result = await requestExport({
        brand: s.brand,
        platform: s.platform,
        radius: s.radius,
        unit: s.unit,
        include: [...s.include],
        drop: [...s.drop],
        thin: s.thin,
        format,
      });
    } finally {
      clearTimeout(slow);
      this.exporting = false;
      this.update();
    }

    if (!result.ok) {
      if (result.kind === "blocked") {
        this.setStatus(`Blocked: ${result.message}`, "error", result.source ? link(result.source, "Source") : undefined);
      } else {
        this.setService("down");
        const retry = Object.assign(el("button", "linklike", "Try again"), { type: "button" });
        retry.addEventListener("click", () => void this.runExport(format));
        this.setStatus(result.message, "error", retry);
      }
      return;
    }
    this.setService("ready");
    const what = `${String(result.count)} location${result.count === 1 ? "" : "s"}`;
    if (format === "paste") {
      const copied = await copyText(result.text);
      this.setStatus(copied ? `Copied ${what} to the clipboard.` : `Your browser blocked the clipboard; copy ${what} from the box.`, copied ? "ok" : "info");
      if (!copied) showManualCopy(result.text);
      return;
    }
    download(result.text, result.filename, result.mediaType);
    this.setStatus(`Downloaded ${result.filename} (${what}).`, "ok");
  }

  private async copyLink(): Promise<void> {
    const copied = await copyText(window.location.href);
    this.setStatus(copied ? "Link copied. It reproduces this exact view." : "Copy the link from the address bar.", copied ? "ok" : "info");
  }
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function showManualCopy(text: string): void {
  const dialog = el("dialog", "copy-dialog");
  const area = el("textarea");
  area.readOnly = true;
  area.value = text;
  const close = Object.assign(el("button", "btn primary", "Done"), { type: "button" });
  close.addEventListener("click", () => {
    dialog.close();
  });
  dialog.addEventListener("close", () => {
    dialog.remove();
  });
  dialog.append(el("h2", undefined, "Copy the export"), area, close);
  document.body.append(dialog);
  dialog.showModal();
  area.select();
}

function download(text: string, filename: string, mediaType: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: mediaType }));
  const a = Object.assign(el("a"), { href: url, download: filename });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 1000);
}

async function boot(): Promise<void> {
  const root = $("app");
  root.dataset["state"] = "loading";
  $("fatal").hidden = true;
  const controller = new AbortController();
  const timer = setTimeout(() => {
    controller.abort();
  }, 20_000);
  try {
    const data = await loadDataset(controller.signal);
    root.dataset["state"] = "ready";
    new App(data);
  } catch (error) {
    root.dataset["state"] = "error";
    $("fatal").hidden = false;
    $("fatal-detail").textContent =
      error instanceof Error && error.name !== "AbortError"
        ? `The data files did not load (${error.message}). Check your connection and try again.`
        : "Loading took too long. Check your connection and try again.";
    console.error(error);
  } finally {
    clearTimeout(timer);
  }
}

$("fatal-retry").addEventListener("click", () => void boot());
void boot();
