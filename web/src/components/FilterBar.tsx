import type { Dashboard } from "../data";
import { formatMonth } from "../format";
import type { Filters } from "../metrics";

interface Props {
  data: Dashboard;
  filters: Filters;
  onChange: (filters: Filters) => void;
}

/** One group of filters for the whole page, so all results always match. */
export function FilterBar({ data, filters, onChange }: Props) {
  const last = data.months.length - 1;
  const presets = [
    { label: "Todo", from: 0 },
    { label: "Últimos 6", from: last - 5 },
    { label: "Últimos 3", from: last - 2 },
  ].filter((preset, index) => index === 0 || preset.from > 0);
  const changed = filters.from !== 0 || filters.to !== last || filters.specialty !== null;

  return (
    <form className="filters" aria-label="Filtros" onSubmit={(event) => event.preventDefault()}>
      <div className="presets" role="group" aria-label="Meses con datos">
        {presets.map((preset) => (
          <button
            key={preset.label}
            type="button"
            aria-pressed={filters.from === preset.from && filters.to === last}
            onClick={() => onChange({ ...filters, from: preset.from, to: last })}
          >
            {preset.label}
          </button>
        ))}
      </div>
      <label>
        <span>Desde</span>
        <select
          value={filters.from}
          onChange={(event) => {
            const from = Number(event.target.value);
            // Keep the first month before the last one.
            onChange({ ...filters, from, to: Math.max(from, filters.to) });
          }}
        >
          {data.months.map((month, index) => (
            <option key={month.id} value={index}>{formatMonth(month.id)}</option>
          ))}
        </select>
      </label>
      <label>
        <span>Hasta</span>
        <select
          value={filters.to}
          onChange={(event) => {
            const to = Number(event.target.value);
            onChange({ ...filters, to, from: Math.min(to, filters.from) });
          }}
        >
          {data.months.map((month, index) => (
            <option key={month.id} value={index}>{formatMonth(month.id)}</option>
          ))}
        </select>
      </label>
      <label className="specialty">
        <span>Especialidad</span>
        <select
          value={filters.specialty ?? ""}
          onChange={(event) => {
            const value = event.target.value;
            onChange({ ...filters, specialty: value === "" ? null : Number(value) });
          }}
        >
          <option value="">Todas las especialidades</option>
          {data.specialties.map((name, index) => (
            <option key={name} value={index}>{name}</option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="text-button"
        disabled={!changed}
        onClick={() => onChange({ from: 0, to: last, specialty: null })}
      >
        Limpiar
      </button>
    </form>
  );
}
