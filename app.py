import os, io, csv, sqlite3, secrets
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import wraps

import qrcode
from flask import Flask, request, redirect, url_for, session, flash, send_file, make_response, abort, render_template_string

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-before-deploy")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ChangeMe123!")
DB_PATH = os.environ.get("DB_PATH", "instance/attendance.db")
TZ = ZoneInfo("Asia/Kolkata")
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

STYLE = """
<style>
*{box-sizing:border-box}body{font-family:Arial,sans-serif;background:#f4f6fb;margin:0;color:#202638}
header{background:#172554;color:white;padding:17px 5%;display:flex;justify-content:space-between;align-items:center}
header a{color:white;margin-left:14px;text-decoration:none}.wrap{max-width:1100px;margin:28px auto;padding:0 16px}
.card{background:white;border-radius:12px;padding:22px;margin:14px 0;box-shadow:0 3px 14px #17255412}
input,button{padding:11px;border:1px solid #ccd2df;border-radius:7px;font-size:15px}
input{width:100%;margin:6px 0 14px}button,.btn{background:#1d4ed8;color:white;border:0;padding:11px 16px;border-radius:7px;cursor:pointer;text-decoration:none;display:inline-block}
table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:11px;border-bottom:1px solid #e7eaf0}
small,.muted{color:#64748b}.msg{padding:12px;background:#e0f2fe;border-radius:8px;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.stat{font-size:27px;font-weight:bold;color:#1d4ed8}
@media(max-width:650px){table{font-size:13px}th,td{padding:7px}}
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
          qr_token TEXT UNIQUE NOT NULL, active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS attendance(
          id INTEGER PRIMARY KEY AUTOINCREMENT, staff_id INTEGER NOT NULL,
          attendance_date TEXT NOT NULL, check_in TEXT, check_out TEXT,
          UNIQUE(staff_id,attendance_date),
          FOREIGN KEY(staff_id) REFERENCES staff(id))""")
init_db()

def now():
    return datetime.now(TZ)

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
    today=now().date().isoformat()
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE active=1 ORDER BY name").fetchall()
        rows=con.execute("""SELECT s.staff_code,s.name,s.department,a.check_in,a.check_out
          FROM staff s LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          WHERE s.active=1 ORDER BY s.name""",(today,)).fetchall()
    present=sum(bool(r["check_in"]) for r in rows)
    body="""
    <div class="grid"><div class="card">Active staff<div class="stat">{{staff|length}}</div></div>
    <div class="card">Checked in today<div class="stat">{{present}}</div></div>
    <div class="card">Not checked in<div class="stat">{{staff|length-present}}</div></div></div>
    <div class="card"><h3>Register staff</h3><form method="post" action="{{url_for('add_staff')}}" class="grid">
    <div><label>Staff ID</label><input name="staff_code" required placeholder="EMP001"></div>
    <div><label>Full name</label><input name="name" required></div>
    <div><label>Department</label><input name="department" required></div>
    <div><label>Mobile (optional)</label><input name="phone"></div>
    <div style="align-self:end"><button>Register & Generate QR</button></div></form></div>
    <div class="card"><h3>Today's attendance — {{today}}</h3><p><a class="btn" href="{{url_for('export_csv')}}">Download today's CSV</a></p>
    <table><tr><th>Staff ID</th><th>Name</th><th>Department</th><th>Check-in</th><th>Check-out</th></tr>
    {% for r in rows %}<tr><td>{{r.staff_code}}</td><td>{{r.name}}</td><td>{{r.department}}</td><td>{{r.check_in or 'Not marked'}}</td><td>{{r.check_out or 'Not marked'}}</td></tr>{% endfor %}</table></div>
    <div class="card"><h3>Staff QR codes</h3><table><tr><th>Staff ID</th><th>Name</th><th>Department</th><th>QR</th></tr>
    {% for s in staff %}<tr><td>{{s.staff_code}}</td><td>{{s.name}}</td><td>{{s.department}}</td><td><a href="{{url_for('staff_qr',staff_id=s.id)}}">View / print QR</a></td></tr>{% endfor %}</table></div>
    """
    return page("Admin Dashboard",body,staff=staff,rows=rows,today=today,present=present)

@app.route("/staff/add",methods=["POST"])
@admin_required
def add_staff():
    code=request.form.get("staff_code","").strip()
    name=request.form.get("name","").strip()
    dept=request.form.get("department","").strip()
    phone=request.form.get("phone","").strip()
    if not all([code,name,dept]):
        flash("Staff ID, name and department are required."); return redirect(url_for("dashboard"))
    try:
        with connect() as con:
            con.execute("INSERT INTO staff(staff_code,name,department,phone,qr_token,created_at) VALUES(?,?,?,?,?,?)",
              (code,name,dept,phone,secrets.token_urlsafe(32),now().isoformat()))
        flash("Staff registered. Open View / print QR to download their QR code.")
    except sqlite3.IntegrityError:
        flash("That Staff ID already exists. Please use a unique ID.")
    return redirect(url_for("dashboard"))

@app.route("/staff/<int:staff_id>/qr")
@admin_required
def staff_qr(staff_id):
    with connect() as con:
        s=con.execute("SELECT * FROM staff WHERE id=? AND active=1",(staff_id,)).fetchone()
    if not s: abort(404)
    target=request.url_root.rstrip("/") + url_for("scan",token=s["qr_token"])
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
    <button onclick="window.print()">Print</button></div>""",s=s)

@app.route("/scan/<token>")
def scan(token):
    with connect() as con:
        staff=con.execute("SELECT * FROM staff WHERE qr_token=? AND active=1",(token,)).fetchone()
        if not staff: abort(404)
        t=now(); day=t.date().isoformat(); stamp=t.strftime("%I:%M:%S %p")
        record=con.execute("SELECT * FROM attendance WHERE staff_id=? AND attendance_date=?",(staff["id"],day)).fetchone()
        if record is None:
            con.execute("INSERT INTO attendance(staff_id,attendance_date,check_in) VALUES(?,?,?)",(staff["id"],day,stamp))
            status="Check-in recorded"; detail="Your attendance entry has been saved."
        elif record["check_out"] is None:
            con.execute("UPDATE attendance SET check_out=? WHERE id=?",(stamp,record["id"]))
            status="Check-out recorded"; detail="Your attendance exit has been saved."
        else:
            status="Attendance already completed"; detail="Both check-in and check-out are already recorded for today."
    return page(status,"""
    <div class="card" style="max-width:520px;text-align:center"><h2>{{status}}</h2>
    <h3>{{staff.name}}</h3><p>{{staff.staff_code}} · {{staff.department}}</p>
    <p>{{detail}}</p><div class="stat">{{stamp}}</div><p class="muted">{{day}} · India time</p></div>
    """,staff=staff,status=status,detail=detail,stamp=stamp,day=day)

@app.route("/reports/today.csv")
@admin_required
def export_csv():
    day=now().date().isoformat()
    with connect() as con:
        rows=con.execute("""SELECT s.staff_code,s.name,s.department,a.check_in,a.check_out
          FROM staff s LEFT JOIN attendance a ON a.staff_id=s.id AND a.attendance_date=?
          WHERE s.active=1 ORDER BY s.name""",(day,)).fetchall()
    out=io.StringIO(); writer=csv.writer(out)
    writer.writerow(["Staff ID","Name","Department","Date","Check-in","Check-out","Status"])
    for r in rows:
        writer.writerow([r["staff_code"],r["name"],r["department"],day,r["check_in"] or "",r["check_out"] or "",
                         "Present" if r["check_in"] else "Absent"])
    response=make_response("\ufeff"+out.getvalue())
    response.headers["Content-Type"]="text/csv; charset=utf-8"
    response.headers["Content-Disposition"]=f"attachment; filename=attendance-{day}.csv"
    return response

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
