import os, io, csv, sqlite3, secrets, math, re, json, base64, urllib.request, urllib.error, urllib.parse
from email.message import EmailMessage
from html import escape as html_escape
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

import psycopg
from psycopg.rows import dict_row
import qrcode
from flask import Flask, request, redirect, url_for, session, flash, send_file, make_response, abort, render_template_string

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-before-deploy")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=True,
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
DB_PATH = os.environ.get("DB_PATH", "instance/attendance.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"): ]
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
TZ = ZoneInfo("Asia/Kolkata")
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

STYLE = """
<style>
:root{--ink:#172033;--muted:#64748b;--primary:#3157d5;--primary-dark:#2444b5;--line:#e5eaf3;--surface:#fff;--bg:#f4f7fc}
*{box-sizing:border-box}
body{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:radial-gradient(circle at 10% 5%,#e8efff 0,transparent 34%),radial-gradient(circle at 90% 90%,#e8f8f5 0,transparent 30%),var(--bg);margin:0;color:var(--ink);min-height:100vh}
header{background:rgba(18,31,67,.97);color:#fff;padding:17px 5%;display:flex;justify-content:space-between;align-items:center;box-shadow:0 8px 24px #14234a18}
header strong{font-size:17px;letter-spacing:.2px}header a{color:#e5edff;margin-left:18px;text-decoration:none;font-size:14px;font-weight:600}header a:hover{color:#fff}
.wrap{max-width:1200px;margin:32px auto;padding:0 18px}.wrap>h2{font-size:25px;letter-spacing:-.5px;margin:0 0 18px}
.card{background:var(--surface);border:1px solid #e9edf5;border-radius:18px;padding:24px;margin:14px 0;box-shadow:0 12px 36px #1d31500d}
input,button,select,textarea{font:inherit}input,select,textarea{width:100%;padding:13px 14px;border:1px solid #d8dfeb;border-radius:10px;font-size:15px;color:var(--ink);background:#fff;outline:none;transition:border-color .2s,box-shadow .2s}
input:focus,select:focus,textarea:focus{border-color:#6683ec;box-shadow:0 0 0 4px #3157d51a}
input{margin:7px 0 17px}label{display:block;font-size:13px;font-weight:700;color:#34415a;margin:0 0 4px}
button,.btn{background:linear-gradient(135deg,var(--primary),#5274ed);color:#fff;border:0;padding:12px 17px;border-radius:10px;cursor:pointer;text-decoration:none;display:inline-flex;justify-content:center;align-items:center;gap:8px;font-weight:700;box-shadow:0 5px 12px #3157d526;transition:transform .15s,filter .15s}
button:hover,.btn:hover{filter:brightness(1.04);transform:translateY(-1px)}button:active,.btn:active{transform:translateY(0)}
.btn-danger{background:#c43e50}.btn-muted{background:#e9eef8;color:#34415a;box-shadow:none}
table{width:100%;border-collapse:collapse;background:white;border-radius:12px;overflow:hidden}th,td{text-align:left;padding:12px;border-bottom:1px solid #e9edf4}th{background:#f5f7fb;color:#475569;font-size:12px;text-transform:uppercase;letter-spacing:.04em}td{font-size:14px}
small,.muted{color:var(--muted)}.msg{padding:13px 15px;background:#eaf2ff;border:1px solid #d5e3ff;color:#24468e;border-radius:10px;margin:12px 0;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px}.stat{font-size:28px;font-weight:800;color:var(--primary);letter-spacing:-.7px}
.status{font-weight:700}.present{color:#15803d}.absent{color:#b91c1c}.leave{color:#b45309}
.inline{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.inline input{width:auto;min-width:120px;margin:0}.leave-action-form{display:flex;flex-direction:row;flex-wrap:nowrap;align-items:center;gap:6px;white-space:nowrap;min-width:max-content}.leave-action-form button{width:auto;flex:0 0 auto;margin:0;padding:8px 12px}
.hr-menu{display:flex;gap:8px;overflow-x:auto;padding:10px;margin:0 0 18px;background:#fff;border:1px solid var(--line);border-radius:14px;position:sticky;top:8px;z-index:20;box-shadow:0 8px 22px #1d31500d}.hr-menu a{flex:0 0 auto;padding:10px 14px;border-radius:9px;text-decoration:none;color:#34415a;font-size:14px;font-weight:700;white-space:nowrap}.hr-menu a.active{background:#3157d5;color:#fff}.hr-menu a:hover{background:#edf1ff}.hr-page-note{color:var(--muted);font-size:13px;margin:-6px 0 14px}
@media(max-width:700px){.hr-menu{top:4px;margin-left:-2px;margin-right:-2px}.hr-menu a{padding:9px 12px;font-size:13px}}
.staff-login-card{width:100%;max-width:470px;margin:20px auto;padding:32px}
.auth-card{max-width:470px;margin:24px auto;padding:32px}.auth-heading{font-size:25px;font-weight:800;letter-spacing:-.7px;margin:0 0 7px}.auth-subtitle{color:var(--muted);font-size:14px;line-height:1.65;margin:0 0 25px}.auth-mark{width:48px;height:48px;border-radius:15px;background:linear-gradient(135deg,#3157d5,#6b87f0);color:white;display:grid;place-items:center;font-size:22px;font-weight:800;margin-bottom:20px;box-shadow:0 8px 18px #3157d52e}.auth-card form>button{width:100%;min-height:48px;margin-top:5px}.password-row{display:flex;gap:8px;align-items:center}.password-row input{flex:1;min-width:0}.password-row button{flex:0 0 48px;min-height:46px;padding:8px;margin:7px 0 17px}.auth-footer{margin:18px 0 0;text-align:center;font-size:14px}.auth-footer a{color:var(--primary);font-weight:700;text-decoration:none}.auth-note{background:#f5f7fc;border-radius:10px;padding:12px 14px;color:#64748b;font-size:12px;line-height:1.6;margin-top:20px}
@media(max-width:700px){.wrap{margin:22px auto;padding:0 14px}.wrap>h2{font-size:22px}.table-wrap{overflow-x:auto}table{min-width:760px}th,td{padding:8px;font-size:13px}.staff-login-card,.auth-card{width:100%;max-width:none;margin:14px 0;padding:25px 20px}.staff-login-card input,.auth-card input{font-size:16px;min-width:0}.staff-login-card .inline,.auth-card .inline{width:100%;gap:8px}.staff-login-card .inline input,.auth-card .inline input{flex:1;width:1%;min-width:0}.staff-login-card form>button{width:100%;min-height:48px;font-size:16px}.staff-login-card .inline button{min-width:48px;min-height:46px}.staff-login-card p{line-height:1.6}header{padding:15px 18px}}
</style>
"""
class DatabaseConnection:
    def __init__(self, connection):
        self.connection = connection
    def __enter__(self):
        self.connection.__enter__()
        return self
    def __exit__(self, exc_type, exc, tb):
        return self.connection.__exit__(exc_type, exc, tb)
    def execute(self, sql, params=()):
        query = sql.strip()
        if query.upper().startswith("INSERT OR IGNORE INTO"):
            query = re.sub(r"^INSERT OR IGNORE INTO", "INSERT INTO", query, flags=re.I)
            query += " ON CONFLICT DO NOTHING"
        elif query.upper().startswith("INSERT OR REPLACE INTO LEAVES"):
            query = re.sub(r"^INSERT OR REPLACE INTO", "INSERT INTO", query, flags=re.I)
            query += " ON CONFLICT(staff_id,leave_date) DO UPDATE SET reason=EXCLUDED.reason"
        return self.connection.execute(query.replace("?", "%s"), params)

def connect():
    if DATABASE_URL:
        return DatabaseConnection(psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=15))
    con=sqlite3.connect(DB_PATH)
    con.row_factory=sqlite3.Row
    return con

def init_db():
    id_col = "BIGSERIAL PRIMARY KEY" if DATABASE_URL else "INTEGER PRIMARY KEY AUTOINCREMENT"
    staff_id_col = "BIGINT" if DATABASE_URL else "INTEGER"
    with connect() as con:
        con.execute(f"""CREATE TABLE IF NOT EXISTS staff(
          id {id_col}, staff_code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL, department TEXT NOT NULL, phone TEXT, email TEXT,
          qr_token TEXT UNIQUE NOT NULL, password_hash TEXT, active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL)""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS attendance(
          id {id_col}, staff_id {staff_id_col} NOT NULL,
          attendance_date TEXT NOT NULL, check_in TEXT, check_out TEXT,
          UNIQUE(staff_id,attendance_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS leaves(
          id {id_col}, staff_id {staff_id_col} NOT NULL,
          leave_date TEXT NOT NULL, reason TEXT DEFAULT '',
          UNIQUE(staff_id,leave_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS week_offs(
          id {id_col}, staff_id {staff_id_col} NOT NULL,
          week_off_date TEXT NOT NULL, reason TEXT DEFAULT '',
          UNIQUE(staff_id,week_off_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS leave_requests(
          id {id_col}, staff_id {staff_id_col} NOT NULL, leave_date TEXT NOT NULL,
          reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending',
          requested_at TEXT NOT NULL, reviewed_at TEXT, reviewer TEXT,
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        if DATABASE_URL:
            lr_columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='leave_requests'").fetchall()}
            if "gmail_thread_id" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS gmail_thread_id TEXT")
        else:
            lr_columns={row["name"] for row in con.execute("PRAGMA table_info(leave_requests)").fetchall()}
            if "gmail_thread_id" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN gmail_thread_id TEXT")
        con.execute("""CREATE TABLE IF NOT EXISTS app_settings(
          setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS password_reset_requests(
          id {id_col}, staff_id {staff_id_col} NOT NULL,
          requested_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending',
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS attendance_locations(
          id {id_col}, staff_id {staff_id_col} NOT NULL,
          attendance_date TEXT NOT NULL, check_in_lat REAL, check_in_lon REAL,
          check_in_accuracy REAL, check_out_lat REAL, check_out_lon REAL,
          check_out_accuracy REAL, FOREIGN KEY(staff_id) REFERENCES staff(id),
          UNIQUE(staff_id,attendance_date))""")
        # Add email field to existing staff records without changing attendance data.
        if DATABASE_URL:
            staff_columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='staff'").fetchall()}
            if "email" not in staff_columns:
                con.execute("ALTER TABLE staff ADD COLUMN IF NOT EXISTS email TEXT")
        else:
            staff_columns={row["name"] for row in con.execute("PRAGMA table_info(staff)").fetchall()}
            if "email" not in staff_columns:
                con.execute("ALTER TABLE staff ADD COLUMN email TEXT")
        # Add login credentials to existing databases without changing attendance records.
        if DATABASE_URL:
            columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='staff'").fetchall()}
            if "password_hash" not in columns:
                con.execute("ALTER TABLE staff ADD COLUMN IF NOT EXISTS password_hash TEXT")
        else:
            columns={row["name"] for row in con.execute("PRAGMA table_info(staff)").fetchall()}
            if "password_hash" not in columns:
                con.execute("ALTER TABLE staff ADD COLUMN password_hash TEXT")
        # Add duty type safely for existing attendance records.
        if DATABASE_URL:
            attendance_columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='attendance'").fetchall()}
            if "duty_type" not in attendance_columns:
                con.execute("ALTER TABLE attendance ADD COLUMN duty_type TEXT NOT NULL DEFAULT 'Full Day'")
        else:
            attendance_columns={row["name"] for row in con.execute("PRAGMA table_info(attendance)").fetchall()}
            if "duty_type" not in attendance_columns:
                con.execute("ALTER TABLE attendance ADD COLUMN duty_type TEXT NOT NULL DEFAULT 'Full Day'")
        # Add date-range support to existing leave requests without changing old records.
        if DATABASE_URL:
            lr_columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='leave_requests'").fetchall()}
            if "to_date" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS to_date TEXT")
                con.execute("UPDATE leave_requests SET to_date=leave_date WHERE to_date IS NULL")
        else:
            lr_columns={row["name"] for row in con.execute("PRAGMA table_info(leave_requests)").fetchall()}
            if "to_date" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN to_date TEXT")
                con.execute("UPDATE leave_requests SET to_date=leave_date WHERE to_date IS NULL")
        # Secure one-time HR calendar approval link fields.
        if DATABASE_URL:
            lr_columns={row["column_name"] for row in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='leave_requests'").fetchall()}
            if "approval_token" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN approval_token TEXT")
            if "approval_token_used_at" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN approval_token_used_at TEXT")
        else:
            lr_columns={row["name"] for row in con.execute("PRAGMA table_info(leave_requests)").fetchall()}
            if "approval_token" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN approval_token TEXT")
            if "approval_token_used_at" not in lr_columns:
                con.execute("ALTER TABLE leave_requests ADD COLUMN approval_token_used_at TEXT")
        # Initialize the office location from the coordinates provided by the admin.
        # INSERT OR IGNORE preserves any office location already configured in this database.
        con.execute("INSERT OR IGNORE INTO app_settings(setting_key,setting_value) VALUES('office_lat','18.423698')")
        con.execute("INSERT OR IGNORE INTO app_settings(setting_key,setting_value) VALUES('office_lon','73.903665')")
init_db()


def migrate_sqlite_to_postgres_once():
    # Copy any SQLite data still present on this Render instance before using PostgreSQL.
    if not DATABASE_URL or not os.path.isfile(DB_PATH):
        return
    tables = ("staff", "attendance", "leaves", "app_settings", "password_reset_requests", "attendance_locations")
    with connect() as pg:
        # Ignore default app_settings rows when checking whether business data was migrated.
        business_tables = ("staff", "attendance", "leaves", "password_reset_requests", "attendance_locations")
        existing = sum(pg.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] for table in business_tables)
        if existing:
            return
        src = sqlite3.connect(DB_PATH)
        src.row_factory = sqlite3.Row
        try:
            for table in tables:
                rows = src.execute(f"SELECT * FROM {table}").fetchall()
                for row in rows:
                    cols = list(row.keys())
                    col_sql = ",".join(cols)
                    marks = ",".join(["%s"] * len(cols))
                    if table == "app_settings":
                        sql = f"INSERT INTO {table} ({col_sql}) VALUES ({marks}) ON CONFLICT(setting_key) DO UPDATE SET setting_value=EXCLUDED.setting_value"
                    else:
                        sql = f"INSERT INTO {table} ({col_sql}) VALUES ({marks}) ON CONFLICT DO NOTHING"
                    pg.execute(sql, [row[col] for col in cols])
            for table in ("staff", "attendance", "leaves", "password_reset_requests", "attendance_locations"):
                pg.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"GREATEST(COALESCE((SELECT MAX(id) FROM {table}), 1), 1), "
                    f"EXISTS(SELECT 1 FROM {table}))"
                )
        finally:
            src.close()


migrate_sqlite_to_postgres_once()


def get_setting(key):
    with connect() as con:
        row=con.execute("SELECT setting_value FROM app_settings WHERE setting_key=?",(key,)).fetchone()
    return row["setting_value"] if row else None

def set_setting(key,value):
    with connect() as con:
        con.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES(?,?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",(key,str(value)))

def distance_metres(lat1,lon1,lat2,lon2):
    radius=6371000
    p1,p2=math.radians(lat1),math.radians(lat2)
    dp=math.radians(lat2-lat1)
    dl=math.radians(lon2-lon1)
    a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*radius*math.asin(math.sqrt(a))

def now():
    return datetime.now(TZ)

def gmail_oauth_config():
    client_id=os.environ.get("GMAIL_CLIENT_ID","").strip()
    client_secret=os.environ.get("GMAIL_CLIENT_SECRET","").strip()
    redirect_uri=os.environ.get("GMAIL_REDIRECT_URI","").strip()
    if not client_id or not client_secret or not redirect_uri:
        raise RuntimeError("Gmail OAuth settings are incomplete. Set GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET and GMAIL_REDIRECT_URI in Render.")
    return client_id,client_secret,redirect_uri

def gmail_api_request(url, data=None, headers=None, method=None):
    req=urllib.request.Request(url,data=data,headers=headers or {},method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req,timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail=exc.read().decode("utf-8","replace")[:1000]
        raise RuntimeError(f"Gmail API returned HTTP {exc.code}: {detail}") from exc

def gmail_access_token():
    refresh_token=os.environ.get("GMAIL_REFRESH_TOKEN","").strip()
    if not refresh_token:
        raise RuntimeError("GMAIL_REFRESH_TOKEN is missing. Reconnect Gmail.")
    client_id,client_secret,_=gmail_oauth_config()
    token=gmail_api_request("https://oauth2.googleapis.com/token",urllib.parse.urlencode({
        "client_id":client_id,"client_secret":client_secret,"refresh_token":refresh_token,
        "grant_type":"refresh_token"
    }).encode("utf-8"),{"Content-Type":"application/x-www-form-urlencoded"})
    access_token=token.get("access_token")
    if not access_token:
        raise RuntimeError("Google did not return an access token. Reconnect Gmail API.")
    return access_token

def leave_email_html(title, intro, staff, leave_date, reason, status_label="Pending"):
    name=html_escape(str(staff["name"] or ""))
    staff_code=html_escape(str(staff["staff_code"] or ""))
    department=html_escape(str(staff.get("department") or ""))
    email=html_escape(str(staff.get("email") or ""))
    safe_date=html_escape(str(leave_date or ""))
    safe_reason=html_escape(str(reason or "")).replace("\\n","<br>")
    rows=(f'<tr><td>Staff Name</td><td>{name}</td></tr>'
          f'<tr><td>MAP ID</td><td>{staff_code}</td></tr>'
          f'<tr><td>Department</td><td>{department or "—"}</td></tr>'
          f'<tr><td>Staff Email</td><td>{email or "—"}</td></tr>'
          f'<tr><td>Leave Date</td><td>{safe_date}</td></tr>'
          f'<tr><td>Reason</td><td>{safe_reason}</td></tr>')
    return f"""<!doctype html><html><body style="margin:0;padding:24px;background:#f3f6fb;font-family:Arial,sans-serif;color:#172033">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
    <table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;width:100%;background:#ffffff;border:1px solid #e5eaf3;border-radius:12px;overflow:hidden">
    <tr><td style="background:#172b59;padding:22px 26px;color:#ffffff"><div style="font-size:12px;letter-spacing:1px;color:#cbd8ff">MAP SERVICES</div><div style="font-size:22px;font-weight:bold;margin-top:7px">Staff Leave Request</div></td></tr>
    <tr><td style="padding:26px"><div style="display:inline-block;padding:7px 12px;border-radius:20px;background:#eef2ff;color:#3157d5;font-size:12px;font-weight:bold">{html_escape(status_label.upper())}</div>
    <h2 style="font-size:20px;margin:18px 0 8px">{html_escape(title)}</h2><p style="font-size:14px;line-height:1.6;color:#475569">{html_escape(intro)}</p>
    <h3 style="font-size:15px;margin:24px 0 10px">Staff Details</h3>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;font-size:14px">{''.join(f'<tr><td style="width:34%;padding:12px;background:#f6f8fc;border-bottom:1px solid #e5eaf3;color:#64748b;font-weight:bold">{label}</td><td style="padding:12px;border-bottom:1px solid #e5eaf3;color:#172033">{value}</td></tr>' for label,value in [('Staff Name',name),('MAP ID',staff_code),('Department',department or '—'),('Staff Email',email or '—'),('Leave Date',safe_date),('Reason',safe_reason)])}</table>
    <p style="font-size:14px;line-height:1.6;margin-top:24px;color:#475569">{'Please review this request and approve or reject it from the admin dashboard.' if status_label=='Pending' else 'This is an update regarding your leave request.'}</p>
    <p style="font-size:14px;margin-top:28px">Regards,<br><strong>MAP Staff Attendance System</strong></p></td></tr>
    <tr><td style="padding:14px 26px;background:#f6f8fc;color:#94a3b8;font-size:11px">This is an automated notification. Please do not reply to this email.</td></tr>
    </table></td></tr></table></body></html>"""

def send_gmail_api_email(recipient, subject, body, html_body=None):
    if not os.environ.get("GMAIL_REFRESH_TOKEN","").strip():
        app.logger.error("Gmail API is not connected: GMAIL_REFRESH_TOKEN is missing")
        return False
    access_token=gmail_access_token()
    message=EmailMessage()
    message["To"]=recipient
    message["From"]=os.environ.get("GMAIL_FROM_EMAIL","kalyani@mapservices.in").strip()
    message["Subject"]=subject
    message.set_content(body)
    if html_body:
        message.add_alternative(html_body,subtype="html")
    raw=base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")
    result=gmail_api_request("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        json.dumps({"raw":raw}).encode("utf-8"),
        {"Authorization":f"Bearer {access_token}","Content-Type":"application/json"})
    app.logger.info("Gmail API accepted email; message_id=%s",result.get("id","unknown"))
    return result

def send_leave_decision_email(staff, leave_date, reason, decision):
    recipient=(staff['email'] or '').strip()
    if not recipient:
        app.logger.error("Leave decision email skipped: staff email is missing")
        return False
    body=(f"Hello {staff['name']},\\n\\nYour leave request has been {decision.lower()}.\\n\\n"
          f"Staff: {staff['name']}\\nMAP ID: {staff['staff_code']}\\n"
          f"Leave Date: {leave_date}\\nReason: {reason}\\n\\n"
          "Regards,\\nMAP Staff Attendance System")
    html_body=leave_email_html(f"Leave Request {decision}",f"Your leave request has been {decision.lower()}.",staff,leave_date,reason,decision)
    return send_gmail_api_email(recipient,f"Leave Request {decision} - {leave_date}",body,html_body)

def send_leave_request_email(staff, leave_date, reason, request_id):
    approval_token=secrets.token_urlsafe(40)
    with connect() as con:
        con.execute("UPDATE leave_requests SET approval_token=?,approval_token_used_at=NULL WHERE id=? AND status='Pending'",(approval_token,request_id))
    base=PUBLIC_BASE_URL or request.url_root.rstrip("/")
    approval_url=base+url_for("hr_leave_calendar_approval",token=approval_token)
    body=(f"Leave Request ID: {request_id}\\n\\nA staff leave request from {staff['name']} requires your review.\\n\\n"
          f"Staff: {staff['name']}\\nMAP ID: {staff['staff_code']}\\n"
          f"Department: {staff['department']}\\nLeave Date: {leave_date}\\n"
          f"Reason: {reason}\\n\\nSelect Approved Leave Dates: {approval_url}\\n"
          "Open the secure link, choose the exact From and To dates in the calendar, and submit approval. "
          "Only the selected dates will be marked as Leave in attendance. The link can be used once. "
          "Alternatively, reply APPROVED or REJECTED on the first line.")
    html_body=leave_email_html("Leave Request Received",f"Request ID: {request_id}. Please select the exact dates you approve using the secure calendar below. Only those dates will be marked as Leave in attendance.",staff,leave_date,reason,"Pending")
    action_html=(f'<div style="margin:28px 0;padding:20px;background:#f3f6ff;border-radius:12px;text-align:center">'
        f'<a href="{html_escape(approval_url, quote=True)}" style="display:inline-block;background:#3157d5;color:#ffffff;text-decoration:none;padding:14px 22px;border-radius:9px;font-weight:bold">Select Approved Leave Dates</a>'
        f'<p style="font-size:12px;color:#64748b;margin:12px 0 0">Choose the approved From and To dates. Only those selected days will be marked as Leave.</p></div>')
    html_body=html_body.replace(
        '<p style="font-size:14px;margin-top:28px">Regards,',
        action_html+'<p style="font-size:14px;margin-top:28px">Regards,'
    )
    result=send_gmail_api_email("kalyani@mapservices.in",
        f"Leave Approval Required - Request #{request_id} - {staff['name']} ({staff['staff_code']})",body,html_body)
    if result and result.get("threadId"):
        with connect() as con:
            con.execute("UPDATE leave_requests SET gmail_thread_id=? WHERE id=?",(result["threadId"],request_id))
    return result

def valid_day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return now().date().isoformat()

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        if not session.get("admin"):
            return redirect(url_for("login",next=request.path))
        return fn(*args,**kwargs)
    return wrapped

def page(title,body,**ctx):
    return render_template_string('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'+STYLE+"""
    <header><strong>Staff QR Attendance</strong><nav>
    {% if session.get('admin') %}<a href="{{url_for('dashboard')}}">Dashboard</a><a href="{{url_for('logout')}}">Logout</a>{% endif %}
    </nav></header><main class="wrap"><h2>{{title}}</h2>
    {% if request.args.get('leave_status') %}<div class="msg" role="status">{{request.args.get('leave_status')}}</div>{% endif %}
    {% with messages=get_flashed_messages() %}{% for m in messages %}<div class="msg">{{m}}</div>{% endfor %}{% endwith %}
    """+body+"</main>",**ctx)

@app.route("/gmail/connect")
@admin_required
def gmail_connect():
    try:
        client_id,_,redirect_uri=gmail_oauth_config()
    except Exception as exc:
        return str(exc),500
    state=secrets.token_urlsafe(32)
    session["gmail_oauth_state"]=state
    params={"client_id":client_id,"redirect_uri":redirect_uri,"response_type":"code",
            "scope":"https://www.googleapis.com/auth/gmail.modify","access_type":"offline",
            "prompt":"consent","include_granted_scopes":"true","state":state}
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?"+urllib.parse.urlencode(params))

@app.route("/oauth2callback")
@admin_required
def oauth2callback():
    if request.args.get("error"):
        return "Google authorization was not completed: "+request.args.get("error",""),400
    expected=session.pop("gmail_oauth_state",None)
    received=request.args.get("state","")
    if not expected or not secrets.compare_digest(expected,received):
        abort(400,"Invalid OAuth state. Please open /gmail/connect again.")
    code=request.args.get("code","")
    if not code:
        abort(400,"Google authorization code is missing.")
    client_id,client_secret,redirect_uri=gmail_oauth_config()
    token=gmail_api_request("https://oauth2.googleapis.com/token",urllib.parse.urlencode({
        "code":code,"client_id":client_id,"client_secret":client_secret,
        "redirect_uri":redirect_uri,"grant_type":"authorization_code"
    }).encode("utf-8"),{"Content-Type":"application/x-www-form-urlencoded"})
    refresh_token=token.get("refresh_token")
    if not refresh_token:
        return "Google did not provide a refresh token. Open /gmail/connect again and approve access.",400
    return page("Gmail API Authorization Successful","""
      <section class="card"><h3>Copy this refresh token securely</h3>
      <p>Add it to Render Environment as <strong>GMAIL_REFRESH_TOKEN</strong>. Do not share it.</p>
      <textarea rows="5" readonly onclick="this.select()">{{refresh_token}}</textarea>
      <p>After saving the variable in Render, deploy the latest commit and test a leave request.</p></section>
    """,refresh_token=refresh_token)

@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("admin") else url_for("login"))

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=request.form.get("username",""); p=request.form.get("password","")
        if secrets.compare_digest(u,ADMIN_USERNAME) and secrets.compare_digest(p,ADMIN_PASSWORD):
            session.clear(); session["admin"]=True
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.")
    return page("Admin Login","""
    <section class="card auth-card">
      <div class="auth-mark">A</div>
      <h3 class="auth-heading">Welcome back</h3>
      <p class="auth-subtitle">Sign in to manage staff, monitor daily attendance and view office check-in records.</p>
      <form method="post">
        <label for="admin-username">Admin username</label>
        <input id="admin-username" name="username" placeholder="Enter admin username" required autocomplete="username">
        <label for="admin-login-password">Password</label>
        <div class="password-row">
          <input id="admin-login-password" type="password" name="password" placeholder="Enter your password" required autocomplete="current-password">
          <button type="button" class="btn-muted" aria-label="Show password" onclick="var f=document.getElementById('admin-login-password');var v=f.type==='password';f.type=v?'text':'password';this.textContent=v?'Hide':'Show';">Show</button>
        </div>
        <button type="submit">Sign in to dashboard <span aria-hidden="true">→</span></button>
      </form>
      <p class="auth-footer"><a href="{{url_for('admin_forgot_password')}}">Forgot admin password?</a></p>
      <div class="auth-note">Secure administrator access. Keep your login credentials private.</div>
    </section>
    """)

@app.route("/admin/forgot-password",methods=["GET","POST"])
def admin_forgot_password():
    if request.method=="POST":
        flash("For admin password recovery, update ADMIN_PASSWORD in Render → staff-qr-attendance → Environment, then save and redeploy.")
        return redirect(url_for("admin_forgot_password"))
    return page("Admin Password Recovery", """<div class="card" style="max-width:520px"><p>Admin password is managed securely in Render Environment Variables.</p><ol><li>Open Render Dashboard → staff-qr-attendance.</li><li>Open Environment.</li><li>Update ADMIN_PASSWORD with a new strong password.</li><li>Save changes and redeploy.</li></ol><a href="{{url_for('login')}}">Back to Admin Login</a></div>""")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@admin_required
def dashboard():
    selected=valid_day(request.args.get("date") or now().date().isoformat())
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE active=1 ORDER BY name").fetchall()
        attendance=con.execute("""SELECT s.id,s.staff_code,s.name,s.department,s.phone,a.check_in,a.check_out,
          al.check_in_lat,al.check_in_lon,al.check_in_accuracy,al.check_out_lat,al.check_out_lon,al.check_out_accuracy,
          l.id AS leave_id,l.reason AS leave_reason,
          w.id AS week_off_id,w.reason AS week_off_reason
          FROM staff s
          LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          LEFT JOIN attendance_locations al ON al.staff_id=s.id AND al.attendance_date=?
          LEFT JOIN leaves l ON l.staff_id=s.id AND l.leave_date=?
          LEFT JOIN week_offs w ON w.staff_id=s.id AND w.week_off_date=?
          WHERE s.active=1 ORDER BY s.name""",(selected,selected,selected,selected)).fetchall()
    rows=[]
    for r in attendance:
        item=dict(r)
        item["status"]="Week Off" if r["week_off_id"] else ("Leave" if r["leave_id"] else ("Present" if r["check_in"] else "Absent"))
        rows.append(item)
    present=sum(r["status"]=="Present" for r in rows)
    absent=sum(r["status"]=="Absent" for r in rows)
    on_leave=sum(r["status"]=="Leave" for r in rows)
    week_off=sum(r["status"]=="Week Off" for r in rows)
    office_lat=get_setting("office_lat")
    office_lon=get_setting("office_lon")
    office_set=bool(office_lat and office_lon)
    tab=request.args.get("tab","dashboard")
    valid_tabs={"dashboard","attendance","leave","staff","reports","settings"}
    if tab not in valid_tabs: tab="dashboard"
    body="""
    <nav class="hr-menu" aria-label="HR dashboard menu">
      <a href="{{url_for('dashboard',tab='dashboard',date=selected)}}" data-hr-tab="dashboard">Dashboard</a>
      <a href="{{url_for('dashboard',tab='attendance',date=selected)}}" data-hr-tab="attendance">Attendance &amp; QR</a>
      <a href="{{url_for('dashboard',tab='leave',date=selected)}}" data-hr-tab="leave">Leave Management</a>
      <a href="{{url_for('dashboard',tab='staff',date=selected)}}" data-hr-tab="staff">Staff Management</a>
      <a href="{{url_for('dashboard',tab='reports',date=selected)}}" data-hr-tab="reports">Reports</a>
      <a href="{{url_for('dashboard',tab='settings',date=selected)}}" data-hr-tab="settings">Settings</a>
    </nav>
    <p class="hr-page-note">Select a menu to open that HR section.</p>
    <div class="card"><h3>Office Location (100-metre radius)</h3>
      <p class="muted">Set the office location once while physically at the office. Staff attendance is accepted only within 100 metres.</p>
      <p><strong>Configuration:</strong> {{'Set' if office_set else 'Not set'}}</p>
      {% if office_set %}<p class="muted">Office coordinates: {{office_lat}}, {{office_lon}}</p>{% endif %}
      <button type="button" onclick="setOfficeLocation()">Set / Update Office Location From This Device</button>
      <p id="office-location-message" class="muted"></p>
    </div>
    <script>
    function setOfficeLocation(){
      const msg=document.getElementById('office-location-message');
      if(!navigator.geolocation){msg.textContent='This browser does not support location.';return;}
      msg.textContent='Getting current office location... Allow location permission.';
      navigator.geolocation.getCurrentPosition(async p=>{
        try{
          const r=await fetch('{{url_for("set_office_location")}}',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({latitude:p.coords.latitude,longitude:p.coords.longitude,accuracy:p.coords.accuracy})});
          const d=await r.json();msg.textContent=d.message;
          if(r.ok){setTimeout(()=>location.reload(),1200);}
        }catch(e){msg.textContent='Could not save office location. Please try again.';}
      },e=>{msg.textContent='Location unavailable: '+e.message;},{enableHighAccuracy:true,timeout:20000,maximumAge:0});
    }
    </script>
    <div class="grid">
      <div class="card">Present<div class="stat">{{present}}</div></div>
      <div class="card">Absent<div class="stat">{{absent}}</div></div>
      <div class="card">On Leave<div class="stat">{{on_leave}}</div></div>
      <div class="card">Week Off<div class="stat">{{week_off}}</div></div>
      <div class="card">Total Active Staff<div class="stat">{{staff|length}}</div></div>
    </div>
    <div class="card"><h3>Daily Attendance</h3>
      <form method="get" class="inline"><input type="hidden" name="tab" value="attendance"><label for="date">Select date:</label><input id="date" type="date" name="date" value="{{selected}}" required><button>Show Attendance</button></form>
      <p class="muted">A staff member is Present after check-in, Absent if no check-in is recorded, and On Leave if admin marks leave for that date.</p>
      <div class="card" style="margin:14px 0;padding:16px;background:#f8faff"><label for="attendance-search">Search Staff (Name / MAP ID / Mobile Number)</label><input id="attendance-search" type="search" style="max-width:520px;margin:7px 0 0" placeholder="Type staff name, MAP ID or mobile number..." oninput="filterDailyAttendance()" autocomplete="off"><p id="attendance-search-count" class="muted" style="margin:8px 0 0">Showing all staff</p></div>
      <div class="table-wrap"><table id="daily-attendance-table"><tr><th>Staff ID</th><th>Name</th><th>Mobile</th><th>Department</th><th>Check-in</th><th>Check-in Location</th><th>Check-out</th><th>Check-out Location</th><th>Status</th><th>Manual Status</th></tr>
      {% for r in rows %}<tr data-staff-search="{{(r.name ~ ' ' ~ r.staff_code ~ ' ' ~ (r.phone or ''))|lower}}">
        <td>{{r.staff_code}}</td><td>{{r.name}}</td><td>{{r.phone or '—'}}</td><td>{{r.department}}</td>
        <td>{{r.check_in or '—'}}</td>
        <td>{% if r.check_in_lat is not none and r.check_in_lon is not none %}<a target="_blank" rel="noopener" href="https://www.google.com/maps?q={{r.check_in_lat}},{{r.check_in_lon}}">View Map</a><small> (±{{r.check_in_accuracy if r.check_in_accuracy is defined else 'GPS'}}m)</small>{% else %}—{% endif %}</td>
        <td>{{r.check_out or '—'}}</td>
        <td>{% if r.check_out_lat is not none and r.check_out_lon is not none %}<a target="_blank" rel="noopener" href="https://www.google.com/maps?q={{r.check_out_lat}},{{r.check_out_lon}}">View Map</a>{% else %}—{% endif %}</td>
        <td class="status {{'present' if r.status=='Present' else ('leave' if r.status in ('Leave','Week Off') else 'absent')}}">{{r.status}}</td>
        <td>
          {% if r.week_off_id %}
            <form method="post" action="{{url_for('remove_week_off')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="week_off_date" value="{{selected}}"><button class="btn-danger">Remove Week Off</button></form>
          {% else %}
            <form method="post" action="{{url_for('mark_week_off')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="week_off_date" value="{{selected}}"><input name="reason" placeholder="Reason (optional)"><button class="btn-muted">Mark Week Off</button></form>
          {% endif %}
          {% if r.leave_id %}
            <form method="post" action="{{url_for('remove_leave')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="leave_date" value="{{selected}}"><button class="btn-danger">Remove Leave</button></form>
          {% elif not r.week_off_id %}
            <form method="post" action="{{url_for('mark_leave')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="leave_date" value="{{selected}}"><input name="reason" placeholder="Reason (optional)"><button class="btn-muted">Mark Leave</button></form>
          {% endif %}
          {% if r.check_in %}
            <form method="post" action="{{url_for('delete_punch_in',staff_id=r.id)}}" class="inline" onsubmit="return confirm('Delete only this staff member’s punch-in for {{selected}}? Check-out will be kept.');">
              <input type="hidden" name="attendance_date" value="{{selected}}">
              <button type="submit" class="btn-danger">Delete Punch-in</button>
            </form>
          {% endif %}
        </td>
      </tr>{% endfor %}</table></div>
      <p id="attendance-search-count" class="muted"></p>
      <p><a class="btn" href="{{url_for('export_csv',date=selected)}}">Download this day's CSV</a></p>
    </div>
    <script>
    function filterDailyAttendance(){
      const input=document.getElementById('attendance-search');
      const query=(input.value||'').trim().toLowerCase();
      const table=document.getElementById('daily-attendance-table');
      const rows=Array.from(table.querySelectorAll('tr[data-staff-search]'));
      let visible=0;
      rows.forEach(row=>{
        const match=(row.dataset.staffSearch||'').includes(query);
        row.style.display=match?'':'none';
        if(match)visible++;
      });
      document.getElementById('attendance-search-count').textContent=query
        ? visible+' matching staff member(s)'
        : rows.length+' staff member(s)';
    }
    filterDailyAttendance();
    </script>
    <div class="card"><h3>Staff-wise Attendance Report</h3>
      <p class="muted">Select one employee and a date range to download their attendance history. The CSV includes every date in the selected range, in chronological order.</p>
      <form method="get" action="{{url_for('export_staff_csv')}}" class="grid">
        <div><label for="report-staff">Select Staff</label><select id="report-staff" name="staff_id" required>
          <option value="">Choose staff member</option>
          {% for s in staff %}<option value="{{s.id}}">{{s.staff_code}} — {{s.name}}</option>{% endfor %}
        </select></div>
        <div><label for="from-date">From Date</label><input id="from-date" type="date" name="from_date" required></div>
        <div><label for="to-date">To Date</label><input id="to-date" type="date" name="to_date" required></div>
        <div style="align-self:end"><button type="submit">Download Staff-wise CSV</button></div>
      </form>
    </div>
    <div class="card"><h3>One Common Staff QR Code</h3><p>All employees scan this same QR, then sign in with their own Staff ID and password. The QR does not identify or select an employee.</p><p><img src="{{url_for('common_qr_png')}}" alt="Common staff attendance QR" style="width:250px;max-width:100%"></p><p><a class="btn" href="{{url_for('common_qr_png')}}">Download Common QR PNG</a> <a class="btn btn-muted" href="{{url_for('employee_attendance')}}">Open staff attendance page</a></p></div>
    <div class="card"><h3>Staff Leave Requests — All Status</h3>
      <p class="muted">HR email replies are checked automatically every 5 minutes. This page refreshes automatically while any request is Pending.</p>
      {% if leave_requests and leave_requests|selectattr('status','equalto','Pending')|list %}<script>setTimeout(function(){window.location.reload();},30000);</script>{% endif %}
      {% if leave_requests %}<div class="table-wrap"><table><tr><th>Staff</th><th>MAP ID</th><th>Leave Period</th><th>Reason</th><th>Requested</th><th>Status</th><th>Reviewed At</th><th>Action</th></tr>
      {% for lr in leave_requests %}<tr><td>{{lr.name}}</td><td>{{lr.staff_code}}</td><td>{{lr.leave_date}} to {{lr.to_date}}</td><td>{{lr.reason}}</td><td>{{lr.requested_at}}</td>
        <td><strong class="status {{'present' if lr.status=='Approved' else ('absent' if lr.status=='Rejected' else '')}}">{{lr.status}}</strong></td><td>{{lr.reviewed_at or '—'}}</td><td>
        {% if lr.status == 'Pending' %}<form method="post" action="{{url_for('review_leave_request',request_id=lr.id)}}" class="leave-action-form"><button name="decision" value="Approved">Approve</button><button class="btn-danger" name="decision" value="Rejected">Reject</button></form>{% endif %}{% if lr.id == 10 and lr.staff_code == 'MAP3111' %}<form method="post" action="{{url_for('delete_test_leave_request',request_id=lr.id)}}" onsubmit="return confirm('Permanently delete TEST leave request #10 for MAP3111 and its matching approved Leave entries? Other records will remain unchanged.');"><button type="submit" class="btn-danger">Delete Test Request #10</button></form>{% elif lr.status != 'Pending' %}—{% endif %}
      </td></tr>{% endfor %}</table></div>{% else %}<p class="muted">No leave requests found.</p>{% endif %}
    </div>
    <div class="card"><h3>Leave Request History</h3>
      {% if leave_history %}<div class="table-wrap"><table><tr><th>Staff</th><th>MAP ID</th><th>Leave Period</th><th>Reason</th><th>Status</th><th>Reviewed At</th></tr>
      {% for lr in leave_history %}<tr><td>{{lr.name}}</td><td>{{lr.staff_code}}</td><td>{{lr.leave_date}} to {{lr.to_date}}</td><td>{{lr.reason}}</td><td><strong class="status {{'present' if lr.status=='Approved' else ('absent' if lr.status=='Rejected' else '')}}">{{lr.status}}</strong></td><td>{{lr.reviewed_at or '—'}}</td></tr>{% endfor %}</table></div>{% else %}<p class="muted">No reviewed leave requests yet.</p>{% endif %}
    </div>
    <div class="card"><h3>Staff password reset requests</h3>
      {% if reset_requests %}<div class="table-wrap"><table><tr><th>Staff ID</th><th>Name</th><th>Requested</th><th>Set New Password</th></tr>
      {% for rr in reset_requests %}<tr><td>{{rr.staff_code}}</td><td>{{rr.name}}</td><td>{{rr.requested_at}}</td><td><form method="post" action="{{url_for('approve_staff_reset',request_id=rr.id)}}" class="inline"><input type="password" name="new_password" minlength="8" placeholder="New password" required><button>Approve & Reset</button></form></td></tr>{% endfor %}
      </table></div>{% else %}<p class="muted">No pending requests.</p>{% endif %}
    </div>
    <div class="card"><h3>Register staff</h3><form method="post" action="{{url_for('add_staff')}}" class="grid">
      <div><label>MAP ID</label><input name="staff_code" required placeholder="e.g. MAP3092" pattern="MAP[0-9]+" title="Enter MAP ID in this format: MAP3092" style="text-transform:uppercase"></div>
      <div><label>Full name</label><input name="name" required></div>
      <div><label>Department</label><input name="department" required></div>
      <div><label>Mobile (optional)</label><input name="phone"></div>
      <div><label>Staff Email ID</label><input type="email" name="email" required placeholder="staff@example.com"></div>
      <div><label>Initial password</label><div style="display:flex;gap:6px;align-items:center"><input id="initial-staff-password" type="password" name="staff_password" minlength="8" required autocomplete="new-password" style="flex:1;min-width:0"><button type="button" class="btn-muted" title="Show or hide password" aria-label="Show or hide initial password" onclick="var f=document.getElementById('initial-staff-password');var show=f.type==='password';f.type=show?'text':'password';this.textContent=show?'🙈':'👁';">👁</button></div></div>
      <div style="align-self:end"><button>Register Staff</button></div>
    </form><p class="muted">Give each employee their own password privately. Do not use a shared password.</p></div>
    <div class="card"><h3>Manage Staff Details</h3>
      <p class="muted">Update staff name, MAP ID, department and mobile number. Delete staff safely to preserve previous attendance records.</p>
      <div class="table-wrap"><table><tr><th>MAP ID</th><th>Name</th><th>Department</th><th>Mobile</th><th>Email</th><th>Actions</th></tr>
      {% for s in staff %}<tr><td>{{s.staff_code}}</td><td>{{s.name}}</td><td>{{s.department}}</td><td>{{s.phone or '—'}}</td><td>{{s.email or '—'}}</td><td class="inline">
        <a class="btn btn-muted" href="{{url_for('edit_staff',staff_id=s.id)}}">Edit</a>
        <form method="post" action="{{url_for('delete_staff',staff_id=s.id)}}" onsubmit="return confirm('Deactivate {{s.name}} ({{s.staff_code}})? They will no longer be able to log in. Previous attendance records will be retained.');">
          <button type="submit" class="btn-danger">Delete</button>
        </form>
      </td></tr>{% endfor %}
      </table></div>
    </div>
    <div class="card"><h3>Staff login setup</h3><p class="muted">Set or reset a password for existing employees. Passwords are stored as secure hashes, not readable text.</p><div class="table-wrap"><table><tr><th>Staff ID</th><th>Name</th><th>Set / Reset Password</th></tr>
      {% for s in staff %}<tr><td>{{s.staff_code}}</td><td>{{s.name}}</td><td><form method="post" action="{{url_for('set_staff_password',staff_id=s.id)}}" class="inline"><input type="password" name="staff_password" minlength="8" placeholder="New password" required autocomplete="new-password"><button>Save Password</button></form></td></tr>{% endfor %}
    </table></div></div>
    <script>
    (function(){
      const tab=new URLSearchParams(window.location.search).get("tab")||"dashboard";
      document.querySelectorAll("[data-hr-tab]").forEach(a=>a.classList.toggle("active",a.dataset.hrTab===tab));
      document.querySelectorAll(".wrap > .card, .wrap > .grid").forEach(el=>{
        let section="dashboard";
        if(el.classList.contains("grid")) section="dashboard";
        else {
          const heading=(el.querySelector("h3")?.textContent||"").toLowerCase();
          if(heading.includes("office location")) section="settings";
          else if(heading.includes("daily attendance")||heading.includes("common staff qr")) section="attendance";
          else if(heading.includes("leave")) section="leave";
          else if(heading.includes("staff-wise")) section="reports";
          else if(heading.includes("staff password")||heading.includes("register staff")||heading.includes("manage staff")||heading.includes("staff login")) section="staff";
        }
        el.hidden=section!==tab;
      });
      const note=document.querySelector(".hr-page-note");
      const labels={dashboard:"Attendance overview and staff totals",attendance:"Daily check-in/check-out, manual status and common QR code",leave:"Review leave requests, approve or reject, and view history",staff:"Register staff, update details and manage login passwords",reports:"Download staff-wise attendance reports",settings:"Configure the office GPS location used for attendance"};
      if(note)note.textContent=labels[tab]||labels.dashboard;
    })();
    </script>
    """
    with connect() as con:
        reset_requests=con.execute("SELECT r.id,r.requested_at,s.staff_code,s.name FROM password_reset_requests r JOIN staff s ON s.id=r.staff_id WHERE r.status='Pending' ORDER BY r.requested_at").fetchall()
        leave_requests=con.execute("SELECT lr.id,lr.leave_date,COALESCE(lr.to_date,lr.leave_date) AS to_date,lr.reason,lr.status,lr.requested_at,lr.reviewed_at,s.staff_code,s.name FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id ORDER BY lr.requested_at DESC LIMIT 100").fetchall()
        leave_history=con.execute("SELECT lr.id,lr.leave_date,COALESCE(lr.to_date,lr.leave_date) AS to_date,lr.reason,lr.status,lr.reviewed_at,s.staff_code,s.name FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id WHERE lr.status IN ('Approved','Rejected') ORDER BY lr.reviewed_at DESC LIMIT 100").fetchall()
    return page("HR Dashboard",body,staff=staff,rows=rows,selected=selected,present=present,absent=absent,on_leave=on_leave,week_off=week_off,office_set=office_set,office_lat=office_lat,office_lon=office_lon,reset_requests=reset_requests,leave_requests=leave_requests,leave_history=leave_history)

@app.route("/office-location",methods=["POST"])
@admin_required
def set_office_location():
    data=request.get_json(silent=True) or {}
    try:
        lat=float(data.get("latitude")); lon=float(data.get("longitude")); accuracy=float(data.get("accuracy"))
        if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError()
        if not math.isfinite(accuracy) or accuracy>50 or accuracy<0:
            return {"message":"Location accuracy is too low (over 50 metres). Try again outdoors or from a phone with GPS."},400
    except (TypeError,ValueError):
        return {"message":"Valid GPS coordinates are required."},400
    set_setting("office_lat",lat); set_setting("office_lon",lon)
    return {"message":f"Office location saved. GPS accuracy: {accuracy:.0f} metres."}

@app.route("/staff/add",methods=["POST"])
@admin_required
def add_staff():
    code=request.form.get("staff_code","").strip()
    name=request.form.get("name","").strip()
    dept=request.form.get("department","").strip()
    phone=request.form.get("phone","").strip()
    email=request.form.get("email","").strip().lower()
    staff_password=request.form.get("staff_password","")
    if not all([code,name,dept,email,staff_password]) or len(staff_password)<8:
        flash("Staff ID, name, department, email and a password of at least 8 characters are required."); return redirect(url_for("dashboard"))
    try:
        with connect() as con:
            con.execute("INSERT INTO staff(staff_code,name,department,phone,email,qr_token,password_hash,created_at) VALUES(?,?,?,?,?,?,?,?)",
              (code,name,dept,phone,email,secrets.token_urlsafe(32),generate_password_hash(staff_password),now().isoformat()))
        flash("Staff registered with individual login credentials. All staff use the Common QR.")
    except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
        flash("That Staff ID already exists. Please use a unique ID.")
    return redirect(url_for("dashboard"))


@app.route("/staff/<int:staff_id>/edit",methods=["GET","POST"])
@admin_required
def edit_staff(staff_id):
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
    if not staff:
        abort(404)
    if request.method=="POST":
        code=request.form.get("staff_code","").strip().upper()
        name=request.form.get("name","").strip()
        dept=request.form.get("department","").strip()
        phone=request.form.get("phone","").strip()
        email=request.form.get("email","").strip().lower()
        if not re.fullmatch(r"MAP[0-9]+",code) or not name or not dept or (email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email)):
            flash("Enter a valid MAP ID (for example MAP3092), name and department.")
            return redirect(url_for("edit_staff",staff_id=staff_id))
        try:
            with connect() as con:
                con.execute("UPDATE staff SET staff_code=?,name=?,department=?,phone=?,email=? WHERE id=? AND active=1",
                            (code,name,dept,phone,email,staff_id))
            flash("Staff details updated successfully.")
            return redirect(url_for("dashboard"))
        except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
            flash("This MAP ID is already assigned to another staff member.")
            return redirect(url_for("edit_staff",staff_id=staff_id))
    body="""<div class="card" style="max-width:650px">
      <form method="post">
        <label for="staff-code">MAP ID</label><input id="staff-code" name="staff_code" value="{{staff.staff_code}}" pattern="MAP[0-9]+" title="Enter MAP ID such as MAP3092" required>
        <label for="staff-name">Full Name</label><input id="staff-name" name="name" value="{{staff.name}}" required>
        <label for="staff-department">Department</label><input id="staff-department" name="department" value="{{staff.department}}" required>
        <label for="staff-phone">Mobile Number</label><input id="staff-phone" name="phone" value="{{staff.phone or ''}}">
        <label for="staff-email">Staff Email ID</label><input id="staff-email" type="email" name="email" value="{{staff.email or ''}}" placeholder="staff@example.com">
        <div class="inline"><button type="submit">Save Changes</button><a class="btn btn-muted" href="{{url_for('dashboard')}}">Cancel</a></div>
      </form>
    </div>"""
    return page("Edit Staff Details",body,staff=staff)


@app.route("/attendance/<int:staff_id>/delete-punch-in",methods=["POST"])
@admin_required
def delete_punch_in(staff_id):
    attendance_date=valid_day(request.form.get("attendance_date") or "")
    with connect() as con:
        cur=con.execute(
            "UPDATE attendance SET check_in=NULL WHERE staff_id=? AND attendance_date=? AND check_in IS NOT NULL",
            (staff_id,attendance_date)
        )
        if cur.rowcount==0:
            flash("No punch-in record found for that staff member and date.")
            return redirect(url_for("dashboard",tab="attendance",date=attendance_date))
        con.execute(
            """UPDATE attendance_locations
               SET check_in_lat=NULL,check_in_lon=NULL,check_in_accuracy=NULL
               WHERE staff_id=? AND attendance_date=?""",
            (staff_id,attendance_date)
        )
    flash("Punch-in deleted. The check-out record and other staff attendance were not changed.")
    return redirect(url_for("dashboard",tab="attendance",date=attendance_date))


@app.route("/staff/<int:staff_id>/delete",methods=["POST"])
@admin_required
def delete_staff(staff_id):
    with connect() as con:
        cur=con.execute("UPDATE staff SET active=0 WHERE id=? AND active=1",(staff_id,))
        if cur.rowcount==0:
            abort(404)
    flash("Staff deactivated. Previous attendance and leave records have been preserved.")
    return redirect(url_for("dashboard"))


@app.route("/staff/<int:staff_id>/password",methods=["POST"])
@admin_required
def set_staff_password(staff_id):
    password=request.form.get("staff_password","")
    if len(password)<8:
        flash("Password must contain at least 8 characters.")
        return redirect(url_for("dashboard"))
    with connect() as con:
        cur=con.execute("UPDATE staff SET password_hash=? WHERE id=? AND active=1",
                        (generate_password_hash(password),staff_id))
        if cur.rowcount==0:
            abort(404)
    flash("Staff password updated. Share it privately with that employee.")
    return redirect(url_for("dashboard"))

@app.route("/admin/common-qr.png")
@admin_required
def common_qr_png():
    base=PUBLIC_BASE_URL or request.url_root.rstrip("/")
    target=base+url_for("employee_attendance")
    qr=qrcode.QRCode(box_size=10,border=4)
    qr.add_data(target); qr.make(fit=True)
    img=qr.make_image(fill_color="black",back_color="white")
    out=io.BytesIO(); img.save(out,format="PNG"); out.seek(0)
    return send_file(out,mimetype="image/png",as_attachment=request.args.get("download")=="1",
                     download_name="staff-common-attendance-qr.png")

@app.route("/staff/forgot-password",methods=["GET","POST"])
def staff_forgot_password():
    if request.method=="POST":
        code=request.form.get("staff_code","").strip()
        with connect() as con:
            staff=con.execute("SELECT id FROM staff WHERE staff_code=? AND active=1",(code,)).fetchone()
            if staff:
                pending=con.execute("SELECT id FROM password_reset_requests WHERE staff_id=? AND status='Pending'",(staff["id"],)).fetchone()
                if not pending:
                    con.execute("INSERT INTO password_reset_requests(staff_id,requested_at,status) VALUES(?,?, 'Pending')",(staff["id"],now().isoformat()))
        return page("Reset Request Submitted", """<div class="card" style="max-width:500px;text-align:center">
          <h3>Request submitted</h3>
          <p>If the Staff ID is registered, your password reset request is now with the admin.</p>
          <p>Please contact the admin. They must approve the request and set a new password from the Admin Dashboard.</p>
          <p><a class="btn" href="{{url_for('employee_attendance')}}">Back to Staff Login</a></p>
        </div>""")
    return page("Staff Forgot Password", """<div class="card" style="max-width:430px">
      <p>Enter your Staff ID to send a password reset request to the admin.</p>
      <form method="post"><label>Staff ID</label><input name="staff_code" required autocomplete="username"><button type="submit">Send Reset Request</button></form>
      <p><a href="{{url_for('employee_attendance')}}">Back to Staff Login</a></p>
    </div>""")

@app.route("/admin/staff-reset/<int:request_id>",methods=["POST"])
@admin_required
def approve_staff_reset(request_id):
    password=request.form.get("new_password","")
    if len(password)<8:
        flash("New password must contain at least 8 characters.")
        return redirect(url_for("dashboard"))
    with connect() as con:
        row=con.execute("SELECT staff_id FROM password_reset_requests WHERE id=? AND status='Pending'",(request_id,)).fetchone()
        if not row: abort(404)
        con.execute("UPDATE staff SET password_hash=? WHERE id=?",(generate_password_hash(password),row["staff_id"]))
        con.execute("UPDATE password_reset_requests SET status='Approved' WHERE id=?",(request_id,))
    flash("Staff password reset successfully.")
    return redirect(url_for("dashboard"))

@app.route("/attendance",methods=["GET","POST"])
def employee_attendance():
    if session.get("staff_id"):
        return redirect(url_for("employee_location"))
    if request.method=="POST":
        code=request.form.get("staff_code","").strip()
        password=request.form.get("password","")
        with connect() as con:
            staff=con.execute("SELECT * FROM staff WHERE staff_code=? AND active=1",(code,)).fetchone()
        if staff and staff["password_hash"] and check_password_hash(staff["password_hash"],password):
            session.clear()
            session.permanent=True
            session["staff_id"]=staff["id"]
            session.modified=True
            return redirect(url_for("employee_location"))
        flash("Invalid Staff ID or password. Please contact admin if you have not received your login.")
    return page("Staff Attendance Login","""
    <section class="card staff-login-card auth-card">
      <div class="auth-mark">S</div>
      <h3 class="auth-heading">Welcome to Staff Portal</h3>
      <p class="auth-subtitle">Sign in with your individual staff credentials to record your office attendance.</p>
      <form method="post">
        <label for="staff-code">Staff ID</label>
        <input id="staff-code" name="staff_code" placeholder="e.g. MAP3092" required autocomplete="username">
        <label for="staff-login-password">Password</label>
        <div class="password-row">
          <input id="staff-login-password" type="password" name="password" placeholder="Enter your password" required autocomplete="current-password">
          <button type="button" class="btn-muted" aria-label="Show password" onclick="var f=document.getElementById('staff-login-password');var v=f.type==='password';f.type=v?'text':'password';this.textContent=v?'Hide':'Show';">Show</button>
        </div>
        <button type="submit">Sign in & continue <span aria-hidden="true">→</span></button>
      </form>
      <p class="auth-footer"><a href="{{url_for('staff_forgot_password')}}">Forgot password?</a></p>
      <div class="auth-note">Use only your own Staff ID and password. Attendance is verified using your office location.</div>
      <p class="auth-footer"><a href="{{url_for('login')}}">Administrator? Go to Admin Login</a></p>
    </section>
    """)

@app.route("/attendance/location",methods=["GET","POST"])
def employee_location():
    staff_id=session.get("staff_id")
    if not staff_id:
        return redirect(url_for("employee_attendance"))
    action=request.args.get("action","checkin") if request.method=="GET" else request.form.get("action","checkin")
    duty_type=request.args.get("duty_type","Full Day") if request.method=="GET" else request.form.get("duty_type","Full Day")
    if duty_type not in ("Full Day","Half Day"):
        duty_type="Full Day"
    duty_hours=4.5 if duty_type=="Half Day" else 9
    if action not in ("checkin","checkout"):
        abort(400)
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
        if not staff:
            session.clear()
            return redirect(url_for("employee_attendance"))
        day=now().date().isoformat()
        record=con.execute("SELECT * FROM attendance WHERE staff_id=? AND attendance_date=?",(staff_id,day)).fetchone()
    if request.method=="GET":
        if action=="checkin" and not record:
            # Show duty selection before starting GPS check-in.
            # The selection page sends the chosen duty_type back to this route.
            if not request.args.get("duty_type"):
                return redirect(url_for("employee_portal"))
        if action=="checkin" and record:
            return redirect(url_for("employee_portal"))
        if action=="checkout":
            if not record or not record["check_in"] or record["check_out"]:
                return redirect(url_for("employee_portal"))
            checkin_at=datetime.strptime(day+" "+record["check_in"],"%Y-%m-%d %I:%M:%S %p").replace(tzinfo=TZ)
            required_hours=4.5 if record["duty_type"]=="Half Day" else 9
            eligible_at=checkin_at+timedelta(hours=required_hours)
            if now()<eligible_at:
                return redirect(url_for("employee_portal"))
        return page("Verify Office Location","""
        <div class="card" style="max-width:520px;text-align:center">
          <h3>{{staff.name}} — {{staff.staff_code}}</h3>
          <p>{% if action=='checkout' %}Verify your office location to complete Check-Out.{% else %}Verify your office location to record Check-In.{% endif %}</p>
          <p>Attendance is accepted only within 100 metres of the office. Keep location permission enabled.</p>
          <p id="location-status" class="muted">Getting an accurate GPS reading. Please wait...</p>
          <p id="location-accuracy" class="muted">GPS accuracy: waiting for signal</p>
          <form id="location-form" method="post">
            <input type="hidden" name="action" value="{{action}}">
            <input type="hidden" name="duty_type" value="{{duty_type}}">
            <input type="hidden" name="latitude" id="latitude">
            <input type="hidden" name="longitude" id="longitude">
            <input type="hidden" name="accuracy" id="accuracy">
          </form>
          <button type="button" id="retry-location" onclick="startLocation()" style="display:none">Try GPS Again</button>
          <p><a class="btn-muted" href="{{url_for('employee_portal')}}">Back to Attendance</a></p>
          <p><a href="{{url_for('employee_logout')}}">Logout</a></p>
        </div>
        <script>
        const statusBox=document.getElementById('location-status');
        const accuracyBox=document.getElementById('location-accuracy');
        const retryButton=document.getElementById('retry-location');
        let watchId=null,bestPosition=null,submitted=false,timer=null;
        function stopWatch(){
          if(watchId!==null){navigator.geolocation.clearWatch(watchId);watchId=null;}
          if(timer){clearTimeout(timer);timer=null;}
        }
        function startLocation(){
          stopWatch();submitted=false;bestPosition=null;retryButton.style.display='none';
          if(!window.isSecureContext){statusBox.textContent='GPS needs a secure HTTPS connection.';retryButton.style.display='inline-block';return;}
          if(!navigator.geolocation){statusBox.textContent='This browser does not support GPS.';retryButton.style.display='inline-block';return;}
          statusBox.textContent='Finding GPS signal. Please wait; accuracy improves as the phone gets a fix.';
          accuracyBox.textContent='GPS accuracy: waiting for signal';
          watchId=navigator.geolocation.watchPosition(p=>{
            if(submitted)return;
            if(!bestPosition||p.coords.accuracy<bestPosition.coords.accuracy)bestPosition=p;
            accuracyBox.textContent='Current GPS accuracy: '+Math.round(p.coords.accuracy)+' metres'+(bestPosition&&bestPosition!==p?' · Best: '+Math.round(bestPosition.coords.accuracy)+' metres':'');
            if(p.coords.accuracy<=50){
              submitted=true;stopWatch();statusBox.textContent='Accurate location received. Verifying office distance...';
              document.getElementById('latitude').value=p.coords.latitude;
              document.getElementById('longitude').value=p.coords.longitude;
              document.getElementById('accuracy').value=p.coords.accuracy;
              document.getElementById('location-form').submit();
            }else{statusBox.textContent='GPS signal is still improving. Keep this page open and wait.';}
          },e=>{
            stopWatch();statusBox.textContent='GPS error: '+e.message+'. Check Location permission and Precise Location, then try again.';
            retryButton.style.display='inline-block';
          },{enableHighAccuracy:true,timeout:60000,maximumAge:0});
          timer=setTimeout(()=>{
            if(submitted)return;stopWatch();
            if(bestPosition){
              accuracyBox.textContent='Best GPS accuracy received: '+Math.round(bestPosition.coords.accuracy)+' metres. Required: 50 metres or better.';
              statusBox.textContent='GPS is not accurate enough yet. Move to an open area and tap Try GPS Again.';
            }else{statusBox.textContent='No GPS fix received. Turn on Location and try again outdoors.';}
            retryButton.style.display='inline-block';
          },30000);
        }
        startLocation();
        </script>
        """,staff=staff,action=action,duty_type=duty_type)
    try:
        lat=float(request.form.get("latitude"));lon=float(request.form.get("longitude"));accuracy=float(request.form.get("accuracy"))
        if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError()
        if not math.isfinite(accuracy) or accuracy<0 or accuracy>50:
            return page("GPS Accuracy Too Low","""
            <div class='card' style='max-width:520px;text-align:center'>
              <p>Your phone reported GPS accuracy of {{accuracy|round|int}} metres. The required accuracy is 50 metres or better.</p>
              <p>This can happen temporarily even when you are at the office. Move near an open area and try again.</p>
              <a class='btn' href='{{url_for("employee_location",action=action)}}'>Try GPS Again</a>
              <p><a href='{{url_for("employee_portal")}}'>Back to Attendance</a></p>
            </div>""",staff=staff,accuracy=accuracy,action=action)
    except (TypeError,ValueError):
        return page("Location Verification Failed","""
        <div class='card' style='max-width:520px;text-align:center'>
          <p>GPS coordinates could not be read. Please try again.</p>
          <a class='btn' href='{{url_for("employee_location",action=action)}}'>Try GPS Again</a>
          <p><a href='{{url_for("employee_portal")}}'>Back to Attendance</a></p>
        </div>""",staff=staff,action=action)
    office_lat=get_setting("office_lat");office_lon=get_setting("office_lon")
    if not office_lat or not office_lon:
        return page("Office Location Not Set","<div class='card'>Admin must first set the office location from the dashboard.</div>",staff=staff)
    distance=distance_metres(lat,lon,float(office_lat),float(office_lon))
    if distance>100:
        return page("Attendance Not Allowed","<div class='card'><h3>{{staff.name}}</h3><p>You are approximately {{distance|round|int}} metres from the office. Attendance is allowed only within 100 metres.</p><p><a href='{{url_for('employee_portal')}}'>Back to Attendance</a></p></div>",staff=staff,distance=distance)
    with connect() as con:
        t=now();day=t.date().isoformat();stamp=t.strftime("%I:%M:%S %p")
        week_off=con.execute("SELECT id FROM week_offs WHERE staff_id=? AND week_off_date=?",(staff["id"],day)).fetchone()
        leave=con.execute("SELECT id FROM leaves WHERE staff_id=? AND leave_date=?",(staff["id"],day)).fetchone()
        if week_off:
            status="Week Off";detail="Admin has marked today as your Week Off. Attendance check-in is not required."
        elif leave:
            status="Leave recorded";detail="Your attendance is marked as leave today."
        else:
            record=con.execute("SELECT * FROM attendance WHERE staff_id=? AND attendance_date=?",(staff["id"],day)).fetchone()
            if action=="checkin":
                if record is None:
                    con.execute("INSERT INTO attendance(staff_id,attendance_date,check_in,duty_type) VALUES(?,?,?,?)",(staff["id"],day,stamp,duty_type))
                    con.execute("""INSERT INTO attendance_locations(staff_id,attendance_date,check_in_lat,check_in_lon,check_in_accuracy)
                      VALUES(?,?,?,?,?) ON CONFLICT(staff_id,attendance_date) DO UPDATE SET
                      check_in_lat=excluded.check_in_lat,check_in_lon=excluded.check_in_lon,check_in_accuracy=excluded.check_in_accuracy""",
                      (staff["id"],day,lat,lon,accuracy))
                    status="Check-in recorded";detail=f"Your {duty_type} attendance is saved. Your {duty_hours:g}-hour duty timer has started."
                else:
                    status="Check-in already recorded";detail="Today's check-in is already saved."
            else:
                if not record or not record["check_in"] or record["check_out"]:
                    status="Check-Out unavailable";detail="There is no open check-in available to check out."
                else:
                    checkin_at=datetime.strptime(day+" "+record["check_in"],"%Y-%m-%d %I:%M:%S %p").replace(tzinfo=TZ)
                    required_hours=4.5 if record["duty_type"]=="Half Day" else 9
                    eligible_at=checkin_at+timedelta(hours=required_hours)
                    if t<eligible_at:
                        remaining=max(0,int((eligible_at-t).total_seconds()))
                        status="Check-Out not available yet"
                        detail=f"Complete {required_hours:g} hours of duty. Please wait {remaining//3600}h {(remaining%3600)//60}m."
                    else:
                        con.execute("UPDATE attendance SET check_out=? WHERE id=? AND check_out IS NULL",(stamp,record["id"]))
                        con.execute("""INSERT INTO attendance_locations(staff_id,attendance_date,check_out_lat,check_out_lon,check_out_accuracy)
                          VALUES(?,?,?,?,?) ON CONFLICT(staff_id,attendance_date) DO UPDATE SET
                          check_out_lat=excluded.check_out_lat,check_out_lon=excluded.check_out_lon,check_out_accuracy=excluded.check_out_accuracy""",
                          (staff["id"],day,lat,lon,accuracy))
                        status="Check-Out recorded";detail="Your manual Check-Out has been saved."
    return page(status,"""
    <div class="card" style="max-width:520px;text-align:center">
      <h2>{{status}}</h2><h3>{{staff.name}}</h3><p>{{staff.staff_code}} · {{staff.department}}</p>
      <p>{{detail}}</p><div class="stat">{{stamp}}</div>
      <p class="muted">{{day}} · India time · Distance from office: {{distance|round|int}} metres</p>
      <p><a class="btn" href="{{url_for('employee_portal')}}">View Attendance / Check-Out</a></p>
      <p><a href="{{url_for('employee_logout')}}">Logout</a></p>
    </div>
    """,staff=staff,status=status,detail=detail,stamp=stamp,day=day,distance=distance)


@app.route("/attendance/portal")
def employee_portal():
    staff_id=session.get("staff_id")
    if not staff_id:
        return redirect(url_for("employee_attendance"))
    day=now().date().isoformat()
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
        record=con.execute("SELECT * FROM attendance WHERE staff_id=? AND attendance_date=?",(staff_id,day)).fetchone()
        my_leave_requests=con.execute("SELECT leave_date,COALESCE(to_date,leave_date) AS to_date,reason,status,requested_at,reviewed_at FROM leave_requests WHERE staff_id=? ORDER BY requested_at DESC LIMIT 10",(staff_id,)).fetchall()
    if not staff:
        session.clear()
        return redirect(url_for("employee_attendance"))
    if not record or not record["check_in"]:
        return page("Select Duty Type","""
        <div class="card" style="max-width:520px">
          <h3>{{staff.name}} — {{staff.staff_code}}</h3>
          {% if my_leave_requests and my_leave_requests|selectattr('status','equalto','Pending')|list %}<script>setTimeout(function(){window.location.reload();},30000);</script>{% endif %}
          <div class="card" style="text-align:left"><h3>My Leave Request Status</h3>{% if my_leave_requests %}<div class="table-wrap"><table><tr><th>Leave Period</th><th>Reason</th><th>Status</th><th>Reviewed</th></tr>{% for lr in my_leave_requests %}<tr><td>{{lr.leave_date}} to {{lr.to_date}}</td><td>{{lr.reason}}</td><td><strong>{{lr.status}}</strong></td><td>{{lr.reviewed_at or '—'}}</td></tr>{% endfor %}</table></div>{% else %}<p class="muted">No leave requests submitted yet.</p>{% endif %}</div>
      <div class="card" style="text-align:left"><h3>Apply for Leave</h3><p class="muted">Request Ram's approval. Leave dashboard par approval ke baad hi mark hogi.</p><form method="post" action="{{url_for('staff_leave_request')}}"><label>From Date</label><input type="date" name="from_date" min="{{today}}" required><label>To Date</label><input type="date" name="to_date" min="{{today}}" required><p class="muted" style="margin-top:-8px">Select the complete leave period. Total days will be calculated automatically.</p><label>Reason</label><textarea name="reason" required placeholder="Enter leave reason"></textarea><button type="submit">Submit Leave Request</button></form></div>
          <div class="card" style="text-align:left"><h3>Add Week Off</h3><p class="muted">Week Off directly add hoga aur dashboard par show hoga.</p><form method="post" action="{{url_for('staff_add_week_off')}}"><label>Week Off Date</label><input type="date" name="week_off_date" min="{{today}}" required><label>Reason (optional)</label><input name="reason" placeholder="Reason"><button type="submit">Add Week Off</button></form></div>
          <p class="muted">Check-In se pehle apni duty select karein. Check-Out selected duty time complete hone ke baad hi enable hoga.</p>
          <form method="get" action="{{url_for('employee_location')}}">
            <input type="hidden" name="action" value="checkin">
            <label for="duty_type">Duty Type</label>
            <select id="duty_type" name="duty_type" required>
              <option value="Full Day">Full Day — 9 Hours</option>
              <option value="Half Day">Half Day — 4.5 Hours</option>
            </select>
            <button type="submit">Continue to Check-In</button>
          </form>
          <p><a href="{{url_for('employee_logout')}}">Logout</a></p>
        </div>""",staff=staff,today=day,my_leave_requests=my_leave_requests)
    checkin_at=datetime.strptime(day+" "+record["check_in"],"%Y-%m-%d %I:%M:%S %p").replace(tzinfo=TZ)
    duty_type=record["duty_type"] if record["duty_type"] in ("Full Day","Half Day") else "Full Day"
    duty_hours=4.5 if duty_type=="Half Day" else 9
    eligible_at=checkin_at+timedelta(hours=duty_hours)
    remaining=max(0,int((eligible_at-now()).total_seconds()))
    checkout_ready=remaining==0 and not record["check_out"]
    return page("My Staff Attendance","""
    <div class="card" style="max-width:560px;text-align:center">
      <h3>{{staff.name}} — {{staff.staff_code}}</h3>
      <p class="muted">{{staff.department}} · {{day}} · India time</p>
      {% if my_leave_requests and my_leave_requests|selectattr('status','equalto','Pending')|list %}<script>setTimeout(function(){window.location.reload();},30000);</script>{% endif %}
      <div class="card" style="text-align:left"><h3>My Leave Request Status</h3>
        {% if my_leave_requests %}<div class="table-wrap"><table><tr><th>Leave Period</th><th>Reason</th><th>Status</th><th>Reviewed</th></tr>
        {% for lr in my_leave_requests %}<tr><td>{{lr.leave_date}} to {{lr.to_date}}</td><td>{{lr.reason}}</td>
        <td><strong class="status {{'present' if lr.status=='Approved' else ('absent' if lr.status=='Rejected' else '')}}">{{lr.status}}</strong></td>
        <td>{{lr.reviewed_at or '—'}}</td></tr>{% endfor %}</table></div>
        {% else %}<p class="muted">No leave requests submitted yet.</p>{% endif %}
      </div>
      <div class="grid">
        <div class="card"><small>Check-In Time</small><div class="stat">{{record.check_in}}</div></div>
        <div class="card"><small>Duty Type / Required Duty</small><div class="stat">{{duty_type}}</div><strong>{{'04:30:00' if duty_type=='Half Day' else '09:00:00'}}</strong></div>
      </div>
      {% if record.check_out %}
        <h3 class="status present">Check-Out Completed</h3>
        <p>Check-Out Time: <strong>{{record.check_out}}</strong></p>
      {% else %}
        <h3 id="duty-state">{% if checkout_ready %}Duty completed — Check-Out is available{% else %}{{duty_type}} duty in progress{% endif %}</h3>
        <div class="stat" id="duty-countdown" data-remaining="{{remaining}}">{{'%02d'|format(remaining//3600)}}:{{'%02d'|format((remaining%3600)//60)}}:{{'%02d'|format(remaining%60)}}</div>
        <p class="muted" id="duty-message">{% if checkout_ready %}You can now manually check out after office location verification.{% else %}Check-Out will become available after {{'4.5' if duty_type=='Half Day' else '9'}} hours from your Check-In time.{% endif %}</p>
        <a id="checkout-button" class="btn" href="{{url_for('employee_location',action='checkout')}}" {% if not checkout_ready %}style="pointer-events:none;opacity:.45" aria-disabled="true"{% endif %}>Verify Location &amp; Check Out</a>
        <script>
        let remaining=Number(document.getElementById('duty-countdown').dataset.remaining);
        const countdown=document.getElementById('duty-countdown');
        const checkout=document.getElementById('checkout-button');
        const state=document.getElementById('duty-state');
        const message=document.getElementById('duty-message');
        function updateDutyCountdown(){
          if(remaining<=0){
            countdown.textContent='00:00:00';state.textContent='Duty completed — Check-Out is available';
            message.textContent='You can now manually check out after office location verification.';
            checkout.style.pointerEvents='auto';checkout.style.opacity='1';checkout.removeAttribute('aria-disabled');return;
          }
          const h=Math.floor(remaining/3600),m=Math.floor((remaining%3600)/60),s=remaining%60;
          countdown.textContent=[h,m,s].map(v=>String(v).padStart(2,'0')).join(':');
          remaining--;setTimeout(updateDutyCountdown,1000);
        }
        if(remaining>0)setTimeout(updateDutyCountdown,1000);
        </script>
      {% endif %}
      <div class="card" style="text-align:left"><h3>Apply for Leave</h3><p class="muted">Leave request Kalyani ko approval ke liye jayegi. Approval ke baad dashboard par Leave mark hoga.</p><form method="post" action="{{url_for('staff_leave_request')}}"><label>From Date</label><input type="date" name="from_date" min="{{today}}" required><label>To Date</label><input type="date" name="to_date" min="{{today}}" required><p class="muted" style="margin-top:-8px">Total leave days: <strong class="leave-day-count">0</strong></p><label>Reason</label><textarea name="reason" required placeholder="Enter leave reason"></textarea><button type="submit">Submit Leave Request</button></form><script>(function(){const card=document.currentScript.parentElement;const form=card.querySelector('form');const from=form.querySelector('[name=from_date]');const to=form.querySelector('[name=to_date]');const count=card.querySelector('.leave-day-count');function calc(){to.min=from.value||'{{today}}';if(to.value&&from.value&&to.value<from.value){to.value=from.value;}const n=(from.value&&to.value)?Math.floor((new Date(to.value+'T00:00:00')-new Date(from.value+'T00:00:00'))/86400000)+1:0;count.textContent=n;}from.addEventListener('change',calc);to.addEventListener('change',calc);calc();})();</script></div>
      <div class="card" style="text-align:left"><h3>Add Week Off</h3><p class="muted">Week Off directly add hoga aur dashboard par show hoga.</p><form method="post" action="{{url_for('staff_add_week_off')}}"><label>Week Off Date</label><input type="date" name="week_off_date" min="{{today}}" required><label>Reason (optional)</label><input name="reason" placeholder="Reason"><button type="submit">Add Week Off</button></form></div>
      <p><a class="btn-muted" href="{{url_for('employee_logout')}}">Logout</a></p>
    </div>
    """,staff=staff,record=record,day=day,today=day,remaining=remaining,checkout_ready=checkout_ready,duty_type=duty_type,my_leave_requests=my_leave_requests)


@app.route("/attendance/logout")
def employee_logout():
    session.pop("staff_id",None)
    return redirect(url_for("employee_attendance"))

@app.route('/staff/leave-request',methods=['POST'])
def staff_leave_request():
    staff_id=session.get('staff_id')
    if not staff_id: return redirect(url_for('employee_attendance'))
    from_value=request.form.get('from_date','').strip()
    to_value=request.form.get('to_date','').strip()
    reason=request.form.get('reason','').strip()
    def back(message): return redirect(url_for('employee_portal',leave_status=message))
    try:
        from_date=date.fromisoformat(from_value); to_date=date.fromisoformat(to_value)
        if from_date.isoformat()!=from_value or to_date.isoformat()!=to_value or from_date<now().date() or to_date<from_date:
            return back('Please select a valid From Date and To Date. To Date must be same as or after From Date.')
    except (TypeError,ValueError):
        return back('Please select valid From Date and To Date.')
    if not reason: return back('Please enter the leave reason.')
    leave_days=(to_date-from_date).days+1
    try:
        with connect() as con:
            staff=con.execute('SELECT * FROM staff WHERE id=? AND active=1',(staff_id,)).fetchone()
            if not staff:
                session.clear(); return redirect(url_for('employee_attendance'))
            day=from_date
            while day<=to_date:
                d=day.isoformat()
                pending=con.execute("SELECT id FROM leave_requests WHERE staff_id=? AND status='Pending' AND leave_date<=? AND COALESCE(to_date,leave_date)>=?",(staff_id,d,d)).fetchone()
                already=con.execute('SELECT id FROM leaves WHERE staff_id=? AND leave_date=?',(staff_id,d)).fetchone()
                weekoff=con.execute('SELECT id FROM week_offs WHERE staff_id=? AND week_off_date=?',(staff_id,d)).fetchone()
                attendance=con.execute('SELECT id FROM attendance WHERE staff_id=? AND attendance_date=?',(staff_id,d)).fetchone()
                if pending or already or weekoff or attendance:
                    return back(f'Leave dates conflict with an existing request, leave, week off or attendance on {d}. Please choose another date range.')
                day+=timedelta(days=1)
            inserted=con.execute("INSERT INTO leave_requests(staff_id,leave_date,to_date,reason,status,requested_at) VALUES(?,?,?,?,'Pending',?) RETURNING id",(staff_id,from_value,to_value,reason,now().isoformat())).fetchone()
        request_id=inserted["id"]
    except Exception:
        app.logger.exception('Leave request could not be saved')
        return back('Leave request could not be saved. Please try again or contact admin.')
    period=f"{from_value} to {to_value} ({leave_days} day(s))"
    try:
        sent=send_leave_request_email(staff,period,reason,request_id)
        if sent: return back(f'Leave request for {leave_days} day(s) submitted successfully and is pending approval. Approval email sent to kalyani@mapservices.in.')
        return back('Leave request saved successfully and is pending approval, but email settings are incomplete. Please contact admin.')
    except Exception as exc:
        app.logger.exception('Leave request email failed')
        return back(f'Leave request saved successfully, but email failed: {type(exc).__name__}. Admin should check Render Logs and Gmail API settings.')

@app.route("/hr/leave-approval/<token>",methods=["GET","POST"])
def hr_leave_calendar_approval(token):
    with connect() as con:
        row=con.execute("""SELECT lr.*,s.name,s.staff_code,s.department,s.email
          FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id
          WHERE lr.approval_token=? AND lr.status='Pending' AND lr.approval_token_used_at IS NULL""",(token,)).fetchone()
    if not row:
        return page("Leave Approval Link Unavailable","<div class='card'><h3>This approval link is invalid, already used, or the request has already been processed.</h3><p>Please contact the administrator if you need assistance.</p></div>"),404
    requested_start=date.fromisoformat(row["leave_date"])
    requested_end=date.fromisoformat(row["to_date"] or row["leave_date"])
    if request.method=="POST":
        try:
            approved_start=date.fromisoformat(request.form.get("approved_from",""))
            approved_end=date.fromisoformat(request.form.get("approved_to",""))
            if approved_start.isoformat()!=request.form.get("approved_from") or approved_end.isoformat()!=request.form.get("approved_to"):
                raise ValueError()
            if approved_start>approved_end or approved_start<requested_start or approved_end>requested_end:
                raise ValueError()
        except (TypeError,ValueError):
            flash("Please select a valid date range within the staff requested dates.")
            return redirect(url_for("hr_leave_calendar_approval",token=token))
        with connect() as con:
            current=con.execute("""SELECT lr.*,s.name,s.staff_code,s.department,s.email
              FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id
              WHERE lr.approval_token=? AND lr.status='Pending' AND lr.approval_token_used_at IS NULL""",(token,)).fetchone()
            if not current:
                abort(409,"This approval link has already been used.")
            day=approved_start
            while day<=approved_end:
                d=day.isoformat()
                weekoff=con.execute("SELECT id FROM week_offs WHERE staff_id=? AND week_off_date=?",(current["staff_id"],d)).fetchone()
                attendance=con.execute("SELECT id FROM attendance WHERE staff_id=? AND attendance_date=?",(current["staff_id"],d)).fetchone()
                if weekoff or attendance:
                    flash(f"Cannot approve: {d} already has a Week Off or attendance record. No leave dates were changed.")
                    return redirect(url_for("hr_leave_calendar_approval",token=token))
                day+=timedelta(days=1)
            day=approved_start
            while day<=approved_end:
                con.execute("INSERT INTO leaves(staff_id,leave_date,reason) VALUES(?,?,?) ON CONFLICT(staff_id,leave_date) DO UPDATE SET reason=excluded.reason",(current["staff_id"],day.isoformat(),current["reason"]))
                day+=timedelta(days=1)
            con.execute("""UPDATE leave_requests SET status='Approved',reviewed_at=?,reviewer=?,approval_token_used_at=?
              WHERE id=? AND status='Pending' AND approval_token_used_at IS NULL""",
              (now().isoformat(),"HR Calendar Approval",now().isoformat(),current["id"]))
        days=(approved_end-approved_start).days+1
        period=f"{approved_start.strftime('%d-%m-%Y')} to {approved_end.strftime('%d-%m-%Y')} ({days} day(s))"
        try:
            sent=send_leave_decision_email(dict(current),period,current["reason"],"Approved")
            notice="Approved successfully. The selected dates are now marked as Leave in attendance."
            if not sent:
                notice+=" Staff email notification could not be sent; please check staff email and Gmail settings."
        except Exception:
            app.logger.exception("HR calendar leave approval notification failed")
            notice="Approved successfully and attendance updated, but the staff email notification failed."
        return page("Leave Approved",f"<div class='card'><h3>{html_escape(notice)}</h3><p>Approved dates: <strong>{html_escape(period)}</strong></p><p>Only these {days} selected day(s) have been marked as Leave.</p></div>")
    return page("Select Approved Leave Dates","""
      <div class="card" style="max-width:650px">
        <h3>Staff Leave Request</h3>
        <p><strong>Staff:</strong> {{row.name}} ({{row.staff_code}})</p>
        <p><strong>Department:</strong> {{row.department}}</p>
        <p><strong>Requested dates:</strong> {{requested_start.strftime('%d-%m-%Y')}} to {{requested_end.strftime('%d-%m-%Y')}}</p>
        <p><strong>Reason:</strong> {{row.reason}}</p>
        <div class="msg">Select the exact dates you are approving. Only these selected dates will be marked as Leave in attendance.</div>
        <form method="post" id="hr-approval-form">
          <label for="approved-from">Approved From Date</label>
          <input id="approved-from" type="date" name="approved_from" min="{{requested_start.isoformat()}}" max="{{requested_end.isoformat()}}" value="{{requested_start.isoformat()}}" required>
          <label for="approved-to">Approved To Date</label>
          <input id="approved-to" type="date" name="approved_to" min="{{requested_start.isoformat()}}" max="{{requested_end.isoformat()}}" value="{{requested_end.isoformat()}}" required>
          <p id="approval-date-error" class="muted" aria-live="polite"></p>
          <button type="submit">Approve Selected Leave Dates</button>
        </form>
      </div>
      <script>
      const fromInput=document.getElementById('approved-from');
      const toInput=document.getElementById('approved-to');
      const errorBox=document.getElementById('approval-date-error');
      fromInput.addEventListener('change',()=>{toInput.min=fromInput.value;if(toInput.value<fromInput.value)toInput.value=fromInput.value;});
      document.getElementById('hr-approval-form').addEventListener('submit',e=>{
        if(!fromInput.value||!toInput.value||fromInput.value>toInput.value){
          e.preventDefault();errorBox.textContent='Please select a valid approved date range.';return;
        }
        if(fromInput.value<fromInput.min||toInput.value>toInput.max){
          e.preventDefault();errorBox.textContent='Approved dates must be within the staff requested dates.';
        }
      });
      </script>
    """,row=row,requested_start=requested_start,requested_end=requested_end)


@app.route('/staff/week-off',methods=['POST'])
def staff_add_week_off():
    staff_id=session.get('staff_id')
    if not staff_id: return redirect(url_for('employee_attendance'))
    week_off_date=request.form.get('week_off_date','').strip()
    reason=request.form.get('reason','').strip()
    try:
        parsed=date.fromisoformat(week_off_date)
        if parsed.isoformat()!=week_off_date or parsed<now().date(): raise ValueError()
    except (TypeError,ValueError):
        flash('Please select today or a future Week Off date.')
        return redirect(url_for('employee_portal'))
    with connect() as con:
        existing=con.execute('SELECT id FROM leaves WHERE staff_id=? AND leave_date=?',(staff_id,week_off_date)).fetchone()
        if existing:
            flash('Leave is already marked for this date. Contact admin to change it.')
            return redirect(url_for('employee_portal'))
        con.execute('INSERT INTO week_offs(staff_id,week_off_date,reason) VALUES(?,?,?) ON CONFLICT(staff_id,week_off_date) DO UPDATE SET reason=excluded.reason',(staff_id,week_off_date,reason))
    flash('Week Off added successfully.')
    return redirect(url_for('employee_portal'))


@app.route("/admin/leave-request/<int:request_id>/delete-test",methods=["POST"])
@admin_required
def delete_test_leave_request(request_id):
    # Deliberately restricted to the explicitly identified test request.
    if request_id != 10:
        abort(404)
    with connect() as con:
        row=con.execute("""SELECT lr.*,s.staff_code,s.name
          FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id
          WHERE lr.id=?""",(request_id,)).fetchone()
        if not row or row["staff_code"] != "MAP3111":
            abort(404)
        start_date=row["leave_date"]
        end_date=row.get("to_date") or start_date
        # Leave rows do not carry a request ID, so remove only matching
        # staff/date/reason entries within this test request's requested period.
        con.execute("""DELETE FROM leaves
          WHERE staff_id=? AND leave_date>=? AND leave_date<=? AND reason=?""",
          (row["staff_id"],start_date,end_date,row["reason"]))
        removed=con.execute("SELECT changes() AS n").fetchone()["n"] if not DATABASE_URL else None
        if DATABASE_URL:
            # psycopg rowcount is available from the DELETE cursor.
            pass
        con.execute("DELETE FROM leave_requests WHERE id=? AND staff_id=?",(request_id,row["staff_id"]))
    flash("Test leave request #10 and its matching approved Leave entries were deleted.")
    return redirect(url_for("dashboard",tab="leave"))

@app.route('/admin/leave-request/<int:request_id>',methods=['POST'])
@admin_required
def review_leave_request(request_id):
    decision=request.form.get('decision','')
    if decision not in ('Approved','Rejected'): abort(400)
    with connect() as con:
        row=con.execute("SELECT lr.*,s.name,s.staff_code,s.department,s.email FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id WHERE lr.id=? AND lr.status='Pending'",(request_id,)).fetchone()
        if not row: abort(404)
        start_date=date.fromisoformat(row['leave_date'])
        end_date=date.fromisoformat(row.get('to_date') or row['leave_date'])
        if decision=='Approved':
            day=start_date
            while day<=end_date:
                d=day.isoformat()
                conflict=con.execute('SELECT id FROM week_offs WHERE staff_id=? AND week_off_date=?',(row['staff_id'],d)).fetchone()
                attendance=con.execute('SELECT id FROM attendance WHERE staff_id=? AND attendance_date=?',(row['staff_id'],d)).fetchone()
                if conflict or attendance:
                    flash(f'Cannot approve: {d} already has a Week Off or attendance record. Resolve the conflict first.')
                    return redirect(url_for('dashboard'))
                day+=timedelta(days=1)
            day=start_date
            while day<=end_date:
                con.execute('INSERT INTO leaves(staff_id,leave_date,reason) VALUES(?,?,?) ON CONFLICT(staff_id,leave_date) DO UPDATE SET reason=excluded.reason',(row['staff_id'],day.isoformat(),row['reason']))
                day+=timedelta(days=1)
        con.execute('UPDATE leave_requests SET status=?,reviewed_at=?,reviewer=? WHERE id=?',(decision,now().isoformat(),ADMIN_USERNAME,request_id))
    days=(end_date-start_date).days+1
    period=f"{start_date.isoformat()} to {end_date.isoformat()} ({days} day(s))"
    try:
        sent=send_leave_decision_email(row,period,row['reason'],decision)
        if sent: flash(f'Leave request {decision.lower()} for {days} day(s). Email notification sent to staff.')
        else: flash('Leave decision saved, but staff email was not sent. Check staff email and Gmail API settings.')
    except Exception:
        app.logger.exception('Leave decision email failed')
        flash('Leave decision saved, but staff email could not be sent. Check Gmail API settings.')
    return redirect(url_for('dashboard',date=row['leave_date']))


def gmail_decode_message_part(part):
    data=(part.get("body") or {}).get("data")
    if data:
        try:
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8","replace")
        except Exception:
            return ""
    return "".join(gmail_decode_message_part(p) for p in (part.get("parts") or []))

def parse_hr_approved_range(reply_text, requested_start, requested_end):
    # If HR only replies APPROVED, approve the complete requested range.
    lines=[line.strip() for line in reply_text.splitlines() if line.strip()]
    first=lines[0].upper() if lines else ""
    if first != "APPROVED":
        return None
    from_match=re.search(r"^APPROVED\\s+FROM\\s*:\\s*(\\d{2}-\\d{2}-\\d{4}|\\d{4}-\\d{2}-\\d{2})\\s*$", reply_text, re.I|re.M)
    to_match=re.search(r"^APPROVED\\s+TO\\s*:\\s*(\\d{2}-\\d{2}-\\d{4}|\\d{4}-\\d{2}-\\d{2})\\s*$", reply_text, re.I|re.M)
    if not from_match and not to_match:
        return (requested_start, requested_end)
    if not from_match or not to_match:
        raise ValueError("HR partial approval must include both APPROVED FROM and APPROVED TO dates.")
    def parse_date(value):
        value=value.strip()
        for fmt in ("%d-%m-%Y","%Y-%m-%d"):
            try:
                return datetime.strptime(value,fmt).date()
            except ValueError:
                pass
        raise ValueError("Invalid date in HR partial approval.")
    approved_start=parse_date(from_match.group(1))
    approved_end=parse_date(to_match.group(1))
    if approved_start>approved_end:
        raise ValueError("HR approved FROM date is after TO date.")
    if approved_start<requested_start or approved_end>requested_end:
        raise ValueError("HR approved dates must be within the staff requested leave dates.")
    return (approved_start,approved_end)


def sync_leave_email_replies():
    access_token=gmail_access_token()
    headers={"Authorization":f"Bearer {access_token}"}
    processed=0
    with connect() as con:
        pending=con.execute("""SELECT lr.*,s.name,s.staff_code,s.department,s.email
          FROM leave_requests lr JOIN staff s ON s.id=lr.staff_id
          WHERE lr.status='Pending' AND lr.gmail_thread_id IS NOT NULL""").fetchall()
    for row in pending:
        with connect() as con:
            thread=gmail_api_request(
                "https://gmail.googleapis.com/gmail/v1/users/me/threads/"+urllib.parse.quote(str(row["gmail_thread_id"]),safe="")+"?format=full",
                headers=headers,method="GET")
            messages=thread.get("messages",[])
            messages.sort(key=lambda m:int(m.get("internalDate","0")))
            decision=None
            reply_text=""
            hr_email=os.environ.get("GMAIL_FROM_EMAIL","kalyani@mapservices.in").strip().lower()
            for msg in messages[1:]:
                msg_headers={h.get("name","").lower():h.get("value","") for h in (msg.get("payload") or {}).get("headers",[])}
                if hr_email not in msg_headers.get("from","").lower():
                    continue
                text_body=gmail_decode_message_part(msg.get("payload") or {})
                first=next((line.strip().upper() for line in text_body.splitlines() if line.strip()),"")
                if first in ("APPROVED","REJECTED"):
                    decision="Approved" if first=="APPROVED" else "Rejected"
                    reply_text=text_body
            if not decision:
                continue
            requested_start=date.fromisoformat(row["leave_date"])
            requested_end=date.fromisoformat(row["to_date"] or row["leave_date"])
            start_date,end_date=requested_start,requested_end
            if decision=="Approved":
                try:
                    approved_range=parse_hr_approved_range(reply_text,requested_start,requested_end)
                except ValueError as exc:
                    app.logger.warning("Email approval for request %s ignored: %s",row["id"],exc)
                    continue
                start_date,end_date=approved_range
                day=start_date
                conflict_date=None
                while day<=end_date:
                    d=day.isoformat()
                    conflict=con.execute("SELECT id FROM week_offs WHERE staff_id=? AND week_off_date=?",(row["staff_id"],d)).fetchone()
                    attendance=con.execute("SELECT id FROM attendance WHERE staff_id=? AND attendance_date=?",(row["staff_id"],d)).fetchone()
                    if conflict or attendance:
                        conflict_date=d
                        break
                    day+=timedelta(days=1)
                if conflict_date:
                    app.logger.warning("Email approval for request %s skipped: date conflict %s",row["id"],conflict_date)
                    continue
                day=start_date
                while day<=end_date:
                    con.execute("INSERT INTO leaves(staff_id,leave_date,reason) VALUES(?,?,?) ON CONFLICT(staff_id,leave_date) DO UPDATE SET reason=excluded.reason",(row["staff_id"],day.isoformat(),row["reason"]))
                    day+=timedelta(days=1)
            con.execute("UPDATE leave_requests SET status=?,reviewed_at=?,reviewer=? WHERE id=? AND status='Pending'",
                        (decision,now().isoformat(),"Email Reply - HR",row["id"]))
            days=(end_date-start_date).days+1
            period=f"{start_date.strftime('%d-%m-%Y')} to {end_date.strftime('%d-%m-%Y')} ({days} day(s))"
            try:
                staff_data=dict(row)
                email_sent=send_leave_decision_email(staff_data,period,staff_data.get("reason",""),decision)
                if not email_sent:
                    app.logger.error("Staff decision email was not sent for request %s; staff email may be missing",row["id"])
                else:
                    app.logger.info("Staff decision email sent for request %s to %s",row["id"],staff_data.get("email",""))
            except Exception:
                app.logger.exception("Staff decision email failed for request %s",row["id"])
            processed+=1
    return processed

@app.route("/admin/sync-leave-replies",methods=["POST"])
@admin_required
def admin_sync_leave_replies():
    try:
        count=sync_leave_email_replies()
        flash(f"Email reply sync completed. {count} leave request(s) updated.")
    except Exception:
        app.logger.exception("Leave reply sync failed")
        flash("Could not read HR email replies. Reconnect Gmail with new permissions and check Render Logs.")
    return redirect(url_for("dashboard",tab="leave"))

@app.route("/tasks/sync-leave-replies")
def scheduled_sync_leave_replies():
    token=os.environ.get("LEAVE_REPLY_SYNC_TOKEN","").strip()
    supplied=request.args.get("token","")
    if not token or not secrets.compare_digest(token,supplied):
        abort(403)
    try:
        count=sync_leave_email_replies()
        return {"ok":True,"updated":count}
    except Exception:
        app.logger.exception("Scheduled leave reply sync failed")
        return {"ok":False,"error":"Gmail sync failed"},500

@app.route("/week-off/mark",methods=["POST"])
@admin_required
def mark_week_off():
    staff_id=request.form.get("staff_id","")
    week_off_date=valid_day(request.form.get("week_off_date"))
    reason=request.form.get("reason","").strip()
    with connect() as con:
        exists=con.execute("SELECT id FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
        if not exists:
            abort(404)
        con.execute("DELETE FROM leaves WHERE staff_id=? AND leave_date=?",(staff_id,week_off_date))
        con.execute("INSERT INTO week_offs(staff_id,week_off_date,reason) VALUES(?,?,?) ON CONFLICT(staff_id,week_off_date) DO UPDATE SET reason=excluded.reason",(staff_id,week_off_date,reason))
    flash("Week Off marked for the selected date.")
    return redirect(url_for("dashboard",date=week_off_date))

@app.route("/week-off/remove",methods=["POST"])
@admin_required
def remove_week_off():
    staff_id=request.form.get("staff_id","")
    week_off_date=valid_day(request.form.get("week_off_date"))
    with connect() as con:
        con.execute("DELETE FROM week_offs WHERE staff_id=? AND week_off_date=?",(staff_id,week_off_date))
    flash("Week Off removed. Attendance status has been recalculated.")
    return redirect(url_for("dashboard",date=week_off_date))


@app.route("/leave/mark",methods=["POST"])
@admin_required
def mark_leave():
    staff_id=request.form.get("staff_id","")
    leave_date=valid_day(request.form.get("leave_date"))
    reason=request.form.get("reason","").strip()
    with connect() as con:
        exists=con.execute("SELECT id FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
        if not exists:
            abort(404)
        con.execute("INSERT OR REPLACE INTO leaves(staff_id,leave_date,reason) VALUES(?,?,?)",(staff_id,leave_date,reason))
    flash("Leave marked for the selected date.")
    return redirect(url_for("dashboard",date=leave_date))

@app.route("/leave/remove",methods=["POST"])
@admin_required
def remove_leave():
    staff_id=request.form.get("staff_id","")
    leave_date=valid_day(request.form.get("leave_date"))
    with connect() as con:
        con.execute("DELETE FROM leaves WHERE staff_id=? AND leave_date=?",(staff_id,leave_date))
    flash("Leave removed. Attendance status has been recalculated.")
    return redirect(url_for("dashboard",date=leave_date))

@app.route("/staff/<int:staff_id>/qr")
@admin_required
def staff_qr(staff_id):
    with connect() as con:
        s=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
    if not s: abort(404)
    base=PUBLIC_BASE_URL or request.url_root.rstrip("/")
    target=base + url_for("scan",token=s["qr_token"])
    qr=qrcode.QRCode(box_size=10,border=4); qr.add_data(target); qr.make(fit=True)
    img=qr.make_image(fill_color="black",back_color="white")
    out=io.BytesIO(); img.save(out,format="PNG"); out.seek(0)
    if request.args.get("download")=="1":
        return send_file(out,mimetype="image/png",as_attachment=True,download_name=f"{s['staff_code']}-QR.png")
    return page("Staff QR Code","""
    <div class="card" style="max-width:500px;text-align:center"><h3>{{s.name}} — {{s.staff_code}}</h3>
    <p>{{s.department}}</p><img src="{{url_for('staff_qr',staff_id=s.id,download=1)}}" style="width:280px;max-width:100%" alt="Staff QR">
    <p>Print this QR and issue it to the correct staff member.</p>
    <a class="btn" href="{{url_for('staff_qr',staff_id=s.id,download=1)}}">Download QR PNG</a>
    <button onclick="window.print()">Print</button><p class="muted">QR link: {{target}}</p></div>""",s=s,target=target)

@app.route("/scan/<token>",methods=["GET","POST"])
def scan(token):
    # Legacy individual QR codes must not bypass the new employee login.
    return redirect(url_for("employee_attendance"))

@app.route("/reports/today.csv")
@admin_required
def export_csv():
    day=valid_day(request.args.get("date") or now().date().isoformat())
    with connect() as con:
        rows=con.execute("""SELECT s.staff_code,s.name,s.department,a.check_in,a.check_out,l.id AS leave_id,w.id AS week_off_id
          FROM staff s
          LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          LEFT JOIN leaves l ON l.staff_id=s.id AND l.leave_date=?
          LEFT JOIN week_offs w ON w.staff_id=s.id AND w.week_off_date=?
          WHERE s.active=1 ORDER BY s.name""",(day,day,day)).fetchall()
    out=io.StringIO(); writer=csv.writer(out)
    writer.writerow(["Staff ID","Name","Department","Date","Check-in","Check-out","Status"])
    for r in rows:
        status="Week Off" if r["week_off_id"] else ("Leave" if r["leave_id"] else ("Present" if r["check_in"] else "Absent"))
        writer.writerow([r["staff_code"],r["name"],r["department"],day,r["check_in"] or "",r["check_out"] or "",status])
    response=make_response("\ufeff"+out.getvalue())
    response.headers["Content-Type"]="text/csv; charset=utf-8"
    response.headers["Content-Disposition"]=f"attachment; filename=attendance-{day}.csv"
    return response


@app.route("/reports/staff.csv")
@admin_required
def export_staff_csv():
    staff_id=request.args.get("staff_id","").strip()
    from_raw=request.args.get("from_date","").strip()
    to_raw=request.args.get("to_date","").strip()
    try:
        from_day=date.fromisoformat(from_raw)
        to_day=date.fromisoformat(to_raw)
        if from_day.isoformat()!=from_raw or to_day.isoformat()!=to_raw:
            raise ValueError()
    except (TypeError,ValueError):
        flash("Please select valid From Date and To Date.")
        return redirect(url_for("dashboard"))
    if from_day>to_day:
        flash("From Date cannot be later than To Date.")
        return redirect(url_for("dashboard"))
    try:
        staff_id_int=int(staff_id)
    except (TypeError,ValueError):
        flash("Please select a staff member.")
        return redirect(url_for("dashboard"))
    with connect() as con:
        staff=con.execute("SELECT id,staff_code,name,department FROM staff WHERE id=? AND active=1",(staff_id_int,)).fetchone()
        if not staff:
            abort(404)
        records=con.execute("""SELECT attendance_date,check_in
          FROM attendance WHERE staff_id=? AND attendance_date>=? AND attendance_date<=?
          ORDER BY attendance_date""",(staff_id_int,from_day.isoformat(),to_day.isoformat())).fetchall()
        leaves=con.execute("""SELECT leave_date FROM leaves
          WHERE staff_id=? AND leave_date>=? AND leave_date<=?""",
          (staff_id_int,from_day.isoformat(),to_day.isoformat())).fetchall()
        week_off_rows=con.execute("""SELECT week_off_date FROM week_offs
          WHERE staff_id=? AND week_off_date>=? AND week_off_date<=?""",
          (staff_id_int,from_day.isoformat(),to_day.isoformat())).fetchall()
    by_date={r["attendance_date"]:r for r in records}
    leave_dates={r["leave_date"] for r in leaves}
    week_off_dates={r["week_off_date"] for r in week_off_rows}
    out=io.StringIO()
    writer=csv.writer(out)
    # One employee per row; each selected date is a separate chronological column.
    date_columns=[]
    current=from_day
    while current<=to_day:
        date_columns.append(current)
        current+=timedelta(days=1)
    writer.writerow(["Staff Name","MAP ID"]+[d.strftime("%d-%m-%Y") for d in date_columns])
    attendance_values=[]
    for day_date in date_columns:
        day=day_date.isoformat()
        record=by_date.get(day)
        attendance_values.append("Week Off" if day in week_off_dates else ("Leave" if day in leave_dates else ("Present" if record and record["check_in"] else "Absent")))
    writer.writerow([staff["name"],staff["staff_code"]]+attendance_values)
    response=make_response("\\ufeff"+out.getvalue())
    response.headers["Content-Type"]="text/csv; charset=utf-8"
    response.headers["Content-Disposition"]=f"attachment; filename=attendance-{staff['staff_code']}-{from_day.isoformat()}-to-{to_day.isoformat()}.csv"
    return response

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
