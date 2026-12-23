import yfinance as yf
import json
from datetime import datetime, timezone

SYMBOLS = ['AMZN', 'COIN', 'DIS', 'HODL', 'JOBY', 'MRNA', 'NET', 'NFLX', 'NVDA', 'SNAP', 'TSLA', 'ZM', 'SPCX', 'MSFT', 'GOOGL', 'META', 'BABA', 'TCEHY']

data = {}
try:
    tickers = yf.Tickers(' '.join(SYMBOLS))
    for sym in SYMBOLS:
        try:
            t = tickers.tickers[sym]
            fi = t.fast_info
            price = fi.last_price
            prev  = fi.previous_close
            # Official close of the session before the latest one. fast_info's
            # previous_close can include after-hours trades, which skews day change.
            try:
                closes = t.history(period='10d', interval='1d', auto_adjust=False)['Close'].dropna()
                if len(closes) >= 2:
                    price = float(closes.iloc[-1])
                    prev  = float(closes.iloc[-2])
            except Exception as e:
                print(f"  {sym} history error: {e}")
            chg   = round(price - prev, 4) if price and prev else None
            chgPct= round((price - prev) / prev * 100, 4) if price and prev else None
            data[sym] = {
                'price':     round(price, 4) if price else None,
                'change':    chg,
                'changePct': chgPct,
                'prevClose': round(prev, 4) if prev else None,
            }
            try:
                mc = fi.market_cap
                if mc: data[sym]['marketCap'] = int(mc)
            except Exception:
                pass
            print(f"  {sym}: ${price}")
        except Exception as e:
            print(f"  {sym} error: {e}")
            data[sym] = {'price': None, 'change': None, 'changePct': None, 'prevClose': None}
except Exception as e:
    print(f"Tickers error: {e}")

output = {
    'updated': datetime.now(timezone.utc).isoformat(),
    'prices': data
}
with open('prices.json', 'w') as f:
    json.dump(output, f, indent=2)
print("Done. prices.json written.")
