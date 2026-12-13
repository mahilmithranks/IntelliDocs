import { useEffect, useMemo, useRef, useState } from "react";
import DocumentCard from "./components/DocumentCard";
import DropZone from "./components/DropZone";
import { extractPdf, fetchHealth } from "./utils/extractApi";

export default function App() {
  const [health, setHealth] = useState({ state: "checking", data: null });
  const [selectedFile, setSelectedFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const abortRef = useRef(null);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((data) => {
        if (active) setHealth({ state: "online", data });
      })
      .catch(() => {
        if (active) setHealth({ state: "offline", data: null });
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!busy) return undefined;
    const startMs = Date.now();
    setElapsedSeconds(0);
    const id = setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startMs) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [busy]);

  const handleSelectFile = async (file) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setSelectedFile(file);
    setBusy(true);
    setError(null);

    try {
      const payload = await extractPdf(file, controller.signal);
      setResult(payload);
    } catch (err) {
      setResult(null);
      setError({
        status: err.status || 0,
        message: err.message || "Unexpected error while calling /extract.",
        requestId: err.requestId || "",
      });
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  };

  const handleCancel = () => {
    abortRef.current?.abort();
  };

  const handleDownloadJson = () => {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const stem = (result.filename || "extraction").replace(/\.pdf$/i, "");
    link.href = url;
    link.download = `${stem}_extracted.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const pageMetaByNo = useMemo(() => {
    const map = {};
    for (const p of result?.pages || []) {
      map[p.page] = p;
    }
    return map;
  }, [result]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>IntelliDocs</h1>
          <p className="subtitle">
            Multi-document PDF extraction inspector with grounding &amp; validation checks
          </p>
        </div>

        <div className={`health-pill health-${health.state}`}>
          <span className="dot" />
          {health.state === "online" && (
            <span>
              API Online · {health.data?.mock_llm ? "Mock mode" : health.data?.model || "Gemini"}
            </span>
          )}
          {health.state === "offline" && (
            <span>API Offline — start uvicorn on 127.0.0.1:8000</span>
          )}
          {health.state === "checking" && <span>Checking API…</span>}
        </div>
      </header>

      <main className="main-content">
        <DropZone
          onSelectFile={handleSelectFile}
          busy={busy}
          elapsedSeconds={elapsedSeconds}
          selectedFile={selectedFile}
          onCancel={handleCancel}
        />

        {error && (
          <div className="error-banner" role="alert">
            <div className="error-head">
              {error.status ? (
                <span className="status-code">HTTP {error.status}</span>
              ) : (
                <span className="status-code">Request Error</span>
              )}
              {error.requestId && (
                <span className="request-id-chip">request_id: {error.requestId}</span>
              )}
            </div>
            <p>{error.message}</p>
          </div>
        )}

        {result && (
          <section className="results-section">
            <div className="summary-bar">
              <div className="summary-meta">
                <div>
                  <strong>File:</strong> <span className="mono">{result.filename}</span>
                </div>
                <div>
                  <strong>request_id:</strong>{" "}
                  <span className="mono">{result.request_id}</span>
                </div>
                <div>
                  <strong>Pages:</strong> {result.num_pages}
                </div>
                <div>
                  <strong>Documents:</strong> {result.documents?.length || 0}
                </div>
                <div>
                  <strong>Total time:</strong> {(result.processing_ms / 1000).toFixed(2)}s
                </div>
                {result.timings_ms && (
                  <div className="muted mono-soft">
                    Stages:{" "}
                    {Object.entries(result.timings_ms)
                      .map(([k, v]) => `${k}=${v}ms`)
                      .join(", ")}
                  </div>
                )}
              </div>

              <button type="button" className="btn btn-primary" onClick={handleDownloadJson}>
                Download JSON
              </button>
            </div>

            {result.warnings?.length > 0 && (
              <div className="alert-box alert-warn">
                <strong>Document Packet Warnings:</strong> {result.warnings.join("; ")}
              </div>
            )}

            <div className="docs-stack">
              {(result.documents || []).map((doc) => (
                <DocumentCard
                  key={doc.document_index}
                  doc={doc}
                  pageMetaByNo={pageMetaByNo}
                />
              ))}
            </div>

            <details className="raw-json-details">
              <summary>Raw JSON Response</summary>
              <pre className="raw-json-pre">{JSON.stringify(result, null, 2)}</pre>
            </details>
          </section>
        )}
      </main>
    </div>
  );
}

