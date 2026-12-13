export const EXTRACT_TIMEOUT_MS = 360_000; // 6 minutes
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

const STATUS_MESSAGES = {
  400: "Invalid request or PDF validation failed.",
  413: "File is too large (exceeds the 20 MB upload limit).",
  429: "Gemini API rate limit reached. Please wait briefly and try again.",
  502: "The extraction model returned an invalid response.",
  504: "Processing exceeded the server request timeout.",
};

export async function fetchHealth() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const res = await fetch(`${API_BASE}/health`, { signal: controller.signal });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

export function formatApiError(status, payload) {
  const prefix = STATUS_MESSAGES[status] || `Extraction failed (HTTP ${status}).`;
  const detail = payload?.detail ? String(payload.detail) : "";
  const requestId = payload?.request_id ? String(payload.request_id) : "";
  const message = detail && detail !== prefix ? `${prefix} ${detail}` : prefix;
  return { status, message, requestId };
}

export async function extractPdf(file, externalSignal) {
  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort();
    else externalSignal.addEventListener("abort", onExternalAbort, { once: true });
  }

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, EXTRACT_TIMEOUT_MS);

  try {
    const formData = new FormData();
    formData.append("file", file);

    const res = await fetch(`${API_BASE}/extract`, {
      method: "POST",
      body: formData,
      signal: controller.signal,
    });

    const text = await res.text();
    let payload = null;
    try {
      payload = text ? JSON.parse(text) : null;
    } catch {
      payload = null;
    }

    if (!res.ok) {
      const errInfo = formatApiError(res.status, payload);
      const err = new Error(errInfo.message);
      err.status = errInfo.status;
      err.requestId = errInfo.requestId;
      throw err;
    }

    return payload;
  } catch (err) {
    if (err.name === "AbortError") {
      const timeoutErr = new Error(
        timedOut
          ? "Request timed out in the browser after 6 minutes."
          : "Extraction request was cancelled."
      );
      timeoutErr.status = timedOut ? 504 : 0;
      timeoutErr.requestId = "";
      throw timeoutErr;
    }
    throw err;
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }
}

export function getConfidenceColor(confidence, status) {
  if (status === "missing" || status === "rejected_ungrounded" || confidence == null) {
    return "red";
  }
  const num = Number(confidence);
  if (Number.isNaN(num) || num < 0.5) return "red";
  if (num >= 0.8) return "green";
  return "amber";
}

export function formatConfidence(confidence) {
  if (confidence == null || Number.isNaN(Number(confidence))) return "0.00";
  return Number(confidence).toFixed(2);
}

export function getLineItemWarnings(item) {
  const checks = item?.checks || {};
  const warnings = [];
  if (checks.evidence_contiguous === false) {
    warnings.push("Non-contiguous evidence");
  }
  if (checks.row_cell_misaligned === true) {
    warnings.push("Row cells misaligned");
  }
  for (const [k, v] of Object.entries(checks)) {
    if (k === "evidence_contiguous" || k === "row_cell_misaligned") continue;
    if (v === false) warnings.push(`${k}: false`);
    else if (typeof v === "string" && v.trim()) warnings.push(`${k}: ${v}`);
  }
  return warnings;
}

