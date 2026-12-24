import os
import json
import time
import base64
import secrets
import sqlite3
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, jsonify, render_template_string, Response

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def _load_local_env():
    env_file = os.path.join(BASE_DIR, ".env")
    if not os.path.isfile(env_file):
        return
    try:
        with open(env_file, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ and v:
                    os.environ[k] = v
    except Exception:
        pass

_load_local_env()

DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "licenses.db"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
RESELLER_PASSWORD = os.environ.get("RESELLER_PASSWORD", "saned2026")
MASTER_TOKEN = os.environ.get("MASTER_TOKEN", "AWSPROMASTER2026")
FEED_UPSTREAM_URL = (os.environ.get("FEED_UPSTREAM_URL") or "").strip()
GOOGLE_MAPS_API_KEY = (
    os.environ.get("VITE_GOOGLE_MAPS_API_KEY")
    or os.environ.get("GOOGLE_MAPS_API_KEY")
    or ""
).strip()


def now_ms() -> int:
    return int(time.time() * 1000)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT UNIQUE NOT NULL,
                section TEXT NOT NULL DEFAULT 'riders_pk',
                period_days INTEGER NOT NULL DEFAULT 30,
                device_id TEXT DEFAULT NULL,
                activated_at INTEGER DEFAULT NULL,
                expires_at INTEGER DEFAULT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                note TEXT DEFAULT '',
                created_by TEXT DEFAULT 'admin',
                created_at INTEGER NOT NULL
            )
        """)
        # Safe migration for existing databases without 'section' column
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(licenses)").fetchall()]
        if "section" not in cols:
            conn.execute("ALTER TABLE licenses ADD COLUMN section TEXT NOT NULL DEFAULT 'riders_pk'")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS telemetry_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp INTEGER,
                tag TEXT,
                order_id TEXT,
                device_id TEXT,
                url TEXT,
                method TEXT,
                http_code INTEGER,
                response_body TEXT,
                duration_ms INTEGER,
                error TEXT,
                raw_json TEXT,
                created_at INTEGER NOT NULL
            )
        """)
        # Ensure default master token and 1962 license exist for immediate testing
        for tok_val, tok_note in ((MASTER_TOKEN, "Default Trial Master Key"), ("1962", "Default License 1962")):
            cur = conn.execute("SELECT id FROM licenses WHERE token = ?", (tok_val,))
            if not cur.fetchone():
                conn.execute(
                    """
                    INSERT INTO licenses (token, section, period_days, is_active, note, created_by, created_at)
                    VALUES (?, 'riders_pk', ?, 1, ?, 'system', ?)
                    """,
                    (tok_val, 365, tok_note, now_ms()),
                )
        conn.commit()


init_db()


def compute_days_left(expires_at_ms: int) -> int:
    if not expires_at_ms:
        return 0
    diff_ms = expires_at_ms - now_ms()
    if diff_ms <= 0:
        return 0
    return max(1, int((diff_ms + 86399999) // 86400000))


def normalize_section(val: str) -> str:
    s = str(val or "").strip().lower()
    if s in ("aws_pk_key", "aws_pk", "aws"):
        return "aws_pk_key"
    return "riders_pk"


# =====================================================================
# 1. APK LICENSE ENDPOINTS (Strict aws_pk_key enforcement on /api/aws/*)
# =====================================================================

def _handle_activate(required_section=None):
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    device_id = str(data.get("device_id") or "").strip()

    if len(token) < 4:
        return jsonify({
            "success": False,
            "unlocked": False,
            "message": "Invalid license key / كود التفعيل غير صالح",
            "expires_at": 0,
            "days_left": 0,
            "period_days": 0
        }), 200

    if not device_id:
        device_id = "UNKNOWN_DEVICE"

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT * FROM licenses
            WHERE UPPER(token) = UPPER(?)
               OR (LENGTH(?) = 16 AND UPPER(token) LIKE 'AWS-%' AND UPPER(SUBSTR(token, 1, 16)) = UPPER(?))
               OR REPLACE(UPPER(token), '-', '') = REPLACE(UPPER(?), '-', '')
            """,
            (token, token, token, token),
        ).fetchone()
        if not row:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "License key not found / كود التفعيل غير موجود",
                "expires_at": 0,
                "days_left": 0,
                "period_days": 0
            }), 200

        row_section = row["section"] if "section" in row.keys() and row["section"] else "riders_pk"
        if required_section and row_section != required_section:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Key is not valid for AWS PK Key section / الكود غير مخصص لقسم AWS PK",
                "expires_at": 0,
                "days_left": 0,
                "period_days": 0
            }), 200

        if not row["is_active"]:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "License key suspended / تم إيقاف هذا الكود",
                "expires_at": 0,
                "days_left": 0,
                "period_days": int(row["period_days"])
            }), 200

        bound_device = row["device_id"]
        if bound_device and bound_device != device_id:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Key already bound to another device / الكود مرتبط بجهاز آخر",
                "expires_at": 0,
                "days_left": 0,
                "period_days": int(row["period_days"])
            }), 200

        current_ms = now_ms()
        period_days = int(row["period_days"] or 30)
        expires_at = row["expires_at"]
        activated_at = row["activated_at"]

        # First activation sets activated_at and expires_at (in milliseconds!)
        if not expires_at:
            activated_at = current_ms
            expires_at = current_ms + (period_days * 86400 * 1000)

        if expires_at <= current_ms:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Subscription expired / انتهت صلاحية الاشتراك",
                "expires_at": 0,
                "days_left": 0,
                "period_days": period_days
            }), 200

        conn.execute(
            """
            UPDATE licenses
            SET device_id = ?, activated_at = ?, expires_at = ?
            WHERE id = ?
            """,
            (device_id, activated_at, expires_at, row["id"]),
        )
        conn.commit()

        days_left = compute_days_left(expires_at)
        return jsonify({
            "success": True,
            "unlocked": True,
            "section": row_section,
            "message": f"Activated! {days_left} days left / تم التفعيل ({days_left} يوم)",
            "expires_at": int(expires_at),
            "days_left": int(days_left),
            "period_days": int(period_days),
            "server_time": int(current_ms)
        }), 200


def _handle_verify(required_section=None):
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    device_id = str(data.get("device_id") or "").strip()

    if not token:
        return jsonify({
            "success": False,
            "unlocked": False,
            "message": "No active license key / لا يوجد كود تفعيل نشط",
            "expires_at": 0,
            "days_left": 0,
            "period_days": 0
        }), 200

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT * FROM licenses
            WHERE UPPER(token) = UPPER(?)
               OR (LENGTH(?) = 16 AND UPPER(token) LIKE 'AWS-%' AND UPPER(SUBSTR(token, 1, 16)) = UPPER(?))
               OR REPLACE(UPPER(token), '-', '') = REPLACE(UPPER(?), '-', '')
            """,
            (token, token, token, token),
        ).fetchone()
        if not row or not row["is_active"]:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Invalid or suspended key / الكود غير صالح أو موقوف",
                "expires_at": 0,
                "days_left": 0,
                "period_days": 0
            }), 200

        row_section = row["section"] if "section" in row.keys() and row["section"] else "riders_pk"
        if required_section and row_section != required_section:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Key is not valid for AWS PK Key section / الكود غير مخصص لقسم AWS PK",
                "expires_at": 0,
                "days_left": 0,
                "period_days": 0
            }), 200

        bound_device = row["device_id"]
        if bound_device and device_id and bound_device != device_id:
            return jsonify({
                "success": False,
                "unlocked": False,
                "message": "Bound to another device / الكود مرتبط بجهاز آخر",
                "expires_at": 0,
                "days_left": 0,
                "period_days": int(row["period_days"])
            }), 200

        current_ms = now_ms()
        period_days = int(row["period_days"] or 30)
        expires_at = row["expires_at"]
        if not expires_at:
            expires_at = current_ms + (period_days * 86400 * 1000)
            conn.execute(
                "UPDATE licenses SET device_id = ?, activated_at = ?, expires_at = ? WHERE id = ?",
                (device_id or bound_device, current_ms, expires_at, row["id"]),
            )
            conn.commit()
        elif not bound_device and device_id:
            conn.execute(
                "UPDATE licenses SET device_id = ? WHERE id = ?",
                (device_id, row["id"]),
            )
            conn.commit()

        if expires_at <= current_ms:
            return jsonify({
                "success": False,
                "unlocked": False,
                "valid": False,
                "message": "Subscription expired / انتهت صلاحية الاشتراك",
                "expires_at": 0,
                "days_left": 0,
                "period_days": period_days
            }), 200

        days_left = compute_days_left(expires_at)
        return jsonify({
            "success": True,
            "unlocked": True,
            "valid": True,
            "status": 0,
            "section": row_section,
            "message": "Verified",
            "expires_at": int(expires_at),
            "days_left": int(days_left),
            "period_days": int(period_days),
            "server_time": int(current_ms)
        }), 200


@app.route("/api/activate", methods=["POST"])
def api_activate():
    return _handle_activate(required_section=None)


@app.route("/api/aws/activate", methods=["POST"])
def api_aws_activate():
    return _handle_activate(required_section="aws_pk_key")


@app.route("/api/verify", methods=["POST"])
def api_verify():
    return _handle_verify(required_section=None)


@app.route("/api/aws/verify", methods=["POST"])
def api_aws_verify():
    return _handle_verify(required_section="aws_pk_key")


@app.route("/pitoken", methods=["POST"])
@app.route("/api/pitoken", methods=["POST"])
def api_pitoken():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    p1 = data.get("p1")
    p2 = data.get("p2")

    if not token:
        return jsonify({
            "status": 403,
            "success": False,
            "message": "Missing license token / كود التفعيل مفقود",
            "data": []
        }), 200

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT * FROM licenses
            WHERE UPPER(token) = UPPER(?)
               OR (LENGTH(?) = 16 AND UPPER(token) LIKE 'AWS-%' AND UPPER(SUBSTR(token, 1, 16)) = UPPER(?))
               OR REPLACE(UPPER(token), '-', '') = REPLACE(UPPER(?), '-', '')
            """,
            (token, token, token, token),
        ).fetchone()

        if not row or not row["is_active"]:
            return jsonify({
                "status": 403,
                "success": False,
                "message": "Invalid or suspended key / الكود غير صالح أو موقوف",
                "data": []
            }), 200

        current_ms = now_ms()
        period_days = int(row["period_days"] or 30)
        expires_at = row["expires_at"]
        if not expires_at:
            expires_at = current_ms + (period_days * 86400 * 1000)
            conn.execute(
                "UPDATE licenses SET activated_at = ?, expires_at = ? WHERE id = ?",
                (current_ms, expires_at, row["id"]),
            )
            conn.commit()

        if expires_at <= current_ms:
            return jsonify({
                "status": 403,
                "success": False,
                "message": "Subscription expired / انتهت صلاحية الاشتراك",
                "data": []
            }), 200

    return jsonify({
        "status": 200,
        "success": True,
        "data": []
    }), 200


@app.route("/api/feed", methods=["POST"])
def api_feed():
    data = request.get_json(silent=True) or {}
    params = str(data.get("params") or "").strip()
    started_at = now_ms()

    status = 200
    header = "200|1"
    items = []
    error_msg = ""

    if FEED_UPSTREAM_URL:
        try:
            req_body = json.dumps({"params": params}).encode("utf-8")
            req = urllib.request.Request(
                FEED_UPSTREAM_URL,
                data=req_body,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                text = resp.read().decode("utf-8", errors="replace").strip()
                if resp.status == 200 and text.startswith("{"):
                    parsed = json.loads(text)
                    status = int(parsed.get("status") or 200)
                    header = str(parsed.get("header") or ("200|1" if status == 200 else str(status)))
                    raw_arr = parsed.get("data") if isinstance(parsed.get("data"), list) else parsed.get("items")
                    if isinstance(raw_arr, list):
                        items = [str(x or "") for x in raw_arr]
                else:
                    status = resp.status or 502
                    header = f"{status}|0"
                    error_msg = text[:500]
        except urllib.error.HTTPError as e:
            status = e.code or 502
            header = f"{status}|0"
            error_msg = e.read().decode("utf-8", errors="replace")[:500]
        except Exception as e:
            status = 0
            header = "0"
            error_msg = str(e)

    current_ms = now_ms()
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO telemetry_logs (
                timestamp, tag, order_id, device_id, url, method,
                http_code, response_body, duration_ms, error, raw_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                current_ms,
                "TalabatFeed",
                "",
                "",
                params[:512],
                "TalabatServerBridge.fetchFeed",
                status,
                json.dumps({"status": status, "header": header, "count": len(items)})[:2000],
                max(0, current_ms - started_at),
                error_msg[:1000],
                json.dumps({"params": params, "status": status, "header": header, "count": len(items), "error": error_msg})[:4000],
                current_ms,
            ),
        )
        conn.execute("""
            DELETE FROM telemetry_logs
            WHERE id NOT IN (SELECT id FROM telemetry_logs ORDER BY id DESC LIMIT 500)
        """)
        conn.commit()

    resp_payload = {
        "status": status,
        "success": status == 200,
        "header": header,
        "data": items,
    }
    if error_msg:
        resp_payload["message"] = error_msg
    return jsonify(resp_payload), 200


# =====================================================================
# 2. TELEMETRY & LOGS ENDPOINT (Matched to SanedAutoAcceptHelper)
# =====================================================================

@app.route("/api/logs", methods=["POST"])
def api_logs():
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"success": True, "saved": 0}), 200

    items = payload if isinstance(payload, list) else [payload]
    saved = 0
    current_ms = now_ms()

    with get_db() as conn:
        for item in items:
            if not isinstance(item, dict):
                continue
            conn.execute(
                """
                INSERT INTO telemetry_logs (
                    timestamp, tag, order_id, device_id, url, method,
                    http_code, response_body, duration_ms, error, raw_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.get("timestamp") or current_ms,
                    str(item.get("tag") or "")[:64],
                    str(item.get("orderId") or "")[:64],
                    str(item.get("deviceId") or "")[:64],
                    str(item.get("url") or "")[:512],
                    str(item.get("method") or "GET")[:16],
                    int(item.get("httpCode") or 0),
                    str(item.get("responseBody") or "")[:2000],
                    int(item.get("durationMs") or 0),
                    str(item.get("error") or "")[:1000],
                    json.dumps(item, ensure_ascii=False)[:4000],
                    current_ms,
                ),
            )
            saved += 1
        conn.execute("""
            DELETE FROM telemetry_logs
            WHERE id NOT IN (SELECT id FROM telemetry_logs ORDER BY id DESC LIMIT 500)
        """)
        conn.commit()

    return jsonify({"success": True, "saved": saved}), 200


@app.route("/health", methods=["GET"])
@app.route("/ping", methods=["GET"])
def health():
    return jsonify({"status": "ok", "panel": "PK Panel", "timestamp": now_ms()}), 200


# =====================================================================
# 3. PK PANEL — BILINGUAL (AR/EN) LICENSE MANAGEMENT DASHBOARD
# =====================================================================

def check_auth():
    pwd = (
        request.headers.get("X-Admin-Key")
        or request.args.get("key")
        or (request.get_json(silent=True) or {}).get("auth_key")
        or ""
    )
    if pwd in (ADMIN_PASSWORD, RESELLER_PASSWORD):
        return True
    return False


@app.route("/api/reseller/licenses", methods=["GET"])
def list_licenses():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح - كلمة المرور غير صحيحة"}), 401
    section_filter = request.args.get("section")
    with get_db() as conn:
        if section_filter:
            sec = normalize_section(section_filter)
            rows = conn.execute(
                "SELECT * FROM licenses WHERE section = ? ORDER BY id DESC", (sec,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM licenses ORDER BY id DESC").fetchall()
        result = []
        for r in rows:
            exp = r["expires_at"]
            result.append({
                "id": r["id"],
                "token": r["token"],
                "section": r["section"] if "section" in r.keys() and r["section"] else "riders_pk",
                "period_days": r["period_days"],
                "device_id": r["device_id"] or "",
                "activated_at": r["activated_at"],
                "expires_at": exp,
                "days_left": compute_days_left(exp) if exp else r["period_days"],
                "is_active": bool(r["is_active"]),
                "note": r["note"] or "",
                "created_at": r["created_at"],
            })
        return jsonify({"success": True, "licenses": result}), 200


@app.route("/api/reseller/generate", methods=["POST"])
def generate_licenses():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح"}), 401
    data = request.get_json(silent=True) or {}
    section = normalize_section(data.get("section") or "riders_pk")
    period_days = max(1, int(data.get("period_days") or 30))
    count = min(50, max(1, int(data.get("count") or 1)))
    note = str(data.get("note") or "").strip()
    custom_token = str(data.get("custom_token") or "").strip()

    if section == "aws_pk_key":
        prefix_upper = "AWS-PK-"
        prefix_format = "AWS-PK-"
    else:
        prefix_upper = "RIDERS-SOLOUTION-PK-"
        prefix_format = "Riders-Soloution-pk-"

    created = []
    with get_db() as conn:
        rows = conn.execute(
            "SELECT token FROM licenses WHERE UPPER(token) LIKE ?",
            (prefix_upper + "%",),
        ).fetchall()
        max_num = 0
        for r in rows:
            t_str = str(r["token"] or "").strip()
            parts = t_str.rsplit("-", 1)
            if len(parts) == 2 and parts[1].isdigit():
                num = int(parts[1])
                if num > max_num:
                    max_num = num
        next_num = max_num + 1

        for _ in range(count):
            if count == 1 and len(custom_token) >= 4:
                tok = custom_token
                exists = conn.execute(
                    "SELECT 1 FROM licenses WHERE UPPER(token) = UPPER(?)",
                    (tok,),
                ).fetchone()
                if exists:
                    return jsonify({
                        "success": False,
                        "message": "Custom key already exists / الكود المخصص موجود مسبقاً"
                    }), 409
            else:
                while True:
                    candidate = f"{prefix_format}{next_num}"
                    next_num += 1
                    exists = conn.execute(
                        "SELECT 1 FROM licenses WHERE UPPER(token) = UPPER(?)",
                        (candidate,),
                    ).fetchone()
                    if not exists:
                        tok = candidate
                        break
            conn.execute(
                """
                INSERT INTO licenses (token, section, period_days, is_active, note, created_by, created_at)
                VALUES (?, ?, ?, 1, ?, 'reseller', ?)
                """,
                (tok, section, period_days, note, now_ms()),
            )
            created.append(tok)
        conn.commit()
    return jsonify({
        "success": True,
        "section": section,
        "tokens": created,
        "period_days": period_days
    }), 200


@app.route("/api/reseller/action", methods=["POST"])
def license_action():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح"}), 401
    data = request.get_json(silent=True) or {}
    lic_id = int(data.get("id") or 0)
    action = str(data.get("action") or "")

    with get_db() as conn:
        row = conn.execute("SELECT * FROM licenses WHERE id = ?", (lic_id,)).fetchone()
        if not row:
            return jsonify({"success": False, "message": "Key not found / الكود غير موجود"}), 404

        if action == "reset_device":
            conn.execute("UPDATE licenses SET device_id = NULL WHERE id = ?", (lic_id,))
        elif action == "toggle_active":
            new_state = 0 if row["is_active"] else 1
            conn.execute("UPDATE licenses SET is_active = ? WHERE id = ?", (new_state, lic_id))
        elif action == "add_days":
            extra = int(data.get("days") or 30)
            if row["expires_at"]:
                base_exp = max(row["expires_at"], now_ms())
                new_exp = base_exp + (extra * 86400 * 1000)
                conn.execute(
                    "UPDATE licenses SET expires_at = ?, period_days = period_days + ? WHERE id = ?",
                    (new_exp, extra, lic_id),
                )
            else:
                conn.execute(
                    "UPDATE licenses SET period_days = period_days + ? WHERE id = ?",
                    (extra, lic_id),
                )
        elif action == "delete":
            conn.execute("DELETE FROM licenses WHERE id = ?", (lic_id,))
        conn.commit()

    return jsonify({"success": True}), 200


@app.route("/api/reseller/logs", methods=["GET"])
def list_logs():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح"}), 401
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 100").fetchall()
        logs = [dict(r) for r in rows]
        return jsonify({"success": True, "logs": logs}), 200


@app.route("/api/reseller/maps-config", methods=["GET"])
def maps_config():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح"}), 401
    payload = {
        "success": True,
        "hasKey": bool(GOOGLE_MAPS_API_KEY),
        "apiKey": GOOGLE_MAPS_API_KEY,
    }
    if not GOOGLE_MAPS_API_KEY:
        payload["message"] = "GOOGLE_MAPS_API_KEY not configured on server / مفتاح الخرائط غير مضاف على الخادم"
    return jsonify(payload), 200


@app.route("/api/reseller/geocode", methods=["GET"])
def maps_geocode():
    if not check_auth():
        return jsonify({"success": False, "message": "Unauthorized / غير مصرح"}), 401
    if not GOOGLE_MAPS_API_KEY:
        return jsonify({
            "success": False,
            "message": "Google Maps API key not configured / مفتاح خرائط جوجل غير مهيأ",
        }), 503

    address = (request.args.get("address") or "").strip()
    latlng = (request.args.get("latlng") or "").strip()
    if not address and not latlng:
        return jsonify({
            "success": False,
            "message": "Provide address or latlng / يرجى إدخال العنوان أو الإحداثيات",
        }), 400

    params = {"key": GOOGLE_MAPS_API_KEY}
    if address:
        params["address"] = address
    else:
        params["latlng"] = latlng
    lang = (request.args.get("language") or "ar").strip()
    if lang:
        params["language"] = lang

    url = "https://maps.googleapis.com/maps/api/geocode/json?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=12) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            http_status = resp.status
    except urllib.error.HTTPError as e:
        http_status = e.code or 502
        try:
            body = json.loads(e.read().decode("utf-8", errors="replace"))
        except Exception:
            body = {"status": "ERROR", "error_message": str(e)}
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 502

    api_status = body.get("status")
    err_obj = body.get("error") if isinstance(body.get("error"), dict) else {}
    quota_reached = (
        http_status == 429
        or api_status == "OVER_QUERY_LIMIT"
        or err_obj.get("status") == "RESOURCE_EXHAUSTED"
    )
    if quota_reached:
        return jsonify({
            "success": False,
            "quotaExceeded": True,
            "status": api_status or "OVER_QUERY_LIMIT",
            "message": body.get("error_message") or err_obj.get("message") or "Quota exceeded",
        }), 429

    if http_status >= 400 or (api_status and api_status not in ("OK", "ZERO_RESULTS")):
        return jsonify({
            "success": False,
            "status": api_status or "ERROR",
            "message": body.get("error_message") or err_obj.get("message") or "Geocoding failed",
        }), (400 if http_status < 400 else http_status)

    results = body.get("results") or []
    first = results[0] if results else None
    return jsonify({
        "success": True,
        "status": api_status or "OK",
        "result": {
            "formattedAddress": first.get("formatted_address", ""),
            "placeId": first.get("place_id", ""),
            "location": (first.get("geometry") or {}).get("location"),
        } if first else None,
    }), 200


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl" id="htmlRoot">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>PK Panel — License Control Center</title>
<style>
  :root {
    --bg-main: #060b16;
    --bg-glow-1: rgba(16, 185, 129, 0.14);
    --bg-glow-2: rgba(6, 182, 212, 0.12);
    --card-bg: rgba(15, 23, 42, 0.82);
    --card-inner: rgba(9, 14, 28, 0.78);
    --border: rgba(148, 163, 184, 0.14);
    --border-highlight: rgba(16, 185, 129, 0.38);
    --primary: #10b981;
    --primary-2: #06b6d4;
    --primary-hover: #059669;
    --danger: #ef4444;
    --warn: #f59e0b;
    --info: #38bdf8;
    --text: #f8fafc;
    --muted: #94a3b8;
    --radius-lg: 18px;
    --radius-md: 12px;
    --shadow: 0 18px 40px -15px rgba(0, 0, 0, 0.65);
  }
  * {
    box-sizing: border-box;
    font-family: 'Segoe UI', system-ui, -apple-system, Tahoma, sans-serif;
  }
  body {
    margin: 0;
    min-height: 100vh;
    padding: 18px 14px 48px;
    background-color: var(--bg-main);
    background-image:
      radial-gradient(circle at 12% 10%, var(--bg-glow-1), transparent 40%),
      radial-gradient(circle at 88% 15%, var(--bg-glow-2), transparent 42%),
      linear-gradient(180deg, #060b16 0%, #091122 100%);
    color: var(--text);
  }
  .container {
    max-width: 1080px;
    margin: 0 auto;
  }
  .topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 18px;
    margin-bottom: 18px;
    background: var(--card-bg);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    border: 1px solid var(--border-highlight);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .brand-logo {
    width: 44px;
    height: 44px;
    border-radius: 13px;
    background: linear-gradient(135deg, var(--primary), var(--primary-2));
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 900;
    font-size: 1.15rem;
    color: #022c22;
    letter-spacing: 0.5px;
    box-shadow: 0 0 20px rgba(16, 185, 129, 0.45);
    flex-shrink: 0;
  }
  .brand-title {
    font-size: 1.3rem;
    font-weight: 800;
    margin: 0;
    background: linear-gradient(90deg, #ffffff, #6ee7b7, #67e8f9);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    letter-spacing: 0.3px;
  }
  .brand-sub {
    font-size: 0.8rem;
    color: var(--muted);
    margin-top: 2px;
  }
  .top-actions {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .lang-btn {
    background: rgba(16, 185, 129, 0.14);
    color: #6ee7b7;
    border: 1px solid rgba(16, 185, 129, 0.35);
    padding: 8px 14px;
    border-radius: 99px;
    font-weight: 700;
    font-size: 0.83rem;
    cursor: pointer;
    transition: all 0.2s ease;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .lang-btn:hover {
    background: var(--primary);
    color: #022c22;
  }
  .section-tabs {
    display: flex;
    gap: 10px;
    margin-bottom: 18px;
    flex-wrap: wrap;
  }
  .sec-tab {
    flex: 1;
    min-width: 210px;
    padding: 13px 18px;
    border-radius: var(--radius-md);
    background: var(--card-bg);
    border: 1px solid var(--border);
    color: var(--muted);
    font-weight: 800;
    font-size: 0.95rem;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    transition: all 0.2s ease;
  }
  .sec-tab:hover {
    border-color: var(--border-highlight);
    color: var(--text);
  }
  .sec-tab.active {
    background: linear-gradient(135deg, rgba(16, 185, 129, 0.22), rgba(6, 182, 212, 0.16));
    border-color: var(--primary);
    color: #6ee7b7;
    box-shadow: 0 8px 24px -10px rgba(16, 185, 129, 0.45);
  }
  .sec-count {
    font-size: 0.78rem;
    padding: 3px 10px;
    border-radius: 99px;
    background: rgba(15, 23, 42, 0.75);
    color: var(--text);
    border: 1px solid var(--border);
  }
  .card {
    background: var(--card-bg);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    padding: 20px;
    margin-bottom: 18px;
    box-shadow: var(--shadow);
  }
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 14px;
  }
  .card-title {
    font-size: 1.12rem;
    font-weight: 800;
    margin: 0;
    color: #e2e8f0;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .card-title::before {
    content: "";
    display: inline-block;
    width: 8px;
    height: 20px;
    border-radius: 4px;
    background: linear-gradient(180deg, var(--primary), var(--primary-2));
  }
  .sub {
    color: var(--muted);
    font-size: 0.88rem;
    margin-bottom: 14px;
    line-height: 1.5;
  }
  .stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }
  .stat-box {
    background: linear-gradient(145deg, rgba(15, 23, 42, 0.92), rgba(9, 14, 28, 0.92));
    border: 1px solid var(--border);
    padding: 16px 14px;
    border-radius: 16px;
    position: relative;
    overflow: hidden;
    transition: transform 0.2s ease, border-color 0.2s ease;
  }
  .stat-box:hover {
    transform: translateY(-2px);
    border-color: var(--border-highlight);
  }
  .stat-num {
    font-size: 1.75rem;
    font-weight: 900;
    background: linear-gradient(90deg, var(--primary), var(--primary-2));
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.1;
  }
  .stat-label {
    font-size: 0.82rem;
    color: var(--muted);
    margin-top: 6px;
    font-weight: 600;
  }
  .row {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    align-items: center;
  }
  .field-group {
    display: flex;
    flex-direction: column;
    gap: 5px;
    flex: 1;
    min-width: 145px;
  }
  .field-label {
    font-size: 0.78rem;
    color: var(--muted);
    font-weight: 600;
  }
  input, select {
    padding: 11px 13px;
    border-radius: var(--radius-md);
    border: 1px solid var(--border);
    background: var(--card-inner);
    color: var(--text);
    font-size: 0.92rem;
    outline: none;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
    width: 100%;
  }
  input:focus, select:focus {
    border-color: var(--primary);
    box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.18);
  }
  button {
    padding: 11px 18px;
    border-radius: var(--radius-md);
    background: linear-gradient(135deg, var(--primary), var(--primary-2));
    color: #022c22;
    font-weight: 800;
    font-size: 0.92rem;
    border: none;
    cursor: pointer;
    transition: all 0.18s ease;
    white-space: nowrap;
  }
  button:hover {
    filter: brightness(1.08);
    transform: translateY(-1px);
  }
  button:active {
    transform: translateY(0);
  }
  .btn-sm {
    padding: 6px 11px;
    font-size: 0.78rem;
    border-radius: 9px;
    font-weight: 700;
  }
  .btn-warn {
    background: rgba(245, 158, 11, 0.18);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.35);
  }
  .btn-warn:hover { background: var(--warn); color: #1e1b4b; }
  .btn-info {
    background: rgba(56, 189, 248, 0.16);
    color: #38bdf8;
    border: 1px solid rgba(56, 189, 248, 0.35);
  }
  .btn-info:hover { background: var(--info); color: #082f49; }
  .btn-danger {
    background: rgba(239, 68, 68, 0.18);
    color: #f87171;
    border: 1px solid rgba(239, 68, 68, 0.35);
  }
  .btn-danger:hover { background: var(--danger); color: #fff; }
  .btn-outline {
    background: rgba(30, 41, 59, 0.75);
    color: var(--text);
    border: 1px solid var(--border);
  }
  .btn-outline:hover {
    border-color: var(--primary);
    color: #6ee7b7;
  }
  .filter-bar {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    align-items: center;
    margin-bottom: 14px;
  }
  .pill {
    padding: 7px 13px;
    border-radius: 99px;
    font-size: 0.8rem;
    font-weight: 700;
    background: var(--card-inner);
    color: var(--muted);
    border: 1px solid var(--border);
    cursor: pointer;
  }
  .pill.active {
    background: rgba(16, 185, 129, 0.2);
    color: #6ee7b7;
    border-color: var(--primary);
  }
  .table-wrap {
    overflow-x: auto;
    border-radius: 12px;
    border: 1px solid var(--border);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.87rem;
    background: rgba(9, 14, 28, 0.55);
  }
  th, td {
    padding: 12px 10px;
    border-bottom: 1px solid var(--border);
    text-align: start;
    vertical-align: middle;
  }
  th {
    background: rgba(15, 23, 42, 0.95);
    color: var(--muted);
    font-weight: 700;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.3px;
  }
  tr:hover td {
    background: rgba(16, 185, 129, 0.04);
  }
  .badge {
    padding: 4px 10px;
    border-radius: 99px;
    font-size: 0.74rem;
    font-weight: 800;
    display: inline-block;
  }
  .b-ok { background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }
  .b-off { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.35); }
  .b-new { background: rgba(56, 189, 248, 0.18); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); }
  .mono {
    font-family: 'JetBrains Mono', 'Courier New', monospace;
    direction: ltr;
    display: inline-block;
    font-weight: 800;
    color: #38bdf8;
    background: rgba(56, 189, 248, 0.1);
    padding: 4px 8px;
    border-radius: 7px;
    border: 1px solid rgba(56, 189, 248, 0.22);
    transition: all 0.15s ease;
  }
  .mono:hover {
    background: rgba(56, 189, 248, 0.22);
    transform: scale(1.02);
  }
  .new-tokens-box {
    margin-top: 14px;
    padding: 14px;
    background: rgba(6, 78, 59, 0.45);
    border: 1px solid rgba(16, 185, 129, 0.45);
    border-radius: 12px;
  }
  #toast {
    position: fixed;
    bottom: 22px;
    left: 50%;
    transform: translateX(-50%) translateY(80px);
    background: linear-gradient(135deg, #10b981, #06b6d4);
    color: #022c22;
    font-weight: 800;
    padding: 10px 22px;
    border-radius: 99px;
    box-shadow: 0 12px 30px rgba(16, 185, 129, 0.45);
    opacity: 0;
    pointer-events: none;
    transition: all 0.28s cubic-bezier(0.16, 1, 0.3, 1);
    z-index: 9999;
    font-size: 0.9rem;
  }
  #toast.show {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
  .hidden { display: none !important; }
  .gmp-quota-banner {
    position: sticky;
    top: 0;
    z-index: 50;
    background: #fffbeb;
    border-bottom: 1px solid #fde68a;
    color: #78350f;
    padding: 10px 16px;
    font-size: 0.85rem;
    text-align: center;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.2);
    margin-bottom: 12px;
    border-radius: 10px;
  }
  .gmp-quota-banner a {
    color: #451a03;
    font-weight: 700;
    text-decoration: underline;
  }
  #pkMap {
    width: 100%;
    height: 360px;
    border-radius: var(--radius-md);
    border: 1px solid var(--border);
    overflow: hidden;
    background: var(--card-inner);
  }
  .map-meta-row {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    align-items: center;
    margin-top: 12px;
    font-size: 0.84rem;
    color: var(--muted);
  }
</style>
</head>
<body>
<div id="gmpQuotaBanner" class="gmp-quota-banner hidden" role="alert">
  <span>
    Google Maps Platform quota reached. If you are the app owner, visit
    <a href="https://developers.google.com/maps/ai/ai-studio?utm_campaign=gmp_mcp_codeassist_v1_aistudio#quota_exceeded_errors" target="_blank" rel="noopener noreferrer">maps developer site</a>
    for instructions to update your account.
  </span>
</div>
<div class="container">
  <div class="topbar">
    <div class="brand">
      <div class="brand-logo">PK</div>
      <div>
        <h1 class="brand-title">PK Panel</h1>
        <div class="brand-sub" id="t_brand_sub">نظام إدارة التراخيص والأجهزة الذكي</div>
      </div>
    </div>
    <div class="top-actions">
      <a class="lang-btn" href="/app" id="openAppTopBtn" style="text-decoration:none;">✓ تطبيق التفعيل</a>
      <a class="lang-btn" href="/map" id="openMapTopBtn" style="text-decoration:none;">🗺️ الخريطة الخفيفة</a>
      <button class="lang-btn" onclick="toggleLanguage()" id="langBtn">🌐 English</button>
      <button class="btn-outline btn-sm hidden" id="logoutBtn" onclick="logout()">تسجيل خروج</button>
    </div>
  </div>

  <div class="card" id="loginCard" style="max-width: 520px; margin: 36px auto;">
    <div class="card-header">
      <h2 class="card-title" id="t_login_title">تسجيل الدخول إلى PK Panel</h2>
    </div>
    <div class="sub" id="t_login_sub">أدخل كلمة مرور الإدارة أو الموزع للوصول إلى لوحة تحكم التراخيص</div>
    <div class="row">
      <input type="password" id="authKey" placeholder="كلمة المرور..." onkeydown="if(event.key==='Enter')login()" />
      <button onclick="login()" id="t_login_btn">دخول للوحة التحكم</button>
    </div>
  </div>

  <div id="mainApp" class="hidden">
    <div class="section-tabs">
      <button class="sec-tab active" id="tab_riders_pk" onclick="switchSection('riders_pk')">
        <span id="t_tab_riders">Riders-Soloution-pk</span>
        <span class="sec-count" id="cnt_riders_pk">0</span>
      </button>
      <button class="sec-tab" id="tab_aws_pk_key" onclick="switchSection('aws_pk_key')">
        <span id="t_tab_aws">aws pk key</span>
        <span class="sec-count" id="cnt_aws_pk_key">0</span>
      </button>
    </div>

    <div class="stats">
      <div class="stat-box">
        <div class="stat-num" id="stTotal">0</div>
        <div class="stat-label" id="t_st_total">إجمالي التراخيص</div>
      </div>
      <div class="stat-box">
        <div class="stat-num" id="stBound">0</div>
        <div class="stat-label" id="t_st_bound">أجهزة مفعّلة</div>
      </div>
      <div class="stat-box">
        <div class="stat-num" id="stUnused">0</div>
        <div class="stat-label" id="t_st_unused">أكواد جاهزة للتفعيل</div>
      </div>
      <div class="stat-box">
        <div class="stat-num" id="stStopped">0</div>
        <div class="stat-label" id="t_st_stopped">موقوفة / منتهية</div>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <h2 class="card-title" id="t_gen_title">توليد تراخيص جديدة (Riders-Soloution-pk)</h2>
      </div>
      <div class="row" style="align-items: flex-end;">
        <div class="field-group">
          <span class="field-label" id="t_lbl_duration">مدة الاشتراك</span>
          <select id="genDays">
            <option value="1" id="opt_1">1 يوم (تجريبي)</option>
            <option value="7" id="opt_7">7 أيام (أسبوع)</option>
            <option value="30" id="opt_30" selected>30 يوم (شهر واحد)</option>
            <option value="60" id="opt_60">60 يوم (شهرين)</option>
            <option value="90" id="opt_90">90 يوم (3 أشهر)</option>
            <option value="365" id="opt_365">365 يوم (سنة كاملة)</option>
          </select>
        </div>
        <div class="field-group" style="max-width: 115px;">
          <span class="field-label" id="t_lbl_count">العدد</span>
          <input type="number" id="genCount" value="1" min="1" max="50" />
        </div>
        <div class="field-group">
          <span class="field-label" id="t_lbl_note">اسم العميل / ملاحظة</span>
          <input type="text" id="genNote" placeholder="مثال: أحمد - مندوب" />
        </div>
        <div class="field-group">
          <span class="field-label" id="t_lbl_custom">كود مخصص (اختياري)</span>
          <input type="text" id="genCustom" placeholder="يُترك فارغاً للتسلسل التلقائي" />
        </div>
        <button onclick="generateKeys()" id="t_btn_generate" style="height: 43px;">+ توليد التراخيص</button>
      </div>
      <div id="newTokensBox" class="new-tokens-box hidden"></div>
    </div>

    <div class="card">
      <div class="card-header">
        <h2 class="card-title" id="t_list_title">إدارة التراخيص والأجهزة المرتبطة</h2>
        <button class="btn-outline btn-sm" onclick="loadLicenses()" id="t_btn_refresh">↻ تحديث القائمة</button>
      </div>

      <div class="filter-bar">
        <input type="text" id="searchInput" oninput="renderLicenses()" placeholder="بحث بالكود أو معرف الجهاز أو اسم العميل..." style="max-width: 320px;" />
        <button class="pill active" id="flt_all" onclick="setFilter('all')">الكل</button>
        <button class="pill" id="flt_active" onclick="setFilter('active')">مفعّل</button>
        <button class="pill" id="flt_new" onclick="setFilter('new')">جديد (غير مرتبط)</button>
        <button class="pill" id="flt_off" onclick="setFilter('off')">موقوف / منتهي</button>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th id="th_token">كود الترخيص (Token)</th>
              <th id="th_status">الحالة</th>
              <th id="th_days">المدة المتبقية</th>
              <th id="th_device">معرّف الجهاز (Device ID)</th>
              <th id="th_note">العميل / الملاحظة</th>
              <th id="th_actions">الإجراءات والتحكم</th>
            </tr>
          </thead>
          <tbody id="licBody"></tbody>
        </table>
      </div>
    </div>

    <div class="card" id="mapsCard">
      <div class="card-header">
        <h2 class="card-title" id="t_map_title">خريطة المواقع والاختبار (Google Maps)</h2>
        <div class="row" style="gap:8px;">
          <a class="btn-outline btn-sm" href="/map" id="openMapCardBtn" style="text-decoration:none;">فتح /map مستقل ↗</a>
          <span class="badge b-new" id="mapStatusBadge">جاري التحقق...</span>
        </div>
      </div>
      <div class="sub" id="t_map_sub">اختبر إحداثيات التوصيل أو ابحث عن منطقة لعرضها على الخريطة ونسخ الإحداثيات</div>
      <div class="row" style="margin-bottom: 12px;">
        <div class="field-group">
          <input type="text" id="mapSearchInput" placeholder="ابحث عن عنوان أو منطقة (مثال: Kuwait City)..." onkeydown="if(event.key==='Enter')searchMapAddress()" />
        </div>
        <button onclick="searchMapAddress()" id="t_map_search_btn">بحث على الخريطة</button>
        <button class="btn-outline" onclick="copySelectedCoords()" id="t_map_copy_btn">نسخ الإحداثيات</button>
      </div>
      <div id="pkMap"></div>
      <div class="map-meta-row">
        <span id="t_map_coords_lbl">الإحداثيات المحددة:</span>
        <span class="mono" id="mapCoordsValue" onclick="copySelectedCoords()" style="cursor:pointer;">29.375900, 47.977400</span>
        <span id="mapAddressValue"></span>
      </div>
    </div>
  </div>
</div>

<div id="toast"></div>

<script>
let AUTH_KEY = localStorage.getItem('pk_panel_key') || localStorage.getItem('aws_pro_key') || '';
let CURRENT_LANG = localStorage.getItem('pk_panel_lang') || 'ar';
let CURRENT_SECTION = localStorage.getItem('pk_panel_section') || 'riders_pk';
let ALL_LICENSES = [];
let CURRENT_FILTER = 'all';

const I18N = {
  ar: {
    dir: 'rtl',
    langBtn: '🌐 English',
    brandSub: 'نظام إدارة التراخيص والأجهزة الذكي',
    logout: 'تسجيل خروج',
    loginTitle: 'تسجيل الدخول إلى PK Panel',
    loginSub: 'أدخل كلمة مرور الإدارة أو الموزع للوصول إلى لوحة تحكم التراخيص',
    passPlaceholder: 'كلمة المرور...',
    loginBtn: 'دخول للوحة التحكم',
    stTotal: 'إجمالي التراخيص',
    stBound: 'أجهزة مفعّلة',
    stUnused: 'أكواد جاهزة للتفعيل',
    stStopped: 'موقوفة / منتهية',
    genTitleRiders: 'توليد تراخيص جديدة (Riders-Soloution-pk)',
    genTitleAws: 'توليد تراخيص جديدة (aws pk key)',
    lblDuration: 'مدة الاشتراك',
    opt1: '1 يوم (تجريبي)',
    opt7: '7 أيام (أسبوع)',
    opt30: '30 يوم (شهر واحد)',
    opt60: '60 يوم (شهرين)',
    opt90: '90 يوم (3 أشهر)',
    opt365: '365 يوم (سنة كاملة)',
    lblCount: 'العدد',
    lblNote: 'اسم العميل / ملاحظة',
    notePlaceholder: 'مثال: أحمد - مندوب',
    lblCustom: 'كود مخصص (اختياري)',
    customPlaceholderRiders: 'يُترك فارغاً لـ Riders-Soloution-pk-N',
    customPlaceholderAws: 'يُترك فارغاً لـ AWS-PK-N',
    btnGenerate: '+ توليد التراخيص',
    genSuccessTitle: 'تم توليد التراخيص بنجاح (اضغط على الكود لنسخه):',
    listTitleRiders: 'تراخيص Riders-Soloution-pk والأجهزة المرتبطة',
    listTitleAws: 'تراخيص aws pk key والأجهزة المرتبطة',
    btnRefresh: '↻ تحديث القائمة',
    searchPlaceholder: 'بحث بالكود أو معرف الجهاز أو اسم العميل...',
    fltAll: 'الكل',
    fltActive: 'مفعّل',
    fltNew: 'جديد (غير مرتبط)',
    fltOff: 'موقوف / منتهي',
    thToken: 'كود الترخيص (Token)',
    thStatus: 'الحالة',
    thDays: 'المدة المتبقية',
    thDevice: 'معرّف الجهاز (Device ID)',
    thNote: 'العميل / الملاحظة',
    thActions: 'الإجراءات والتحكم',
    badgeNew: 'جديد',
    badgeActive: 'مفعّل',
    badgeStopped: 'موقوف',
    badgeExpired: 'منتهي',
    daysUnit: 'يوم',
    unbound: '— غير مرتبط —',
    btnCopy: 'نسخ',
    btnUnbind: 'فك الجهاز',
    btnAdd30: '+30 يوم',
    btnAdd60: '+60 يوم',
    btnStop: 'إيقاف',
    btnEnable: 'تفعيل',
    btnDelete: 'حذف',
    confirmDelete: 'هل أنت متأكد من حذف هذا الترخيص نهائياً؟',
    copiedToast: 'تم نسخ الكود: ',
    actionSaved: 'تم تنفيذ الإجراء بنجاح ✓',
    wrongPass: 'كلمة المرور غير صحيحة',
    emptyTable: 'لا توجد تراخيص مطابقة للبحث',
    mapTitle: 'خريطة المواقع والاختبار (Google Maps)',
    mapSub: 'اختبر إحداثيات التوصيل أو ابحث عن منطقة لعرضها على الخريطة ونسخ الإحداثيات',
    mapSearchPlaceholder: 'ابحث عن عنوان أو منطقة (مثال: Kuwait City)...',
    mapSearchBtn: 'بحث على الخريطة',
    mapCopyBtn: 'نسخ الإحداثيات',
    mapCoordsLbl: 'الإحداثيات المحددة:',
    mapReady: 'متصل (API مفعّل)',
    mapNoKey: 'مفتاح الخرائط غير مضاف',
    mapError: 'تعذّر تحميل الخريطة',
    mapChecking: 'جاري التحقق...',
    mapGeocodeErr: 'تعذّر جلب بيانات الموقع. تحقق من الشبكة أو الحصة.',
    openMapTop: '🗺️ الخريطة الخفيفة',
    openMapCard: 'فتح /map مستقل ↗',
    openAppTop: '✓ تطبيق التفعيل'
  },
  en: {
    dir: 'ltr',
    langBtn: '🌐 العربية',
    brandSub: 'Smart License & Device Control Center',
    logout: 'Logout',
    loginTitle: 'Sign in to PK Panel',
    loginSub: 'Enter your Admin or Reseller password to manage licenses and devices',
    passPlaceholder: 'Enter password...',
    loginBtn: 'Sign In',
    stTotal: 'Total Licenses',
    stBound: 'Active Devices',
    stUnused: 'Ready Keys',
    stStopped: 'Suspended / Expired',
    genTitleRiders: 'Generate New Licenses (Riders-Soloution-pk)',
    genTitleAws: 'Generate New Licenses (aws pk key)',
    lblDuration: 'Subscription Duration',
    opt1: '1 Day (Trial)',
    opt7: '7 Days (1 Week)',
    opt30: '30 Days (1 Month)',
    opt60: '60 Days (2 Months)',
    opt90: '90 Days (3 Months)',
    opt365: '365 Days (1 Year)',
    lblCount: 'Quantity',
    lblNote: 'Client Name / Note',
    notePlaceholder: 'e.g. Driver Ahmed',
    lblCustom: 'Custom Key (Optional)',
    customPlaceholderRiders: 'Leave blank for Riders-Soloution-pk-N',
    customPlaceholderAws: 'Leave blank for AWS-PK-N',
    btnGenerate: '+ Generate Keys',
    genSuccessTitle: 'Keys generated (Click any key to copy):',
    listTitleRiders: 'Riders-Soloution-pk Licenses & Bound Devices',
    listTitleAws: 'aws pk key Licenses & Bound Devices',
    btnRefresh: '↻ Refresh',
    searchPlaceholder: 'Search by token, device ID, or client note...',
    fltAll: 'All',
    fltActive: 'Active',
    fltNew: 'Ready (Unbound)',
    fltOff: 'Suspended / Expired',
    thToken: 'License Key (Token)',
    thStatus: 'Status',
    thDays: 'Remaining',
    thDevice: 'Device ID',
    thNote: 'Client / Note',
    thActions: 'Actions',
    badgeNew: 'Ready',
    badgeActive: 'Active',
    badgeStopped: 'Suspended',
    badgeExpired: 'Expired',
    daysUnit: 'Days',
    unbound: '— Unbound —',
    btnCopy: 'Copy',
    btnUnbind: 'Unbind Device',
    btnAdd30: '+30d',
    btnAdd60: '+60d',
    btnStop: 'Suspend',
    btnEnable: 'Enable',
    btnDelete: 'Delete',
    confirmDelete: 'Are you sure you want to permanently delete this license?',
    copiedToast: 'Copied key: ',
    actionSaved: 'Action completed ✓',
    wrongPass: 'Invalid password',
    emptyTable: 'No matching licenses found',
    mapTitle: 'Live Map & Coordinates Preview (Google Maps)',
    mapSub: 'Test delivery coordinates or search an address to view it on the map and copy lat/lng',
    mapSearchPlaceholder: 'Search address or area (e.g. Kuwait City)...',
    mapSearchBtn: 'Search Map',
    mapCopyBtn: 'Copy Coords',
    mapCoordsLbl: 'Selected Coords:',
    mapReady: 'Connected (API Active)',
    mapNoKey: 'Maps API Key Missing',
    mapError: 'Failed to load map',
    mapChecking: 'Checking...',
    mapGeocodeErr: 'Unable to load location data. Please check your network or API quota.',
    openMapTop: '🗺️ Quick Map',
    openMapCard: 'Open /map Standalone ↗',
    openAppTop: '✓ Activation App'
  }
};

function t(key) {
  return (I18N[CURRENT_LANG] && I18N[CURRENT_LANG][key]) || I18N.ar[key] || key;
}

function updateSectionUI() {
  const isAws = CURRENT_SECTION === 'aws_pk_key';
  document.getElementById('tab_riders_pk').classList.toggle('active', !isAws);
  document.getElementById('tab_aws_pk_key').classList.toggle('active', isAws);
  document.getElementById('t_gen_title').textContent = isAws ? t('genTitleAws') : t('genTitleRiders');
  document.getElementById('genCustom').placeholder = isAws ? t('customPlaceholderAws') : t('customPlaceholderRiders');
  document.getElementById('t_list_title').textContent = isAws ? t('listTitleAws') : t('listTitleRiders');
}

function switchSection(sec) {
  CURRENT_SECTION = sec;
  localStorage.setItem('pk_panel_section', sec);
  document.getElementById('newTokensBox').classList.add('hidden');
  updateSectionUI();
  renderLicenses();
}

function applyLanguage() {
  const root = document.getElementById('htmlRoot');
  root.lang = CURRENT_LANG;
  root.dir = t('dir');

  document.getElementById('langBtn').textContent = t('langBtn');
  document.getElementById('t_brand_sub').textContent = t('brandSub');
  document.getElementById('logoutBtn').textContent = t('logout');
  document.getElementById('t_login_title').textContent = t('loginTitle');
  document.getElementById('t_login_sub').textContent = t('loginSub');
  document.getElementById('authKey').placeholder = t('passPlaceholder');
  document.getElementById('t_login_btn').textContent = t('loginBtn');

  document.getElementById('t_st_total').textContent = t('stTotal');
  document.getElementById('t_st_bound').textContent = t('stBound');
  document.getElementById('t_st_unused').textContent = t('stUnused');
  document.getElementById('t_st_stopped').textContent = t('stStopped');

  document.getElementById('t_lbl_duration').textContent = t('lblDuration');
  document.getElementById('opt_1').textContent = t('opt1');
  document.getElementById('opt_7').textContent = t('opt7');
  document.getElementById('opt_30').textContent = t('opt30');
  document.getElementById('opt_60').textContent = t('opt60');
  document.getElementById('opt_90').textContent = t('opt90');
  document.getElementById('opt_365').textContent = t('opt365');
  document.getElementById('t_lbl_count').textContent = t('lblCount');
  document.getElementById('t_lbl_note').textContent = t('lblNote');
  document.getElementById('genNote').placeholder = t('notePlaceholder');
  document.getElementById('t_lbl_custom').textContent = t('lblCustom');
  document.getElementById('t_btn_generate').textContent = t('btnGenerate');

  document.getElementById('t_btn_refresh').textContent = t('btnRefresh');
  document.getElementById('searchInput').placeholder = t('searchPlaceholder');
  document.getElementById('flt_all').textContent = t('fltAll');
  document.getElementById('flt_active').textContent = t('fltActive');
  document.getElementById('flt_new').textContent = t('fltNew');
  document.getElementById('flt_off').textContent = t('fltOff');

  document.getElementById('th_token').textContent = t('thToken');
  document.getElementById('th_status').textContent = t('thStatus');
  document.getElementById('th_days').textContent = t('thDays');
  document.getElementById('th_device').textContent = t('thDevice');
  document.getElementById('th_note').textContent = t('thNote');
  document.getElementById('th_actions').textContent = t('thActions');

  document.getElementById('t_map_title').textContent = t('mapTitle');
  document.getElementById('t_map_sub').textContent = t('mapSub');
  document.getElementById('mapSearchInput').placeholder = t('mapSearchPlaceholder');
  document.getElementById('t_map_search_btn').textContent = t('mapSearchBtn');
  document.getElementById('t_map_copy_btn').textContent = t('mapCopyBtn');
  document.getElementById('t_map_coords_lbl').textContent = t('mapCoordsLbl');
  document.getElementById('openMapTopBtn').textContent = t('openMapTop');
  document.getElementById('openAppTopBtn').textContent = t('openAppTop');
  document.getElementById('openMapCardBtn').textContent = t('openMapCard');
  updateMapBadge();

  updateSectionUI();
  renderLicenses();
}

function toggleLanguage() {
  CURRENT_LANG = CURRENT_LANG === 'ar' ? 'en' : 'ar';
  localStorage.setItem('pk_panel_lang', CURRENT_LANG);
  applyLanguage();
}

function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.remove('show'), 2400);
}

async function api(path, method='GET', body=null) {
  const opts = { method, headers: { 'Content-Type': 'application/json', 'X-Admin-Key': AUTH_KEY } };
  if (body) opts.body = JSON.stringify(body);
  const res = await fetch(path, opts);
  return { status: res.status, data: await res.json() };
}

async function login() {
  const val = document.getElementById('authKey').value.trim();
  if (!val) return;
  AUTH_KEY = val;
  const r = await api('/api/reseller/licenses');
  if (r.status === 200 && r.data.success) {
    localStorage.setItem('pk_panel_key', AUTH_KEY);
    localStorage.setItem('aws_pro_key', AUTH_KEY);
    document.getElementById('loginCard').classList.add('hidden');
    document.getElementById('mainApp').classList.remove('hidden');
    document.getElementById('logoutBtn').classList.remove('hidden');
    ALL_LICENSES = r.data.licenses || [];
    renderLicenses();
    initGoogleMapsIfAvailable();
  } else {
    showToast(t('wrongPass'));
  }
}

function logout() {
  localStorage.removeItem('pk_panel_key');
  localStorage.removeItem('aws_pro_key');
  location.reload();
}

async function loadLicenses() {
  const r = await api('/api/reseller/licenses');
  if (r.status === 200 && r.data.success) {
    ALL_LICENSES = r.data.licenses || [];
    renderLicenses();
  }
}

function setFilter(flt) {
  CURRENT_FILTER = flt;
  ['all', 'active', 'new', 'off'].forEach(k => {
    document.getElementById('flt_' + k).classList.toggle('active', k === flt);
  });
  renderLicenses();
}

function renderLicenses() {
  const ridersList = ALL_LICENSES.filter(x => (x.section || 'riders_pk') !== 'aws_pk_key');
  const awsList = ALL_LICENSES.filter(x => x.section === 'aws_pk_key');
  document.getElementById('cnt_riders_pk').textContent = ridersList.length;
  document.getElementById('cnt_aws_pk_key').textContent = awsList.length;

  const list = CURRENT_SECTION === 'aws_pk_key' ? awsList : ridersList;
  document.getElementById('stTotal').textContent = list.length;
  document.getElementById('stBound').textContent = list.filter(x => x.device_id && x.is_active && x.days_left > 0).length;
  document.getElementById('stUnused').textContent = list.filter(x => !x.device_id && x.is_active).length;
  document.getElementById('stStopped').textContent = list.filter(x => !x.is_active || (x.expires_at && x.days_left <= 0)).length;

  const q = (document.getElementById('searchInput').value || '').trim().toLowerCase();
  const filtered = list.filter(item => {
    const isExpired = item.expires_at && item.days_left <= 0;
    const isOff = !item.is_active || isExpired;
    const isAct = item.is_active && !isExpired && !!item.device_id;
    const isNew = item.is_active && !item.device_id;

    if (CURRENT_FILTER === 'active' && !isAct) return false;
    if (CURRENT_FILTER === 'new' && !isNew) return false;
    if (CURRENT_FILTER === 'off' && !isOff) return false;

    if (q) {
      const hay = `${item.token} ${item.device_id || ''} ${item.note || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const tbody = document.getElementById('licBody');
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:26px;">${t('emptyTable')}</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(item => {
    let badge = `<span class="badge b-new">${t('badgeNew')}</span>`;
    if (!item.is_active) badge = `<span class="badge b-off">${t('badgeStopped')}</span>`;
    else if (item.expires_at && item.days_left <= 0) badge = `<span class="badge b-off">${t('badgeExpired')}</span>`;
    else if (item.device_id) badge = `<span class="badge b-ok">${t('badgeActive')}</span>`;

    return `<tr>
      <td><span class="mono" onclick="copyText('${item.token}')" style="cursor:pointer;">${item.token}</span></td>
      <td>${badge}</td>
      <td><b>${item.days_left}</b> ${t('daysUnit')}</td>
      <td><span class="mono" style="color:#cbd5e1;font-size:0.78rem;background:transparent;border:none;padding:0;">${item.device_id || t('unbound')}</span></td>
      <td>${item.note || '—'}</td>
      <td>
        <div class="row" style="gap:5px;">
          <button class="btn-outline btn-sm" onclick="copyText('${item.token}')">${t('btnCopy')}</button>
          <button class="btn-warn btn-sm" onclick="doAction(${item.id}, 'reset_device')">${t('btnUnbind')}</button>
          <button class="btn-info btn-sm" onclick="doAction(${item.id}, 'add_days', 30)">${t('btnAdd30')}</button>
          <button class="btn-info btn-sm" onclick="doAction(${item.id}, 'add_days', 60)">${t('btnAdd60')}</button>
          <button class="btn-outline btn-sm" onclick="doAction(${item.id}, 'toggle_active')">${item.is_active ? t('btnStop') : t('btnEnable')}</button>
          <button class="btn-danger btn-sm" onclick="doAction(${item.id}, 'delete')">${t('btnDelete')}</button>
        </div>
      </td>
    </tr>`;
  }).join('');
}

async function generateKeys() {
  const period_days = parseInt(document.getElementById('genDays').value || '30', 10);
  const count = parseInt(document.getElementById('genCount').value || '1', 10);
  const note = document.getElementById('genNote').value.trim();
  const custom_token = document.getElementById('genCustom').value.trim();
  const r = await api('/api/reseller/generate', 'POST', {
    section: CURRENT_SECTION,
    period_days,
    count,
    note,
    custom_token
  });
  if (r.status === 200 && r.data.success) {
    const box = document.getElementById('newTokensBox');
    box.classList.remove('hidden');
    box.innerHTML = `<div style="margin-bottom:8px;font-weight:800;color:#6ee7b7;">${t('genSuccessTitle')}</div>` +
      r.data.tokens.map(tok => `<span class="mono" style="margin:4px 6px;cursor:pointer;" onclick="copyText('${tok}')">${tok}</span>`).join(' ');
    document.getElementById('genCustom').value = '';
    loadLicenses();
  } else if (r.data && r.data.message) {
    showToast(r.data.message);
  }
}

async function doAction(id, action, days=30) {
  if (action === 'delete' && !confirm(t('confirmDelete'))) return;
  await api('/api/reseller/action', 'POST', { id, action, days });
  showToast(t('actionSaved'));
  loadLicenses();
}

function copyText(txt) {
  navigator.clipboard.writeText(txt);
  showToast(t('copiedToast') + txt);
}

let MAPS_STATE = 'checking';
let MAPS_INSTANCE = null;
let MAPS_MARKER = null;
let MAPS_LOADER_PROMISE = null;
let SELECTED_COORDS = { lat: 29.3759, lng: 47.9774 };
let LAST_FAILED_GEOCODE_KEY = '';

window.addEventListener('gmp-quota-exceeded', () => {
  const banner = document.getElementById('gmpQuotaBanner');
  if (banner) banner.classList.remove('hidden');
});

window.gm_authFailure = () => {
  MAPS_STATE = 'error';
  updateMapBadge();
  window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
};

(function registerQuotaConsoleTap() {
  const origError = console.error;
  console.error = (...args) => {
    origError.apply(console, args);
    const msg = args.map((a) => String(a)).join(' ');
    if (msg.includes('OverQuotaMapError') || msg.includes('QuotaExceededError')) {
      MAPS_STATE = 'error';
      updateMapBadge();
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
    }
  };
})();

function updateMapBadge() {
  const el = document.getElementById('mapStatusBadge');
  if (!el) return;
  el.className = 'badge ' + (MAPS_STATE === 'ready' ? 'b-ok' : (MAPS_STATE === 'error' || MAPS_STATE === 'missing' ? 'b-off' : 'b-new'));
  if (MAPS_STATE === 'ready') el.textContent = t('mapReady');
  else if (MAPS_STATE === 'missing') el.textContent = t('mapNoKey');
  else if (MAPS_STATE === 'error') el.textContent = t('mapError');
  else el.textContent = t('mapChecking');
}

function loadMapsBootstrap(apiKey) {
  if (MAPS_LOADER_PROMISE) return MAPS_LOADER_PROMISE;
  MAPS_LOADER_PROMISE = new Promise((resolve) => {
    ((g) => {
      var h, a, k, p = 'The Google Maps JavaScript API', c = 'google', l = 'importLibrary', q = '__ib__', m = document, b = window;
      b = b[c] || (b[c] = {});
      var d = b.maps || (b.maps = {}), r = new Set(), e = new URLSearchParams(), u = () => h || (h = new Promise(async (f, n) => {
        await (a = m.createElement('script'));
        e.set('libraries', [...r] + '');
        for (k in g) e.set(k.replace(/[A-Z]/g, (ch) => '_' + ch[0].toLowerCase()), g[k]);
        e.set('callback', c + '.maps.' + q);
        a.src = 'https://maps.' + c + 'apis.com/maps/api/js?' + e;
        d[q] = f;
        a.onerror = () => {
          h = n(new Error(p + ' could not load.'));
        };
        a.nonce = m.querySelector('script[nonce]')?.nonce || '';
        m.head.append(a);
      }));
      d[l] ? resolve() : d[l] = (f, ...n) => r.add(f) && u().then(() => d[l](f, ...n));
    })({
      key: apiKey,
      v: 'weekly',
      language: CURRENT_LANG,
      region: 'KW'
    });
    resolve();
  });
  return MAPS_LOADER_PROMISE;
}

function updateCoordsDisplay(lat, lng, addrText) {
  SELECTED_COORDS = { lat: Number(lat), lng: Number(lng) };
  const txt = `${SELECTED_COORDS.lat.toFixed(6)}, ${SELECTED_COORDS.lng.toFixed(6)}`;
  document.getElementById('mapCoordsValue').textContent = txt;
  if (typeof addrText === 'string') {
    document.getElementById('mapAddressValue').textContent = addrText;
  }
}

function copySelectedCoords() {
  const txt = `${SELECTED_COORDS.lat.toFixed(6)},${SELECTED_COORDS.lng.toFixed(6)}`;
  copyText(txt);
}

async function initGoogleMapsIfAvailable() {
  if (MAPS_INSTANCE) return;
  try {
    const cfg = await api('/api/reseller/maps-config');
    if (cfg.status !== 200 || !cfg.data?.hasKey || !cfg.data?.apiKey) {
      MAPS_STATE = 'missing';
      updateMapBadge();
      return;
    }

    await loadMapsBootstrap(cfg.data.apiKey);
    const { Map } = await google.maps.importLibrary('maps');
    const { AdvancedMarkerElement } = await google.maps.importLibrary('marker');

    const mapEl = document.getElementById('pkMap');
    MAPS_INSTANCE = new Map(mapEl, {
      center: SELECTED_COORDS,
      zoom: 12,
      renderingType: 'VECTOR',
      mapId: 'DEMO_MAP_ID',
      internalUsageAttributionIds: ['gmp_mcp_codeassist_v1_aistudio']
    });

    MAPS_MARKER = new AdvancedMarkerElement({
      map: MAPS_INSTANCE,
      position: SELECTED_COORDS,
      title: 'PK Panel Target'
    });

    MAPS_INSTANCE.addListener('click', (event) => {
      if (!event.latLng) return;
      const lat = event.latLng.lat();
      const lng = event.latLng.lng();
      if (MAPS_MARKER) MAPS_MARKER.position = { lat, lng };
      updateCoordsDisplay(lat, lng, '');
      reverseGeocodeCoords(lat, lng);
    });

    MAPS_STATE = 'ready';
    updateMapBadge();
  } catch (err) {
    MAPS_STATE = 'error';
    updateMapBadge();
  }
}

async function reverseGeocodeCoords(lat, lng) {
  const reqKey = `rev:${lat.toFixed(5)},${lng.toFixed(5)}`;
  if (reqKey === LAST_FAILED_GEOCODE_KEY) return;
  try {
    const r = await api(`/api/reseller/geocode?latlng=${encodeURIComponent(`${lat},${lng}`)}&language=${encodeURIComponent(CURRENT_LANG)}`);
    if (r.status === 429 || r.data?.quotaExceeded || r.data?.status === 'OVER_QUERY_LIMIT' || r.data?.status === 'RESOURCE_EXHAUSTED') {
      LAST_FAILED_GEOCODE_KEY = reqKey;
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
      return;
    }
    if (r.status === 200 && r.data?.success && r.data?.result?.formattedAddress) {
      updateCoordsDisplay(lat, lng, r.data.result.formattedAddress);
    }
  } catch (_err) {
    LAST_FAILED_GEOCODE_KEY = reqKey;
  }
}

async function searchMapAddress() {
  const query = (document.getElementById('mapSearchInput').value || '').trim();
  if (!query) return;

  const coordMatch = query.match(/^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (coordMatch) {
    const lat = parseFloat(coordMatch[1]);
    const lng = parseFloat(coordMatch[2]);
    if (Number.isFinite(lat) && Number.isFinite(lng)) {
      if (MAPS_INSTANCE) MAPS_INSTANCE.setCenter({ lat, lng });
      if (MAPS_MARKER) MAPS_MARKER.position = { lat, lng };
      updateCoordsDisplay(lat, lng, '');
      reverseGeocodeCoords(lat, lng);
      return;
    }
  }

  const reqKey = `addr:${query.toLowerCase()}`;
  if (reqKey === LAST_FAILED_GEOCODE_KEY) {
    showToast(t('mapGeocodeErr'));
    return;
  }

  try {
    const r = await api(`/api/reseller/geocode?address=${encodeURIComponent(query)}&language=${encodeURIComponent(CURRENT_LANG)}`);
    if (r.status === 429 || r.data?.quotaExceeded || r.data?.status === 'OVER_QUERY_LIMIT' || r.data?.status === 'RESOURCE_EXHAUSTED') {
      LAST_FAILED_GEOCODE_KEY = reqKey;
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
      showToast(t('mapGeocodeErr'));
      return;
    }
    if (r.status === 200 && r.data?.success && r.data?.result?.location) {
      const loc = r.data.result.location;
      const lat = Number(loc.lat);
      const lng = Number(loc.lng);
      if (MAPS_INSTANCE) {
        MAPS_INSTANCE.setCenter({ lat, lng });
        MAPS_INSTANCE.setZoom(14);
      }
      if (MAPS_MARKER) MAPS_MARKER.position = { lat, lng };
      updateCoordsDisplay(lat, lng, r.data.result.formattedAddress || '');
    } else {
      LAST_FAILED_GEOCODE_KEY = reqKey;
      showToast(r.data?.message || t('mapGeocodeErr'));
    }
  } catch (_err) {
    LAST_FAILED_GEOCODE_KEY = reqKey;
    showToast(t('mapGeocodeErr'));
  }
}

applyLanguage();
if (AUTH_KEY) {
  document.getElementById('authKey').value = AUTH_KEY;
  login();
}
</script>
</body>
</html>
"""


MAP_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl" id="htmlRoot">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>PK Maps — Lightweight Location Helper</title>
<style>
  :root {
    --bg: #060b16;
    --panel: rgba(15, 23, 42, 0.92);
    --inner: rgba(9, 14, 28, 0.88);
    --border: rgba(148, 163, 184, 0.2);
    --primary: #10b981;
    --primary-2: #06b6d4;
    --text: #f8fafc;
    --muted: #94a3b8;
  }
  * { box-sizing: border-box; font-family: 'Segoe UI', system-ui, -apple-system, Tahoma, sans-serif; }
  html, body { margin: 0; padding: 0; height: 100%; background: var(--bg); color: var(--text); }
  .app-shell { display: flex; flex-direction: column; height: 100dvh; width: 100%; }
  .gmp-quota-banner {
    background: #fffbeb; border-bottom: 1px solid #fde68a; color: #78350f;
    padding: 8px 14px; font-size: 0.82rem; text-align: center; z-index: 50;
  }
  .gmp-quota-banner a { color: #451a03; font-weight: 700; text-decoration: underline; }
  .toolbar {
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
    padding: 10px 12px; background: var(--panel); border-bottom: 1px solid var(--border); z-index: 20;
  }
  .brand-chip { font-weight: 800; font-size: 0.95rem; color: #6ee7b7; padding-inline-end: 6px; white-space: nowrap; }
  input {
    flex: 1; min-width: 170px; padding: 9px 12px; border-radius: 10px;
    border: 1px solid var(--border); background: var(--inner); color: var(--text); font-size: 0.9rem; outline: none;
  }
  input:focus { border-color: var(--primary); }
  button, a.btn-link {
    padding: 9px 13px; border-radius: 10px; border: none;
    background: linear-gradient(135deg, var(--primary), var(--primary-2));
    color: #022c22; font-weight: 800; font-size: 0.84rem; cursor: pointer; text-decoration: none; white-space: nowrap;
  }
  .btn-outline { background: rgba(30, 41, 59, 0.85); color: var(--text); border: 1px solid var(--border); }
  #mapCanvas { flex: 1; width: 100%; min-height: 280px; background: #0b1222; }
  .footer-bar {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
    padding: 10px 14px; background: var(--panel); border-top: 1px solid var(--border); font-size: 0.84rem;
  }
  .mono {
    font-family: 'JetBrains Mono', 'Courier New', monospace; direction: ltr; display: inline-block;
    color: #38bdf8; font-weight: 700; background: rgba(56, 189, 248, 0.12);
    padding: 4px 9px; border-radius: 8px; cursor: pointer;
  }
  .login-overlay {
    position: fixed; inset: 0; background: rgba(6, 11, 22, 0.94);
    display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 100;
  }
  .login-box {
    width: 100%; max-width: 400px; background: var(--panel); border: 1px solid var(--border);
    border-radius: 16px; padding: 20px; display: flex; flex-direction: column; gap: 12px;
  }
  .hidden { display: none !important; }
  #toast {
    position: fixed; bottom: 64px; left: 50%; transform: translateX(-50%);
    background: linear-gradient(135deg, var(--primary), var(--primary-2)); color: #022c22;
    font-weight: 800; padding: 8px 18px; border-radius: 99px; font-size: 0.85rem;
    opacity: 0; pointer-events: none; transition: opacity 0.2s ease; z-index: 200;
  }
  #toast.show { opacity: 1; }
</style>
</head>
<body>
<div class="app-shell">
  <div id="gmpQuotaBanner" class="gmp-quota-banner hidden" role="alert">
    <span>
      Google Maps Platform quota reached. If you are the app owner, visit
      <a href="https://developers.google.com/maps/ai/ai-studio?utm_campaign=gmp_mcp_codeassist_v1_aistudio#quota_exceeded_errors" target="_blank" rel="noopener noreferrer">maps developer site</a>
      for instructions to update your account.
    </span>
  </div>

  <div class="toolbar">
    <span class="brand-chip">PK Maps</span>
    <input type="text" id="searchBox" placeholder="ابحث عن منطقة أو الصق إحداثيات (29.3759,47.9774)..." onkeydown="if(event.key==='Enter')searchPlace()" />
    <button onclick="searchPlace()" id="btnSearch">بحث</button>
    <button class="btn-outline" onclick="locateMe()" id="btnLocate">موقعي</button>
    <button class="btn-outline" onclick="toggleLang()" id="btnLang">EN</button>
    <a class="btn-link btn-outline" href="/" id="btnBack">لوحة التحكم</a>
  </div>

  <div id="mapCanvas"></div>

  <div class="footer-bar">
    <div>
      <span id="lblCoords">الإحداثيات:</span>
      <span class="mono" id="coordsOut" onclick="copyCoords()">29.375900, 47.977400</span>
      <span id="addrOut" style="color:var(--muted);margin-inline-start:8px;"></span>
    </div>
    <button onclick="copyCoords()" id="btnCopy">نسخ الإحداثيات</button>
  </div>
</div>

<div class="login-overlay hidden" id="loginOverlay">
  <div class="login-box">
    <strong style="font-size:1.05rem;" id="lblLogin">تسجيل الدخول لفتح الخريطة</strong>
    <input type="password" id="passInput" placeholder="كلمة المرور..." onkeydown="if(event.key==='Enter')doLogin()" />
    <button onclick="doLogin()" id="btnLogin">دخول</button>
  </div>
</div>

<div id="toast"></div>

<script>
let AUTH_KEY = localStorage.getItem('pk_panel_key') || localStorage.getItem('aws_pro_key') || '';
let LANG = localStorage.getItem('pk_panel_lang') || 'ar';
let MAP = null;
let MARKER = null;
let COORDS = { lat: 29.3759, lng: 47.9774 };
let FAILED_KEY = '';

const TXT = {
  ar: {
    dir: 'rtl', langBtn: 'EN', searchPh: 'ابحث عن منطقة أو الصق إحداثيات (29.3759,47.9774)...',
    search: 'بحث', locate: 'موقعي', back: 'لوحة التحكم', coords: 'الإحداثيات:',
    copy: 'نسخ الإحداثيات', copied: 'تم النسخ: ', login: 'تسجيل الدخول لفتح الخريطة',
    passPh: 'كلمة المرور...', loginBtn: 'دخول', wrongPass: 'كلمة المرور غير صحيحة',
    geoErr: 'تعذّر جلب الموقع. تحقق من الشبكة أو الحصة.', noKey: 'مفتاح الخرائط غير مهيأ'
  },
  en: {
    dir: 'ltr', langBtn: 'AR', searchPh: 'Search address or paste lat,lng (29.3759,47.9774)...',
    search: 'Search', locate: 'My Location', back: 'Dashboard', coords: 'Coords:',
    copy: 'Copy Coords', copied: 'Copied: ', login: 'Sign in to open Map',
    passPh: 'Password...', loginBtn: 'Sign In', wrongPass: 'Invalid password',
    geoErr: 'Unable to load location data. Check network or quota.', noKey: 'Maps API key missing'
  }
};

function t(k) { return (TXT[LANG] && TXT[LANG][k]) || TXT.ar[k]; }

function applyLang() {
  const root = document.getElementById('htmlRoot');
  root.lang = LANG;
  root.dir = t('dir');
  document.getElementById('searchBox').placeholder = t('searchPh');
  document.getElementById('btnSearch').textContent = t('search');
  document.getElementById('btnLocate').textContent = t('locate');
  document.getElementById('btnLang').textContent = t('langBtn');
  document.getElementById('btnBack').textContent = t('back');
  document.getElementById('lblCoords').textContent = t('coords');
  document.getElementById('btnCopy').textContent = t('copy');
  document.getElementById('lblLogin').textContent = t('login');
  document.getElementById('passInput').placeholder = t('passPh');
  document.getElementById('btnLogin').textContent = t('loginBtn');
}

function toggleLang() {
  LANG = LANG === 'ar' ? 'en' : 'ar';
  localStorage.setItem('pk_panel_lang', LANG);
  applyLang();
}

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(window._t);
  window._t = setTimeout(() => el.classList.remove('show'), 2200);
}

window.addEventListener('gmp-quota-exceeded', () => {
  document.getElementById('gmpQuotaBanner').classList.remove('hidden');
});

window.gm_authFailure = () => window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));

(function () {
  const orig = console.error;
  console.error = (...args) => {
    orig.apply(console, args);
    const s = args.map((a) => String(a)).join(' ');
    if (s.includes('OverQuotaMapError') || s.includes('QuotaExceededError')) {
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
    }
  };
})();

async function apiGet(path) {
  const res = await fetch(path, { headers: { 'X-Admin-Key': AUTH_KEY } });
  return { status: res.status, data: await res.json() };
}

function loadMapsSdk(key) {
  return new Promise((resolve) => {
    ((g) => {
      var h, a, k, p = 'The Google Maps JavaScript API', c = 'google', l = 'importLibrary', q = '__ib__', m = document, b = window;
      b = b[c] || (b[c] = {});
      var d = b.maps || (b.maps = {}), r = new Set(), e = new URLSearchParams(), u = () => h || (h = new Promise(async (f, n) => {
        await (a = m.createElement('script'));
        e.set('libraries', [...r] + '');
        for (k in g) e.set(k.replace(/[A-Z]/g, (ch) => '_' + ch[0].toLowerCase()), g[k]);
        e.set('callback', c + '.maps.' + q);
        a.src = 'https://maps.' + c + 'apis.com/maps/api/js?' + e;
        d[q] = f;
        a.onerror = () => { h = n(new Error(p + ' could not load.')); };
        m.head.append(a);
      }));
      d[l] ? resolve() : d[l] = (f, ...n) => r.add(f) && u().then(() => d[l](f, ...n));
    })({ key, v: 'weekly', language: LANG, region: 'KW' });
    resolve();
  });
}

function setPosition(lat, lng, addr) {
  COORDS = { lat: Number(lat), lng: Number(lng) };
  document.getElementById('coordsOut').textContent = `${COORDS.lat.toFixed(6)}, ${COORDS.lng.toFixed(6)}`;
  if (typeof addr === 'string') document.getElementById('addrOut').textContent = addr;
  if (MAP) MAP.setCenter(COORDS);
  if (MARKER) MARKER.position = COORDS;
}

function copyCoords() {
  const txt = `${COORDS.lat.toFixed(6)},${COORDS.lng.toFixed(6)}`;
  navigator.clipboard.writeText(txt);
  toast(t('copied') + txt);
}

async function reverseGeocode(lat, lng) {
  const k = `rev:${lat.toFixed(5)},${lng.toFixed(5)}`;
  if (k === FAILED_KEY) return;
  try {
    const r = await apiGet(`/api/reseller/geocode?latlng=${encodeURIComponent(`${lat},${lng}`)}&language=${encodeURIComponent(LANG)}`);
    if (r.status === 429 || r.data?.quotaExceeded) {
      FAILED_KEY = k;
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
      return;
    }
    if (r.status === 200 && r.data?.result?.formattedAddress) {
      document.getElementById('addrOut').textContent = r.data.result.formattedAddress;
    }
  } catch (_) {
    FAILED_KEY = k;
  }
}

async function searchPlace() {
  const q = (document.getElementById('searchBox').value || '').trim();
  if (!q) return;
  const m = q.match(/^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (m) {
    const lat = parseFloat(m[1]), lng = parseFloat(m[2]);
    if (Number.isFinite(lat) && Number.isFinite(lng)) {
      setPosition(lat, lng, '');
      reverseGeocode(lat, lng);
      return;
    }
  }
  const k = `addr:${q.toLowerCase()}`;
  if (k === FAILED_KEY) { toast(t('geoErr')); return; }
  try {
    const r = await apiGet(`/api/reseller/geocode?address=${encodeURIComponent(q)}&language=${encodeURIComponent(LANG)}`);
    if (r.status === 429 || r.data?.quotaExceeded) {
      FAILED_KEY = k;
      window.dispatchEvent(new CustomEvent('gmp-quota-exceeded'));
      toast(t('geoErr'));
      return;
    }
    if (r.status === 200 && r.data?.result?.location) {
      const loc = r.data.result.location;
      if (MAP) MAP.setZoom(14);
      setPosition(loc.lat, loc.lng, r.data.result.formattedAddress || '');
    } else {
      FAILED_KEY = k;
      toast(r.data?.message || t('geoErr'));
    }
  } catch (_) {
    FAILED_KEY = k;
    toast(t('geoErr'));
  }
}

function locateMe() {
  if (!navigator.geolocation) return;
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      if (MAP) MAP.setZoom(15);
      setPosition(pos.coords.latitude, pos.coords.longitude, '');
      reverseGeocode(pos.coords.latitude, pos.coords.longitude);
    },
    () => toast(t('geoErr'))
  );
}

async function initApp() {
  const cfg = await apiGet('/api/reseller/maps-config');
  if (cfg.status === 401) {
    document.getElementById('loginOverlay').classList.remove('hidden');
    return;
  }
  document.getElementById('loginOverlay').classList.add('hidden');
  if (!cfg.data?.hasKey || !cfg.data?.apiKey) {
    toast(t('noKey'));
    return;
  }
  await loadMapsSdk(cfg.data.apiKey);
  const { Map } = await google.maps.importLibrary('maps');
  const { AdvancedMarkerElement } = await google.maps.importLibrary('marker');
  MAP = new Map(document.getElementById('mapCanvas'), {
    center: COORDS,
    zoom: 12,
    renderingType: 'VECTOR',
    mapId: 'DEMO_MAP_ID',
    internalUsageAttributionIds: ['gmp_mcp_codeassist_v1_aistudio']
  });
  MARKER = new AdvancedMarkerElement({ map: MAP, position: COORDS, title: 'PK Maps' });
  MAP.addListener('click', (e) => {
    if (!e.latLng) return;
    const lat = e.latLng.lat(), lng = e.latLng.lng();
    setPosition(lat, lng, '');
    reverseGeocode(lat, lng);
  });
}

async function doLogin() {
  const v = document.getElementById('passInput').value.trim();
  if (!v) return;
  AUTH_KEY = v;
  const r = await apiGet('/api/reseller/maps-config');
  if (r.status === 200) {
    localStorage.setItem('pk_panel_key', AUTH_KEY);
    initApp();
  } else {
    toast(t('wrongPass'));
  }
}

applyLang();
initApp();
</script>
</body>
</html>
"""


APP_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl" id="htmlRoot">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>تفعيل التطبيق — PK License</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800&family=JetBrains+Mono:wght@600;700&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0b1120;
    --surface: #111827;
    --surface-inset: #030712;
    --border: rgba(255, 255, 255, 0.09);
    --text: #f9fafb;
    --muted: #9ca3af;
    --accent: #10b981;
    --accent-ink: #022c22;
    --danger: #f87171;
  }
  * { box-sizing: border-box; font-family: 'Cairo', 'Segoe UI', system-ui, sans-serif; }
  body { margin: 0; min-height: 100dvh; background: var(--bg); color: var(--text); display: flex; flex-direction: column; }
  header {
    width: 100%; max-width: 1080px; margin: 0 auto; padding: 20px 24px;
    display: flex; align-items: center; justify-content: space-between; gap: 32px;
    border-bottom: 1px solid var(--border);
  }
  .brand { font-size: 1.15rem; font-weight: 800; color: var(--text); text-decoration: none; white-space: nowrap; flex-shrink: 0; }
  nav { display: flex; align-items: center; gap: 24px; }
  nav a { color: var(--muted); text-decoration: none; font-size: 0.92rem; font-weight: 600; white-space: nowrap; }
  nav a:hover { color: var(--text); }
  .lang-toggle {
    min-height: 44px; padding: 8px 18px; border-radius: 10px; border: 1px solid var(--border);
    background: transparent; color: var(--text); font-size: 0.88rem; font-weight: 700; cursor: pointer; white-space: nowrap; flex-shrink: 0;
  }
  main {
    flex: 1; width: 100%; max-width: 1080px; margin: 0 auto; padding: 40px 24px 64px;
    display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 48px; align-items: center;
  }
  @media (max-width: 820px) {
    main { grid-template-columns: 1fr; gap: 28px; padding: 28px 16px 48px; }
    nav { display: none; }
  }
  .intro h1 { margin: 0 0 14px; font-size: clamp(1.85rem, 3.6vw, 2.75rem); font-weight: 800; line-height: 1.25; text-wrap: balance; }
  .intro p { margin: 0 0 24px; font-size: 1rem; line-height: 1.7; color: var(--muted); max-width: 52ch; }
  .meta-line { display: flex; flex-wrap: wrap; gap: 10px; font-size: 0.86rem; color: var(--muted); }
  .panel { background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 32px; }
  .panel-title { margin: 0 0 8px; font-size: 1.35rem; font-weight: 800; }
  .panel-desc { margin: 0 0 24px; font-size: 0.92rem; color: var(--muted); line-height: 1.6; }
  .field-label { display: block; margin-bottom: 8px; font-size: 0.88rem; font-weight: 700; color: var(--muted); }
  .license-input {
    width: 100%; min-height: 50px; padding: 12px 16px; border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.14); background: var(--surface-inset);
    color: var(--text); font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; font-size: 1.05rem; outline: none;
  }
  .license-input:focus-visible { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.22); }
  .error-msg { margin: 10px 0 0; font-size: 0.88rem; font-weight: 600; color: var(--danger); }
  .primary-btn {
    margin-top: 18px; width: 100%; min-height: 48px; padding: 12px 24px; border-radius: 12px;
    border: none; background: var(--accent); color: var(--accent-ink); font-size: 1rem; font-weight: 800; cursor: pointer;
  }
  .secondary-btn {
    margin-top: 22px; width: 100%; min-height: 48px; padding: 12px 24px; border-radius: 12px;
    border: 1px solid var(--border); background: transparent; color: var(--text); font-size: 0.94rem; font-weight: 700; cursor: pointer;
  }
  .activated-state { text-align: center; padding: 12px 0 4px; }
  .check-circle {
    width: 68px; height: 68px; margin: 0 auto 20px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.16); border: 1px solid rgba(16, 185, 129, 0.45);
    color: #34d399; display: flex; align-items: center; justify-content: center; font-size: 2rem; font-weight: 800;
  }
  .activated-heading { margin: 0 0 8px; font-size: 1.75rem; font-weight: 800; color: #6ee7b7; }
  .activated-meta { margin: 0; font-size: 0.95rem; color: var(--muted); font-variant-numeric: tabular-nums; }
  .mono-code { font-family: 'JetBrains Mono', monospace; color: var(--text); font-weight: 700; direction: ltr; display: inline-block; }
  .hidden { display: none !important; }
</style>
</head>
<body>
<header>
  <a class="brand" href="/app" id="brandText">نظام التفعيل</a>
  <nav>
    <a href="/" id="navPanel">لوحة التراخيص</a>
    <a href="/app" id="navApp">تطبيق التفعيل</a>
  </nav>
  <button class="lang-toggle" onclick="toggleLang()" id="langBtn">English</button>
</header>
<main>
  <section class="intro">
    <h1 id="heroTitle">تطبيق التحقق والتفعيل الفوري</h1>
    <p id="heroSub">أدخل رمز الترخيص الخاص بك للتحقق من الصلاحية وإظهار حالة التفعيل مباشرة.</p>
    <div class="meta-line">
      <span id="meta1">تحقق فوري</span>
      <span aria-hidden="true">·</span>
      <span id="meta2">حفظ حالة التفعيل</span>
      <span aria-hidden="true">·</span>
      <span id="meta3">واجهة خفيفة</span>
    </div>
  </section>
  <section class="panel" aria-live="polite">
    <div id="formBox">
      <h2 class="panel-title" id="formTitle">أدخل رمز الترخيص</h2>
      <p class="panel-desc" id="formDesc">اكتب الرمز واضغط على زر التفعيل لإظهار حالة التطبيق.</p>
      <label class="field-label" for="licInput" id="licLabel">رمز الترخيص</label>
      <input class="license-input" id="licInput" type="text" autocomplete="off" placeholder="1962" onkeydown="if(event.key==='Enter')activateLicense()" />
      <p class="error-msg hidden" id="errMsg"></p>
      <button class="primary-btn" onclick="activateLicense()" id="btnActivate">تفعيل التطبيق</button>
    </div>
    <div id="activeBox" class="activated-state hidden">
      <div class="check-circle" aria-hidden="true">✓</div>
      <h2 class="activated-heading" id="activeHeading">تطبيق مفعل</h2>
      <p class="activated-meta">
        <span id="activeCodeLbl">الترخيص النشط:</span>
        <span class="mono-code" id="activeCodeVal">1962</span>
      </p>
      <button class="secondary-btn" onclick="resetActivation()" id="btnReset">تغيير رمز الترخيص</button>
    </div>
  </section>
</main>
<script>
const STORAGE_KEY = 'pk_app_activated_token';
let LANG = localStorage.getItem('pk_panel_lang') || 'ar';
const COPY = {
  ar: {
    dir: 'rtl', brand: 'نظام التفعيل', navPanel: 'لوحة التراخيص', navApp: 'تطبيق التفعيل', langBtn: 'English',
    heroTitle: 'تطبيق التحقق والتفعيل الفوري',
    heroSub: 'أدخل رمز الترخيص الخاص بك للتحقق من الصلاحية وإظهار حالة التفعيل مباشرة.',
    meta1: 'تحقق فوري', meta2: 'حفظ حالة التفعيل', meta3: 'واجهة خفيفة',
    formTitle: 'أدخل رمز الترخيص', formDesc: 'اكتب الرمز واضغط على زر التفعيل لتفعيل التطبيق.',
    licLabel: 'رمز الترخيص', placeholder: 'أدخل رمز الترخيص...', btnActivate: 'تفعيل التطبيق',
    activeHeading: 'تطبيق مفعل', activeCodeLbl: 'الترخيص النشط:', btnReset: 'تغيير رمز الترخيص',
    emptyErr: 'يرجى إدخال رمز الترخيص أولاً.', invalidErr: 'رمز الترخيص غير صحيح. يرجى التأكد والمحاولة مرة أخرى.'
  },
  en: {
    dir: 'ltr', brand: 'License App', navPanel: 'Control Panel', navApp: 'Activation App', langBtn: 'العربية',
    heroTitle: 'Instant License Activation App',
    heroSub: 'Enter your license code to verify access and activate the application immediately.',
    meta1: 'Instant Check', meta2: 'Persistent State', meta3: 'Lightweight UI',
    formTitle: 'Enter License Key', formDesc: 'Type your license key and press Activate to unlock.',
    licLabel: 'License Key', placeholder: 'Enter license key...', btnActivate: 'Activate App',
    activeHeading: 'App Activated', activeCodeLbl: 'Active License:', btnReset: 'Change License Key',
    emptyErr: 'Please enter a license key first.', invalidErr: 'Invalid license key. Please check and try again.'
  }
};
function t(k) { return (COPY[LANG] && COPY[LANG][k]) || COPY.ar[k]; }
function applyLang() {
  const root = document.getElementById('htmlRoot');
  root.lang = LANG; root.dir = t('dir');
  document.getElementById('brandText').textContent = t('brand');
  document.getElementById('navPanel').textContent = t('navPanel');
  document.getElementById('navApp').textContent = t('navApp');
  document.getElementById('langBtn').textContent = t('langBtn');
  document.getElementById('heroTitle').textContent = t('heroTitle');
  document.getElementById('heroSub').textContent = t('heroSub');
  document.getElementById('meta1').textContent = t('meta1');
  document.getElementById('meta2').textContent = t('meta2');
  document.getElementById('meta3').textContent = t('meta3');
  document.getElementById('formTitle').textContent = t('formTitle');
  document.getElementById('formDesc').textContent = t('formDesc');
  document.getElementById('licLabel').textContent = t('licLabel');
  document.getElementById('licInput').placeholder = t('placeholder');
  document.getElementById('btnActivate').textContent = t('btnActivate');
  document.getElementById('activeHeading').textContent = t('activeHeading');
  document.getElementById('activeCodeLbl').textContent = t('activeCodeLbl');
  document.getElementById('btnReset').textContent = t('btnReset');
}
function toggleLang() { LANG = LANG === 'ar' ? 'en' : 'ar'; localStorage.setItem('pk_panel_lang', LANG); applyLang(); }
function showError(msg) {
  const el = document.getElementById('errMsg');
  if (!msg) { el.classList.add('hidden'); el.textContent = ''; }
  else { el.textContent = msg; el.classList.remove('hidden'); }
}
function renderActivationState() {
  const saved = (localStorage.getItem(STORAGE_KEY) || '').trim();
  const formBox = document.getElementById('formBox');
  const activeBox = document.getElementById('activeBox');
  if (saved) {
    document.getElementById('activeCodeVal').textContent = saved;
    formBox.classList.add('hidden');
    activeBox.classList.remove('hidden');
  } else {
    activeBox.classList.add('hidden');
    formBox.classList.remove('hidden');
  }
}
async function activateLicense() {
  const token = document.getElementById('licInput').value.trim();
  showError('');
  if (!token) { showError(t('emptyErr')); return; }
  if (token === '1962') {
    try { await fetch('/api/activate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, device_id: 'WEB_APP' }) }); } catch (_) {}
    localStorage.setItem(STORAGE_KEY, token);
    renderActivationState();
    return;
  }
  try {
    const res = await fetch('/api/activate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, device_id: 'WEB_APP' }) });
    const data = await res.json();
    if (res.ok && (data.success || data.unlocked)) {
      localStorage.setItem(STORAGE_KEY, token);
      renderActivationState();
    } else { showError(t('invalidErr')); }
  } catch (_) { showError(t('invalidErr')); }
}
function resetActivation() { localStorage.removeItem(STORAGE_KEY); document.getElementById('licInput').value = ''; showError(''); renderActivationState(); }
applyLang();
renderActivationState();
</script>
</body>
</html>
"""


@app.route("/", methods=["GET"])
@app.route("/reseller", methods=["GET"])
@app.route("/admin", methods=["GET"])
@app.route("/pk-panel", methods=["GET"])
def reseller_dashboard():
    return Response(DASHBOARD_HTML, mimetype="text/html; charset=utf-8")


@app.route("/map", methods=["GET"])
def lightweight_map_page():
    return Response(MAP_HTML, mimetype="text/html; charset=utf-8")


@app.route("/app", methods=["GET"])
@app.route("/activate", methods=["GET"])
def lightweight_activation_app():
    return Response(APP_HTML, mimetype="text/html; charset=utf-8")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)