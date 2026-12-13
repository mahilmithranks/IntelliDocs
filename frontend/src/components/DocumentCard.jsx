import FieldsTable from "./FieldsTable";
import LineItemsTable from "./LineItemsTable";
import ValidationPanel from "./ValidationPanel";
import { formatConfidence, getConfidenceColor } from "../utils/extractApi";

export default function DocumentCard({ doc, pageMetaByNo }) {
  const typeColor = getConfidenceColor(doc.type_confidence, "ok");
  const pagesLabel =
    doc.pages && doc.pages.length > 0
      ? doc.pages
          .map((pno) => {
            const mode = pageMetaByNo?.[pno]?.mode;
            return mode ? `p.${pno} (${mode})` : `p.${pno}`;
          })
          .join(", ")
      : "—";

  const hasAlerts =
    doc.warnings?.length > 0 ||
    doc.missing_required_fields?.length > 0 ||
    doc.low_confidence_fields?.length > 0 ||
    doc.rejected_fields?.length > 0;

  return (
    <article className="doc-card">
      <header className="doc-header">
        <div className="doc-title-group">
          <span className="doc-index">Document #{doc.document_index + 1}</span>
          <h3 className="doc-type">{doc.document_type}</h3>
          <span className={`conf-badge conf-${typeColor}`} title="Type confidence">
            Type conf: {formatConfidence(doc.type_confidence)}
          </span>
          <span className="pages-pill">Pages: {pagesLabel}</span>
        </div>

        <span className={`review-badge ${doc.needs_review ? "review-flag" : "review-ok"}`}>
          {doc.needs_review ? "Needs Review" : "Review OK"}
        </span>
      </header>

      {hasAlerts && (
        <section className="alerts-grid">
          {doc.warnings?.length > 0 && (
            <div className="alert-box alert-warn">
              <strong>Warnings ({doc.warnings.length})</strong>
              <ul>
                {doc.warnings.map((w, idx) => (
                  <li key={idx} className="mono-soft">
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {doc.missing_required_fields?.length > 0 && (
            <div className="alert-box alert-danger">
              <strong>Missing Required Fields</strong>
              <div className="chip-list">
                {doc.missing_required_fields.map((f) => (
                  <span key={f} className="chip chip-red mono-soft">
                    {f}
                  </span>
                ))}
              </div>
            </div>
          )}

          {doc.low_confidence_fields?.length > 0 && (
            <div className="alert-box alert-warn">
              <strong>Low Confidence Fields</strong>
              <div className="chip-list">
                {doc.low_confidence_fields.map((f) => (
                  <span key={f} className="chip chip-amber mono-soft">
                    {f}
                  </span>
                ))}
              </div>
            </div>
          )}

          {doc.rejected_fields?.length > 0 && (
            <div className="alert-box alert-danger">
              <strong>Rejected Ungrounded Fields</strong>
              <ul>
                {doc.rejected_fields.map((rf, idx) => (
                  <li key={`${rf.name}-${idx}`}>
                    <span className="mono">{rf.name}</span>
                    {rf.raw_llm_value != null && (
                      <>
                        {" "}
                        — raw: <code>{rf.raw_llm_value}</code>
                      </>
                    )}
                    {rf.reason && <span className="muted"> ({rf.reason})</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      <FieldsTable
        title="Schema Fields"
        fieldsMap={doc.fields}
        emptyText="No schema fields present."
      />

      <FieldsTable
        title="Discovered Fields"
        fieldsMap={doc.discovered_fields}
        emptyText="No extra fields discovered."
      />

      <LineItemsTable lineItems={doc.line_items} />

      <ValidationPanel checks={doc.validation?.checks} />
    </article>
  );
}

