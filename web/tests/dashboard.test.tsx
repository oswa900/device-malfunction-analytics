import { readFileSync } from "node:fs";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DashboardView } from "../src/App";
import { axisTicks, linePath } from "../src/components/LineChart";
import { parseDashboard } from "../src/data";
import type { Dashboard } from "../src/data";
import { formatMonth } from "../src/format";
import { calendarMonths, findIncreases, summarize } from "../src/metrics";

const file = new URL("../public/data/dashboard.json", import.meta.url);
const published = parseDashboard(JSON.parse(readFileSync(file, "utf-8")));
const all = { from: 0, to: published.months.length - 1, specialty: null };

/** Small example: 3 reports in January (31 days) and 1 in March (31 days). */
const small: Dashboard = {
  schemaVersion: 1,
  source: "synthetic",
  dataVersions: ["test"],
  months: [{ id: "2024-01", days: 31 }, { id: "2024-03", days: 31 }],
  specialties: ["A", "B"],
  products: [{ code: "P1", name: "Pump" }, { code: "P2", name: "Bed" }],
  problems: ["Break", "Leak"],
  reportCounts: [
    [0, 0, 2, 0, 1, 0, 0, 0, 0, 1],
    [0, 1, 1, 1, 0, 0, 0, 0, 0, 0],
    [1, 0, 1, 0, 0, 1, 0, 0, 0, 0],
  ],
  productCounts: [[0, 0, 0, 2], [1, 0, 1, 1]],
  problemCounts: [[0, 0, 1, 2], [0, 1, 1, 1], [1, 0, 0, 1]],
  delays: [[0, -1, 2, 6, 9.2], [0, 0, 1, 4, 4]],
  expected: { reports: 4, topProblems: [], topProducts: [], increases: [] },
};

/** One product, with the number of reports for each month. */
function productData(reports: number[], ids?: string[]): Dashboard {
  const months = reports.map((_, i) => ({
    id: ids?.[i] ?? `2024-0${i + 1}`,
    days: 30,
  }));
  return {
    ...small,
    months,
    productCounts: reports.flatMap((count, i) => (count ? [[i, 0, 0, count]] : [])),
  };
}

const increasesIn = (data: Dashboard, specialty: number | null = null) =>
  findIncreases(data, { from: 0, to: data.months.length - 1, specialty });

describe("published data compared with SQL", () => {
  const summary = summarize(published, all);

  it("has the same totals and rankings", () => {
    expect(summary.reports).toBe(published.expected.reports);
    expect(summary.problems.slice(0, 10).map((p) => [p.label, p.reports])).toEqual(
      published.expected.topProblems,
    );
    expect(summary.products.slice(0, 10).map((p) => [p.detail, p.reports])).toEqual(
      published.expected.topProducts,
    );
  });

  it("finds the same increases", () => {
    const found = summary.increases.map(({ month, code, reports }) => ({ month, code, reports }));
    expect(found).toEqual(
      published.expected.increases.map(({ month, code, reports }) => ({ month, code, reports })),
    );
    summary.increases.forEach((item, i) => {
      expect(item.timesUsual).toBeCloseTo(published.expected.increases[i]!.timesUsual, 5);
    });
  });

  it("gets the same total by adding up all the specialties", () => {
    const total = published.specialties
      .map((_, specialty) => summarize(published, { ...all, specialty }).reports)
      .reduce((sum, value) => sum + value, 0);
    expect(total).toBe(published.expected.reports);
  });
});

describe("filters", () => {
  it("matches the hand-calculated results", () => {
    const result = summarize(small, { from: 0, to: 1, specialty: null });
    expect(result.reports).toBe(4);
    expect(result.perDay).toBeCloseTo(4 / 62); // only months with data
    expect(result.productTypes).toBe(2);
    expect(result.problems.map((p) => [p.label, p.share])).toEqual([["Leak", 0.75], ["Break", 0.25]]);
    expect(result.quality.map((q) => q.reports)).toEqual([1, 1, 1, 0, 0, 0, 1]);
  });

  it("uses the same filters for all results", () => {
    const result = summarize(small, { from: 0, to: 0, specialty: 0 });
    expect(result.reports).toBe(2);
    expect(result.products.map((p) => p.label)).toEqual(["Pump"]);
    expect(result.problems).toMatchObject([{ label: "Leak", reports: 2, share: 1 }]);
    expect(result.timeline[0]).toMatchObject({ medianDelay: 4, delayCoverage: 0.5 });
  });

  it("uses the median for all specialties, not an average", () => {
    const result = summarize(small, { from: 0, to: 0, specialty: null });
    expect(result.timeline[0]!.medianDelay).toBe(6);
  });

  it("shows missing months as empty, not as zero", () => {
    const { timeline } = summarize(small, { from: 0, to: 1, specialty: null });
    expect(timeline.map((p) => [p.month, p.reports])).toEqual([
      ["2024-01", 3], ["2024-02", null], ["2024-03", 1],
    ]);
  });

  it("works when there are no results", () => {
    const result = summarize(small, { from: 1, to: 1, specialty: 1 });
    expect(result).toMatchObject({ reports: 0, perDay: 0, problems: [], products: [] });
    expect(result.quality.every((item) => item.share === 0)).toBe(true);
  });
});

describe("increases", () => {
  it.each([[119, 0], [120, 1], [240, 1]])("with %i reports finds %i", (reports, found) => {
    expect(increasesIn(productData([60, 60, 60, reports]))).toHaveLength(found);
  });

  it("needs enough previous reports and a usual value above zero", () => {
    expect(increasesIn(productData([30, 30, 30, 400]))).toEqual([]);
    expect(increasesIn(productData([150, 0, 0, 400]))).toEqual([]);
  });

  it("needs three consecutive previous months", () => {
    const ids = ["2024-01", "2024-03", "2024-04", "2024-05"];
    expect(increasesIn(productData([60, 60, 60, 400], ids))).toEqual([]);
  });

  it("can use months before the selected period", () => {
    const data = productData([60, 60, 60, 240]);
    expect(findIncreases(data, { from: 3, to: 3, specialty: null })).toHaveLength(1);
    expect(findIncreases(data, { from: 0, to: 2, specialty: null })).toEqual([]);
    expect(increasesIn(data, 1)).toEqual([]);
  });
});

describe("charts and text", () => {
  it("does not connect points across a gap", () => {
    const path = linePath([1, 2, null, 3], (x) => x, (y) => y);
    expect(path).toBe("M0.0,1.0L1.0,2.0M3.0,3.0");
  });

  it.each([0, 0.4, 7, 98, 12345])("has enough axis values for %d", (maximum) => {
    const ticks = axisTicks(maximum);
    expect(ticks[0]).toBe(0);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(maximum);
    expect(ticks.length).toBeLessThanOrEqual(7);
  });

  it("handles a change of year", () => {
    expect(calendarMonths("2023-11", "2024-02")).toEqual([
      "2023-11", "2023-12", "2024-01", "2024-02",
    ]);
    expect(formatMonth("2024-01")).toBe("ene 2024");
  });
});

describe("page", () => {
  it("shows a warning for synthetic data only", () => {
    const warning = "Datos sintéticos: no son resultados de openFDA";
    expect(renderToString(<DashboardView data={small} />)).toContain(warning);
    expect(renderToString(<DashboardView data={{ ...small, source: "openfda" }} />)).not.toContain(
      warning,
    );
  });

  it("shows API text as text, not as HTML", () => {
    const html = renderToString(
      <DashboardView data={{ ...small, problems: ["Break", "<img src=x onerror=alert(1)>"] }} />,
    );
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;img src=x");
  });

  it.each([
    null, {}, { ...small, schemaVersion: 2 }, { ...small, months: [] },
    { ...small, productCounts: [[0, 0, "1", 2]] }, { ...small, delays: [[0, 1]] },
  ])("rejects invalid data (case %#)", (value) => {
    expect(() => parseDashboard(value)).toThrow("formato esperado");
  });
});
