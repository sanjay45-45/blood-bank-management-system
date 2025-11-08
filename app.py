
from flask import Flask, render_template, request, redirect, session, flash, url_for
import sqlite3, hashlib, pandas as pd
from pathlib import Path
from sklearn.neighbors import NearestNeighbors
import math

DB_PATH = 'blood_bank.db'
app = Flask(__name__, static_folder='static', template_folder='templates')
app.secret_key = 'replace_with_a_random_secret_for_prod'

def db_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def hash_pw(p): return hashlib.sha256(p.encode()).hexdigest()

def parse_float(v, default=None):
    try:
        if v is None or str(v).strip()=='':
            return default
        return float(v)
    except Exception:
        return default

def compatible(donor_bg, donor_rh, req_bg, req_rh):
    if donor_bg == req_bg and donor_rh == req_rh: return True
    if donor_bg == 'O': return True
    if donor_rh == '-' and req_rh == '+': return True
    if donor_bg == 'A' and req_bg in ('A','AB'): return True
    if donor_bg == 'B' and req_bg in ('B','AB'): return True
    if donor_bg == 'AB' and req_bg == 'AB': return True
    return False

def haversine(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return float('inf')
    R = 6371
    phi1,phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2-lat1)
    dlambda = math.radians(lon2-lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return 2*R*math.asin(math.sqrt(a))

@app.context_processor
def inject_now():
    return {'year': 2025}

@app.route('/')
def index():
    conn = db_conn()
    donors = conn.execute('SELECT * FROM donors ORDER BY id DESC LIMIT 12').fetchall()
    conn.close()
    return render_template('index.html', donors=donors)

@app.route('/register', methods=('GET','POST'))
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        email = request.form['email'].strip()
        pwd = hash_pw(request.form['password'])
        role = request.form.get('role','donor')
        conn = db_conn()
        try:
            conn.execute("INSERT INTO users (username,email,password,role) VALUES (?,?,?,?)", (username,email,pwd,role))
            conn.commit()
            flash('Registered! Please login.','success')
            return redirect('/login')
        except Exception:
            flash('User already exists','error')
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/login', methods=('GET','POST'))
def login():
    if request.method=='POST':
        username = request.form['username'].strip()
        pwd = hash_pw(request.form['password'])
        conn = db_conn()
        user = conn.execute('SELECT * FROM users WHERE username=? AND password=?',(username,pwd)).fetchone()
        conn.close()
        if user:
            session['user'] = dict(user)
            flash('Welcome back!','success')
            return redirect('/')
        flash('Invalid credentials','error')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    flash('Logged out','success')
    return redirect('/')

@app.route('/donor/register', methods=('GET','POST'))
def donor_register():
    if request.method=='POST':
        d = request.form
        lat = parse_float(d.get('latitude'))
        lon = parse_float(d.get('longitude'))
        conn = db_conn()
        conn.execute('''INSERT INTO donors (name,email,phone,blood_group,rh,age,last_donation_days,latitude,longitude,city,available)
            VALUES (?,?,?,?,?,?,?,?,?,?,1)''', (d['name'], d.get('email'), d.get('phone'), d['blood_group'], d.get('rh','+'),
              int(d.get('age') or 30), int(d.get('last_donation_days') or 90),
              lat, lon, d.get('city') or 'Unknown'))
        conn.commit(); conn.close()
        flash('Donor registered!','success')
        return redirect(url_for('donor_list'))
    return render_template('donor_register.html')

@app.route('/donors')
def donor_list():
    conn = db_conn()
    donors = conn.execute('SELECT * FROM donors').fetchall()
    conn.close()
    return render_template('donor_list.html', donors=donors)

@app.route('/donor/<int:donor_id>')
def donor_profile(donor_id):
    conn = db_conn()
    d = conn.execute('SELECT * FROM donors WHERE id=?',(donor_id,)).fetchone()
    conn.close()
    return render_template('donor_profile.html', d=d)

@app.route('/patient/request', methods=('GET','POST'))
def patient_request():
    if request.method == 'POST':
        d = request.form
        req_lat = parse_float(d.get('latitude'))
        req_lon = parse_float(d.get('longitude'))
        req_bg = d['blood_group'].strip()
        req_rh = d.get('rh', '+').strip()
        req_city = (d.get('city') or '').strip().lower()

        # persist the request
        conn = db_conn()
        conn.execute(
            '''INSERT INTO requests (name,phone,blood_group,rh,units_needed,city,latitude,longitude)
               VALUES (?,?,?,?,?,?,?,?)''',
            (d['name'], d.get('phone'), req_bg, req_rh,
             int(d.get('units_needed') or 1), d.get('city') or 'Unknown', req_lat, req_lon)
        )
        conn.commit()

        # load donors
        donors_df = pd.read_sql_query('SELECT * FROM donors WHERE available=1', conn)
        conn.close()

        # compatibility column (strict check)
        donors_df['compatible'] = donors_df.apply(
            lambda row: compatible(row['blood_group'], row['rh'], req_bg, req_rh),
            axis=1
        )
        donors_df = donors_df[donors_df['compatible'] == True]

        # normalize city column for comparison
        donors_df['city_norm'] = donors_df['city'].fillna('').str.strip().str.lower()

        # 1) Prefer same-city matches (including donors with missing coords but same city)
        city_matches = donors_df[donors_df['city_norm'] == req_city].copy()
        city_matches['distance_km'] = city_matches.apply(
            lambda r: haversine(req_lat, req_lon, r['latitude'], r['longitude']) if (req_lat is not None and req_lon is not None and pd.notna(r['latitude']) and pd.notna(r['longitude'])) else None,
            axis=1
        )
        city_matches = city_matches.sort_values(['distance_km'], na_position='last').to_dict('records')

        # 2) If not enough city matches, include nearby compatible donors within MAX_DISTANCE_KM
        MAX_DISTANCE_KM = 200  # adjust as needed
        matches = city_matches.copy()
        if len(matches) < 10:
            donors_with_coords = donors_df.dropna(subset=['latitude','longitude']).copy()
            # compute distances only if request provided coords
            if req_lat is not None and req_lon is not None and not donors_with_coords.empty:
                donors_with_coords['dist_km'] = donors_with_coords.apply(
                    lambda r: haversine(req_lat, req_lon, r['latitude'], r['longitude']), axis=1
                )
                nearby = donors_with_coords[donors_with_coords['dist_km'] <= MAX_DISTANCE_KM].sort_values('dist_km')
                # append those not already in matches (by id)
                existing_ids = {m['id'] for m in matches}
                for _, row in nearby.iterrows():
                    if row['id'] not in existing_ids:
                        matches.append({
                            **row.drop(labels=['dist_km','city_norm']).to_dict(),
                            'distance_km': row['dist_km']
                        })
                        existing_ids.add(row['id'])
                        if len(matches) >= 30:
                            break

        # 3) Finally append compatible donors without coords (if they are not already included and are in same city)
        donors_no_coords = donors_df[(donors_df['latitude'].isna()) | (donors_df['longitude'].isna())].copy()
        for _, r in donors_no_coords.iterrows():
            if req_city and r['city_norm'] == req_city:
                if all(m.get('id') != r['id'] for m in matches):
                    rec = r.to_dict()
                    rec['distance_km'] = None
                    matches.append(rec)

        return render_template('search_results.html', matches=matches, req={'name':d['name'],'blood_group':req_bg,'city':d.get('city','')})
    return render_template('patient_request.html')

@app.route('/donor/delete/<int:donor_id>', methods=['POST'])
def donor_delete(donor_id):
    if 'user' not in session or session['user'].get('role') != 'admin':
        flash('Only admin can delete donors', 'error')
        return redirect(url_for('donor_list'))
    conn = db_conn()
    conn.execute('DELETE FROM donors WHERE id=?', (donor_id,))
    conn.commit()
    conn.close()
    flash('Donor deleted', 'success')
    return redirect(url_for('donor_list'))

@app.route('/admin')
def admin():
    if 'user' not in session or session['user']['role'] != 'admin':
        flash('Admin only','error'); return redirect('/')
    conn = db_conn()
    donors = conn.execute('SELECT COUNT(*) as c FROM donors').fetchone()['c']
    requests = conn.execute('SELECT COUNT(*) as c FROM requests').fetchone()['c']
    conn.close()
    return render_template('admin.html', donors=donors, requests=requests)

if __name__ == '__main__':
    if not Path(DB_PATH).exists():
        print("Database not found. Run 'python init_db.py' first.")
    app.run(debug=True, host='127.0.0.1', port=5000)
