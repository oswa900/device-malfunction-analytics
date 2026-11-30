import { useState } from "react";
import { formatInteger, formatPercent } from "../format";
import type { RankedItem } from "../metrics";

const VISIBLE_ITEMS = 8;
const MAX_ITEMS = 20;

/** Bars from highest to lowest. Every value is visible, without a tooltip. */
export function BarList({ items, emptyText }: { items: RankedItem[]; emptyText: string }) {
  const [expanded, setExpanded] = useState(false);
  if (items.length === 0) return <p className="empty">{emptyText}</p>;

  const available = Math.min(items.length, MAX_ITEMS);
  const visible = items.slice(0, expanded ? available : VISIBLE_ITEMS);
  const highest = items[0]!.reports;
  return (
    <>
      <ol className="bar-list">
        {visible.map((item) => (
          <li key={item.id}>
            <span className="bar-label">
              {item.detail && <code>{item.detail}</code>}
              <span>{item.label}</span>
            </span>
            <span className="bar-value">
              <strong>{formatInteger(item.reports)}</strong>
              <span>{formatPercent(item.share)}</span>
            </span>
            <span className="bar-track" aria-hidden="true">
              <span className="bar" style={{ width: `${(item.reports / highest) * 100}%` }} />
            </span>
          </li>
        ))}
      </ol>
      {available > VISIBLE_ITEMS && (
        <button
          type="button"
          className="text-button"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Ver menos" : `Ver los primeros ${available}`}
        </button>
      )}
    </>
  );
}
