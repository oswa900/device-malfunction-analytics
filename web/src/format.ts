/** Show numbers and dates in the format used in Mexico. */

const integer = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("es-MX", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const percent = new Intl.NumberFormat("es-MX", {
  style: "percent",
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const MONTHS = [
  "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic",
];

export const formatInteger = (value: number) => integer.format(value);
export const formatDecimal = (value: number) => decimal.format(value);
export const formatPercent = (value: number) => percent.format(value);

/** Show one decimal for small values so they do not become 0. */
export const formatRate = (value: number) =>
  value > 0 && value < 100 ? formatDecimal(value) : formatInteger(value);

/** "2024-03" -> "mar 2024". Using text avoids time zone errors. */
export function formatMonth(id: string): string {
  const [year, month] = id.split("-");
  return `${MONTHS[Number(month) - 1] ?? month} ${year}`;
}
