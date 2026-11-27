// Unified API client with automatic quota-modal interception and replay.

let onQuotaExceeded = null;
let onQuotaHeaders = null;

export function configureApiCallbacks({ quotaExceededHandler, quotaHeadersHandler }) {
  onQuotaExceeded = quotaExceededHandler;
  onQuotaHeaders = quotaHeadersHandler;
}

export async function apiRequest(url, { method = "GET", body = null, responseType = "json" } = {}) {
  const opts = {
    method,
    credentials: "same-origin",
    headers: {},
  };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }

  const res = await fetch(url, opts);

  const remLight = res.headers.get("X-Quota-Remaining-Light");
  const remHeavy = res.headers.get("X-Quota-Remaining-Heavy");
  if (remLight !== null && remHeavy !== null && onQuotaHeaders) {
    onQuotaHeaders({
      lightRemaining: Number(remLight),
      heavyRemaining: Number(remHeavy),
      cacheStatus: res.headers.get("X-Cache-Status"),
    });
  }

  if (!res.ok) {
    let errData = { code: "http_error", message: `请求失败 (${res.status})` };
    try {
      errData = await res.json();
    } catch {
      // keep default
    }
    if (
      res.status === 429 &&
      (errData.code === "quota_exceeded" || errData.code === "tier_limit_exceeded") &&
      errData.tier === "guest" &&
      onQuotaExceeded
    ) {
      const upgraded = await onQuotaExceeded(errData.message);
      if (upgraded) {
        return apiRequest(url, { method, body, responseType });
      }
    }
    const detailMsg = Array.isArray(errData.detail)
      ? errData.detail.map((d) => (typeof d === "object" && d?.msg ? d.msg : String(d))).join("；")
      : typeof errData.detail === "string"
        ? errData.detail
        : "";
    const err = new Error(errData.message || detailMsg || `HTTP ${res.status}`);
    err.code = errData.code;
    err.status = res.status;
    throw err;
  }

  if (responseType === "blob") {
    return {
      blob: await res.blob(),
      disposition: res.headers.get("Content-Disposition") || "",
    };
  }
  return res.json();
}
