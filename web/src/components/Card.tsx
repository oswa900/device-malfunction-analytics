import { useId } from "react";
import type { ReactNode } from "react";

interface Props {
  title: string;
  description: string;
  wide?: boolean;
  children: ReactNode;
}

export function Card({ title, description, wide = false, children }: Props) {
  const titleId = useId();
  return (
    <section className={wide ? "card wide" : "card"} aria-labelledby={titleId}>
      <header>
        <h2 id={titleId}>{title}</h2>
        <p>{description}</p>
      </header>
      {children}
    </section>
  );
}

interface TableProps {
  caption: string;
  headers: string[];
  /** The first value identifies each row. */
  rows: string[][];
  /** Number of text columns on the left. The others contain numbers. */
  textColumns?: number;
}

export function DataTable({ caption, headers, rows, textColumns = 1 }: TableProps) {
  const cellClass = (index: number) => (index < textColumns ? undefined : "number");
  return (
    // tabIndex lets keyboard users scroll a wide table.
    <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table>
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            {headers.map((header, index) => (
              <th key={header} scope="col" className={cellClass(index)}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((value, index) =>
                index === 0 ? (
                  <th key={index} scope="row">{value}</th>
                ) : (
                  <td key={index} className={cellClass(index)}>{value}</td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Chart data as a table, for people who do not use the chart. */
export function TableDetails(props: TableProps) {
  return (
    <details className="table-details">
      <summary>Ver datos en una tabla</summary>
      <DataTable {...props} />
    </details>
  );
}
