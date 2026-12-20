import os
import secrets
import sqlite3
import uuid
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("MARKET_DB", os.path.join(BASE, "market.db"))
UPLOAD_DIR = os.path.join(BASE, "static", "uploads")
ALLOWED_EXT = {"jpg", "jpeg", "png", "webp", "gif"}
PER_PAGE = 12

CATEGORIES = ["Electronics", "Phones & Tablets", "Furniture", "Home & Garden",
              "Appliances", "Fashion", "Vehicles & Parts", "Books & Media",
              "Sports & Fitness", "Baby & Kids", "Tools & Equipment", "Other"]
CONDITIONS = ["Like new", "Good", "Fair", "For parts"]
LOCATIONS = ["Nairobi", "Mombasa", "Kisumu", "Nakuru", "Eldoret", "Thika",
             "Kiambu", "Machakos", "Nyeri", "Other"]

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
os.makedirs(UPLOAD_DIR, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  phone TEXT, location TEXT, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS listings(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT NOT NULL, description TEXT NOT NULL, category TEXT NOT NULL,
  condition TEXT NOT NULL, price INTEGER NOT NULL, negotiable INTEGER DEFAULT 1,
  location TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  views INTEGER DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS images(
  id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  filename TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS favorites(
  user_id INTEGER NOT NULL, listing_id INTEGER NOT NULL, PRIMARY KEY(user_id, listing_id));
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  sender_id INTEGER NOT NULL, recipient_id INTEGER NOT NULL, body TEXT NOT NULL,
  is_read INTEGER DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports(
  id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_listings_status ON listings(status, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_rcpt ON messages(recipient_id, is_read);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    db.commit()
    db.close()


def now():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


# ---------- helpers ----------
def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    if "user" not in g:
        g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return g.user


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user():
            flash("Please log in first.", "error")
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrapper


@app.before_request
def csrf_protect():
    if request.method == "POST":
        token = session.get("csrf")
        if not token or token != request.form.get("csrf"):
            abort(400, "Invalid or missing CSRF token")


@app.context_processor
def inject():
    unread = 0
    u = current_user()
    if u:
        unread = get_db().execute(
            "SELECT COUNT(*) c FROM messages WHERE recipient_id=? AND is_read=0",
            (u["id"],)).fetchone()["c"]
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return dict(me=u, unread=unread, csrf=session["csrf"], CATEGORIES=CATEGORIES,
                CONDITIONS=CONDITIONS, LOCATIONS=LOCATIONS)


@app.template_filter("kes")
def kes(v):
    return f"KES {int(v):,}"


@app.template_filter("ago")
def ago(s):
    d = datetime.utcnow() - datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    secs = int(d.total_seconds())
    for n, unit in ((86400 * 30, "mo"), (86400 * 7, "w"), (86400, "d"), (3600, "h"), (60, "m")):
        if secs >= n:
            return f"{secs // n}{unit} ago"
    return "just now"


def save_images(files, listing_id, limit=6):
    db = get_db()
    existing = db.execute("SELECT COUNT(*) c FROM images WHERE listing_id=?", (listing_id,)).fetchone()["c"]
    saved = 0
    for f in files:
        if not f or not f.filename or existing + saved >= limit:
            continue
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_EXT:
            flash(f"Skipped {f.filename}: unsupported file type.", "error")
            continue
        head = f.stream.read(12)
        f.stream.seek(0)
        ok = (head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n"
              or head[:4] == b"RIFF" or head[:3] == b"GIF")
        if not ok:
            flash(f"Skipped {f.filename}: not a valid image.", "error")
            continue
        name = f"{uuid.uuid4().hex}.{ext}"
        f.save(os.path.join(UPLOAD_DIR, name))
        db.execute("INSERT INTO images(listing_id, filename) VALUES(?,?)", (listing_id, name))
        saved += 1


def validate_listing(form):
    errors = []
    title = form.get("title", "").strip()
    desc = form.get("description", "").strip()
    try:
        price = int(form.get("price", ""))
        if price < 0 or price > 100_000_000:
            raise ValueError
    except ValueError:
        price = None
        errors.append("Enter a valid price in KES.")
    if len(title) < 5 or len(title) > 100:
        errors.append("Title must be 5-100 characters.")
    if len(desc) < 10 or len(desc) > 3000:
        errors.append("Description must be 10-3000 characters.")
    if form.get("category") not in CATEGORIES:
        errors.append("Pick a category.")
    if form.get("condition") not in CONDITIONS:
        errors.append("Pick a condition.")
    if form.get("location") not in LOCATIONS:
        errors.append("Pick a location.")
    data = dict(title=title, description=desc, price=price, category=form.get("category"),
                condition=form.get("condition"), location=form.get("location"),
                negotiable=1 if form.get("negotiable") else 0)
    return data, errors


# ---------- browse ----------
@app.route("/")
def index():
    db = get_db()
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    loc = request.args.get("location", "")
    cond = request.args.get("condition", "")
    sort = request.args.get("sort", "new")
    pmin = request.args.get("min", type=int)
    pmax = request.args.get("max", type=int)
    page = max(request.args.get("page", 1, type=int), 1)

    where, args = ["l.status='active'"], []
    if q:
        where.append("(l.title LIKE ? OR l.description LIKE ?)")
        args += [f"%{q}%", f"%{q}%"]
    if cat in CATEGORIES:
        where.append("l.category=?"); args.append(cat)
    if loc in LOCATIONS:
        where.append("l.location=?"); args.append(loc)
    if cond in CONDITIONS:
        where.append("l.condition=?"); args.append(cond)
    if pmin is not None:
        where.append("l.price>=?"); args.append(pmin)
    if pmax is not None:
        where.append("l.price<=?"); args.append(pmax)
    order = {"new": "l.created_at DESC, l.id DESC", "low": "l.price ASC",
             "high": "l.price DESC", "pop": "l.views DESC"}.get(sort, "l.created_at DESC")
    w = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) c FROM listings l WHERE {w}", args).fetchone()["c"]
    rows = db.execute(
        f"""SELECT l.*, (SELECT filename FROM images WHERE listing_id=l.id ORDER BY id LIMIT 1) AS img
            FROM listings l WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?""",
        args + [PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
    favs = set()
    if current_user():
        favs = {r["listing_id"] for r in db.execute(
            "SELECT listing_id FROM favorites WHERE user_id=?", (current_user()["id"],))}
    pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
    qs = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template("index.html", listings=rows, total=total, page=page, pages=pages,
                           favs=favs, qs=qs, f=request.args)


@app.route("/listing/<int:lid>")
def listing(lid):
    db = get_db()
    l = db.execute("""SELECT l.*, u.name seller_name, u.phone seller_phone, u.created_at seller_since
                      FROM listings l JOIN users u ON u.id=l.user_id WHERE l.id=?""", (lid,)).fetchone()
    if not l:
        abort(404)
    me = current_user()
    if l["status"] == "removed" and not (me and me["id"] == l["user_id"]):
        abort(404)
    if not me or me["id"] != l["user_id"]:
        db.execute("UPDATE listings SET views=views+1 WHERE id=?", (lid,))
        db.commit()
    imgs = db.execute("SELECT * FROM images WHERE listing_id=? ORDER BY id", (lid,)).fetchall()
    fav = bool(me and db.execute("SELECT 1 FROM favorites WHERE user_id=? AND listing_id=?",
                                 (me["id"], lid)).fetchone())
    similar = db.execute(
        """SELECT l.*, (SELECT filename FROM images WHERE listing_id=l.id ORDER BY id LIMIT 1) img
           FROM listings l WHERE category=? AND status='active' AND l.id!=? ORDER BY created_at DESC LIMIT 4""",
        (l["category"], lid)).fetchall()
    return render_template("listing.html", l=l, imgs=imgs, fav=fav, similar=similar)


@app.route("/user/<int:uid>")
def profile(uid):
    db = get_db()
    u = db.execute("SELECT id,name,location,created_at FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    rows = db.execute(
        """SELECT l.*, (SELECT filename FROM images WHERE listing_id=l.id ORDER BY id LIMIT 1) img
           FROM listings l WHERE user_id=? AND status='active' ORDER BY created_at DESC""", (uid,)).fetchall()
    return render_template("profile.html", u=u, listings=rows)


# ---------- auth ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        name, email = f.get("name", "").strip(), f.get("email", "").strip().lower()
        phone, pw = f.get("phone", "").strip(), f.get("password", "")
        errs = []
        if len(name) < 2: errs.append("Enter your name.")
        if "@" not in email or "." not in email: errs.append("Enter a valid email.")
        if len(pw) < 8: errs.append("Password must be at least 8 characters.")
        if not errs and get_db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            errs.append("That email is already registered.")
        if errs:
            for e in errs: flash(e, "error")
            return render_template("register.html", f=f)
        db = get_db()
        cur = db.execute("INSERT INTO users(name,email,phone,location,password_hash,created_at) VALUES(?,?,?,?,?,?)",
                         (name, email, phone, f.get("location"), generate_password_hash(pw), now()))
        db.commit()
        session.clear(); session["uid"] = cur.lastrowid
        flash("Welcome aboard! Post your first item.", "ok")
        return redirect(url_for("index"))
    return render_template("register.html", f={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            session.clear(); session["uid"] = u["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("index"))
        flash("Wrong email or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("index"))


# ---------- sell ----------
@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    if request.method == "POST":
        data, errs = validate_listing(request.form)
        files = request.files.getlist("images")
        if not any(f.filename for f in files):
            errs.append("Add at least one photo.")
        if errs:
            for e in errs: flash(e, "error")
            return render_template("sell.html", l=request.form, editing=False)
        db = get_db()
        cur = db.execute(
            """INSERT INTO listings(user_id,title,description,category,condition,price,negotiable,location,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (current_user()["id"], data["title"], data["description"], data["category"], data["condition"],
             data["price"], data["negotiable"], data["location"], now()))
        save_images(files, cur.lastrowid)
        db.commit()
        flash("Your item is live!", "ok")
        return redirect(url_for("listing", lid=cur.lastrowid))
    return render_template("sell.html", l={"location": current_user()["location"] or "Nairobi", "negotiable": "1"},
                           editing=False)


def own_listing(lid):
    l = get_db().execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
    if not l: abort(404)
    if l["user_id"] != current_user()["id"]: abort(403)
    return l


@app.route("/listing/<int:lid>/edit", methods=["GET", "POST"])
@login_required
def edit(lid):
    l = own_listing(lid)
    db = get_db()
    if request.method == "POST":
        data, errs = validate_listing(request.form)
        if errs:
            for e in errs: flash(e, "error")
        else:
            db.execute("""UPDATE listings SET title=?,description=?,category=?,condition=?,price=?,
                          negotiable=?,location=? WHERE id=?""",
                       (data["title"], data["description"], data["category"], data["condition"],
                        data["price"], data["negotiable"], data["location"], lid))
            for iid in request.form.getlist("delete_img"):
                r = db.execute("SELECT filename FROM images WHERE id=? AND listing_id=?", (iid, lid)).fetchone()
                if r:
                    try: os.remove(os.path.join(UPLOAD_DIR, r["filename"]))
                    except OSError: pass
                    db.execute("DELETE FROM images WHERE id=?", (iid,))
            save_images(request.files.getlist("images"), lid)
            db.commit()
            flash("Listing updated.", "ok")
            return redirect(url_for("listing", lid=lid))
    imgs = db.execute("SELECT * FROM images WHERE listing_id=?", (lid,)).fetchall()
    form = request.form if request.method == "POST" else {**dict(l), "negotiable": "1" if l["negotiable"] else ""}
    return render_template("sell.html", l=form, editing=True, imgs=imgs, lid=lid)


@app.route("/listing/<int:lid>/status", methods=["POST"])
@login_required
def set_status(lid):
    own_listing(lid)
    st = request.form.get("status")
    if st not in ("active", "sold", "removed"): abort(400)
    db = get_db()
    db.execute("UPDATE listings SET status=? WHERE id=?", (st, lid))
    db.commit()
    flash({"active": "Relisted.", "sold": "Marked as sold.", "removed": "Listing removed."}[st], "ok")
    return redirect(url_for("my_listings"))


@app.route("/my/listings")
@login_required
def my_listings():
    rows = get_db().execute(
        """SELECT l.*, (SELECT filename FROM images WHERE listing_id=l.id ORDER BY id LIMIT 1) img
           FROM listings l WHERE user_id=? AND status!='removed' ORDER BY created_at DESC""",
        (current_user()["id"],)).fetchall()
    return render_template("my_listings.html", listings=rows)


# ---------- favourites ----------
@app.route("/listing/<int:lid>/favorite", methods=["POST"])
@login_required
def toggle_fav(lid):
    db, uid = get_db(), current_user()["id"]
    if db.execute("SELECT 1 FROM favorites WHERE user_id=? AND listing_id=?", (uid, lid)).fetchone():
        db.execute("DELETE FROM favorites WHERE user_id=? AND listing_id=?", (uid, lid))
    else:
        db.execute("INSERT INTO favorites VALUES(?,?)", (uid, lid))
    db.commit()
    ref = request.referrer or ""
    return redirect(ref if ref.startswith(request.host_url) else url_for("listing", lid=lid))


@app.route("/favorites")
@login_required
def favorites():
    rows = get_db().execute(
        """SELECT l.*, (SELECT filename FROM images WHERE listing_id=l.id ORDER BY id LIMIT 1) img
           FROM listings l JOIN favorites f ON f.listing_id=l.id WHERE f.user_id=? AND l.status!='removed'
           ORDER BY l.created_at DESC""", (current_user()["id"],)).fetchall()
    return render_template("favorites.html", listings=rows, favs={r["id"] for r in rows})


# ---------- messaging ----------
@app.route("/listing/<int:lid>/message", methods=["POST"])
@login_required
def send_message(lid):
    db, me = get_db(), current_user()
    l = db.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
    if not l: abort(404)
    body = request.form.get("body", "").strip()
    to = request.form.get("to", type=int) or l["user_id"]
    if me["id"] == l["user_id"]:
        # seller replying: must be to someone who has messaged about this listing
        if not db.execute("SELECT 1 FROM messages WHERE listing_id=? AND sender_id=?", (lid, to)).fetchone():
            abort(400)
    else:
        to = l["user_id"]
    if not body or len(body) > 1000:
        flash("Message must be 1-1000 characters.", "error")
    else:
        db.execute("INSERT INTO messages(listing_id,sender_id,recipient_id,body,created_at) VALUES(?,?,?,?,?)",
                   (lid, me["id"], to, body, now()))
        db.commit()
        flash("Message sent.", "ok")
    return redirect(request.form.get("back") if (request.form.get("back") or "").startswith("/")
                    else url_for("listing", lid=lid))


@app.route("/messages")
@login_required
def inbox():
    me = current_user()["id"]
    rows = get_db().execute(
        """SELECT m.listing_id, l.title, CASE WHEN m.sender_id=? THEN m.recipient_id ELSE m.sender_id END other_id,
                  MAX(m.id) last_id, SUM(CASE WHEN m.recipient_id=? AND m.is_read=0 THEN 1 ELSE 0 END) unread
           FROM messages m JOIN listings l ON l.id=m.listing_id
           WHERE m.sender_id=? OR m.recipient_id=?
           GROUP BY m.listing_id, other_id ORDER BY last_id DESC""", (me, me, me, me)).fetchall()
    db = get_db()
    threads = []
    for r in rows:
        last = db.execute("SELECT body, created_at FROM messages WHERE id=?", (r["last_id"],)).fetchone()
        other = db.execute("SELECT name FROM users WHERE id=?", (r["other_id"],)).fetchone()
        threads.append(dict(r, body=last["body"], at=last["created_at"], other=other["name"]))
    return render_template("inbox.html", threads=threads)


@app.route("/messages/<int:lid>/<int:other>")
@login_required
def thread(lid, other):
    db, me = get_db(), current_user()["id"]
    l = db.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
    o = db.execute("SELECT id,name FROM users WHERE id=?", (other,)).fetchone()
    if not l or not o: abort(404)
    msgs = db.execute(
        """SELECT * FROM messages WHERE listing_id=? AND
           ((sender_id=? AND recipient_id=?) OR (sender_id=? AND recipient_id=?)) ORDER BY id""",
        (lid, me, other, other, me)).fetchall()
    if not msgs: abort(404)
    db.execute("UPDATE messages SET is_read=1 WHERE listing_id=? AND recipient_id=? AND sender_id=?",
               (lid, me, other))
    db.commit()
    return render_template("thread.html", l=l, o=o, msgs=msgs)


# ---------- report ----------
@app.route("/listing/<int:lid>/report", methods=["POST"])
@login_required
def report(lid):
    reason = request.form.get("reason", "").strip()[:500]
    if reason:
        db = get_db()
        db.execute("INSERT INTO reports(listing_id,user_id,reason,created_at) VALUES(?,?,?,?)",
                   (lid, current_user()["id"], reason, now()))
        db.commit()
        flash("Thanks, we'll review this listing.", "ok")
    return redirect(url_for("listing", lid=lid))


@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(400)
def err(e):
    return render_template("error.html", e=e), e.code


init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("DEBUG") == "1", host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
