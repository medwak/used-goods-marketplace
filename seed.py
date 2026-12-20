"""Create demo users and listings. Usage: python seed.py
Demo logins: wanjiku@example.com / amina@example.com, password: password123"""
import random, os, struct, zlib
from werkzeug.security import generate_password_hash
import app as A

def png(path, rgb, w=640, h=480):
    # tiny solid-colour placeholder PNG, no Pillow needed
    row = b"\x00" + bytes(rgb) * w
    raw = row * h
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    open(path, "wb").write(data)

ITEMS = [
 ("Samsung Galaxy A54 128GB", "Phones & Tablets", "Good", 28000, "Nairobi", "Used for one year, battery health great, comes with charger and case. Small scratch on the back."),
 ("iPhone 11 64GB Black", "Phones & Tablets", "Fair", 32000, "Nairobi", "Works perfectly, screen replaced once. Battery at 81%. No box."),
 ("3-seater fabric sofa", "Furniture", "Good", 18500, "Nakuru", "Grey sofa, very comfortable, no tears. Buyer collects."),
 ("HP EliteBook 840 G5 i5 8GB", "Electronics", "Like new", 42000, "Nairobi", "8th gen i5, 256GB SSD, 8GB RAM, Windows 11. Great for office work."),
 ("Ramtons 2-door fridge 220L", "Appliances", "Good", 15000, "Mombasa", "Cools well, quiet, moving out so must sell."),
 ("Mountain bike 26 inch", "Sports & Fitness", "Good", 9500, "Kisumu", "21-speed, new tyres, recently serviced."),
 ("Wooden dining table + 4 chairs", "Furniture", "Fair", 12000, "Thika", "Solid mahogany. Some marks on the top, sturdy."),
 ("Canon EOS 2000D with 18-55 lens", "Electronics", "Good", 36000, "Nairobi", "Low shutter count, bag and two batteries included."),
 ("Kids bunk bed with mattresses", "Baby & Kids", "Good", 22000, "Kiambu", "Steel frame, two mattresses included."),
 ("Toyota Vitz 2012 front bumper", "Vehicles & Parts", "Good", 4500, "Nairobi", "Original bumper, no cracks."),
 ("Electric kettle 1.7L", "Appliances", "Like new", 1200, "Eldoret", "Used a handful of times."),
 ("Men's leather jacket, size L", "Fashion", "Good", 3500, "Nairobi", "Genuine leather, warm, zip works well."),
 ("Bosch cordless drill set", "Tools & Equipment", "Good", 6500, "Machakos", "Two batteries, charger and 30 bits."),
 ("Harry Potter complete box set", "Books & Media", "Good", 5000, "Nyeri", "All 7 books, paperback."),
 ("Sony PS4 Slim 500GB + 2 pads", "Electronics", "Good", 27000, "Nairobi", "Comes with FIFA and Spider-Man."),
 ("Garden chairs set of 4", "Home & Garden", "Fair", 3200, "Mombasa", "Plastic, UV-faded but solid."),
]
COLORS = [(31,122,77),(52,152,219),(231,126,34),(142,68,173),(192,57,43),(44,62,80),(22,160,133),(127,140,141)]

A.init_db()
import sqlite3
db = sqlite3.connect(A.DB_PATH)
if db.execute("SELECT COUNT(*) FROM listings").fetchone()[0]:
    print("Database already has listings; skipping seed."); raise SystemExit
users = []
for n, e, p, loc in [("Wanjiku M.", "wanjiku@example.com", "0712 000 111", "Nairobi"),
                     ("Amina O.", "amina@example.com", "0733 000 222", "Mombasa")]:
    c = db.execute("INSERT INTO users(name,email,phone,location,password_hash,created_at) VALUES(?,?,?,?,?,?)",
                   (n, e, p, loc, generate_password_hash("password123"), A.now()))
    users.append(c.lastrowid)
random.seed(4)
for i, (t, cat, cond, price, loc, desc) in enumerate(ITEMS):
    c = db.execute("""INSERT INTO listings(user_id,title,description,category,condition,price,negotiable,location,views,created_at)
                      VALUES(?,?,?,?,?,?,?,?,?,datetime('now',?))""",
                   (users[i % 2], t, desc, cat, cond, price, 1, loc, random.randint(3, 120), f"-{i*7} hours"))
    fn = f"seed_{i}.png"
    png(os.path.join(A.UPLOAD_DIR, fn), COLORS[i % len(COLORS)])
    db.execute("INSERT INTO images(listing_id,filename) VALUES(?,?)", (c.lastrowid, fn))
db.commit()
print("Seeded 2 users and", len(ITEMS), "listings.")
