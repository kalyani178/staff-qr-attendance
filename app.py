import os, io, csv, sqlite3, secrets, math, hashlib, hmac, base64, urllib.request, urllib.parse, json
from datetime import datetime, date
from zoneinfo import ZoneInfo
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

import qrcode
from flask import Flask, request, redirect, url_for, session, flash, send_file, make_response, abort, render_template_string

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-before-deploy")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("DB_PATH", "instance/attendance.db")
if not DATABASE_URL:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
TZ = ZoneInfo("Asia/Kolkata")
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

STYLE = """
<style>
*{box-sizing:border-box}body{font-family:Arial,sans-serif;background:#f4f6fb;margin:0;color:#202638}
header{background:#172554;color:white;padding:17px 5%;display:flex;justify-content:space-between;align-items:center}
header a{color:white;margin-left:14px;text-decoration:none}.wrap{max-width:1200px;margin:28px auto;padding:0 16px}
.card{background:white;border-radius:12px;padding:22px;margin:14px 0;box-shadow:0 3px 14px #17255412}
input,button{padding:11px;border:1px solid #ccd2df;border-radius:7px;font-size:15px}
input{width:100%;margin:6px 0 14px}button,.btn{background:#1d4ed8;color:white;border:0;padding:10px 14px;border-radius:7px;cursor:pointer;text-decoration:none;display:inline-block}
.btn-danger{background:#b91c1c}.btn-muted{background:#475569}
table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:11px;border-bottom:1px solid #e7eaf0}
small,.muted{color:#64748b}.msg{padding:12px;background:#e0f2fe;border-radius:8px;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.stat{font-size:27px;font-weight:bold;color:#1d4ed8}
.status{font-weight:bold}.present{color:#15803d}.absent{color:#b91c1c}.leave{color:#b45309}
.inline{display:flex;gap:6px;align-items:center;flex-wrap:wrap}.inline input{width:auto;min-width:120px;margin:0}
@media(max-width:700px){.table-wrap{overflow-x:auto}table{min-width:760px}th,td{padding:7px;font-size:13px}}
</style>
"""
class PostgresCompat:
    def __init__(self, raw):
        self.raw=raw
    def __enter__(self):
        self.raw.__enter__()
        return self
    def __exit__(self, exc_type, exc, tb):
        return self.raw.__exit__(exc_type, exc, tb)
    def execute(self, sql, params=()):
        return self.raw.execute(sql.replace("?", "%s"), params)

def connect():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        dsn=DATABASE_URL.replace("postgres://", "postgresql://", 1)
        if "sslmode=" not in dsn:
            dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
        return PostgresCompat(psycopg.connect(dsn, row_factory=dict_row))
    con=sqlite3.connect(DB_PATH)
    con.row_factory=sqlite3.Row
    return con

def init_db():
    pg=bool(DATABASE_URL)
    id_type="BIGSERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    fk_type="BIGINT" if pg else "INTEGER"
    with connect() as con:
        con.execute(f"""CREATE TABLE IF NOT EXISTS staff(
          id {id_type}, staff_code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL, department TEXT NOT NULL, phone TEXT,
          qr_token TEXT UNIQUE NOT NULL, password_hash TEXT, active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL)""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS attendance(
          id {id_type}, staff_id {fk_type} NOT NULL,
          attendance_date TEXT NOT NULL, check_in TEXT, check_out TEXT,
          UNIQUE(staff_id,attendance_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS leaves(
          id {id_type}, staff_id {fk_type} NOT NULL,
          leave_date TEXT NOT NULL, reason TEXT DEFAULT '',
          UNIQUE(staff_id,leave_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS app_settings(
          setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS attendance_locations(
          id {id_type}, staff_id {fk_type} NOT NULL,
          attendance_date TEXT NOT NULL, check_in_lat REAL, check_in_lon REAL,
          check_in_accuracy REAL, check_out_lat REAL, check_out_lon REAL,
          check_out_accuracy REAL, FOREIGN KEY(staff_id) REFERENCES staff(id),
          UNIQUE(staff_id,attendance_date))""")
        con.execute(f"""CREATE TABLE IF NOT EXISTS password_reset_otps(
          staff_id {fk_type} PRIMARY KEY, otp_hash TEXT NOT NULL, expires_at TEXT NOT NULL,
          attempts INTEGER NOT NULL DEFAULT 0, last_sent_at TEXT NOT NULL,
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        if pg:
            columns={row["column_name"] for row in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='staff'").fetchall()}
        else:
            columns={row["name"] for row in con.execute("PRAGMA table_info(staff)").fetchall()}
        if "password_hash" not in columns:
            con.execute("ALTER TABLE staff ADD COLUMN password_hash TEXT")
        con.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('office_lat','18.423698') ON CONFLICT(setting_key) DO NOTHING")
        con.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('office_lon','73.903665') ON CONFLICT(setting_key) DO NOTHING")
