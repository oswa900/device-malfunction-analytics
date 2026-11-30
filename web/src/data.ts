/** Data created by `python -m malfunctions export-web`. */

export interface Dashboard {
  schemaVersion: number;
  source: "openfda" | "synthetic";
  dataVersions: string[];
  months: { id: string; days: number }[];
  specialties: string[];
  products: { code: string; name: string }[];
  problems: string[];
  /** [month, specialty, reports, 7 data quality counts] */
  reportCounts: number[][];
  /** [month, specialty, product, reports] */
  productCounts: number[][];
  /** [month, specialty, problem, reports] */
  problemCounts: number[][];
  /** [month, specialty (-1 = all), reports with valid dates, median, p90] */
  delays: number[][];
  /** SQL results used only by the tests */
  expected: {
    reports: number;
    topProblems: [string, number][];
    topProducts: [string, number][];
    increases: { month: string; code: string; reports: number; timesUsual: number }[];
  };
}

function isTable(value: unknown, width: number): value is number[][] {
  return (
    Array.isArray(value) &&
    value.every(
      (row) => Array.isArray(row) && row.length === width && row.every(Number.isFinite),
    )
  );
}

/** Check the file before using it. A clear error is better than wrong charts. */
export function parseDashboard(value: unknown): Dashboard {
  const data = value as Partial<Dashboard> | null;
  const valid =
    typeof data === "object" &&
    data !== null &&
    data.schemaVersion === 1 &&
    (data.source === "openfda" || data.source === "synthetic") &&
    Array.isArray(data.months) &&
    data.months.length > 0 &&
    data.months.every((month) => /^\d{4}-\d{2}$/.test(month.id) && month.days > 0) &&
    [data.specialties, data.products, data.problems, data.dataVersions].every(Array.isArray) &&
    isTable(data.reportCounts, 10) &&
    isTable(data.productCounts, 4) &&
    isTable(data.problemCounts, 4) &&
    isTable(data.delays, 5);
  if (!valid) throw new Error("El archivo de datos no tiene el formato esperado.");
  return data as Dashboard;
}

export async function loadDashboard(signal: AbortSignal): Promise<Dashboard> {
  const response = await fetch(`${import.meta.env.BASE_URL}data/dashboard.json`, { signal });
  if (!response.ok) throw new Error(`No se pudieron cargar los datos (HTTP ${response.status}).`);
  return parseDashboard(await response.json());
}
