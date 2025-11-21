from flask import Flask, render_template, request, redirect, url_for, session, g, flash, jsonify
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import os

DATABASE = 'finance.db'
SECRET_KEY = os.environ.get('SECRET_KEY', 'replace_this_with_a_random_secret_in_production')

app = Flask(__name__)
app.config.from_object(__name__)
app.secret_key = SECRET_KEY

# --- Database helpers ---

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    conn = get_db()
    cur = conn.execute(query, args)
    conn.commit()
    return cur.lastrowid

# --- Optional: initialize DB via function ---

def init_db():
    with app.app_context():
        with open('schema.sql', mode='r') as f:
            get_db().executescript(f.read())
    print('Initialized the database.')

# If you want to auto-initialize when running directly, uncomment below:
# if __name__ == '__main__' and not os.path.exists(DATABASE):
#     init_db()

# --- Routes ---

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        if not name or not email or not password:
            flash('Please fill all fields.', 'danger')
            return render_template('register.html')
        hashed = generate_password_hash(password)
        try:
            execute_db('INSERT INTO users (name, email, password) VALUES (?, ?, ?)', (name, email, hashed))
            flash('Registration successful. Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already registered.', 'danger')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        user = query_db('SELECT * FROM users WHERE email = ?', (email,), one=True)
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['user_id']
            session['name'] = user['name']
            flash('Logged in successfully.', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    uid = session['user_id']
    # totals
    income_row = query_db("SELECT IFNULL(SUM(amount),0) AS total FROM transactions WHERE user_id = ? AND type='income'", (uid,), one=True)
    expense_row = query_db("SELECT IFNULL(SUM(amount),0) AS total FROM transactions WHERE user_id = ? AND type='expense'", (uid,), one=True)
    total_income = income_row['total'] if income_row else 0
    total_expense = expense_row['total'] if expense_row else 0
    balance = total_income - total_expense

    # Recent transactions
    recent = query_db('SELECT * FROM transactions WHERE user_id = ? ORDER BY date DESC LIMIT 10', (uid,))

    # Category-wise sums for chart
    categories = query_db("SELECT category, SUM(amount) as total FROM transactions WHERE user_id = ? AND type='expense' GROUP BY category", (uid,))
    cat_labels = [row['category'] or 'Uncategorized' for row in categories]
    cat_values = [row['total'] for row in categories]

    # Monthly trend (last 6 months)
    months = []
    month_vals = []
    now = datetime.now()
    for i in range(5, -1, -1):
        # calculate month/year n months ago
        month_index = (now.month - i - 1) % 12 + 1
        year = now.year if now.month - i > 0 else now.year - 1
        label = f"{year}-{month_index:02d}"
        months.append(label)
        row = query_db("SELECT IFNULL(SUM(CASE WHEN type='expense' THEN -amount WHEN type='income' THEN amount ELSE 0 END),0) as net FROM transactions WHERE user_id = ? AND strftime('%Y-%m', date)=?", (uid, label), one=True)
        month_vals.append(row['net'] if row else 0)

    return render_template('dashboard.html', total_income=total_income, total_expense=total_expense, balance=balance, recent=recent, cat_labels=cat_labels, cat_values=cat_values, months=months, month_vals=month_vals)

@app.route('/add', methods=['GET', 'POST'])
def add_transaction():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        uid = session['user_id']
        try:
            amount = float(request.form['amount'])
        except ValueError:
            flash('Invalid amount.', 'danger')
            return redirect(url_for('add_transaction'))
        ttype = request.form['type']
        category = request.form.get('category') or 'Uncategorized'
        date = request.form.get('date') or datetime.now().strftime('%Y-%m-%d')
        note = request.form.get('note')
        execute_db('INSERT INTO transactions (user_id, amount, type, category, date, note) VALUES (?, ?, ?, ?, ?, ?)', (uid, amount, ttype, category, date, note))
        flash('Transaction added.', 'success')
        return redirect(url_for('dashboard'))
    return render_template('add_transaction.html')

# Simple API endpoint returning transactions as JSON (useful for AJAX or mobile clients)
@app.route('/api/transactions')
def api_transactions():
    if 'user_id' not in session:
        return jsonify({'error': 'unauthorized'}), 401
    uid = session['user_id']
    rows = query_db('SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC', (uid,))
    out = [dict(r) for r in rows]
    return jsonify(out)

if __name__ == '__main__':
    # Create DB file if not exists (safe-guard for quick start)
    if not os.path.exists(DATABASE):
        init_db()
    app.run(debug=True)
