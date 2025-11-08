
import sqlite3, hashlib, csv
from pathlib import Path

DB = Path('blood_bank.db')

def hash_pw(p): return hashlib.sha256(p.encode()).hexdigest()

def init():
    conn = sqlite3.connect(DB)
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE, email TEXT, password TEXT, role TEXT)''')

    c.execute('''CREATE TABLE IF NOT EXISTS donors (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT, phone TEXT,
        blood_group TEXT, rh TEXT, age INTEGER, last_donation_days INTEGER,
        latitude REAL, longitude REAL, city TEXT, available INTEGER DEFAULT 1)''')

    c.execute('''CREATE TABLE IF NOT EXISTS requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT,
        blood_group TEXT, rh TEXT, units_needed INTEGER, city TEXT,
        latitude REAL, longitude REAL, status TEXT DEFAULT 'open', created_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')

    admin_pw = hash_pw('admin123')
    try:
        c.execute("INSERT INTO users (username,email,password,role) VALUES (?,?,?,?)", 
                  ('admin','admin@bloodbank.com',admin_pw,'admin'))
    except Exception:
        pass

    conn.commit()

    csv_file = Path('data/sample_donors.csv')
    if csv_file.exists():
        with open(csv_file, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for r in reader:
                c.execute("SELECT id FROM donors WHERE email=? OR phone=?", (r['email'], r['phone']))
                if c.fetchone(): continue
                def safefloat(x):
                    try:
                        if x is None or str(x).strip()=='': return None
                        return float(x)
                    except:
                        return None
                lat = safefloat(r.get('latitude'))
                lon = safefloat(r.get('longitude'))
                c.execute('''INSERT INTO donors(name,email,phone,blood_group,rh,age,last_donation_days,latitude,longitude,city,available)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (
                    r['name'], r['email'], r['phone'], r['blood_group'], r.get('rh','+'),
                    int(r.get('age',30)), int(r.get('last_donation_days',60)),
                    lat, lon, r.get('city','Unknown'), 1
                ))
    conn.commit()
    conn.close()
    print('DB initialized and seeded (if sample_donors.csv present).')

if __name__ == '__main__':
    init()
