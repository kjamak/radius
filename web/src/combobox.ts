/** Accessible brand search (WAI-ARIA combobox with a listbox popup). */
import type { Brand } from "./types";

const MAX_RESULTS = 60;

function fold(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/['’`]/g, "");
}

/** Brands whose name (or a merged variant) contains the query; prefix matches first. */
export function searchBrands(brands: readonly Brand[], query: string): Brand[] {
  const q = fold(query.trim());
  if (!q) return brands.slice(0, MAX_RESULTS);
  const scored: [number, Brand][] = [];
  for (const brand of brands) {
    const names = [brand.name, ...brand.variants].map(fold);
    if (names.some((n) => n.startsWith(q))) scored.push([0, brand]);
    else if (names.some((n) => n.includes(q))) scored.push([1, brand]);
  }
  // brands is already sorted by count, and sort() is stable.
  return scored
    .sort((a, b) => a[0] - b[0])
    .slice(0, MAX_RESULTS)
    .map(([, b]) => b);
}

export interface ComboboxOptions {
  input: HTMLInputElement;
  list: HTMLUListElement;
  brands: readonly Brand[];
  onSelect: (brand: Brand) => void;
}

export function createCombobox({ input, list, brands, onSelect }: ComboboxOptions): {
  setValue(brand: Brand | undefined): void;
} {
  let results: Brand[] = [];
  let active = -1;
  let committed = "";

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };

  const highlight = (index: number) => {
    active = index;
    list.querySelectorAll<HTMLElement>("[role=option]").forEach((el, i) => {
      el.setAttribute("aria-selected", String(i === index));
      if (i === index) {
        input.setAttribute("aria-activedescendant", el.id);
        el.scrollIntoView({ block: "nearest" });
      }
    });
  };

  const render = () => {
    results = searchBrands(brands, input.value === committed ? "" : input.value);
    list.replaceChildren();
    if (!results.length) {
      const empty = document.createElement("li");
      empty.className = "combo-empty";
      empty.textContent = `No chain called “${input.value.trim()}” in this city. Try a shorter name.`;
      list.append(empty);
    }
    results.forEach((brand, i) => {
      const li = document.createElement("li");
      li.id = `brand-opt-${String(i)}`;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      const name = document.createElement("span");
      name.className = "opt-name";
      name.textContent = brand.name;
      const count = document.createElement("span");
      count.className = "opt-count";
      count.textContent = String(brand.count);
      count.title = `${String(brand.count)} locations included by default, ${String(brand.total)} found`;
      li.append(name, count);
      li.addEventListener("mousedown", (e) => {
        e.preventDefault(); // keep focus in the input
        choose(i);
      });
      list.append(li);
    });
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    highlight(results.length ? 0 : -1);
  };

  const choose = (index: number) => {
    const brand = results[index];
    if (!brand) return;
    committed = brand.name;
    input.value = brand.name;
    close();
    onSelect(brand);
  };

  input.addEventListener("focus", () => {
    input.select();
    render();
  });
  input.addEventListener("input", render);
  input.addEventListener("blur", () => {
    close();
    input.value = committed;
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) {
        render();
        return;
      }
      const step = e.key === "ArrowDown" ? 1 : -1;
      highlight(Math.max(0, Math.min(results.length - 1, active + step)));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (!list.hidden && active >= 0) choose(active);
    } else if (e.key === "Escape") {
      close();
      input.value = committed;
      input.select();
    }
  });

  return {
    setValue(brand) {
      committed = brand?.name ?? "";
      input.value = committed;
    },
  };
}
