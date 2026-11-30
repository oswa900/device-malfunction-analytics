"""Save the results as CSV files, charts, and a Markdown report in Spanish."""

import csv
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # create image files without opening a window
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402

from malfunctions.analysis import Result  # noqa: E402
from malfunctions.extract import MonthState  # noqa: E402

# One color is enough because each chart has only one data series.
BLUE, SURFACE = "#257de0", "#ffffff"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

WARNING = (
    "**Cómo interpretar estos datos:** un reporte no confirma una falla ni su causa. "
    "Puede estar incompleto o sin verificar, y varios reportes pueden tratar del mismo "
    "evento. Como no se sabe cuántos dispositivos están en uso, **no se pueden calcular "
    "tasas de falla ni comparar la seguridad de los productos**. Un aumento también "
    "puede deberse a cambios en la forma de reportar. No uses estos datos para tomar "
    "decisiones médicas."
)


def _new_chart(title: str, subtitle: str, height: float):
    figure, axis = plt.subplots(figsize=(10, height), facecolor=SURFACE)
    axis.set_facecolor(SURFACE)
    # Convert inches to a fraction of the figure, so spacing is the same in all charts.
    figure.text(0.02, 1 - 0.35 / height, title, fontsize=15, fontweight="bold", color=TEXT)
    figure.text(0.02, 1 - 0.65 / height, subtitle, fontsize=10, color=MUTED)
    axis.spines[:].set_visible(False)
    axis.tick_params(length=0, colors=MUTED, labelsize=10)
    axis.set_axisbelow(True)
    return figure, axis


def _save_chart(figure, path: Path, height: float) -> None:
    figure.tight_layout(rect=(0.01, 0.01, 0.99, 1 - 0.8 / height))
    figure.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(figure)  # release its memory


def draw_trend(path: Path, result: Result, note: str) -> None:
    """Draw reports per day for each month. Missing months leave a gap."""
    values = {row[0]: row[2] for row in result.rows}
    first, last = min(values), max(values)
    labels, (year, month) = [], map(int, first.split("-"))
    while f"{year}-{month:02d}" <= last:
        labels.append(f"{year}-{month:02d}")
        year, month = year + month // 12, month % 12 + 1
    heights = [values.get(label, float("nan")) for label in labels]

    figure, axis = _new_chart("Reportes recibidos por día", note, 4.8)
    axis.plot(range(len(labels)), heights, color=BLUE, linewidth=2, marker="o",
              markersize=8, markeredgecolor=SURFACE, markeredgewidth=2, clip_on=False)
    axis.set_ylim(0, max(max(values.values()) * 1.18, 1))
    axis.set_xlim(-0.3, len(labels) - 0.5)
    step = max(1, len(labels) // 12)
    axis.set_xticks(range(0, len(labels), step), labels[::step])
    axis.yaxis.set_major_locator(MaxNLocator(5, integer=True))
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
    axis.grid(axis="y", color=GRID, linewidth=1)
    axis.annotate(f"{heights[-1]:,.0f}", (len(labels) - 1, heights[-1]), xytext=(0, 10),
                  textcoords="offset points", ha="center", color=TEXT, fontweight="bold")
    _save_chart(figure, path, 4.8)


def draw_bars(path: Path, title: str, labels: list[str], values: list[int], note: str):
    """Draw horizontal bars, from highest to lowest."""
    height = 1.6 + 0.5 * len(labels)
    figure, axis = _new_chart(title, note, height)
    wrapped = [textwrap.fill(textwrap.shorten(label, 76, placeholder="…"), 38)
               for label in labels]
    axis.barh(range(len(values)), values, color=BLUE, height=0.55)
    axis.set_yticks(range(len(values)), wrapped)
    axis.invert_yaxis()
    axis.set_xlim(0, max(values) * 1.14)
    axis.set_xticks([])  # every bar shows its value
    axis.tick_params(axis="y", colors=TEXT)
    for position, value in enumerate(values):
        axis.annotate(f"{value:,}", (value, position), xytext=(6, 0),
                      textcoords="offset points", va="center", color=TEXT, fontsize=10)
    _save_chart(figure, path, height)


def _format(value) -> str:
    if value is None:
        return "Sin datos"
    if isinstance(value, float):
        return f"{value:,.1f}"
    if isinstance(value, int):
        return f"{value:,}"
    # API text must not create Markdown columns, links, images, or HTML.
    text = " ".join(str(value).split())
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for character in "\\`*_[]|":
        text = text.replace(character, "\\" + character)
    return text


def _table(headers: list[str], rows) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_format(value) for value in row) + " |" for row in rows]
    return "\n".join(lines)


def _write_csv(path: Path, result: Result) -> None:
    def safe(value):
        # Excel can run text that starts with these characters as a formula.
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(result.columns)
        writer.writerows([safe(value) for value in row] for row in result.rows)


def create_report(
    output_dir: Path, months: list[MonthState], results: dict[str, Result]
) -> Path:
    """Create all the files. Real and synthetic results use different folders."""
    source = months[0].source
    folder = output_dir / source
    folder.mkdir(parents=True, exist_ok=True)
    for name, result in results.items():
        _write_csv(folder / f"{name}.csv", result)

    overview = results["overview"].first()
    quality = results["data_quality"].first()
    join = results["join_warning"].first()
    total = overview["reports"]
    if source == "synthetic":
        source_note = "DATOS SINTÉTICOS: no son resultados de openFDA"
        versions = "no aplica"
    else:
        source_note = "Fuente: openFDA | Reportes sin verificar"
        versions = ", ".join(sorted({m.last_updated for m in months if m.last_updated}))
    note = f"{source_note} | {total:,} reportes"

    draw_trend(folder / "monthly_trend.png", results["monthly_trend"], note)
    top_problems = results["top_problems"].rows[:10]
    if top_problems:
        draw_bars(folder / "top_problems.png", "Problemas más reportados",
                  [row[0] for row in top_problems], [row[1] for row in top_problems],
                  f"{note} | Un reporte puede tener varios problemas")
    top_products = results["top_products"].rows[:10]
    draw_bars(folder / "top_products.png", "Tipos de producto con más reportes",
              [f"{row[0]}: {row[1] or 'Sin nombre'}" for row in top_products],
              [row[2] for row in top_products], f"{note} | No son tasas de falla")

    def count(name: str) -> list:
        return [quality[name], 100.0 * quality[name] / total]

    increases = results["product_increases"].rows
    increases_text = (
        _table(["Mes", "Código", "Producto", "Reportes", "Por día", "Habitual por día",
                "Veces lo habitual"], increases)
        if increases else "Ningún producto cumplió las condiciones."
    )
    sections = [
        "# Reportes de fallas de dispositivos médicos",
        f"**{source_note}**",
        WARNING,
        f"- **Periodo:** {overview['first_date']} a {overview['last_date']}\n"
        f"- **Meses completos ({len(months)}):** {', '.join(m.month for m in months)}\n"
        f"- **Versión de los datos:** {versions}\n"
        f"- **Reportes:** {total:,}\n"
        f"- **Tipos de producto:** {overview['product_types']:,}\n"
        f"- **Tipos de problema:** {overview['problem_types']:,}",
        "## Tendencia mensual",
        "Se comparan reportes **por día** porque los meses tienen distinta duración.",
        "![Reportes por día de cada mes](monthly_trend.png)",
        _table(["Mes", "Reportes", "Por día"], results["monthly_trend"].rows),
        "## Problemas más reportados",
        "Cada problema se cuenta una vez por reporte. Como un reporte puede tener varios "
        "problemas, los porcentajes pueden sumar más de 100 %.",
        "![Diez problemas más reportados](top_problems.png)" if top_problems else "Sin datos.",
        _table(["Problema", "Reportes", "% de los reportes"], top_problems),
        "## Tipos de producto con más reportes (Pareto)",
        "Se usa el primer dispositivo de cada reporte. **Más reportes no significa que "
        "un producto sea menos seguro:** quizá se usa más.",
        "![Diez tipos de producto con más reportes](top_products.png)",
        _table(["Código", "Producto", "Reportes", "%", "% acumulado"], top_products),
        "## Aumentos por revisar",
        "Se muestran los 20 aumentos más grandes: meses con al menos **el doble** de "
        "reportes por día que la mediana de los 3 meses anteriores. Debe haber 100 "
        "reportes o más en el mes y también en esos 3 meses juntos. Los productos sin "
        "reportes habituales no aparecen. **Un aumento no demuestra un problema de "
        "calidad.** Como se comparan muchos productos, algunos pueden deberse al azar.",
        increases_text,
        "## Días entre el evento y el reporte",
        "Solo incluye fechas válidas. **Cobertura** es el porcentaje de reportes "
        "incluidos. P90 significa que el 90 % se recibió en esa cantidad de días o menos.",
        _table(["Mes", "Reportes", "Cobertura (%)", "Mediana", "P90"],
               results["reporting_delay"].rows),
        "## Calidad de los datos",
        _table(["Revisión", "Reportes", "%"], [
            ["Sin código de producto", *count("no_product_code")],
            ["Sin problema registrado", *count("no_problem")],
            ["Sin fecha del evento", *count("no_event_date")],
            ["Fecha del evento inválida", *count("invalid_event_date")],
            ["Evento posterior al reporte", *count("event_after_report")],
            ["Con varios dispositivos", *count("several_devices")],
            ["Con problemas repetidos", *count("repeated_problems")],
        ]),
        f"Se eliminaron **{quality['repeated_values_removed']:,} problemas repetidos** "
        "dentro de un mismo reporte.",
        "**Cuidado con los JOIN:** al unir reportes y problemas antes de contar, se "
        f"obtienen {join['wrong_after_join']:,} filas en lugar de "
        f"{join['correct_reports']:,} reportes. Además, se pierden los reportes sin "
        "problemas.",
    ]
    path = folder / "report.md"
    path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return path
