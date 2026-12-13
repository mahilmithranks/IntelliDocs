import { formatConfidence, getConfidenceColor } from "../utils/extractApi";

export default function FieldsTable({ title, fieldsMap, emptyText }) {
  const entries = Object.entries(fieldsMap || {});

  return (
    <div className="panel">
      <div className="panel-header">
        <h4>{title}</h4>
        <span className="muted-count">{entries.length} fields</span>
      </div>

      {entries.length === 0 ? (
        <p className="muted empty-note">{emptyText}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Field</th>
                <th>Value</th>
                <th>Normalized Value</th>
                <th>Confidence</th>
                <th>Status</th>
                <th>Page</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(([name, field]) => {
                const isMissing =
                  field?.status === "missing" ||
                  field?.value === null ||
                  field?.value === undefined;
                const color = getConfidenceColor(field?.confidence, field?.status);

                return (
                  <tr key={name} className={isMissing ? "row-muted" : ""}>
                    <td className="mono">{name}</td>
                    <td>{field?.value ?? <span className="dash">—</span>}</td>
                    <td className="mono-soft">
                      {field?.normalized_value ?? <span className="dash">—</span>}
                    </td>
                    <td>
                      <span className={`conf-badge conf-${color}`}>
                        {formatConfidence(field?.confidence)}
                      </span>
                    </td>
                    <td>
                      <span className={`status-pill status-${field?.status || "missing"}`}>
                        {field?.status || "missing"}
                      </span>
                    </td>
                    <td className="num">{field?.page ?? "—"}</td>
                    <td className="evidence-cell">
                      {field?.evidence ? (
                        <span className="evidence-text">{field.evidence}</span>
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

