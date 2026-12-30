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
DB_PATH = os.environ.get("DB_PATH", "instance/attendance.db")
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
def connect():
    con=sqlite3.connect(DB_PATH)
    con.row_factory=sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS staff(
          id INTEGER PRIMARY KEY AUTOINCREMENT, staff_code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL, department TEXT NOT NULL, phone TEXT,
          qr_token TEXT UNIQUE NOT NULL, password_hash TEXT, active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS attendance(
          id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER NOT NULL,
          attendance_date TEXT NOT NULL, check_in TEXT, check_out TEXT,
          UNIQUE(staff_id,attendance_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS leaves(
          id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER NOT NULL,
          leave_date TEXT NOT NULL, reason TEXT DEFAULT '',
          UNIQUE(staff_id,leave_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS app_settings(
          setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS attendance_locations(
          id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER NOT NULL,
          attendance_date TEXT NOT NULL, check_in_lat REAL, check_in_lon REAL,
          check_in_accuracy REAL, check_out_lat REAL, check_out_lon REAL,
          check_out_accuracy REAL, FOREIGN KEY(staff_id) REFERENCES staff(id),
          UNIQUE(staff_id,attendance_date))""")
        con.execute("""CREATE TABLE IF NOT EXISTS password_reset_otps(
          staff_id INTEGER PRIMARY KEY, otp_hash TEXT NOT NULL, expires_at TEXT NOT NULL,
          attempts INTEGER NOT NULL DEFAULT 0, last_sent_at TEXT NOT NULL,
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
        # Add login credentials to existing databases without changing attendance records.
        columns={row["name"] for row in con.execute("PRAGMA table_info(staff)").fetchall()}
        if "password_hash" not in columns:
            con.execute("ALTER TABLE staff ADD COLUMN password_hash TEXT")
        # Initialize the office location from the coordinates provided by the admin.
        # INSERT OR IGNORE preserves any office location already configured in this database.
        con.execute("INSERT OR IGNORE INTO app_settings(setting_key,setting_value) VALUES('office_lat','18.423698')")
        con.execute("INSERT OR IGNORE INTO app_settings(setting_key,setting_value) VALUES('office_lon','73.903665')")
init_db()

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
    return render_template_string(STYLE+"""
    <header><strong>Staff QR Attendance</strong><nav>
    {% if session.get('admin') %}<a href="{{url_for('dashboard')}}">Dashboard</a><a href="{{url_for('logout')}}">Logout</a>{% endif %}
    </nav></header><main class="wrap"><h2>{{title}}</h2>
    {% with messages=get_flashed_messages() %}{% for m in messages %}<div class="msg">{{m}}</div>{% endfor %}{% endwith %}
    """+body+"</main>",**ctx)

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
    <div class="card" style="max-width:430px"><form method="post">
    <label>Username</label><input name="username" required autocomplete="username">
    <label>Password</label><input type="password" name="password" required autocomplete="current-password">
    <button>Login</button></form><p class="muted">Before deployment, set strong ADMIN_USERNAME, ADMIN_PASSWORD and SECRET_KEY environment variables.</p></div>
    """)

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@admin_required
def dashboard():
    selected=valid_day(request.args.get("date") or now().date().isoformat())
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE active=1 ORDER BY name").fetchall()
        attendance=con.execute("""SELECT s.id,s.staff_code,s.name,s.department,a.check_in,a.check_out,
          al.check_in_lat,al.check_in_lon,al.check_in_accuracy,al.check_out_lat,al.check_out_lon,al.check_out_accuracy,
          l.id AS leave_id,l.reason AS leave_reason
          FROM staff s
          LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          LEFT JOIN attendance_locations al ON al.staff_id=s.id AND al.attendance_date=?
          LEFT JOIN leaves l ON l.staff_id=s.id AND l.leave_date=?
          WHERE s.active=1 ORDER BY s.name""",(selected,selected,selected)).fetchall()
    rows=[]
    for r in attendance:
        item=dict(r)
        item["status"]="Leave" if r["leave_id"] else ("Present" if r["check_in"] else "Absent")
        rows.append(item)
    present=sum(r["status"]=="Present" for r in rows)
    absent=sum(r["status"]=="Absent" for r in rows)
    on_leave=sum(r["status"]=="Leave" for r in rows)
    office_lat=get_setting("office_lat")
    office_lon=get_setting("office_lon")
    office_set=bool(office_lat and office_lon)
    body="""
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
      <div class="card">Total Active Staff<div class="stat">{{staff|length}}</div></div>
    </div>
    <div class="card"><h3>Daily Attendance</h3>
      <form method="get" class="inline"><label for="date">Select date:</label><input id="date" type="date" name="date" value="{{selected}}" required><button>Show Attendance</button></form>
      <p class="muted">A staff member is Present after check-in, Absent if no check-in is recorded, and On Leave if admin marks leave for that date.</p>
      <div class="table-wrap"><table><tr><th>Staff ID</th><th>Name</th><th>Department</th><th>Check-in</th><th>Check-in Location</th><th>Check-out</th><th>Check-out Location</th><th>Status</th><th>Leave action</th></tr>
      {% for r in rows %}<tr>
        <td>{{r.staff_code}}</td><td>{{r.name}}</td><td>{{r.department}}</td>
        <td>{{r.check_in or '—'}}</td>
        <td>{% if r.check_in_lat is not none and r.check_in_lon is not none %}<a target="_blank" rel="noopener" href="https://www.google.com/maps?q={{r.check_in_lat}},{{r.check_in_lon}}">View Map</a><small> (±{{r.check_in_accuracy if r.check_in_accuracy is defined else 'GPS'}}m)</small>{% else %}—{% endif %}</td>
        <td>{{r.check_out or '—'}}</td>
        <td>{% if r.check_out_lat is not none and r.check_out_lon is not none %}<a target="_blank" rel="noopener" href="https://www.google.com/maps?q={{r.check_out_lat}},{{r.check_out_lon}}">View Map</a>{% else %}—{% endif %}</td>
        <td class="status {{'present' if r.status=='Present' else ('leave' if r.status=='Leave' else 'absent')}}">{{r.status}}</td>
        <td>{% if r.leave_id %}
          <form method="post" action="{{url_for('remove_leave')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="leave_date" value="{{selected}}"><button class="btn-danger">Remove Leave</button></form>
        {% else %}
          <form method="post" action="{{url_for('mark_leave')}}" class="inline"><input type="hidden" name="staff_id" value="{{r.id}}"><input type="hidden" name="leave_date" value="{{selected}}"><input name="reason" placeholder="Reason (optional)"><button class="btn-muted">Mark Leave</button></form>
        {% endif %}</td>
      </tr>{% endfor %}</table></div>
      <p><a class="btn" href="{{url_for('export_csv',date=selected)}}">Download this day's CSV</a></p>
    </div>
    <div class="card"><h3>One Common Staff QR Code</h3><p>All employees scan this same QR, then sign in with their own Staff ID and password. The QR does not identify or select an employee.</p><p><img src="{{url_for('common_qr_png')}}" alt="Common staff attendance QR" style="width:250px;max-width:100%"></p><p><a class="btn" href="{{url_for('common_qr_png')}}">Download Common QR PNG</a> <a class="btn btn-muted" href="{{url_for('employee_attendance')}}">Open staff attendance page</a></p></div>
    <div class="card"><h3>Register staff</h3><form method="post" action="{{url_for('add_staff')}}" class="grid">
      <div><label>Staff ID</label><input name="staff_code" required placeholder="EMP001"></div>
      <div><label>Full name</label><input name="name" required></div>
      <div><label>Department</label><input name="department" required></div>
      <div><label>Mobile (optional)</label><input name="phone"></div>
      <div><label>Initial password</label><input type="password" name="staff_password" minlength="8" required autocomplete="new-password"></div>
      <div style="align-self:end"><button>Register Staff</button></div>
    </form><p class="muted">Give each employee their own password privately. Do not use a shared password.</p></div>
    <div class="card"><h3>Staff login setup</h3><p class="muted">Set or reset a password for existing employees. Passwords are stored as secure hashes, not readable text.</p><div class="table-wrap"><table><tr><th>Staff ID</th><th>Name</th><th>Set / Reset Password</th></tr>
      {% for s in staff %}<tr><td>{{s.staff_code}}</td><td>{{s.name}}</td><td><form method="post" action="{{url_for('set_staff_password',staff_id=s.id)}}" class="inline"><input type="password" name="staff_password" minlength="8" placeholder="New password" required autocomplete="new-password"><button>Save Password</button></form></td></tr>{% endfor %}
    </table></div></div>
    """
    return page("Admin Dashboard",body,staff=staff,rows=rows,selected=selected,present=present,absent=absent,on_leave=on_leave,office_set=office_set,office_lat=office_lat,office_lon=office_lon)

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
    staff_password=request.form.get("staff_password","")
    if not all([code,name,dept,staff_password]) or len(staff_password)<8:
        flash("Staff ID, name, department and a password of at least 8 characters are required."); return redirect(url_for("dashboard"))
    try:
        with connect() as con:
            con.execute("INSERT INTO staff(staff_code,name,department,phone,qr_token,password_hash,created_at) VALUES(?,?,?,?,?,?,?)",
              (code,name,dept,phone,secrets.token_urlsafe(32),generate_password_hash(staff_password),now().isoformat()))
        flash("Staff registered with individual login credentials. All staff use the Common QR.")
    except sqlite3.IntegrityError:
        flash("That Staff ID already exists. Please use a unique ID.")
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
            session["staff_id"]=staff["id"]
            return redirect(url_for("employee_location"))
        flash("Invalid Staff ID or password. Please contact admin if you have not received your login.")
    return page("Staff Attendance Login","""
    <div class="card" style="max-width:430px">
      <p>Enter your own Staff ID and password. Do not use another employee's account.</p>
      <form method="post">
        <label>Employee / Staff ID</label><input name="staff_code" required autocomplete="username">
        <label>Password</label><input type="password" name="password" required autocomplete="current-password">
        <button>Login & Continue</button>
      </form>
      <p><a href="{{url_for('forgot_password')}}">Forgot Password?</a></p>
    </div>
    """)


def send_reset_sms(phone, otp):
    sid=os.environ.get("TWILIO_ACCOUNT_SID","").strip()
    token=os.environ.get("TWILIO_AUTH_TOKEN","").strip()
    sender=os.environ.get("TWILIO_FROM_NUMBER","").strip()
    if not all([sid,token,sender]):
        raise RuntimeError("SMS service is not configured. Admin must configure Twilio credentials.")
    url=f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    data=urllib.parse.urlencode({"To":phone,"From":sender,
        "Body":f"Your Staff QR Attendance password reset OTP is {otp}. It expires in 5 minutes. Do not share it."}).encode()
    req=urllib.request.Request(url,data=data,headers={
        "Authorization":"Basic "+base64.b64encode(f"{sid}:{token}".encode()).decode(),
        "Content-Type":"application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req,timeout=15) as response:
        result=json.loads(response.read().decode())
        if response.status not in (200,201) or result.get("status") in ("failed","undelivered"):
            raise RuntimeError("SMS provider did not accept the message.")

@app.route("/attendance/forgot-password",methods=["GET","POST"])
def forgot_password():
    if request.method=="POST":
        code=request.form.get("staff_code","").strip()
        with connect() as con:
            staff=con.execute("SELECT id,phone,active FROM staff WHERE staff_code=?",(code,)).fetchone()
        # Do not reveal whether a Staff ID exists.
        if not staff or not staff["active"] or not staff["phone"]:
            flash("If the Staff ID is registered with a mobile number, reset instructions will be sent.")
            return redirect(url_for("forgot_password"))
        current=now()
        with connect() as con:
            old=con.execute("SELECT last_sent_at FROM password_reset_otps WHERE staff_id=?",(staff["id"],)).fetchone()
        if old:
            try:
                if (current-datetime.fromisoformat(old["last_sent_at"])).total_seconds()<60:
                    flash("Please wait 60 seconds before requesting another OTP.")
                    return redirect(url_for("forgot_password"))
            except ValueError:
                pass
        otp=f"{secrets.randbelow(1000000):06d}"
        otp_hash=hashlib.sha256((otp+app.secret_key).encode()).hexdigest()
        expires=(current+__import__("datetime").timedelta(minutes=5)).isoformat()
        with connect() as con:
            con.execute("""INSERT INTO password_reset_otps(staff_id,otp_hash,expires_at,attempts,last_sent_at)
              VALUES(?,?,?,0,?) ON CONFLICT(staff_id) DO UPDATE SET otp_hash=excluded.otp_hash,
              expires_at=excluded.expires_at,attempts=0,last_sent_at=excluded.last_sent_at""",
              (staff["id"],otp_hash,expires,current.isoformat()))
        try:
            send_reset_sms(staff["phone"],otp)
        except Exception:
            with connect() as con:
                con.execute("DELETE FROM password_reset_otps WHERE staff_id=?",(staff["id"],))
            flash("OTP could not be sent. Please contact the administrator.")
            return redirect(url_for("forgot_password"))
        session["reset_staff_id"]=staff["id"]
        flash("OTP sent to your registered mobile number. It is valid for 5 minutes.")
        return redirect(url_for("verify_reset_otp"))
    return page("Forgot Password","""
    <div class="card" style="max-width:430px">
      <p>Enter your Staff ID. An OTP will be sent to the mobile number registered by the administrator.</p>
      <form method="post"><label>Staff ID</label><input name="staff_code" required autocomplete="username"><button>Send OTP</button></form>
      <p><a href="{{url_for('employee_attendance')}}">Back to Login</a></p>
    </div>
    """)

@app.route("/attendance/verify-reset-otp",methods=["GET","POST"])
def verify_reset_otp():
    staff_id=session.get("reset_staff_id")
    if not staff_id:
        return redirect(url_for("forgot_password"))
    if request.method=="POST":
        otp=request.form.get("otp","").strip()
        with connect() as con:
            record=con.execute("SELECT * FROM password_reset_otps WHERE staff_id=?",(staff_id,)).fetchone()
        if not record:
            flash("OTP expired. Please request a new OTP.")
            return redirect(url_for("forgot_password"))
        if datetime.fromisoformat(record["expires_at"])<now():
            with connect() as con: con.execute("DELETE FROM password_reset_otps WHERE staff_id=?",(staff_id,))
            session.pop("reset_staff_id",None)
            flash("OTP expired. Please request a new OTP.")
            return redirect(url_for("forgot_password"))
        if record["attempts"]>=5:
            with connect() as con: con.execute("DELETE FROM password_reset_otps WHERE staff_id=?",(staff_id,))
            session.pop("reset_staff_id",None)
            flash("Too many incorrect attempts. Please request a new OTP.")
            return redirect(url_for("forgot_password"))
        expected=hashlib.sha256((otp+app.secret_key).encode()).hexdigest()
        if not hmac.compare_digest(expected,record["otp_hash"]):
            with connect() as con:
                con.execute("UPDATE password_reset_otps SET attempts=attempts+1 WHERE staff_id=?",(staff_id,))
            flash("Incorrect OTP. Please try again.")
            return redirect(url_for("verify_reset_otp"))
        session["reset_verified"]=True
        return redirect(url_for("reset_password"))
    return page("Verify OTP","""
    <div class="card" style="max-width:430px">
      <p>Enter the 6-digit OTP sent to your registered mobile. OTP expires in 5 minutes.</p>
      <form method="post"><label>OTP</label><input name="otp" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required><button>Verify OTP</button></form>
    </div>
    """)

@app.route("/attendance/reset-password",methods=["GET","POST"])
def reset_password():
    staff_id=session.get("reset_staff_id")
    if not staff_id or not session.get("reset_verified"):
        return redirect(url_for("forgot_password"))
    with connect() as con:
        record=con.execute("SELECT expires_at FROM password_reset_otps WHERE staff_id=?",(staff_id,)).fetchone()
    if not record or datetime.fromisoformat(record["expires_at"])<now():
        session.pop("reset_staff_id",None); session.pop("reset_verified",None)
        flash("Password reset session expired. Please request a new OTP.")
        return redirect(url_for("forgot_password"))
    if request.method=="POST":
        password=request.form.get("new_password","")
        confirm=request.form.get("confirm_password","")
        if len(password)<8:
            flash("Password must contain at least 8 characters.")
        elif password!=confirm:
            flash("Passwords do not match.")
        else:
            with connect() as con:
                con.execute("UPDATE staff SET password_hash=? WHERE id=? AND active=1",
                    (generate_password_hash(password),staff_id))
                con.execute("DELETE FROM password_reset_otps WHERE staff_id=?",(staff_id,))
            session.pop("reset_staff_id",None); session.pop("reset_verified",None)
            flash("Password reset successful. Please login with your new password.")
            return redirect(url_for("employee_attendance"))
    return page("Set New Password","""
    <div class="card" style="max-width:430px">
      <form method="post">
        <label>New Password (minimum 8 characters)</label><input type="password" name="new_password" minlength="8" required autocomplete="new-password">
        <label>Confirm New Password</label><input type="password" name="confirm_password" minlength="8" required autocomplete="new-password">
        <button>Reset Password</button>
      </form>
    </div>
    """)

@app.route("/attendance/location",methods=["GET","POST"])
def employee_location():
    staff_id=session.get("staff_id")
    if not staff_id:
        return redirect(url_for("employee_attendance"))
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
    if not staff:
        session.clear()
        return redirect(url_for("employee_attendance"))
    if request.method=="GET":
        return page("Verify Office Location","""
        <div class="card" style="max-width:520px;text-align:center">
          <h3>{{staff.name}} — {{staff.staff_code}}</h3>
          <p>Allow GPS access. Attendance is accepted only within 100 metres of the office.</p>
          <p id="location-status" class="muted">Checking your current location...</p>
          <form id="location-form" method="post">
            <input type="hidden" name="latitude" id="latitude">
            <input type="hidden" name="longitude" id="longitude">
            <input type="hidden" name="accuracy" id="accuracy">
          </form>
          <p><a href="{{url_for('employee_logout')}}">Not you? Logout</a></p>
        </div>
        <script>
        const statusBox=document.getElementById('location-status');
        if(!window.isSecureContext){statusBox.textContent='Secure HTTPS connection is required for GPS.';}
        else if(!navigator.geolocation){statusBox.textContent='This browser does not support GPS location.';}
        else{
          statusBox.textContent='Allow location permission. Verifying office distance...';
          navigator.geolocation.getCurrentPosition(p=>{
            document.getElementById('latitude').value=p.coords.latitude;
            document.getElementById('longitude').value=p.coords.longitude;
            document.getElementById('accuracy').value=p.coords.accuracy;
            document.getElementById('location-form').submit();
          },e=>{statusBox.textContent='GPS failed: '+e.message+'. Enable precise location and refresh this page.';},
          {enableHighAccuracy:true,timeout:20000,maximumAge:0});
        }
        </script>
        """,staff=staff)
    try:
        lat=float(request.form.get("latitude")); lon=float(request.form.get("longitude")); accuracy=float(request.form.get("accuracy"))
        if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError()
        if not math.isfinite(accuracy) or accuracy<0 or accuracy>50: raise ValueError()
    except (TypeError,ValueError):
        return page("Location Verification Failed","<div class='card'>GPS accuracy must be 50 metres or better. Enable precise location and try again.</div>",staff=staff)
    office_lat=get_setting("office_lat"); office_lon=get_setting("office_lon")
    if not office_lat or not office_lon:
        return page("Office Location Not Set","<div class='card'>Admin must first set the office location from the dashboard.</div>",staff=staff)
    distance=distance_metres(lat,lon,float(office_lat),float(office_lon))
    if distance>100:
        return page("Attendance Not Allowed","<div class='card'><h3>{{staff.name}}</h3><p>You are approximately {{distance|round|int}} metres from the office. Attendance is allowed only within 100 metres.</p><p><a href='{{url_for('employee_logout')}}'>Logout</a></p></div>",staff=staff,distance=distance)
    with connect() as con:
        t=now(); day=t.date().isoformat(); stamp=t.strftime("%I:%M:%S %p")
        leave=con.execute("SELECT id FROM leaves WHERE staff_id=? AND leave_date=?",(staff["id"],day)).fetchone()
        if leave:
            status="Leave recorded"; detail="Your attendance is marked as leave today."
        else:
            record=con.execute("SELECT * FROM attendance WHERE staff_id=? AND attendance_date=?",(staff["id"],day)).fetchone()
            if record is None:
                con.execute("INSERT INTO attendance(staff_id,attendance_date,check_in) VALUES(?,?,?)",(staff["id"],day,stamp))
                con.execute("""INSERT INTO attendance_locations(staff_id,attendance_date,check_in_lat,check_in_lon,check_in_accuracy)
                  VALUES(?,?,?,?,?) ON CONFLICT(staff_id,attendance_date) DO UPDATE SET
                  check_in_lat=excluded.check_in_lat,check_in_lon=excluded.check_in_lon,check_in_accuracy=excluded.check_in_accuracy""",
                  (staff["id"],day,lat,lon,accuracy))
                status="Check-in recorded"; detail="Your attendance entry has been saved."
            elif record["check_out"] is None:
                con.execute("UPDATE attendance SET check_out=? WHERE id=?",(stamp,record["id"]))
                con.execute("""INSERT INTO attendance_locations(staff_id,attendance_date,check_out_lat,check_out_lon,check_out_accuracy)
                  VALUES(?,?,?,?,?) ON CONFLICT(staff_id,attendance_date) DO UPDATE SET
                  check_out_lat=excluded.check_out_lat,check_out_lon=excluded.check_out_lon,check_out_accuracy=excluded.check_out_accuracy""",
                  (staff["id"],day,lat,lon,accuracy))
                status="Check-out recorded"; detail="Your attendance exit has been saved."
            else:
                status="Attendance already completed"; detail="Both check-in and check-out are already recorded for today."
    return page(status,"""
    <div class="card" style="max-width:520px;text-align:center">
      <h2>{{status}}</h2><h3>{{staff.name}}</h3><p>{{staff.staff_code}} · {{staff.department}}</p>
      <p>{{detail}}</p><div class="stat">{{stamp}}</div>
      <p class="muted">{{day}} · India time · Distance from office: {{distance|round|int}} metres</p>
      <p><a class="btn" href="{{url_for('employee_logout')}}">Logout</a></p>
    </div>
    """,staff=staff,status=status,detail=detail,stamp=stamp,day=day,distance=distance)

@app.route("/attendance/logout")
def employee_logout():
    session.pop("staff_id",None)
    return redirect(url_for("employee_attendance"))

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
        rows=con.execute("""SELECT s.staff_code,s.name,s.department,a.check_in,a.check_out,l.id AS leave_id
          FROM staff s
          LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          LEFT JOIN leaves l ON l.staff_id=s.id AND l.leave_date=?
          WHERE s.active=1 ORDER BY s.name""",(day,day)).fetchall()
    out=io.StringIO(); writer=csv.writer(out)
    writer.writerow(["Staff ID","Name","Department","Date","Check-in","Check-out","Status"])
    for r in rows:
        status="Leave" if r["leave_id"] else ("Present" if r["check_in"] else "Absent")
        writer.writerow([r["staff_code"],r["name"],r["department"],day,r["check_in"] or "",r["check_out"] or "",status])
    response=make_response("\ufeff"+out.getvalue())
    response.headers["Content-Type"]="text/csv; charset=utf-8"
    response.headers["Content-Disposition"]=f"attachment; filename=attendance-{day}.csv"
    return response

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
