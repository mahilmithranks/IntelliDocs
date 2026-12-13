import {
  formatConfidence,
  getConfidenceColor,
  getLineItemWarnings,
} from "../utils/extractApi";

const PREFERRED_CELL_ORDER = [
  "description",
  "quantity",
  "unit",
  "unit_price",
  "tax_rate",
  "amount",
];

function collectCellColumns(lineItems) {
  const seen = new Set();
  for (const item of lineItems) {
    for (const [k, v] of Object.entries(item?.cells || {})) {
      if (v !== null && v !== undefined && String(v).trim() !== "") {
        seen.add(k);
      }
    }
  }
  if (seen.size === 0) {
    for (const item of lineItems) {
      for (const k of Object.keys(item?.cells || {})) seen.add(k);
    }
  }
  const ordered = PREFERRED_CELL_ORDER.filter((k) => seen.has(k));
  const extras = [...seen].filter((k) => !PREFERRED_CELL_ORDER.includes(k));
  return [...ordered, ...extras];
}

export default function LineItemsTable({ lineItems }) {
  const items = lineItems || [];
  const cellCols = collectCellColumns(items);

  return (
    <div className="panel">
      <div className="panel-header">
        <h4>Line Items</h4>
        <span className="muted-count">{items.length} rows</span>
      </div>

      {items.length === 0 ? (
        <p className="muted empty-note">No line items extracted.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Row</th>
                <th>Page</th>
                {cellCols.map((col) => (
                  <th key={col}>{col}</th>
                ))}
                <th>Confidence</th>
                <th>Row Warnings</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, idx) => {
                const rowWarnings = getLineItemWarnings(item);
                const color = getConfidenceColor(item?.confidence, "ok");

                return (
                  <tr
                    key={`${item?.row ?? idx}-${idx}`}
                    className={rowWarnings.length > 0 ? "row-warn" : ""}
                  >
                    <td className="num">{item?.row ?? idx + 1}</td>
                    <td className="num">{item?.page ?? "—"}</td>
                    {cellCols.map((col) => (
                      <td key={col}>
                        {item?.cells?.[col] ?? <span className="dash">—</span>}
                      </td>
                    ))}
                    <td>
                      <span className={`conf-badge conf-${color}`}>
                        {formatConfidence(item?.confidence)}
                      </span>
                    </td>
                    <td>
                      {rowWarnings.length === 0 ? (
                        <span className="muted">None</span>
                      ) : (
                        <div className="chip-list">
                          {rowWarnings.map((w, wi) => (
                            <span key={wi} className="chip chip-amber">
                              {w}
                            </span>
                          ))}
                        </div>
                      )}
                    </td>
                    <td className="evidence-cell">
                      {item?.evidence ? (
                        <span className="evidence-text">{item.evidence}</span>
                      ) : (
                        <span className="dash">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

