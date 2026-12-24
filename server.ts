import fs from "node:fs";
import path from "node:path";
import express, { type Request, type Response, type NextFunction } from "express";

const app = express();

const BASE_DIR = process.cwd();
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || "admin123";
const RESELLER_PASSWORD = process.env.RESELLER_PASSWORD || "saned2026";
const MASTER_TOKEN = process.env.MASTER_TOKEN || "AWSPROMASTER2026";
const FEED_UPSTREAM_URL = (process.env.FEED_UPSTREAM_URL || "").trim();
const GOOGLE_MAPS_API_KEY = (
  process.env.VITE_GOOGLE_MAPS_API_KEY ||
  process.env.GOOGLE_MAPS_API_KEY ||
  ""
).trim();
const PORT = Number(process.env.PORT) || 3000;

const DASHBOARD_HTML = fs.readFileSync(
  path.join(BASE_DIR, "views", "dashboard.html"),
  "utf-8"
);
const MAP_HTML = fs.readFileSync(
  path.join(BASE_DIR, "views", "map.html"),
  "utf-8"
);
const APP_HTML = fs.readFileSync(
  path.join(BASE_DIR, "views", "app.html"),
  "utf-8"
);

app.use(express.json({ limit: "2mb" }));
app.use((err: Error & { type?: string }, req: Request, _res: Response, next: NextFunction) => {
  if (err && err.type === "entity.parse.failed") {
    req.body = {};
    return next();
  }
  return next(err);
});

type LicenseSection = "riders_pk" | "aws_pk_key";

interface LicenseRecord {
  id: number;
  token: string;
  section: LicenseSection;
  period_days: number;
  device_id: string | null;
  activated_at: number | null;
  expires_at: number | null;
  is_active: number;
  note: string;
  created_by: string;
  created_at: number;
}

interface TelemetryLogRecord {
  id: number;
  timestamp: number;
  tag: string;
  order_id: string;
  device_id: string;
  url: string;
  method: string;
  http_code: number;
  response_body: string;
  duration_ms: number;
  error: string;
  raw_json: string;
  created_at: number;
}

function nowMs(): number {
  return Date.now();
}

// MOCKED — in-memory store replacing SQLite licenses & telemetry_logs tables
const licenses: LicenseRecord[] = [];
const telemetryLogs: TelemetryLogRecord[] = [];
let nextLicenseId = 1;
let nextLogId = 1;

function initDb(): void {
  const existingMaster = licenses.find((r) => r.token === MASTER_TOKEN);
  if (!existingMaster) {
    licenses.push({
      id: nextLicenseId++,
      token: MASTER_TOKEN,
      section: "riders_pk",
      period_days: 365,
      device_id: null,
      activated_at: null,
      expires_at: null,
      is_active: 1,
      note: "Default Trial Master Key",
      created_by: "system",
      created_at: nowMs(),
    });
  }
  const existing1962 = licenses.find((r) => r.token === "1962");
  if (!existing1962) {
    licenses.push({
      id: nextLicenseId++,
      token: "1962",
      section: "riders_pk",
      period_days: 365,
      device_id: null,
      activated_at: null,
      expires_at: null,
      is_active: 1,
      note: "Default License 1962",
      created_by: "system",
      created_at: nowMs(),
    });
  }
}

initDb();

function computeDaysLeft(expiresAtMs: number | null): number {
  if (!expiresAtMs) return 0;
  const diffMs = expiresAtMs - nowMs();
  if (diffMs <= 0) return 0;
  return Math.max(1, Math.floor((diffMs + 86399999) / 86400000));
}

function normalizeSection(val: unknown): LicenseSection {
  const s = String(val ?? "").trim().toLowerCase();
  if (s === "aws_pk_key" || s === "aws_pk" || s === "aws") {
    return "aws_pk_key";
  }
  return "riders_pk";
}

function findLicenseByToken(token: string): LicenseRecord | undefined {
  const upperToken = token.toUpperCase();
  const strippedToken = upperToken.replace(/-/g, "");
  return licenses.find((row) => {
    const rowUpper = row.token.toUpperCase();
    if (rowUpper === upperToken) return true;
    if (
      token.length === 16 &&
      rowUpper.startsWith("AWS-") &&
      rowUpper.slice(0, 16) === upperToken
    ) {
      return true;
    }
    if (rowUpper.replace(/-/g, "") === strippedToken) return true;
    return false;
  });
}

// =====================================================================
// 1. APK LICENSE ENDPOINTS (Strict aws_pk_key enforcement on /api/aws/*)
// =====================================================================

function handleActivate(req: Request, res: Response, requiredSection: LicenseSection | null): void {
  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const token = String(data.token ?? "").trim();
  let deviceId = String(data.device_id ?? "").trim();

  if (token.length < 4) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Invalid license key / كود التفعيل غير صالح",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  if (!deviceId) {
    deviceId = "UNKNOWN_DEVICE";
  }

  const row = findLicenseByToken(token);
  if (!row) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "License key not found / كود التفعيل غير موجود",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  const rowSection = row.section || "riders_pk";
  if (requiredSection && rowSection !== requiredSection) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Key is not valid for AWS PK Key section / الكود غير مخصص لقسم AWS PK",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  if (!row.is_active) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "License key suspended / تم إيقاف هذا الكود",
      expires_at: 0,
      days_left: 0,
      period_days: Number(row.period_days),
    });
    return;
  }

  const boundDevice = row.device_id;
  if (boundDevice && boundDevice !== deviceId) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Key already bound to another device / الكود مرتبط بجهاز آخر",
      expires_at: 0,
      days_left: 0,
      period_days: Number(row.period_days),
    });
    return;
  }

  const currentMs = nowMs();
  const periodDays = Number(row.period_days || 30);
  let expiresAt = row.expires_at;
  let activatedAt = row.activated_at;

  if (!expiresAt) {
    activatedAt = currentMs;
    expiresAt = currentMs + periodDays * 86400 * 1000;
  }

  if (expiresAt <= currentMs) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Subscription expired / انتهت صلاحية الاشتراك",
      expires_at: 0,
      days_left: 0,
      period_days: periodDays,
    });
    return;
  }

  row.device_id = deviceId;
  row.activated_at = activatedAt;
  row.expires_at = expiresAt;

  const daysLeft = computeDaysLeft(expiresAt);
  res.status(200).json({
    success: true,
    unlocked: true,
    section: rowSection,
    message: `Activated! ${daysLeft} days left / تم التفعيل (${daysLeft} يوم)`,
    expires_at: Number(expiresAt),
    days_left: Number(daysLeft),
    period_days: Number(periodDays),
    server_time: Number(currentMs),
  });
}

function handleVerify(req: Request, res: Response, requiredSection: LicenseSection | null): void {
  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const token = String(data.token ?? "").trim();
  const deviceId = String(data.device_id ?? "").trim();

  if (!token) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "No active license key / لا يوجد كود تفعيل نشط",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  const row = findLicenseByToken(token);
  if (!row || !row.is_active) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Invalid or suspended key / الكود غير صالح أو موقوف",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  const rowSection = row.section || "riders_pk";
  if (requiredSection && rowSection !== requiredSection) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Key is not valid for AWS PK Key section / الكود غير مخصص لقسم AWS PK",
      expires_at: 0,
      days_left: 0,
      period_days: 0,
    });
    return;
  }

  const boundDevice = row.device_id;
  if (boundDevice && deviceId && boundDevice !== deviceId) {
    res.status(200).json({
      success: false,
      unlocked: false,
      message: "Bound to another device / الكود مرتبط بجهاز آخر",
      expires_at: 0,
      days_left: 0,
      period_days: Number(row.period_days),
    });
    return;
  }

  const currentMs = nowMs();
  const periodDays = Number(row.period_days || 30);
  let expiresAt = row.expires_at;

  if (!expiresAt) {
    expiresAt = currentMs + periodDays * 86400 * 1000;
    row.device_id = deviceId || boundDevice;
    row.activated_at = currentMs;
    row.expires_at = expiresAt;
  } else if (!boundDevice && deviceId) {
    row.device_id = deviceId;
  }

  if (expiresAt <= currentMs) {
    res.status(200).json({
      success: false,
      unlocked: false,
      valid: false,
      message: "Subscription expired / انتهت صلاحية الاشتراك",
      expires_at: 0,
      days_left: 0,
      period_days: periodDays,
    });
    return;
  }

  const daysLeft = computeDaysLeft(expiresAt);
  res.status(200).json({
    success: true,
    unlocked: true,
    valid: true,
    status: 0,
    section: rowSection,
    message: "Verified",
    expires_at: Number(expiresAt),
    days_left: Number(daysLeft),
    period_days: Number(periodDays),
    server_time: Number(currentMs),
  });
}

app.post("/api/activate", (req, res) => handleActivate(req, res, null));
app.post("/api/aws/activate", (req, res) => handleActivate(req, res, "aws_pk_key"));
app.post("/api/verify", (req, res) => handleVerify(req, res, null));
app.post("/api/aws/verify", (req, res) => handleVerify(req, res, "aws_pk_key"));

const handlePitoken = (req: Request, res: Response): void => {
  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const token = String(data.token ?? "").trim();

  if (!token) {
    res.status(200).json({
      status: 403,
      success: false,
      message: "Missing license token / كود التفعيل مفقود",
      data: [],
    });
    return;
  }

  const row = findLicenseByToken(token);
  if (!row || !row.is_active) {
    res.status(200).json({
      status: 403,
      success: false,
      message: "Invalid or suspended key / الكود غير صالح أو موقوف",
      data: [],
    });
    return;
  }

  const currentMs = nowMs();
  const periodDays = Number(row.period_days || 30);
  let expiresAt = row.expires_at;
  if (!expiresAt) {
    expiresAt = currentMs + periodDays * 86400 * 1000;
    row.activated_at = currentMs;
    row.expires_at = expiresAt;
  }

  if (expiresAt <= currentMs) {
    res.status(200).json({
      status: 403,
      success: false,
      message: "Subscription expired / انتهت صلاحية الاشتراك",
      data: [],
    });
    return;
  }

  res.status(200).json({
    status: 200,
    success: true,
    data: [],
  });
};

app.post("/pitoken", handlePitoken);
app.post("/api/pitoken", handlePitoken);

app.post("/api/feed", async (req, res) => {
  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const params = String(data.params ?? "").trim();
  const startedAt = nowMs();

  let status = 200;
  let header = "200|1";
  let items: string[] = [];
  let errorMsg = "";

  if (FEED_UPSTREAM_URL) {
    try {
      const upstreamRes = await fetch(FEED_UPSTREAM_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ params }),
      });
      const text = await upstreamRes.text();
      if (upstreamRes.ok && text.trim().startsWith("{")) {
        const parsed = JSON.parse(text) as Record<string, unknown>;
        status = Number(parsed.status ?? 200) || 200;
        header = String(parsed.header ?? (status === 200 ? "200|1" : String(status)));
        const rawArr = Array.isArray(parsed.data)
          ? parsed.data
          : Array.isArray(parsed.items)
            ? parsed.items
            : [];
        items = rawArr.map((x) => String(x ?? ""));
      } else {
        status = upstreamRes.status || 502;
        header = `${status}|0`;
        errorMsg = text.slice(0, 500);
      }
    } catch (err) {
      status = 0;
      header = "0";
      errorMsg = err instanceof Error ? err.message : String(err);
    }
  }

  const currentMs = nowMs();
  telemetryLogs.push({
    id: nextLogId++,
    timestamp: currentMs,
    tag: "TalabatFeed",
    order_id: "",
    device_id: "",
    url: params.slice(0, 512),
    method: "TalabatServerBridge.fetchFeed",
    http_code: status,
    response_body: JSON.stringify({ status, header, count: items.length }).slice(0, 2000),
    duration_ms: Math.max(0, currentMs - startedAt),
    error: errorMsg.slice(0, 1000),
    raw_json: JSON.stringify({ params, status, header, count: items.length, error: errorMsg }).slice(0, 4000),
    created_at: currentMs,
  });
  if (telemetryLogs.length > 500) {
    telemetryLogs.splice(0, telemetryLogs.length - 500);
  }

  res.status(200).json({
    status,
    success: status === 200,
    header,
    data: items,
    ...(errorMsg ? { message: errorMsg } : {}),
  });
});

// =====================================================================
// 2. TELEMETRY & LOGS ENDPOINT (Matched to SanedAutoAcceptHelper)
// =====================================================================

app.post("/api/logs", (req, res) => {
  const payload = req.body;
  if (payload === undefined || payload === null) {
    res.status(200).json({ success: true, saved: 0 });
    return;
  }

  const items = Array.isArray(payload) ? payload : [payload];
  let saved = 0;
  const currentMs = nowMs();

  for (const item of items) {
    if (!item || typeof item !== "object" || Array.isArray(item)) continue;
    const obj = item as Record<string, unknown>;
    telemetryLogs.push({
      id: nextLogId++,
      timestamp: Number(obj.timestamp || currentMs),
      tag: String(obj.tag ?? "").slice(0, 64),
      order_id: String(obj.orderId ?? "").slice(0, 64),
      device_id: String(obj.deviceId ?? "").slice(0, 64),
      url: String(obj.url ?? "").slice(0, 512),
      method: String(obj.method ?? "GET").slice(0, 16),
      http_code: Number(obj.httpCode || 0) || 0,
      response_body: String(obj.responseBody ?? "").slice(0, 2000),
      duration_ms: Number(obj.durationMs || 0) || 0,
      error: String(obj.error ?? "").slice(0, 1000),
      raw_json: JSON.stringify(obj).slice(0, 4000),
      created_at: currentMs,
    });
    saved += 1;
  }

  if (telemetryLogs.length > 500) {
    telemetryLogs.splice(0, telemetryLogs.length - 500);
  }

  res.status(200).json({ success: true, saved });
});

const handleHealth = (_req: Request, res: Response): void => {
  res.status(200).json({ status: "ok", panel: "PK Panel", timestamp: nowMs() });
};

app.get("/health", handleHealth);
app.get("/ping", handleHealth);

// =====================================================================
// 3. PK PANEL — BILINGUAL (AR/EN) LICENSE MANAGEMENT DASHBOARD
// =====================================================================

function checkAuth(req: Request): boolean {
  const bodyObj = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const pwd = String(
    req.header("X-Admin-Key") ||
      req.query.key ||
      bodyObj.auth_key ||
      ""
  );
  return pwd === ADMIN_PASSWORD || pwd === RESELLER_PASSWORD;
}

app.get("/api/reseller/licenses", (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({
      success: false,
      message: "Unauthorized / غير مصرح - كلمة المرور غير صحيحة",
    });
    return;
  }

  const sectionFilter = req.query.section ? String(req.query.section) : "";
  const filtered = sectionFilter
    ? licenses.filter((r) => r.section === normalizeSection(sectionFilter))
    : licenses;

  const sorted = [...filtered].sort((a, b) => b.id - a.id);
  const result = sorted.map((r) => {
    const exp = r.expires_at;
    return {
      id: r.id,
      token: r.token,
      section: r.section || "riders_pk",
      period_days: r.period_days,
      device_id: r.device_id || "",
      activated_at: r.activated_at,
      expires_at: exp,
      days_left: exp ? computeDaysLeft(exp) : r.period_days,
      is_active: Boolean(r.is_active),
      note: r.note || "",
      created_at: r.created_at,
    };
  });

  res.status(200).json({ success: true, licenses: result });
});

app.post("/api/reseller/generate", (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({ success: false, message: "Unauthorized / غير مصرح" });
    return;
  }

  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const section = normalizeSection(data.section || "riders_pk");
  const periodDays = Math.max(1, parseInt(String(data.period_days || 30), 10) || 30);
  const count = Math.min(50, Math.max(1, parseInt(String(data.count || 1), 10) || 1));
  const note = String(data.note ?? "").trim();
  const customToken = String(data.custom_token ?? "").trim();

  const prefixUpper = section === "aws_pk_key" ? "AWS-PK-" : "RIDERS-SOLOUTION-PK-";
  const prefixFormat = section === "aws_pk_key" ? "AWS-PK-" : "Riders-Soloution-pk-";

  let maxNum = 0;
  for (const r of licenses) {
    const tStr = String(r.token || "").trim();
    if (!tStr.toUpperCase().startsWith(prefixUpper)) continue;
    const lastDash = tStr.lastIndexOf("-");
    if (lastDash !== -1) {
      const suffix = tStr.slice(lastDash + 1);
      if (/^\d+$/.test(suffix)) {
        const num = parseInt(suffix, 10);
        if (num > maxNum) maxNum = num;
      }
    }
  }
  let nextNum = maxNum + 1;

  const created: string[] = [];
  for (let i = 0; i < count; i++) {
    let tok = "";
    if (count === 1 && customToken.length >= 4) {
      tok = customToken;
      const exists = licenses.some((r) => r.token.toUpperCase() === tok.toUpperCase());
      if (exists) {
        res.status(409).json({
          success: false,
          message: "Custom key already exists / الكود المخصص موجود مسبقاً",
        });
        return;
      }
    } else {
      while (true) {
        const candidate = `${prefixFormat}${nextNum}`;
        nextNum += 1;
        const exists = licenses.some((r) => r.token.toUpperCase() === candidate.toUpperCase());
        if (!exists) {
          tok = candidate;
          break;
        }
      }
    }

    licenses.push({
      id: nextLicenseId++,
      token: tok,
      section,
      period_days: periodDays,
      device_id: null,
      activated_at: null,
      expires_at: null,
      is_active: 1,
      note,
      created_by: "reseller",
      created_at: nowMs(),
    });
    created.push(tok);
  }

  res.status(200).json({
    success: true,
    section,
    tokens: created,
    period_days: periodDays,
  });
});

app.post("/api/reseller/action", (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({ success: false, message: "Unauthorized / غير مصرح" });
    return;
  }

  const data = (req.body && typeof req.body === "object" ? req.body : {}) as Record<string, unknown>;
  const licId = parseInt(String(data.id || 0), 10) || 0;
  const action = String(data.action ?? "");

  const idx = licenses.findIndex((r) => r.id === licId);
  if (idx === -1) {
    res.status(404).json({ success: false, message: "Key not found / الكود غير موجود" });
    return;
  }

  const row = licenses[idx];
  if (action === "reset_device") {
    row.device_id = null;
  } else if (action === "toggle_active") {
    row.is_active = row.is_active ? 0 : 1;
  } else if (action === "add_days") {
    const extra = parseInt(String(data.days || 30), 10) || 30;
    if (row.expires_at) {
      const baseExp = Math.max(row.expires_at, nowMs());
      row.expires_at = baseExp + extra * 86400 * 1000;
      row.period_days += extra;
    } else {
      row.period_days += extra;
    }
  } else if (action === "delete") {
    licenses.splice(idx, 1);
  }

  res.status(200).json({ success: true });
});

app.get("/api/reseller/logs", (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({ success: false, message: "Unauthorized / غير مصرح" });
    return;
  }

  const logs = [...telemetryLogs].sort((a, b) => b.id - a.id).slice(0, 100);
  res.status(200).json({ success: true, logs });
});

app.get("/api/reseller/maps-config", (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({ success: false, message: "Unauthorized / غير مصرح" });
    return;
  }

  res.status(200).json({
    success: true,
    hasKey: Boolean(GOOGLE_MAPS_API_KEY),
    apiKey: GOOGLE_MAPS_API_KEY,
    ...(GOOGLE_MAPS_API_KEY
      ? {}
      : { message: "GOOGLE_MAPS_API_KEY not configured on server / مفتاح الخرائط غير مضاف على الخادم" }),
  });
});

app.get("/api/reseller/geocode", async (req, res) => {
  if (!checkAuth(req)) {
    res.status(401).json({ success: false, message: "Unauthorized / غير مصرح" });
    return;
  }

  if (!GOOGLE_MAPS_API_KEY) {
    res.status(503).json({
      success: false,
      message: "Google Maps API key not configured / مفتاح خرائط جوجل غير مهيأ",
    });
    return;
  }

  const address = String(req.query.address ?? "").trim();
  const latlng = String(req.query.latlng ?? "").trim();
  if (!address && !latlng) {
    res.status(400).json({
      success: false,
      message: "Provide address or latlng / يرجى إدخال العنوان أو الإحداثيات",
    });
    return;
  }

  try {
    const params = new URLSearchParams({ key: GOOGLE_MAPS_API_KEY });
    if (address) {
      params.set("address", address);
    } else {
      params.set("latlng", latlng);
    }
    const lang = String(req.query.language ?? "ar").trim();
    if (lang) params.set("language", lang);

    const upstream = await fetch(
      `https://maps.googleapis.com/maps/api/geocode/json?${params.toString()}`
    );
    const body = (await upstream.json()) as {
      status?: string;
      error_message?: string;
      error?: { status?: string; message?: string };
      results?: Array<{
        formatted_address?: string;
        place_id?: string;
        geometry?: { location?: { lat?: number; lng?: number } };
      }>;
    };

    const quotaReached =
      upstream.status === 429 ||
      body.status === "OVER_QUERY_LIMIT" ||
      body.error?.status === "RESOURCE_EXHAUSTED";

    if (quotaReached) {
      res.status(429).json({
        success: false,
        quotaExceeded: true,
        status: body.status || "OVER_QUERY_LIMIT",
        message: body.error_message || body.error?.message || "Quota exceeded",
      });
      return;
    }

    if (!upstream.ok || (body.status && body.status !== "OK" && body.status !== "ZERO_RESULTS")) {
      res.status(upstream.ok ? 400 : upstream.status).json({
        success: false,
        status: body.status || "ERROR",
        message: body.error_message || body.error?.message || "Geocoding failed",
      });
      return;
    }

    const first = Array.isArray(body.results) && body.results.length > 0 ? body.results[0] : null;
    res.status(200).json({
      success: true,
      status: body.status || "OK",
      result: first
        ? {
            formattedAddress: first.formatted_address || "",
            placeId: first.place_id || "",
            location: first.geometry?.location || null,
          }
        : null,
    });
  } catch (err) {
    res.status(502).json({
      success: false,
      message: err instanceof Error ? err.message : "Failed to reach Geocoding API",
    });
  }
});

const serveDashboard = (_req: Request, res: Response): void => {
  res.status(200).type("text/html; charset=utf-8").send(DASHBOARD_HTML);
};

app.get("/", serveDashboard);
app.get("/reseller", serveDashboard);
app.get("/admin", serveDashboard);
app.get("/pk-panel", serveDashboard);
app.get("/map", (_req: Request, res: Response) => {
  res.status(200).type("text/html; charset=utf-8").send(MAP_HTML);
});
app.get(["/app", "/activate"], (_req: Request, res: Response) => {
  res.status(200).type("text/html; charset=utf-8").send(APP_HTML);
});

app.listen(PORT, "0.0.0.0", () => {
  console.log(`PK Panel Express server running on http://0.0.0.0:${PORT}`);
});
