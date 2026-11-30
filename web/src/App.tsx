import { useEffect, useMemo, useState } from "react";
import { BarList } from "./components/BarList";
import { Card, DataTable, TableDetails } from "./components/Card";
import { FilterBar } from "./components/FilterBar";
import { LineChart } from "./components/LineChart";
import { ThemeButton } from "./components/ThemeButton";
import { loadDashboard } from "./data";
import type { Dashboard } from "./data";
import {
  formatDecimal, formatInteger, formatMonth, formatPercent, formatRate,
} from "./format";
import { summarize } from "./metrics";
import type { Filters } from "./metrics";

const show = (value: number | null, format: (value: number) => string) =>
  value === null ? "Sin datos" : format(value);

export function DashboardView({ data }: { data: Dashboard }) {
  const [filters, setFilters] = useState<Filters>({
    from: 0,
    to: data.months.length - 1,
    specialty: null,
  });
  // Calculate again only when the data or the filters change.
  const summary = useMemo(() => summarize(data, filters), [data, filters]);
  const { timeline } = summary;
  const months = timeline.map((point) => point.month);
  const synthetic = data.source === "synthetic";
  const topProblem = summary.problems[0];
  const specialty =
    filters.specialty === null ? "Todas las especialidades" : data.specialties[filters.specialty];
  const period =
    `${formatMonth(data.months[filters.from]!.id)} a ${formatMonth(data.months[filters.to]!.id)}`;

  return (
    <>
      <header className="hero">
        <div className="container">
          <nav>
            <span className="brand">
              <img src="./icon.svg" alt="" width="32" height="32" /> Señales
            </span>
            <ThemeButton />
          </nav>
          <p className={synthetic ? "badge synthetic" : "badge"}>
            {synthetic ? "⚠ Datos sintéticos: no son resultados de openFDA" : "Datos públicos de openFDA"}
          </p>
          <h1>Reportes de fallas de dispositivos médicos</h1>
          <p className="lead">
            Explora tendencias, problemas frecuentes y cambios que conviene revisar.
          </p>
        </div>
      </header>

      <main className="container">
        <FilterBar data={data} filters={filters} onChange={setFilters} />
        <p className="visually-hidden" aria-live="polite">
          {formatInteger(summary.reports)} reportes. {period}. {specialty}.
        </p>

        <section className="tiles" aria-label="Resumen">
          <div className="tile main-tile">
            <span>Reportes</span>
            <strong>{formatInteger(summary.reports)}</strong>
            <small>{period}</small>
          </div>
          <div className="tile">
            <span>Reportes por día</span>
            <strong>{formatRate(summary.perDay)}</strong>
            <small>Promedio de los meses con datos</small>
          </div>
          <div className="tile">
            <span>Tipos de producto</span>
            <strong>{formatInteger(summary.productTypes)}</strong>
            <small>Con al menos un reporte</small>
          </div>
          <div className="tile">
            <span>Problema más reportado</span>
            <strong className="tile-text">{topProblem?.label ?? "Sin datos"}</strong>
            <small>{topProblem ? `En ${formatPercent(topProblem.share)} de los reportes` : "—"}</small>
          </div>
        </section>

        <aside className="notice">
          <strong>Un reporte no confirma una falla ni su causa.</strong> Puede estar incompleto
          o sin verificar. Como no se sabe cuántos dispositivos están en uso, estos datos{" "}
          <strong>no permiten calcular tasas de falla ni comparar la seguridad de los
          productos</strong>. No los uses para tomar decisiones médicas.
        </aside>

        {summary.reports === 0 ? (
          <p className="card empty">No hay reportes con estos filtros.</p>
        ) : (
          <div className="grid-layout">
            <Card
              wide
              title="Reportes recibidos por día"
              description="Se muestra el promedio diario porque los meses tienen distinta duración."
            >
              <LineChart
                label="Reportes recibidos por día en cada mes"
                months={months}
                format={formatRate}
                series={[{
                  name: "reportes por día",
                  color: "var(--series-1)",
                  values: timeline.map((point) => point.perDay),
                }]}
                note={(index) => {
                  const total = timeline[index]?.reports ?? null;
                  return total === null ? null : `${formatInteger(total)} en el mes`;
                }}
              />
              <TableDetails
                caption="Reportes por mes"
                headers={["Mes", "Reportes", "Por día"]}
                rows={timeline.map((point) => [
                  formatMonth(point.month),
                  show(point.reports, formatInteger),
                  show(point.perDay, formatRate),
                ])}
              />
            </Card>

            <Card
              title="Problemas más reportados"
              description="Cada problema cuenta una vez por reporte. Los porcentajes pueden sumar más de 100 %."
            >
              <BarList items={summary.problems} emptyText="No hay problemas registrados." />
            </Card>

            <Card
              title="Productos con más reportes"
              description="Más reportes no significa que un producto sea menos seguro: quizá se usa más."
            >
              <BarList items={summary.products} emptyText="No hay códigos de producto." />
            </Card>

            <Card
              wide
              title="Aumentos por revisar"
              description="Meses con al menos el doble de reportes por día que la mediana de los 3 meses anteriores. Se exigen 100 reportes en el mes y 100 en esos 3 meses juntos. Se muestran hasta 20. Un aumento no demuestra un problema de calidad."
            >
              {summary.increases.length === 0 ? (
                <p className="empty">Ningún producto cumple estas condiciones.</p>
              ) : (
                <DataTable
                  caption="Aumentos por revisar"
                  textColumns={2}
                  headers={["Producto", "Mes", "Reportes", "Por día", "Habitual por día", "Veces lo habitual"]}
                  rows={summary.increases.map((item) => [
                    `${item.code} · ${item.name}`,
                    formatMonth(item.month),
                    formatInteger(item.reports),
                    formatRate(item.perDay),
                    formatRate(item.usualPerDay),
                    `${formatDecimal(item.timesUsual)}×`,
                  ])}
                />
              )}
            </Card>

            <Card
              title="Días entre el evento y el reporte"
              description="Solo incluye fechas válidas. P90: el 90 % se recibió en esa cantidad de días o menos."
            >
              <LineChart
                label="Días entre el evento y el reporte en cada mes"
                months={months}
                format={(value) => `${formatDecimal(value)} días`}
                series={[
                  {
                    name: "Mediana",
                    color: "var(--series-1)",
                    values: timeline.map((point) => point.medianDelay),
                  },
                  {
                    name: "P90",
                    color: "var(--series-2)",
                    values: timeline.map((point) => point.p90Delay),
                  },
                ]}
                note={(index) => {
                  const coverage = timeline[index]?.delayCoverage ?? null;
                  return coverage === null ? null : `Cobertura: ${formatPercent(coverage)}`;
                }}
              />
              <TableDetails
                caption="Días entre el evento y el reporte"
                headers={["Mes", "Mediana", "P90", "Cobertura"]}
                rows={timeline.map((point) => [
                  formatMonth(point.month),
                  show(point.medianDelay, formatDecimal),
                  show(point.p90Delay, formatDecimal),
                  show(point.delayCoverage, formatPercent),
                ])}
              />
            </Card>

            <Card
              title="Calidad de los datos"
              description="Porcentaje de reportes con cada situación. Un reporte puede tener varias."
            >
              <ul className="meters">
                {summary.quality.map((item) => (
                  <li key={item.label}>
                    <span>{item.label}</span>
                    <span className="meter-value">
                      <strong>{formatPercent(item.share)}</strong> ({formatInteger(item.reports)})
                    </span>
                    <span className="meter-track" aria-hidden="true">
                      <span style={{ width: `${item.share * 100}%` }} />
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        )}

        <section className="process" aria-labelledby="process-title">
          <h2 id="process-title">Cómo se procesan los datos</h2>
          <ol>
            <li><strong>Descargar</strong><span>Python obtiene los reportes por páginas y puede continuar una descarga interrumpida.</span></li>
            <li><strong>Limpiar</strong><span>Quita los problemas repetidos y no guarda fabricantes, pacientes ni textos libres.</span></li>
            <li><strong>Comprobar</strong><span>Solo se analizan los meses con todos los reportes esperados.</span></li>
            <li><strong>Analizar</strong><span>DuckDB consulta los archivos Parquet y crea el resumen que usa esta página.</span></li>
          </ol>
        </section>
      </main>

      <footer className="container">
        <p>
          Proyecto académico, sin relación con la FDA.{" "}
          {synthetic
            ? "Esta versión usa datos sintéticos."
            : `Versión de los datos: ${data.dataVersions.join(", ")}.`}
        </p>
        <a href="https://open.fda.gov/apis/device/event/" target="_blank" rel="noreferrer">
          Acerca de la API de openFDA
        </a>
      </footer>
    </>
  );
}

export function App() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadDashboard(controller.signal).then(setData, (reason: unknown) => {
      if (controller.signal.aborted) return; // the page was closed
      setError(reason instanceof Error ? reason.message : "Ocurrió un error inesperado.");
    });
    return () => controller.abort();
  }, []);

  if (error) {
    return (
      <main className="status" role="alert">
        <h1>No se pudo abrir el panel</h1>
        <p>{error}</p>
        <button type="button" onClick={() => location.reload()}>Intentar de nuevo</button>
      </main>
    );
  }
  if (!data) return <main className="status" role="status">Cargando datos…</main>;
  return <DashboardView data={data} />;
}
