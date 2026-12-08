"""Refresh exchange_rates from a free public API (no key needed).

    python update_rates.py

Run it once a day (cron / your host's scheduler). Prices shown to customers are
converted with these rates; the rate used is frozen on each order (orders.fx_rate).
Optional markup covers currency-conversion fees: FX_MARKUP=0.03 adds 3 %.
"""
import os
from decimal import Decimal

import requests

import config
from db import get_db

API = os.environ.get("FX_API_URL", "https://open.er-api.com/v6/latest/INR")
MARKUP = Decimal(os.environ.get("FX_MARKUP", "0.03"))


def main():
    data = requests.get(API, timeout=20).json()
    if data.get("result") != "success":
        raise SystemExit(f"rate API error: {data}")
    rates = data["rates"]
    conn = get_db()
    cur = conn.cursor()
    for code in config.SUPPORTED_CURRENCIES:
        if code == "INR":
            rate = Decimal(1)
        elif code in rates:
            rate = (Decimal(str(rates[code])) * (1 + MARKUP)).quantize(Decimal("0.00000001"))
        else:
            print(f"  ! no rate for {code}, keeping the old one")
            continue
        cur.execute("INSERT INTO exchange_rates (currency, rate_per_inr) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE rate_per_inr=VALUES(rate_per_inr)", (code, rate))
        print(f"  1 INR = {rate} {code}")
    conn.commit()
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
