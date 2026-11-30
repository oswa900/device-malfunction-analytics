import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { formatInteger, formatMonth } from "../format";

export interface Series {
  name: string;
  /** Color variable from styles.css */
  color: string;
  values: (number | null)[];
}

interface Props {
  label: string;
  months: string[];
  series: Series[];
  format: (value: number) => string;
  /** Additional information for the tooltip */
  note?: (index: number) => string | null;
}

const HEIGHT = 270;
const MARGIN = { top: 24, right: 28, bottom: 32, left: 52 };

/** Choose clear axis values, such as 0, 50, 100, and 150. */
export function axisTicks(maximum: number): number[] {
  if (maximum <= 0) return [0, 1];
  const rough = maximum / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const multiple = [1, 2, 2.5, 5, 10].find((value) => value * power >= rough) ?? 10;
  const step = Math.max(1, multiple * power); // whole numbers are easier to read
  const ticks = [0];
  while (ticks.at(-1)! < maximum) ticks.push(ticks.at(-1)! + step);
  return ticks;
}

/** Build the line. A missing value starts a new section instead of joining points. */
export function linePath(
  values: (number | null)[],
  x: (index: number) => number,
  y: (value: number) => number,
): string {
  let path = "";
  values.forEach((value, index) => {
    if (value === null) return;
    const previous = index > 0 ? values[index - 1] : null;
    const command = previous === null || previous === undefined ? "M" : "L";
    path += `${command}${x(index).toFixed(1)},${y(value).toFixed(1)}`;
  });
  return path;
}

export function LineChart({ label, months, series, format, note }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const helpId = useId();
  const [width, setWidth] = useState(720);
  const [active, setActive] = useState<number | null>(null);

  // Draw at the real width, so text stays the same size on small screens.
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.max(280, entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const last = months.length - 1;
  // After a filter change, the selected point may no longer exist.
  const selected = active !== null && active <= last ? active : null;
  const values = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const ticks = axisTicks(Math.max(0, ...values));
  const top = ticks.at(-1)!;
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom;
  const x = (index: number) =>
    MARGIN.left + (last === 0 ? plotWidth / 2 : (index / last) * plotWidth);
  const y = (value: number) => MARGIN.top + plotHeight * (1 - value / top);
  // Show fewer month names when there is not enough space.
  const labelStep = Math.max(1, Math.ceil(months.length / Math.max(1, plotWidth / 76)));

  function selectNearest(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const ratio = (event.clientX - box.left - MARGIN.left) / plotWidth;
    setActive(Math.min(last, Math.max(0, Math.round(ratio * last))));
  }

  function selectWithKeyboard(event: KeyboardEvent) {
    const current = selected ?? last;
    const next = {
      ArrowLeft: Math.max(0, current - 1),
      ArrowRight: Math.min(last, current + 1),
      Home: 0,
      End: last,
    }[event.key];
    if (next !== undefined) {
      event.preventDefault(); // do not scroll the page
      setActive(next);
    } else if (event.key === "Escape") {
      setActive(null);
    }
  }

  const describe = (index: number) =>
    `${formatMonth(months[index]!)}: ` +
    series
      .map((s) => {
        const value = s.values[index] ?? null;
        return `${s.name}, ${value === null ? "sin datos" : format(value)}`;
      })
      .join("; ");

  return (
    <div className="line-chart" ref={container}>
      {series.length > 1 && (
        <ul className="legend">
          {series.map((s) => (
            <li key={s.name}>
              <span className="line-key" style={{ background: s.color }} />
              {s.name}
            </li>
          ))}
        </ul>
      )}
      <div
        className="plot"
        tabIndex={0}
        role="group"
        aria-label={label}
        aria-describedby={helpId}
        onKeyDown={selectWithKeyboard}
        onFocus={(event) => {
          // Select the last point only when the user arrives with the keyboard.
          if (event.currentTarget.matches(":focus-visible")) setActive((v) => v ?? last);
        }}
        onBlur={() => setActive(null)}
      >
        <svg
          width={width}
          height={HEIGHT}
          aria-hidden="true"
          onPointerMove={selectNearest}
          onPointerDown={selectNearest}
          onPointerLeave={() => setActive(null)}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                className={tick === 0 ? "baseline" : "grid"}
                x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)}
              />
              <text className="axis" x={MARGIN.left - 10} y={y(tick) + 4} textAnchor="end">
                {formatInteger(tick)}
              </text>
            </g>
          ))}
          {months.map((month, index) =>
            // Count from the end, so the most recent month is always shown.
            (last - index) % labelStep === 0 ? (
              <text className="axis" key={month} x={x(index)} y={HEIGHT - 8} textAnchor="middle">
                {formatMonth(month)}
              </text>
            ) : null,
          )}
          {selected !== null && (
            <line
              className="crosshair"
              x1={x(selected)} x2={x(selected)} y1={MARGIN.top} y2={y(0)}
            />
          )}
          {series.map((s) => (
            <g key={s.name}>
              <path className="line" d={linePath(s.values, x, y)} style={{ stroke: s.color }} />
              {s.values.map((value, index) => {
                if (value === null) return null;
                // A point between two gaps has no line, so it needs a marker.
                const alone =
                  (s.values[index - 1] ?? null) === null && (s.values[index + 1] ?? null) === null;
                return index === last || index === selected || alone ? (
                  <circle
                    key={index} className="point" cx={x(index)} cy={y(value)} r={5}
                    style={{ fill: s.color }}
                  />
                ) : null;
              })}
            </g>
          ))}
          {series.length === 1 && selected === null && typeof series[0]!.values[last] === "number" && (
            <text
              className="end-label" textAnchor="end"
              x={x(last) + 8} y={y(series[0]!.values[last]!) - 13}
            >
              {format(series[0]!.values[last]!)}
            </text>
          )}
        </svg>
        {selected !== null && (
          <div
            className="tooltip"
            aria-hidden="true"
            // Use the side with more space, so it never covers the selected point.
            style={
              x(selected) < width / 2
                ? { left: x(selected) + 14, maxWidth: width - x(selected) - 14 }
                : { right: width - x(selected) + 14, maxWidth: x(selected) - 14 }
            }
          >
            <span className="tooltip-title">{formatMonth(months[selected]!)}</span>
            {series.map((s) => {
              const value = s.values[selected] ?? null;
              return (
                <span className="tooltip-row" key={s.name}>
                  <span className="line-key" style={{ background: s.color }} />
                  <strong>{value === null ? "Sin datos" : format(value)}</strong>
                  <span>{s.name}</span>
                </span>
              );
            })}
            {note?.(selected) && <span className="tooltip-note">{note(selected)}</span>}
          </div>
        )}
      </div>
      <p className="visually-hidden" id={helpId}>
        Usa las flechas izquierda y derecha para ver cada mes. También puedes ver los datos
        en una tabla.
      </p>
      <p className="visually-hidden" aria-live="polite">
        {selected === null ? "" : describe(selected)}
      </p>
    </div>
  );
}
