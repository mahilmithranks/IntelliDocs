import { useRef, useState } from "react";

export default function DropZone({ onSelectFile, busy, elapsedSeconds, selectedFile, onCancel }) {
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef(null);

  const handleFiles = (files) => {
    const file = files?.[0];
    if (file) onSelectFile(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    if (!busy) handleFiles(e.dataTransfer.files);
  };

  return (
    <section className="upload-section">
      <div
        className={`dropzone ${dragOver ? "dropzone-active" : ""} ${busy ? "dropzone-busy" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        onClick={() => !busy && inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !busy) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        aria-label="Upload a PDF document"
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="file-input-hidden"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
          disabled={busy}
        />

        {busy ? (
          <div className="busy-state">
            <span className="spinner" aria-hidden="true" />
            <div>
              <strong>
                Extracting {selectedFile?.name || "PDF"}… {elapsedSeconds}s elapsed
              </strong>
              <p className="muted">
                Scanned PDFs typically take 1 to 2 minutes on CPU (6-minute request timeout).
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={(e) => {
                e.stopPropagation();
                onCancel();
              }}
            >
              Cancel
            </button>
          </div>
        ) : (
          <div className="idle-state">
            <p className="drop-title">Drop a PDF here, or click to browse</p>
            <p className="muted">
              Supports multi-page digital, scanned, and mixed business PDFs (up to 20 MB / 30 pages).
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

