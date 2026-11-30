/** Dashboard calculations. They do not use React, so they are easy to test. */

import type { Dashboard } from "./data";

export interface Filters {
  /** Positions in data.months. Both months are included. */
  from: number;
  to: number;
  /** Position in data.specialties, or null for all of them. */
  specialty: number | null;
}

export interface RankedItem {
  id: number;
  label: string;
  detail?: string;
  reports: number;
  /** Share of all reports that match the filters, from 0 to 1. */
  share: number;
}

export interface Increase {
  month: string;
  code: string;
  name: string;
  reports: number;
  perDay: number;
  usualPerDay: number;
  timesUsual: number;
}

export interface TimePoint {
  month: string;
  reports: number | null;
  perDay: number | null;
  medianDelay: number | null;
  p90Delay: number | null;
  /** Share of reports with valid dates, from 0 to 1. */
  delayCoverage: number | null;
}

export interface Summary {
  reports: number;
  perDay: number;
  productTypes: number;
  timeline: TimePoint[];
  problems: RankedItem[];
  products: RankedItem[];
  increases: Increase[];
  quality: { label: string; reports: number; share: number }[];
}

// Same order as the last 7 values in each reportCounts row
const QUALITY_LABELS = [
  "Sin código de producto",
  "Sin problema registrado",
  "Sin fecha del evento",
  "Fecha del evento inválida",
  "Evento posterior al reporte",
  "Con varios dispositivos",
  "Con problemas repetidos",
];

// These rules must match product_increases in sql/analysis.sql.
const PREVIOUS_MONTHS = 3;
const MIN_REPORTS = 100;
const MIN_TIMES_USUAL = 2;
const MAX_INCREASES = 20;

/** Convert YYYY-MM to a number, so consecutive months differ by 1. */
export function monthNumber(id: string): number {
  const [year = 0, month = 0] = id.split("-").map(Number);
  return year * 12 + month - 1;
}

/** List all calendar months, including those without data, to show the gaps. */
export function calendarMonths(first: string, last: string): string[] {
  const months: string[] = [];
  for (let value = monthNumber(first); value <= monthNumber(last); value += 1) {
    months.push(`${Math.floor(value / 12)}-${String((value % 12) + 1).padStart(2, "0")}`);
  }
  return months;
}

function matches(row: number[], filters: Filters): boolean {
  const month = row[0]!;
  return (
    month >= filters.from &&
    month <= filters.to &&
    (filters.specialty === null || row[1] === filters.specialty)
  );
}

/** Add up the reports for each product or problem. */
function totalsById(rows: number[][], filters: Filters): Map<number, number> {
  const totals = new Map<number, number>();
  for (const row of rows) {
    if (matches(row, filters)) totals.set(row[2]!, (totals.get(row[2]!) ?? 0) + row[3]!);
  }
  return totals;
}

function rank(
  totals: Map<number, number>,
  reports: number,
  describe: (id: number) => { label: string; detail?: string },
): RankedItem[] {
  return [...totals]
    .map(([id, count]) => ({
      id,
      ...describe(id),
      reports: count,
      share: reports > 0 ? count / reports : 0,
    }))
    // IDs are in alphabetical order, so ties always have the same order.
    .sort((a, b) => b.reports - a.reports || a.id - b.id);
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? sorted[middle]!
    : (sorted[middle - 1]! + sorted[middle]!) / 2;
}

/**
 * Compare each month with the median of the 3 months before it.
 * Months before the selected period can be used for this comparison.
 */
export function findIncreases(data: Dashboard, filters: Filters): Increase[] {
  // Every month starts at zero, because months with no reports also count.
  const counts = new Map<number, number[]>();
  for (const [month, specialty, product, reports] of data.productCounts) {
    if (filters.specialty !== null && specialty !== filters.specialty) continue;
    const byMonth = counts.get(product!) ?? data.months.map(() => 0);
    byMonth[month!]! += reports!;
    counts.set(product!, byMonth);
  }

  const increases: Increase[] = [];
  for (let index = Math.max(filters.from, PREVIOUS_MONTHS); index <= filters.to; index += 1) {
    const month = data.months[index]!;
    const oldest = data.months[index - PREVIOUS_MONTHS]!;
    // Skip this month if any of the 3 previous months is missing.
    if (monthNumber(month.id) - monthNumber(oldest.id) !== PREVIOUS_MONTHS) continue;

    for (const [product, byMonth] of counts) {
      const reports = byMonth[index]!;
      const previous = byMonth.slice(index - PREVIOUS_MONTHS, index);
      const previousTotal = previous.reduce((sum, value) => sum + value, 0);
      if (reports < MIN_REPORTS || previousTotal < MIN_REPORTS) continue;

      const perDay = reports / month.days;
      const usualPerDay = median(
        previous.map((value, i) => value / data.months[index - PREVIOUS_MONTHS + i]!.days),
      );
      if (usualPerDay === 0 || perDay < MIN_TIMES_USUAL * usualPerDay) continue;
      const { code, name } = data.products[product]!;
      increases.push({
        month: month.id, code, name, reports, perDay, usualPerDay,
        timesUsual: perDay / usualPerDay,
      });
    }
  }
  const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
  return increases
    .sort((a, b) =>
      b.timesUsual - a.timesUsual || compare(a.month, b.month) || compare(a.code, b.code))
    .slice(0, MAX_INCREASES);
}

/** Calculate everything shown in the dashboard with the same filters. */
export function summarize(data: Dashboard, filters: Filters): Summary {
  const monthTotals = data.months.map(() => 0);
  const quality = QUALITY_LABELS.map(() => 0);
  let reports = 0;
  for (const row of data.reportCounts) {
    if (!matches(row, filters)) continue;
    reports += row[2]!;
    monthTotals[row[0]!]! += row[2]!;
    quality.forEach((_, i) => (quality[i]! += row[i + 3]!));
  }

  const selected = data.months.slice(filters.from, filters.to + 1);
  const days = selected.reduce((sum, month) => sum + month.days, 0);
  const products = totalsById(data.productCounts, filters);

  // Medians cannot be combined, so use the one already calculated for each month.
  const delays = new Map(
    data.delays
      .filter((row) => row[1] === (filters.specialty ?? -1))
      .map((row) => [row[0]!, row]),
  );
  const position = new Map(data.months.map((month, index) => [month.id, index]));
  const timeline = calendarMonths(selected[0]!.id, selected.at(-1)!.id).map((month) => {
    const index = position.get(month);
    if (index === undefined) {
      return {
        month, reports: null, perDay: null,
        medianDelay: null, p90Delay: null, delayCoverage: null,
      };
    }
    const total = monthTotals[index]!;
    const delay = delays.get(index);
    return {
      month,
      reports: total,
      perDay: total / data.months[index]!.days,
      medianDelay: delay?.[3] ?? null,
      p90Delay: delay?.[4] ?? null,
      delayCoverage: total > 0 ? (delay?.[2] ?? 0) / total : null,
    };
  });

  return {
    reports,
    perDay: reports / days,
    productTypes: products.size,
    timeline,
    problems: rank(totalsById(data.problemCounts, filters), reports, (id) => ({
      label: data.problems[id]!,
    })),
    products: rank(products, reports, (id) => ({
      label: data.products[id]!.name,
      detail: data.products[id]!.code,
    })),
    increases: findIncreases(data, filters),
    quality: QUALITY_LABELS.map((label, i) => ({
      label,
      reports: quality[i]!,
      share: reports > 0 ? quality[i]! / reports : 0,
    })),
  };
}
