"""J-Team billing and onboarding extensions; uses existing Flask-Login and DB."""
import io
import json
import os
import re
import secrets
import tempfile
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from xml.sax.saxutils import escape

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

bp = Blueprint("operations", __name__)
TYPES = ("Estimate", "Invoice", "Receipt")
TRACKS = ("Client orientation", "Technician onboarding", "J-Team operations", "PayMeNow", "IT & security")
CENT = Decimal("0.01")
DEFAULTS = {"business":"J-Team Resource", "email":"", "address":"", "labor_rate":"50.82", "mileage_rate":"0.60"}
_db = _is_admin = _send_email = None

def install(app, get_db, is_admin, send_email):
    global _db, _is_admin, _send_email
    _db, _is_admin, _send_email = get_db, is_admin, send_email
    app.register_blueprint(bp)

def setup(db):
    for sql in (
        """CREATE TABLE IF NOT EXISTS jt_billing_settings (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS jt_documents (
          id TEXT PRIMARY KEY, client_id INTEGER, kind TEXT NOT NULL, payload TEXT NOT NULL,
          created_at TEXT NOT NULL, released INTEGER NOT NULL DEFAULT 0, sent_at TEXT)""",
        """CREATE TABLE IF NOT EXISTS jt_service_catalog (
          id TEXT PRIMARY KEY, label TEXT NOT NULL, rate TEXT NOT NULL, kind TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS jt_lessons (
          id TEXT PRIMARY KEY, track TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
          resource_url TEXT NOT NULL DEFAULT '', question TEXT NOT NULL DEFAULT '', answer TEXT NOT NULL DEFAULT '')""",
        """CREATE TABLE IF NOT EXISTS jt_assignments (
          client_id INTEGER NOT NULL, lesson_id TEXT NOT NULL, completed_at TEXT,
          PRIMARY KEY(client_id, lesson_id))"""
    ):
        db.execute(sql)

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def admin_only(fn):
    @wraps(fn)
    @login_required
    def wrapped(*a, **kw):
        if not _is_admin():
            abort(403)
        return fn(*a, **kw)
    return wrapped

def csrf():
    if "operations_csrf" not in session:
        session["operations_csrf"] = secrets.token_urlsafe(32)
    return session["operations_csrf"]

@bp.context_processor
def context():
    return {"operations_csrf": csrf, "operations_admin": _is_admin()}

@bp.before_request
def protect_post():
    if request.method == "POST":
        expected = session.get("operations_csrf")
        supplied = request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(expected, supplied):
            abort(400, "Invalid form token; refresh the page.")

def text_field(name, limit=500, required=False):
    value = request.form.get(name, "").strip()
    if len(value) > limit or (required and not value):
        raise ValueError(f"Invalid or missing {name.replace('_',' ')}.")
    return value

def number(value, label="Amount"):
    try:
        val = Decimal(str(value))
        if not val.is_finite() or val < 0 or val > Decimal("1000000") or val.as_tuple().exponent < -6:
            raise ValueError
        return val
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a nonnegative number (up to 1,000,000; max six decimals).")

def money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))

def calculate(hours, miles, late_days, labor_rate="50.82", mileage_rate="0.60", items=(), paid="0"):
    h,m,d,r,mi = [number(v) for v in (hours,miles,late_days,labor_rate,mileage_rate)]
    labor, travel = h*r, m*mi
    base = labor + travel
    # Original PayMeNow: int(base * .60) / 30 using integer division.
    daily = int(base*Decimal(".60")) // 30
    delay = Decimal(daily)*d
    clean_items = []
    for row in items:
        qty, rate = number(row["quantity"]), number(row["rate"])
        clean_items.append({**row, "quantity":str(qty), "rate":str(rate), "amount":money(qty*rate)})
    # Round displayed line amounts before summing so document lines reconcile.
    labor_amt, travel_amt, delay_amt = map(lambda x: Decimal(money(x)), (labor, travel, delay))
    total = labor_amt + travel_amt + delay_amt + sum((Decimal(row["amount"]) for row in clean_items), Decimal(0))
    payment = number(paid, "Amount paid").quantize(CENT, rounding=ROUND_HALF_UP)
    if payment > total: raise ValueError("Amount paid cannot exceed the total.")
    return {"hours":str(h),"miles":str(m),"late_days":str(d),"labor_rate":str(r),"mileage_rate":str(mi),
            "labor":money(labor_amt),"travel":money(travel_amt),"daily_delay":str(daily),"delay":money(delay_amt),
            "items":clean_items,"total":money(total),"paid":money(payment),"balance":money(total-payment)}

def settings():
    row = _db().execute("SELECT payload FROM jt_billing_settings WHERE id=1").fetchone()
    return json.loads(row["payload"]) if row else DEFAULTS.copy()

def document(row):
    result = dict(row)
    result.update(json.loads(row["payload"]))
    return result

def get_document(doc_id, admin=False):
    row = _db().execute("SELECT * FROM jt_documents WHERE id=?", (doc_id,)).fetchone()
    if not row: abort(404)
    if not _is_admin() and (admin or row["released"] != 1 or str(row["client_id"]) != current_user.id):
        abort(404)
    return document(row)

def clients():
    return _db().execute("SELECT id, name, email FROM clients ORDER BY name").fetchall()

def validate_email(s):
    if s and not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+",s):
        raise ValueError("Enter a single valid customer email address.")
    return s

@bp.route("/billing")
@login_required
def billing():
    if _is_admin():
        rows = _db().execute("SELECT * FROM jt_documents ORDER BY created_at DESC").fetchall()
    else:
        rows = _db().execute("SELECT * FROM jt_documents WHERE client_id=? AND released=1 ORDER BY created_at DESC",(current_user.id,)).fetchall()
    return render_template("operations/billing.html", docs=[document(row) for row in rows])

@bp.route("/billing/settings", methods=["GET","POST"])
@admin_only
def billing_settings():
    cfg = settings()
    if request.method == "POST":
        try:
            cfg = {"business":text_field("business",120,True),"email":validate_email(text_field("email",254)),
                   "address":text_field("address",500),"labor_rate":str(number(text_field("labor_rate",24,True))),
                   "mileage_rate":str(number(text_field("mileage_rate",24,True)))}
            db = _db()
            db.execute("INSERT INTO jt_billing_settings(id,payload) VALUES (1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",(json.dumps(cfg),))
            db.commit()
            flash("Business settings saved.")
            return redirect(url_for(".billing_settings"))
        except ValueError as e: flash(str(e))
    return render_template("operations/settings.html", cfg=cfg)

@bp.route("/billing/catalog", methods=["GET","POST"])
@admin_only
def catalog():
    db = _db()
    if request.method == "POST":
        try:
            label = text_field("label",150,True)
            rate = money(number(text_field("rate",24,True)))
            kind = text_field("kind",20,True)
            if kind not in ("Service","Material","Package"): raise ValueError("Invalid item type.")
            db.execute("INSERT INTO jt_service_catalog(id,label,rate,kind) VALUES (?,?,?,?)",(uuid.uuid4().hex,label,rate,kind))
            db.commit(); flash("Catalog item added.")
            return redirect(url_for(".catalog"))
        except ValueError as e: flash(str(e))
    return render_template("operations/catalog.html", items=db.execute("SELECT * FROM jt_service_catalog ORDER BY label").fetchall())

@bp.route("/billing/catalog/<item_id>/delete", methods=["POST"])
@admin_only
def delete_catalog(item_id):
    db = _db(); db.execute("DELETE FROM jt_service_catalog WHERE id=?", (item_id,)); db.commit()
    flash("Catalog item removed; existing documents are unchanged.")
    return redirect(url_for(".catalog"))

@bp.route("/billing/new", methods=["GET","POST"])
@bp.route("/billing/<doc_id>/edit", methods=["GET","POST"])
@admin_only
def compose(doc_id=None):
    cfg = settings()
    old = get_document(doc_id, True) if doc_id else None
    if old and (old["released"] or old["sent_at"]): abort(409, "Published documents cannot be edited. Create a new document.")
    form = old or {"kind":"Estimate","customer":"","email":"","phone":"","address":"","description":"","work_order":"",
                   "issue_date":date.today().isoformat(),"due_date":"","notes":"Thank you for your business.",
                   "hours":"0","miles":"0","late_days":"0","paid":"0","items":[],"client_id":None}
    if request.method == "POST":
        try:
            form = {key: text_field(key, limit, req) for key,limit,req in (
                ("kind",20,True),("customer",150,True),("email",254,False),("phone",80,False),
                ("address",600,False),("description",4000,False),("work_order",100,False),
                ("issue_date",10,True),("due_date",10,False),("notes",2000,False),
                ("hours",24,True),("miles",24,True),("late_days",24,True),("paid",24,True))}
            if form["kind"] not in TYPES: raise ValueError("Invalid document type.")
            validate_email(form["email"])
            date.fromisoformat(form["issue_date"])
            if form["due_date"] and date.fromisoformat(form["due_date"]) < date.fromisoformat(form["issue_date"]):
                raise ValueError("Due date must be on or after issue date.")
            client_id = text_field("client_id",20)
            client = _db().execute("SELECT id FROM clients WHERE id=?",(int(client_id),)).fetchone() if client_id.isdigit() else None
            if client_id and not client: raise ValueError("Invalid portal account.")
            form["client_id"] = client["id"] if client else None
            descriptions = request.form.getlist("item_description")
            qtys = request.form.getlist("item_qty")
            rates = request.form.getlist("item_rate")
            if not (len(descriptions)==len(qtys)==len(rates)) or len(descriptions)>40: raise ValueError("Invalid line items (maximum 40).")
            rows = []
            for label,qty,rate in zip(descriptions,qtys,rates):
                if not label.strip(): continue
                if len(label)>180: raise ValueError("Line item description is too long.")
                rows.append({"description":label.strip(),"quantity":qty,"rate":rate})
            form["items"] = rows
            # Keep original rate and seller snapshot while editing a draft.
            seller = old["seller"] if old else cfg
            calc = calculate(form["hours"],form["miles"],form["late_days"],seller["labor_rate"],seller["mileage_rate"],rows,form["paid"])
            if form["kind"] == "Receipt" and Decimal(calc["paid"]) <= 0:
                raise ValueError("A receipt requires a positive amount actually received.")
            form.update(calc)
            payload = {**form,"seller":seller}
            payload.pop("client_id",None)
            db=_db()
            if doc_id:
                db.execute("UPDATE jt_documents SET client_id=?, kind=?, payload=? WHERE id=? AND released=0 AND sent_at IS NULL",
                       (form["client_id"],form["kind"],json.dumps(payload),doc_id))
            else:
                doc_id=uuid.uuid4().hex
                db.execute("INSERT INTO jt_documents(id,client_id,kind,payload,created_at) VALUES (?,?,?,?,?)",
                       (doc_id,form["client_id"],form["kind"],json.dumps(payload),now()))
            db.commit()
            flash("Draft saved. Review before sharing or emailing.")
            return redirect(url_for(".detail",doc_id=doc_id))
        except (ValueError, InvalidOperation) as e: flash(str(e))
    return render_template("operations/compose.html", form=form,cfg=old["seller"] if old else cfg,clients=clients(),
                           catalog=_db().execute("SELECT * FROM jt_service_catalog ORDER BY label").fetchall(),doc_id=doc_id)

@bp.route("/billing/<doc_id>")
@login_required
def detail(doc_id):
    doc=get_document(doc_id)
    linked = _db().execute("SELECT name,email FROM clients WHERE id=?", (doc["client_id"],)).fetchone() if _is_admin() and doc["client_id"] else None
    return render_template("operations/detail.html", doc=doc, linked=linked)

def pdf_bytes(doc):
    out=io.BytesIO()
    styles=getSampleStyleSheet()
    body=styles["BodyText"]
    def p(s): return Paragraph(escape(str(s or "")).replace("\n","<br/>"),body)
    story=[Paragraph(escape(doc["seller"]["business"]),styles["Title"]),
           p(doc["seller"]["address"]), p(doc["seller"]["email"]), Spacer(1,12),
           Paragraph(f'{doc["kind"]} · {doc["id"][:10].upper()}', styles["Heading1"]),
           p("Issued: "+doc["issue_date"]+("   |   Due: "+doc["due_date"] if doc["due_date"] else "")),
           p("Bill to: "+doc["customer"]),p(doc["email"]),p(doc["phone"]),p(doc["address"]),
           p("Work order: "+doc["work_order"]),p(doc["description"]),Spacer(1,12)]
    rows=[[p("Description"),p("Qty"),p("Rate"),p("Amount")]]
    for desc,qty,rate,amt in [
      ("Total job hours (including travel)",doc["hours"],doc["labor_rate"],doc["labor"]),
      ("Distance (miles)",doc["miles"],doc["mileage_rate"],doc["travel"]),
      ("Payment delay (late days)",doc["late_days"],doc["daily_delay"],doc["delay"])]:
        rows.append([p(desc),p(qty),p("$"+rate),p("$"+amt)])
    for item in doc["items"]:
        rows.append([p(item["description"]),p(item["quantity"]),p("$"+money(Decimal(item["rate"]))),p("$"+item["amount"])])
    table=Table(rows,colWidths=[3.45*inch,.70*inch,1*inch,1*inch],repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#c9d9ec")),
        ("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,-1),.4,colors.HexColor("#d9e0ea")),
        ("BOTTOMPADDING",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),7)]))
    story += [table,Spacer(1,16),p("Total: $"+doc["total"]),p("Amount paid: $"+doc["paid"]),
              Paragraph("Balance: $"+doc["balance"],styles["Heading2"]),p(doc["notes"])]
    SimpleDocTemplate(out,pagesize=(612,792),rightMargin=42,leftMargin=42,topMargin=36,bottomMargin=36).build(story)
    return out.getvalue()

@bp.route("/billing/<doc_id>/pdf")
@login_required
def pdf(doc_id):
    doc=get_document(doc_id)
    return send_file(io.BytesIO(pdf_bytes(doc)),mimetype="application/pdf",as_attachment=True,
                     download_name=f'{doc["kind"]}-{doc_id[:10]}.pdf',max_age=0)

@bp.route("/billing/<doc_id>/share", methods=["POST"])
@admin_only
def share(doc_id):
    doc=get_document(doc_id,True)
    if not doc["client_id"] or not _db().execute("SELECT id FROM clients WHERE id=?", (doc["client_id"],)).fetchone(): flash("Assign a valid portal account before sharing."); return redirect(url_for(".detail",doc_id=doc_id))
    db=_db(); db.execute("UPDATE jt_documents SET released=1 WHERE id=?",(doc_id,)); db.commit()
    flash("Document shared with the selected account; editing is locked.")
    return redirect(url_for(".detail",doc_id=doc_id))

@bp.route("/billing/<doc_id>/email", methods=["POST"])
@admin_only
def email(doc_id):
    doc=get_document(doc_id,True)
    if not doc["email"] or request.form.get("confirm")!="yes":
        flash("A saved recipient and explicit confirmation are required.")
        return redirect(url_for(".detail",doc_id=doc_id))
    if doc["sent_at"]:
        flash("Already sent. Download the PDF if another copy is needed.")
        return redirect(url_for(".detail",doc_id=doc_id))
    transport = os.environ.get("EMAIL_TRANSPORT","smtp").lower()
    keys = ("RESEND_API_KEY","FROM_EMAIL") if transport=="resend" else ("SMTP_SERVER","SMTP_USERNAME","SMTP_PASSWORD")
    if os.environ.get("EMAIL_ENABLED", "false").lower() != "true" or not all(os.environ.get(k) for k in keys):
        flash("Email is not configured or enabled. Download the PDF or configure the email provider first.")
        return redirect(url_for(".detail",doc_id=doc_id))
    # Claim once; uncertain/failing delivery needs manual resolution, not automatic retry.
    db=_db()
    claim="Sending"
    cur=db.execute("UPDATE jt_documents SET sent_at=? WHERE id=? AND sent_at IS NULL",(claim,doc_id))
    db.commit()
    if cur.rowcount != 1: abort(409)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            filename=f'{doc["kind"]}-{doc_id[:10]}.pdf'
            path=os.path.join(tmp,filename)
            with open(path,"wb") as f: f.write(pdf_bytes(doc))
            ok=_send_email(doc["email"],f'{doc["seller"]["business"]}: {doc["kind"]} {doc_id[:10].upper()}',
                      f'Hello {doc["customer"]},\n\nPlease find your {doc["kind"].lower()} attached.\n\n{doc["seller"]["business"]}',
                      attachment_path=path,attachment_name=filename)
    except Exception:
        ok=False
    db.execute("UPDATE jt_documents SET sent_at=? WHERE id=?",(now() if ok else "Delivery unconfirmed",doc_id)); db.commit()
    flash("Email accepted by configured mail server." if ok else "Delivery unconfirmed. Check email configuration and logs before retrying; no automatic resend.")
    return redirect(url_for(".detail",doc_id=doc_id))

@bp.route("/onboarding")
@login_required
def onboarding():
    rows=_db().execute("""SELECT l.id,l.track,l.title,l.content,a.completed_at FROM jt_assignments a
        JOIN jt_lessons l ON l.id=a.lesson_id WHERE a.client_id=? ORDER BY l.track,l.title""",(current_user.id,)).fetchall()
    return render_template("operations/onboarding.html",lessons=rows,done=sum(bool(r["completed_at"]) for r in rows))

@bp.route("/onboarding/<lesson_id>", methods=["GET","POST"])
@login_required
def lesson(lesson_id):
    db=_db()
    row=db.execute("""SELECT l.*,a.completed_at FROM jt_assignments a JOIN jt_lessons l
        ON l.id=a.lesson_id WHERE a.client_id=? AND l.id=?""",(current_user.id,lesson_id)).fetchone()
    if not row: abort(404)
    if request.method=="POST":
        if row["question"] and request.form.get("answer","").strip().casefold()!=row["answer"].strip().casefold():
            flash("Try the knowledge check again.")
        else:
            db.execute("UPDATE jt_assignments SET completed_at=? WHERE client_id=? AND lesson_id=?",(now(),current_user.id,lesson_id));db.commit()
            flash("Lesson completed.");return redirect(url_for(".onboarding"))
    return render_template("operations/lesson.html",lesson=row)

@bp.route("/admin/onboarding",methods=["GET","POST"])
@admin_only
def onboarding_admin():
    db=_db()
    if request.method=="POST":
        try:
            track=text_field("track",100,True)
            if track not in TRACKS: raise ValueError("Select a valid track.")
            title=text_field("title",150,True); content=text_field("content",12000,True)
            resource=text_field("resource_url",1500)
            if resource and not re.fullmatch(r"https://[^\s]+",resource): raise ValueError("Resource links must use HTTPS.")
            question=text_field("question",300); answer=text_field("answer",300)
            if bool(question)!=bool(answer): raise ValueError("Set both a knowledge-check question and answer, or neither.")
            db.execute("INSERT INTO jt_lessons(id,track,title,content,resource_url,question,answer) VALUES (?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex,track,title,content,resource,question,answer))
            db.commit();flash("Lesson created.");return redirect(url_for(".onboarding_admin"))
        except ValueError as e: flash(str(e))
    lessons=db.execute("SELECT * FROM jt_lessons ORDER BY track,title").fetchall()
    progress=db.execute("""SELECT c.name,c.email,l.title,l.track,a.completed_at FROM jt_assignments a
        JOIN clients c ON c.id=a.client_id JOIN jt_lessons l ON l.id=a.lesson_id ORDER BY c.name,l.track,l.title""").fetchall()
    return render_template("operations/onboarding_admin.html",tracks=TRACKS,lessons=lessons,clients=clients(),progress=progress)

@bp.route("/admin/onboarding/assign",methods=["POST"])
@admin_only
def assign():
    db=_db()
    client_id=request.form.get("client_id","")
    if not client_id.isdigit() or not db.execute("SELECT id FROM clients WHERE id=?",(int(client_id),)).fetchone(): abort(400)
    lesson_ids=request.form.getlist("lesson_ids")
    if not lesson_ids: flash("Select at least one lesson.");return redirect(url_for(".onboarding_admin"))
    for lesson_id in lesson_ids:
        if not db.execute("SELECT id FROM jt_lessons WHERE id=?",(lesson_id,)).fetchone(): abort(400)
        db.execute("INSERT INTO jt_assignments(client_id,lesson_id) VALUES (?,?) ON CONFLICT(client_id,lesson_id) DO NOTHING",(int(client_id),lesson_id))
    db.commit();flash("Training assigned.");return redirect(url_for(".onboarding_admin"))

STARTERS = [
    ("client-welcome","Client orientation","Welcome to J-Team Resource",
     "Use your dashboard to access your tickets, shared billing documents, training and licensed software. Keep your login private. If a service request needs attention, submit a ticket with a concise subject and a description of the problem. Do not include passwords or sensitive information.",
     "Where do you submit a service request?","tickets"),
    ("tech-workorder","Technician onboarding","Work order documentation",
     "Before starting, confirm the scope, site contact and authorization. Record total billable hours including travel, distance traveled, equipment details, work performed and any unresolved issues. Verify your documentation and submit through the assigned work-order process. Never expose customer information or credentials.",
     "Should billable travel time be included in total job hours?","yes"),
    ("operations-billing","PayMeNow","Prepare an estimate",
     "Select Estimate, enter customer details and the work order, record total hours and miles, and add approved service items. Use zero late-payment days unless the payment window has passed. Review the calculated draft with the customer details and approved rates before sharing or emailing.",
     "Which document type should you use for an estimate?","estimate"),
    ("security-basics","IT & security","Protect customer information",
     "Use only authorized accounts, networks and tools. Never collect credentials through ordinary tickets or share sensitive material without authorization. Confirm permissions before changing configurations or transferring files. Escalate suspected incidents to the appropriate contact.",
     "Should passwords be included in ordinary support tickets?","no"),
]
@bp.route("/admin/onboarding/starters", methods=["POST"])
@admin_only
def starters():
    db=_db()
    for lesson_id,track,title,content,question,answer in STARTERS:
        db.execute("INSERT INTO jt_lessons(id,track,title,content,resource_url,question,answer) VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                   (lesson_id,track,title,content,"",question,answer))
    db.commit(); flash("Starter lessons added. Assign them to the appropriate accounts.")
    return redirect(url_for(".onboarding_admin"))
