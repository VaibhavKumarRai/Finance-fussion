from flask import Flask, render_template, request, jsonify, redirect, url_for
import sqlite3
import yfinance as yf
from datetime import datetime, timedelta
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

DB_PATH = "transactions.db"

# ------------ DB SETUP ------------
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                amount REAL NOT NULL,
                description TEXT
            )
        """)
        conn.commit()

def get_all_transactions():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM transactions")
    rows = cursor.fetchall()
    conn.close()
    return rows


# ------------ STOCKS CONFIG ------------
INDIAN_STOCKS = {
    'OLA':      {'symbol': 'OLA.NS',       'name': 'Ola Electric Mobility'},
    'VARDHMAN': {'symbol': 'VTL.NS',       'name': 'Vardhman Textiles'},
    'WAAREE':   {'symbol': 'WAAREE.NS',    'name': 'Waaree Energies'},
    'GODFREY':  {'symbol': 'GODFRYPHLP.NS','name': 'Godfrey Phillips India'},
    'BSE':      {'symbol': 'BSE.NS',       'name': 'BSE Limited'},
    'JIOFIN':   {'symbol': 'JIOFIN.NS',    'name': 'Jio Financial Services'},
    'ZOMATO':   {'symbol': 'ZOMATO.NS',    'name': 'Zomato Limited'},
    'MAZAGON':  {'symbol': 'MAZDOCK.NS',   'name': 'Mazagon Dock Shipbuilders'},
    'IRFC':     {'symbol': 'IRFC.NS',      'name': 'Indian Railway Finance Corp'}
}

# ------------ HELPERS ------------
def _safe_round(value, ndigits=2, default=0.0):
    try:
        if value is None:
            return default
        return round(float(value), ndigits)
    except Exception:
        return default

def get_stock_data(symbol: str):
    """Fetch near real-time stock data using yfinance with safe fallbacks."""
    try:
        t = yf.Ticker(symbol)

        fi = getattr(t, "fast_info", None)
        info = {}
        try:
            if fi:
                info = {
                    "last_price": getattr(fi, "last_price", None),
                    "previous_close": getattr(fi, "previous_close", None),
                    "day_high": getattr(fi, "day_high", None),
                    "day_low": getattr(fi, "day_low", None),
                    "year_high": getattr(fi, "year_high", None),
                    "year_low": getattr(fi, "year_low", None),
                    "market_cap": getattr(fi, "market_cap", None),
                    "volume": getattr(fi, "volume", None),
                    "ten_day_average_volume": getattr(fi, "ten_day_average_volume", None),
                }
        except Exception:
            info = {}

        if not info.get("last_price"):
            try:
                i = t.info or {}
            except Exception:
                i = {}
            info.setdefault("last_price", i.get("currentPrice") or i.get("regularMarketPrice"))
            info.setdefault("previous_close", i.get("previousClose"))
            info.setdefault("day_high", i.get("dayHigh"))
            info.setdefault("day_low", i.get("dayLow"))
            info.setdefault("year_high", i.get("fiftyTwoWeekHigh"))
            info.setdefault("year_low", i.get("fiftyTwoWeekLow"))
            info.setdefault("market_cap", i.get("marketCap"))
            info.setdefault("volume", i.get("volume"))
            info.setdefault("ten_day_average_volume", i.get("averageVolume10days") or i.get("averageVolume"))

        current_price = info.get("last_price")
        previous_close = info.get("previous_close")

        if current_price is None or previous_close is None:
            try:
                hist = t.history(period="2d")
                if not hist.empty:
                    current_price = current_price or hist["Close"].iloc[-1]
                    if len(hist) >= 2:
                        previous_close = previous_close or hist["Close"].iloc[-2]
                    else:
                        previous_close = previous_close or hist["Close"].iloc[-1]
            except Exception:
                pass

        current_price = _safe_round(current_price, 2, 0.0)
        previous_close = _safe_round(previous_close, 2, 0.0)

        change = current_price - previous_close if previous_close else 0.0
        change_percent = (change / previous_close * 100) if previous_close else 0.0

        volume = info.get("volume") or 0
        avg_volume = info.get("ten_day_average_volume") or 0
        try:
            volume_change = ((volume - avg_volume) / avg_volume * 100) if avg_volume else 0.0
        except Exception:
            volume_change = 0.0

        return {
            'symbol': symbol,
            'current_price': current_price,
            'previous_close': previous_close,
            'change': _safe_round(change, 2, 0.0),
            'change_percent': _safe_round(change_percent, 2, 0.0),
            'volume': int(volume) if volume else 0,
            'avg_volume': int(avg_volume) if avg_volume else 0,
            'volume_change': _safe_round(volume_change, 2, 0.0),
            'market_cap': info.get('market_cap') or 0,
            'day_high': info.get('day_high') or 0,
            'day_low': info.get('day_low') or 0,
            '52_week_high': info.get('year_high') or 0,
            '52_week_low': info.get('year_low') or 0
        }
    except Exception as e:
        print(f"[get_stock_data] Error for {symbol}: {e}")
        return None

def get_historical_data(symbol: str, period: str = '1mo'):
     
    try:
        t = yf.Ticker(symbol)
        hist = t.history(period=period)
        if hist is None or hist.empty:
            return []
        data = []
        for date, row in hist.iterrows():
            data.append({
                'date': date.strftime('%Y-%m-%d'),
                'open': _safe_round(row.get('Open'), 2, 0.0),
                'high': _safe_round(row.get('High'), 2, 0.0),
                'low': _safe_round(row.get('Low'), 2, 0.0),
                'close': _safe_round(row.get('Close'), 2, 0.0),
                'volume': int(row.get('Volume') or 0)
            })
        return data
    except Exception as e:
        print(f"[get_historical_data] Error for {symbol}: {e}")
        return []

# ------------ PAGES ------------
@app.route('/')
def index():
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM transactions')
        transactions = c.fetchall()
    return render_template('index.html', transactions=transactions)

@app.route('/yf')
def YF():
    return render_template('YF.html')

@app.route('/gst')
def gst_calculator():
    return render_template('gst_calculator.html')

@app.route('/emi')
def emi():
    return render_template('emi.html')
@app.route('/SIP_ca')
def SIP_ca():
    return render_template('SIP_ca.html')

# ------------ TRANSACTIONS CRUD ------------
@app.route('/add', methods=['GET', 'POST'])
def add_transaction():
    if request.method == 'POST':
        txn_type = request.form['type']
        amount = float(request.form['amount'])
        description = request.form.get('description', '')

        with sqlite3.connect(DB_PATH) as conn:
            c = conn.cursor()
            c.execute(
                'INSERT INTO transactions (type, amount, description) VALUES (?, ?, ?)',
                (txn_type, amount, description)
            )
            conn.commit()
        return redirect(url_for('index'))
    return render_template('add_transaction.html')

@app.route('/delete/<int:id>')
def delete_transaction(id):
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()
        c.execute('DELETE FROM transactions WHERE id = ?', (id,))
        conn.commit()
    return redirect(url_for('index'))

@app.route("/transaction-history")
def transaction_history():
    transactions = get_all_transactions()
    return render_template("transaction_history.html", transactions=transactions)

#STOCK APIs
@app.route('/api/stocks')
def api_get_stocks():
    stocks_data = []
    for key, meta in INDIAN_STOCKS.items():
        data = get_stock_data(meta['symbol'])
        if data:
            data['name'] = meta['name']
            data['key'] = key
            stocks_data.append(data)
    return jsonify({'status': 'success', 'data': stocks_data})

@app.route('/api/stock/<symbol>')
def api_get_single_stock(symbol):
    key = symbol.upper()
    if key in INDIAN_STOCKS:
        meta = INDIAN_STOCKS[key]
        data = get_stock_data(meta['symbol'])
        if data:
            data['name'] = meta['name']
            data['key'] = key
            data['history'] = get_historical_data(meta['symbol'])
            return jsonify({'status': 'success', 'data': data})
    return jsonify({'status': 'error', 'message': 'Stock not found'}), 404

@app.route('/api/volume-shockers')
def api_get_volume_shockers():
    shockers = []
    for key, meta in INDIAN_STOCKS.items():
        data = get_stock_data(meta['symbol'])
        if data and data['volume_change'] > 20:
            shockers.append({
                'name': meta['name'],
                'symbol': key,
                'volume': data['volume'],
                'volume_change': data['volume_change'],
                'current_price': data['current_price'],
                'change_percent': data['change_percent']
            })
    shockers.sort(key=lambda x: x['volume_change'], reverse=True)
    return jsonify({'status': 'success', 'data': shockers[:5]})

@app.route('/api/portfolio')
def api_get_portfolio():
    # demo stub
    return jsonify({
        'status': 'success',
        'data': {
            'invested': 24500.90,
            'current': 30080.57,
            'change': 5579.67,
            'change_percent': 22.77,
            'holdings': []
        }
    })

@app.route('/api/search')
def api_search_stocks():
    query = request.args.get('q', '').upper()
    results = []
    if query:
        for key, meta in INDIAN_STOCKS.items():
            if query in key or query in meta['name'].upper():
                results.append({
                    'symbol': key,
                    'name': meta['name'],
                    'exchange': 'NSE'
                })
    return jsonify({'status': 'success', 'data': results})

@app.route('/api/intraday/<symbol>')
def api_get_intraday(symbol):
    key = symbol.upper()
    if key in INDIAN_STOCKS:
        sym = INDIAN_STOCKS[key]['symbol']
        try:
            t = yf.Ticker(sym)
            intraday = t.history(period='1d', interval='1m')
            data = []
            if intraday is not None and not intraday.empty:
                for ts, row in intraday.iterrows():
                    data.append({
                        'time': ts.strftime('%H:%M'),
                        'price': _safe_round(row.get('Close'), 2, 0.0),
                        'volume': int(row.get('Volume') or 0)
                    })
            return jsonify({'status': 'success', 'data': data})
        except Exception as e:
            print(f"[api_get_intraday] Error for {sym}: {e}")
    return jsonify({'status': 'error', 'message': 'Could not fetch intraday data'}), 404

# ------------ MAIN ------------
if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)
