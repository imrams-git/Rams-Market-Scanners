#!/usr/bin/env python3
"""
S&P 500 screener for the "Hilega-Milega" indicator (US market).

Same indicator and same buy rule as the NIFTY 500 version, adapted to US stocks:

    _rsi   = rsi(close, 9)
    wma_21 = wma(_rsi, 21)   -> plotted red,   "Strength"
    ema_3  = ema(_rsi, 3)    -> plotted green, "Price"

Buy screen (--mode buy, the default):
    RSI(9) > 50
    AND the green line (ema_3 of RSI) is above 50 today and was <= 50 on each of
        the previous `--prior-bars` bars (default 2, use 3 for a slower cross)
    AND the red line (wma_21 of RSI) is above 45, below the green line, and rising

All three indicators use Pine's own seeding, so the numbers match TradingView:
RSI uses Wilder / ta.rma (SMA-seeded), EMA uses ta.ema (SMA-seeded), WMA is a
plain linear-weighted mean.

Universe and data
-----------------
Constituents: S&P 500, scraped from Wikipedia's current list (the GitHub
s-and-p-500-companies CSV is the fallback), cached to sp500_constituents.csv.
Prices: Yahoo Finance daily bars, and hourly bars for the 4-hour timeframe.

Timeframes
----------
D (daily, default), 4H (4-hour) and W (weekly). Weekly candles are built by
resampling the daily series with the week starting Monday, and 4-hour candles
by resampling Yahoo's hourly series onto the US session, so the 4H bars start
at 09:30 and 13:30 New York time exactly as on a TradingView 4-hour chart.
Any other timeframe is rejected on purpose.

Unbroken volume levels
----------------------
Every buy-screen match is then passed through the CV Alert level scan: on each
of 1H, 2H, 4H and D it finds the nearest unbroken high-volume level above CMP,
using only bars from the last 6 months (--level-months), and the reported
target is the highest of those timeframes. A level is broken by any later wick
beyond it. Results are sorted by % from CMP to that target, and stocks with no
unbroken level are kept at the bottom and labelled. Weekly is not scanned.
D2Ern is the number of calendar days to the next earnings date from Yahoo.

Usage
-----
    python sp500_hilega_milega_screener.py                 # daily, buy screen + levels
    python sp500_hilega_milega_screener.py --tf 4H          # 4-hour
    python sp500_hilega_milega_screener.py --tf W           # weekly
    python sp500_hilega_milega_screener.py --prior-bars 3   # slower cross
    python sp500_hilega_milega_screener.py --mode bullish   # looser screen
    python sp500_hilega_milega_screener.py --selftest

Requires: requests, pandas, numpy, lxml (for the Wikipedia table).
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

VERSION = "1.3.0"

SP500_WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
SP500_GITHUB_CSV = ("https://raw.githubusercontent.com/datasets/s-and-p-500-companies/"
                    "main/data/constituents.csv")
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"

TF_LABEL = {
    "D": "Daily",
    "W": "Weekly (weeks start Monday)",
    "4H": "4-hour (bars start 09:30 and 13:30 ET)",
}


def normalize_tf(value: str) -> str:
    """Accept daily, 4-hour or weekly; anything else is refused."""
    v = str(value).strip().upper()
    mapping = {
        "D": "D", "1D": "D", "DAILY": "D", "DAY": "D",
        "4H": "4H", "H4": "4H", "240M": "4H", "240": "4H",
        "W": "W", "1W": "W", "1WK": "W", "WEEKLY": "W", "WEEK": "W",
    }
    if v not in mapping:
        raise SystemExit(
            f"Unsupported timeframe {value!r}. Supported: D (daily), 4H (4-hour), W (weekly)."
        )
    return mapping[v]


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/json,*/*",
}

RSI_LEN = 9
WMA_LEN = 21
EMA_LEN = 3


# --------------------------------------------------------------------------
# indicators (Pine-exact)
# --------------------------------------------------------------------------
def rma(values: np.ndarray, n: int) -> np.ndarray:
    """Pine ta.rma: SMA seed over the first n values, then alpha = 1/n."""
    values = np.asarray(values, dtype=float)
    out = np.full(values.shape, np.nan)
    if len(values) < n:
        return out
    out[n - 1] = np.mean(values[:n])
    alpha = 1.0 / n
    for i in range(n, len(values)):
        out[i] = out[i - 1] + alpha * (values[i] - out[i - 1])
    return out


def ema_pine(values: np.ndarray, n: int) -> np.ndarray:
    """Pine ta.ema: SMA seed over the first n values, then alpha = 2/(n+1)."""
    values = np.asarray(values, dtype=float)
    out = np.full(values.shape, np.nan)
    if len(values) < n:
        return out
    out[n - 1] = np.mean(values[:n])
    alpha = 2.0 / (n + 1)
    for i in range(n, len(values)):
        out[i] = alpha * values[i] + (1 - alpha) * out[i - 1]
    return out


def wma_pine(values: np.ndarray, n: int) -> np.ndarray:
    """Pine ta.wma: linear weights 1..n on the last n values."""
    values = np.asarray(values, dtype=float)
    out = np.full(values.shape, np.nan)
    if len(values) < n:
        return out
    w = np.arange(1, n + 1, dtype=float)
    wsum = w.sum()
    for i in range(n - 1, len(values)):
        window = values[i - n + 1 : i + 1]
        if np.isnan(window).any():
            continue
        out[i] = float(np.dot(window, w) / wsum)
    return out


def rsi_pine(close: np.ndarray, n: int = RSI_LEN) -> np.ndarray:
    """Pine ta.rsi: 100 - 100/(1+rma(gain)/rma(loss))."""
    close = np.asarray(close, dtype=float)
    out = np.full(close.shape, np.nan)
    if len(close) < n + 1:
        return out
    change = np.diff(close)
    up = np.maximum(change, 0.0)
    dn = np.maximum(-change, 0.0)
    ru = rma(up, n)
    rd = rma(dn, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = np.where(rd > 0, ru / rd, np.inf)
    rsi_vals = 100.0 - 100.0 / (1.0 + rs)
    out[1:] = rsi_vals
    return out


def _leading_nan_strip(series: np.ndarray) -> tuple[np.ndarray, int]:
    arr = np.asarray(series, dtype=float)
    start = 0
    while start < len(arr) and np.isnan(arr[start]):
        start += 1
    return arr[start:], start


def indicator_frame(close: np.ndarray) -> pd.DataFrame:
    """RSI9, EMA3-of-RSI and WMA21-of-RSI on the same index as `close`."""
    close = np.asarray(close, dtype=float)
    rsi = rsi_pine(close, RSI_LEN)
    rsi_clean, offset = _leading_nan_strip(rsi)
    ema3 = np.full(close.shape, np.nan)
    wma21 = np.full(close.shape, np.nan)
    if len(rsi_clean):
        e = ema_pine(rsi_clean, EMA_LEN)
        w = wma_pine(rsi_clean, WMA_LEN)
        ema3[offset:] = e
        wma21[offset:] = w
    return pd.DataFrame({"close": close, "rsi": rsi, "ema3": ema3, "wma21": wma21})


# --------------------------------------------------------------------------
# data access
# --------------------------------------------------------------------------
def yahoo_symbol(symbol: str) -> str:
    """US ticker -> Yahoo ticker: class shares use a dash (BRK.B -> BRK-B)."""
    return symbol.replace(".", "-")


def fetch_constituents(cache_path: str, refresh: bool = False) -> pd.DataFrame:
    """S&P 500 list from Wikipedia, with the GitHub CSV as fallback."""
    if os.path.exists(cache_path) and not refresh:
        df = pd.read_csv(cache_path)
        if {"Symbol", "Company Name"}.issubset(df.columns):
            print(f"Universe: {len(df)} symbols (cached: {cache_path})", file=sys.stderr)
            return df
    errors = []

    try:
        r = requests.get(SP500_WIKI_URL, headers=HEADERS, timeout=30)
        r.raise_for_status()
        raw = pd.read_html(io.StringIO(r.text))[0]
        df = pd.DataFrame({
            "Symbol": raw["Symbol"].astype(str).str.strip(),
            "Company Name": raw["Security"].astype(str).str.strip(),
            "Industry": raw["GICS Sector"].astype(str).str.strip()
            if "GICS Sector" in raw.columns else "",
        })
        if len(df) < 400:
            raise ValueError(f"only {len(df)} rows parsed")
        df.to_csv(cache_path, index=False)
        print(f"Universe: {len(df)} symbols (downloaded from Wikipedia)", file=sys.stderr)
        return df
    except Exception as exc:  # noqa: BLE001 - fall back to the GitHub CSV
        errors.append(f"Wikipedia: {type(exc).__name__}: {exc}")

    try:
        r = requests.get(SP500_GITHUB_CSV, headers=HEADERS, timeout=30)
        r.raise_for_status()
        raw = pd.read_csv(io.StringIO(r.text))
        df = pd.DataFrame({
            "Symbol": raw["Symbol"].astype(str).str.strip(),
            "Company Name": raw["Security"].astype(str).str.strip(),
            "Industry": raw["GICS Sector"].astype(str).str.strip()
            if "GICS Sector" in raw.columns else "",
        })
        df.to_csv(cache_path, index=False)
        print(f"Universe: {len(df)} symbols (downloaded from the GitHub dataset)", file=sys.stderr)
        return df
    except Exception as exc:  # noqa: BLE001 - reported below
        errors.append(f"GitHub CSV: {type(exc).__name__}: {exc}")

    raise SystemExit(
        "Could not download the S&P 500 constituent list.\n  "
        + "\n  ".join(errors)
        + "\nPass --universe your_list.csv with a 'Symbol' column, or retry later."
    )


def resample_weekly(frame: pd.DataFrame) -> pd.DataFrame:
    """Daily bars -> weekly bars: week starts Monday, last close, summed volume."""
    return (
        frame.resample("W-MON", label="left", closed="left")
        .agg({"close": "last", "volume": "sum"})
        .dropna(subset=["close"])
    )


def resample_4h(frame: pd.DataFrame) -> pd.DataFrame:
    """Hourly bars -> 4-hour US bars starting 09:30 and 13:30 New York time.

    Grouped on the local wall clock (first half of the session before 13:30,
    second half after) rather than with a fixed resample offset, because a
    fixed offset slips by an hour once US daylight saving changes.
    """
    t = frame.index
    minutes = t.hour * 60 + t.minute
    day = pd.Series([d for d in t.date], index=t)
    part = pd.Series((minutes >= 13 * 60 + 30).astype(int), index=t)
    grouped = frame.groupby([day, part])
    out = pd.DataFrame({
        "close": grouped["close"].last(),
        "volume": grouped["volume"].sum(),
    })
    labels = [
        pd.Timestamp(d).tz_localize("America/New_York")
        + pd.Timedelta(hours=9, minutes=30 + 240 * int(p))
        for d, p in out.index
    ]
    out.index = pd.DatetimeIndex(labels)
    return out.sort_index().dropna(subset=["close"])


def fetch_close(symbol: str, tf: str = "D", rng: str = "2y",
                retries: int = 3) -> pd.DataFrame | None:
    """Daily or weekly OHLCV for one US ticker from Yahoo Finance, or None.

    Daily candles are downloaded directly. Weekly candles are resampled from
    them (week starting Monday, last close, summed volume), so the weekly and
    daily screens always see the same underlying prices.
    """
    url = YAHOO_CHART.format(sym=quote(yahoo_symbol(symbol), safe=""))
    interval = "1h" if tf == "4H" else "1d"
    params = {"range": rng, "interval": interval, "includePrePost": "false"}
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=25)
            if r.status_code == 429:
                time.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code != 200:
                return None
            payload = r.json()
            result = (payload.get("chart") or {}).get("result")
            if not result:
                return None
            res = result[0]
            ts = res.get("timestamp") or []
            quote_data = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            close = quote_data.get("close") or []
            volume = quote_data.get("volume") or []
            if not ts or not close:
                return None
            n = min(len(ts), len(close))
            vols = list(volume[:n]) + [None] * (n - len(volume[:n]))
            idx = pd.to_datetime(
                np.asarray(ts[:n], dtype="int64"), unit="s", utc=True
            ).tz_convert("America/New_York")
            if tf != "4H":
                idx = idx.normalize()  # keep the intraday clock for 4-hour bars
            frame = pd.DataFrame(
                {
                    "close": pd.to_numeric(pd.Series(close[:n]), errors="coerce").to_numpy(dtype=float),
                    "volume": pd.to_numeric(pd.Series(vols), errors="coerce").to_numpy(dtype=float),
                },
                index=idx,
            )
            frame = (
                frame[~frame.index.duplicated(keep="last")]
                .dropna(subset=["close"])
                .sort_index()
            )
            if len(frame) < 60:
                return None
            if tf == "W":
                frame = resample_weekly(frame)
            elif tf == "4H":
                frame = resample_4h(frame)
            if len(frame) < 40:
                return None
            return frame
        except Exception:  # noqa: BLE001 - network/JSON hiccup, retry
            time.sleep(1.0 * (attempt + 1))
    return None


# --------------------------------------------------------------------------
# analysis
# --------------------------------------------------------------------------
def _bar_label(ts: pd.Timestamp) -> str:
    """Date only for daily/weekly bars, date and time for intraday bars."""
    if ts.hour == 0 and ts.minute == 0:
        return ts.strftime("%Y-%m-%d")
    return ts.strftime("%Y-%m-%d %H:%M")


def analyse(symbol: str, frame: pd.DataFrame, rise_bars: int = 1) -> dict | None:
    close = frame["close"].to_numpy(dtype=float)
    volume = frame["volume"].to_numpy(dtype=float)
    if len(close) < WMA_LEN + RSI_LEN + 5:
        return None
    ind = indicator_frame(close)
    last = ind.iloc[-1]
    if pd.isna(last["wma21"]) or pd.isna(last["ema3"]):
        return None

    ema3 = ind["ema3"].to_numpy()
    wma21 = ind["wma21"].to_numpy()
    rsi = ind["rsi"].to_numpy()

    # bars since the most recent EMA3-above-WMA21 cross
    bars_since_cross = None
    for back in range(1, min(len(ind), 260)):
        i = len(ind) - back
        if i < 1:
            break
        prev_diff = ema3[i - 1] - wma21[i - 1]
        cur_diff = ema3[i] - wma21[i]
        if np.isnan(prev_diff) or np.isnan(cur_diff):
            break
        if prev_diff <= 0 < cur_diff:
            bars_since_cross = back - 1
            break

    # bars since the green line (EMA3 of RSI) crossed the 50 level upwards
    bars_since_cross50 = None
    for back in range(1, min(len(ind), 60)):
        i = len(ind) - back
        if i < 1:
            break
        a, b = ema3[i - 1], ema3[i]
        if np.isnan(a) or np.isnan(b):
            break
        if a <= 50 < b:
            bars_since_cross50 = back - 1
            break

    # red line (WMA21 of RSI) rising over the last `rise_bars` bars
    j = len(wma21) - 1 - max(1, rise_bars)
    wma_rising = bool(
        j >= 0
        and np.isfinite(wma21[-1])
        and np.isfinite(wma21[j])
        and wma21[-1] > wma21[j]
    )

    # how many bars before today the green line spent at or below 50
    prior_below = 0
    for k in range(2, min(len(ema3), 22)):
        if np.isfinite(ema3[-k]) and ema3[-k] <= 50:
            prior_below += 1
        else:
            break

    cross_today = bars_since_cross == 0
    prev_close = close[-2] if len(close) > 1 else np.nan
    avg_vol = float(np.nanmean(volume[-20:])) if np.isfinite(volume[-20:]).any() else float("nan")
    chg = (close[-1] / prev_close - 1.0) * 100.0 if prev_close else float("nan")
    turnover_m = (avg_vol * close[-1] / 1e6) if np.isfinite(avg_vol) else float("nan")

    return {
        "Symbol": symbol,
        "Close": round(float(close[-1]), 2),
        "Chg%": round(float(chg), 2),
        "AvgVol20": int(avg_vol) if np.isfinite(avg_vol) else 0,
        "TurnoverM": round(float(turnover_m), 2) if np.isfinite(turnover_m) else 0.0,
        "RSI9": round(float(rsi[-1]), 2),
        "EMA3": round(float(ema3[-1]), 2),
        "WMA21": round(float(wma21[-1]), 2),
        "Spread": round(float(ema3[-1] - wma21[-1]), 2),
        "State": "Bullish" if ema3[-1] > wma21[-1] else "Bearish",
        "CrossUpToday": "Yes" if cross_today else "No",
        "BarsSinceCrossUp": bars_since_cross if bars_since_cross is not None else -1,
        "Cross50Today": "Yes" if bars_since_cross50 == 0 else "No",
        "BarsSinceCross50": bars_since_cross50 if bars_since_cross50 is not None else -1,
        "WMA21Rising": "Yes" if wma_rising else "No",
        "PriorBarsBelow50": prior_below,
        "LastBar": _bar_label(frame.index[-1]),
    }


def apply_screen(df: pd.DataFrame, mode: str, max_bars: int, min_rsi: float,
                 min_turnover_m: float, red_low: float = 45.0,
                 prior_bars: int = 2) -> pd.DataFrame:
    df = df[df["TurnoverM"] >= min_turnover_m]
    if mode == "buy":
        df = df[
            (df["RSI9"] > 50)
            & (df["BarsSinceCross50"] >= 0)
            & (df["BarsSinceCross50"] < max_bars)
            & (df["PriorBarsBelow50"] >= prior_bars)
            & (df["WMA21"] > red_low)
            & (df["WMA21"] < df["EMA3"])
            & (df["WMA21Rising"] == "Yes")
        ]
        df = df.sort_values(["BarsSinceCross50", "RSI9"], ascending=[True, False])
        return df.reset_index(drop=True)
    if mode == "bullish":
        df = df[(df["State"] == "Bullish") & (df["RSI9"] > max(min_rsi, 50.0))]
    elif mode == "cross":
        df = df[
            (df["BarsSinceCrossUp"] >= 0)
            & (df["BarsSinceCrossUp"] < max_bars)
            & (df["RSI9"] > min_rsi)
        ]
    elif mode == "bearish":
        df = df[(df["State"] == "Bearish") & (df["RSI9"] < 50.0)]
    elif mode != "all":
        raise SystemExit(f"unknown --mode {mode!r} (use buy|bullish|cross|bearish|all)")
    if mode != "bearish":
        df = df.sort_values(["BarsSinceCrossUp", "RSI9"], ascending=[True, False],
                            na_position="last")
    else:
        df = df.sort_values("RSI9", ascending=True)
    return df.reset_index(drop=True)


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------
COLS = ["Symbol", "Company", "TF", "Close", "Chg%", "TurnoverM", "RSI9", "EMA3", "WMA21",
        "Spread", "State", "CrossUpToday", "BarsSinceCrossUp", "LastBar"]


def print_table(df: pd.DataFrame, limit: int) -> None:
    if df.empty:
        print("\nNo stocks matched the screen.")
        return
    view = df.head(limit)[[c for c in COLS if c in df.columns]].copy()
    view["Company"] = view["Company"].astype(str).str.slice(0, 34)
    headers = list(view.columns)
    widths = {h: max(len(h), *(len(str(v)) for v in view[h])) for h in headers}
    line = "  ".join(h.ljust(widths[h]) for h in headers)
    print("\n" + line)
    print("-" * len(line))
    for _, row in view.iterrows():
        print("  ".join(str(row[h]).ljust(widths[h]) for h in headers))


# --------------------------------------------------------------------------
# self test
# --------------------------------------------------------------------------
def selftest() -> int:
    ok = True

    # 1. monotonic rise -> RSI 100, monotonic fall -> RSI 0
    up = np.arange(1, 200, dtype=float)
    down = up[::-1].copy()
    r_up = rsi_pine(up)[-1]
    r_dn = rsi_pine(down)[-1]
    print(f"RSI all-gains  = {r_up:.4f} (expect 100)")
    print(f"RSI all-losses = {r_dn:.4f} (expect 0)")
    ok &= abs(r_up - 100) < 1e-9 and abs(r_dn - 0) < 1e-9

    # 2. rma/ema/wma against brute force
    rng = np.random.default_rng(7)
    x = rng.normal(0, 1, 300).cumsum() + 100
    r = rma(x, 9)
    manual = np.mean(x[:9])
    for i in range(9, len(x)):
        manual = manual + (x[i] - manual) / 9.0
    ok &= abs(r[-1] - manual) < 1e-9
    w = wma_pine(x, 21)
    brute = sum(x[-21:][k] * (k + 1) for k in range(21)) / sum(range(1, 22))
    ok &= abs(w[-1] - brute) < 1e-9
    e = ema_pine(x, 3)
    manual_e = np.mean(x[:3])
    for i in range(3, len(x)):
        manual_e = 0.5 * x[i] + 0.5 * manual_e
    ok &= abs(e[-1] - manual_e) < 1e-9
    print(f"rma/ema/wma brute-force match: {ok}")

    # 3. RSI vs an independent pandas implementation (converged region)
    s = pd.Series(x)
    ch = s.diff()
    gain = ch.clip(lower=0).ewm(alpha=1 / 9, adjust=False).mean()
    loss = (-ch.clip(upper=0)).ewm(alpha=1 / 9, adjust=False).mean()
    rsi_pd = (100 - 100 / (1 + gain / loss)).to_numpy()
    mine = rsi_pine(x, 9)
    diff = np.nanmax(np.abs(mine[150:] - rsi_pd[150:]))
    print(f"max |RSI - pandas ewm RSI| after warm-up = {diff:.3e}")
    ok &= diff < 1e-6

    # 4. live data sanity check on one real symbol, daily and weekly
    d = fetch_close("AAPL", "D", "10y")
    if d is None:
        print("live-data check: SKIPPED (Yahoo unreachable)")
    else:
        ind = indicator_frame(d["close"].to_numpy(dtype=float))
        last = ind.iloc[-1]
        print(f"AAPL daily last bar {d.index[-1].date()}: close={last['close']:.2f} "
              f"RSI9={last['rsi']:.2f} EMA3={last['ema3']:.2f} WMA21={last['wma21']:.2f}")
        ok &= 0 <= last["rsi"] <= 100 and not pd.isna(last["ema3"]) and not pd.isna(last["wma21"])

        w = resample_weekly(d)
        if w is None:
            print("weekly resample check: SKIPPED")
        else:
            same_close = abs(float(w["close"].iloc[-1]) - float(d["close"].iloc[-1])) < 1e-9
            monday = w.index[-1].weekday() == 0
            print(f"weekly bars={len(w)} last week starts {w.index[-1].date()} "
                  f"(Monday={monday}), weekly close matches daily={same_close}")
            ok &= same_close and monday and len(w) > 40
            wind = indicator_frame(w["close"].to_numpy(dtype=float)).iloc[-1]
            print(f"AAPL weekly: RSI9={wind['rsi']:.2f} EMA3={wind['ema3']:.2f} "
                  f"WMA21={wind['wma21']:.2f}")
            ok &= 0 <= wind["rsi"] <= 100 and not pd.isna(wind["ema3"]) and not pd.isna(wind["wma21"])

    # 5. 4-hour bars: two per session, starting 09:30 and 13:30 ET
    h = fetch_close("AAPL", "4H", "2y")
    if h is None:
        print("4H check: SKIPPED (no hourly data)")
    else:
        times = sorted({t.strftime("%H:%M") for t in h.index})
        days = h.groupby(h.index.date).size()
        two_per_day = int((days == 2).sum())
        print(f"4H bars={len(h)} start times={times} days={len(days)} days with 2 bars={two_per_day}")
        ok &= times == ["09:30", "13:30"] and two_per_day >= 0.9 * len(days)

    # 6. unbroken high-volume levels on a synthetic frame
    idx = pd.date_range("2024-01-01 09:30", periods=40, freq="D", tz="America/New_York")
    vol = np.full(40, 1000.0)
    vol[10] = 5000.0
    high = np.full(40, 105.0)
    high[10] = 110.0
    low = np.full(40, 99.0)
    low[10] = 98.0
    close = np.full(40, 100.0)
    frame = pd.DataFrame({"open": close, "high": high, "low": low, "close": close, "volume": vol}, index=idx)
    up, up_ago, down, down_ago = unbroken_levels(frame, 100.0, 10, 2.0, skip_last=1)
    print(f"level test: above={up} ({up_ago} bars ago) below={down} (expect 110.0 / 29 / 98.0)")
    ok &= up == 110.0 and down == 98.0 and up_ago == 29

    high2 = high.copy()
    high2[25] = 111.0  # a wick one cent over the level
    up2, _, _, _ = unbroken_levels(frame.assign(high=high2), 100.0, 10, 2.0, skip_last=1)
    print(f"level test: wick to 111 breaks the 110 level -> above={up2} (expect None)")
    ok &= up2 is None

    high3 = high.copy()
    high3[-1] = 108.0          # huge-volume last bar that does not clear 110
    vol3 = vol.copy()
    vol3[-1] = 9000.0
    up3, _, _, _ = unbroken_levels(
        pd.DataFrame({"open": close, "high": high3, "low": low, "close": close, "volume": vol3}, index=idx),
        100.0, 10, 2.0, skip_last=1)
    print(f"level test: newest bar cannot create a level -> above={up3} (expect 110.0)")
    ok &= up3 == 110.0

    high4 = high.copy()
    high4[-1] = 112.0          # newest bar wicks through 110, so that level is broken
    up4, _, _, _ = unbroken_levels(
        pd.DataFrame({"open": close, "high": high4, "low": low, "close": close, "volume": vol3}, index=idx),
        100.0, 10, 2.0, skip_last=1)
    print(f"level test: newest bar still breaks an older level -> above={up4} (expect None)")
    ok &= up4 is None

    # 7. 2H / 4H bins built from the same hourly series
    hh = fetch_ohlcv("AAPL", "1h", "2y")
    if hh is not None:
        two = session_resample(hh, 120)
        four = session_resample(hh, 240)
        t2 = sorted({t.strftime("%H:%M") for t in two.index})
        t4 = sorted({t.strftime("%H:%M") for t in four.index})
        print(f"resample: 2H starts={t2} bars={len(two)} | 4H starts={t4} bars={len(four)}")
        ok &= t2 == ["09:30", "11:30", "13:30", "15:30"] and t4 == ["09:30", "13:30"]

    # 8. other timeframes must be refused
    try:
        normalize_tf("1h")
        rejected = False
    except SystemExit:
        rejected = True
    print(f"intraday timeframe rejected: {rejected}")
    ok &= rejected

    print("\nSELFTEST:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# volume "unbroken level" scanner (the CV Alert high/low lines)
# --------------------------------------------------------------------------
LEVEL_TFS = ["1H", "2H", "4H", "D"]
MARKET_NAME = "S&P 500 (US)"
MARKET_FILE = "sp500"
CACHE_FILE = "sp500_constituents.csv"
SESSION_OPEN_MIN = 9 * 60 + 30  # 09:30 New York
TZ_NAME = "America/New_York"


def yahoo_ticker(symbol: str) -> str:
    """US ticker -> Yahoo ticker (class shares use a dash)."""
    return symbol.replace(".", "-")


def fetch_ohlcv(symbol: str, interval: str, rng: str, retries: int = 3) -> pd.DataFrame | None:
    """Full OHLCV frame from Yahoo, stamped in New York time."""
    url = YAHOO_CHART.format(sym=quote(yahoo_symbol(symbol), safe=""))
    params = {"range": rng, "interval": interval, "includePrePost": "false"}
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=30)
            if r.status_code == 429:
                time.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code != 200:
                return None
            res = (r.json().get("chart") or {}).get("result")
            if not res:
                return None
            res = res[0]
            q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            ts = res.get("timestamp") or []
            if not ts:
                return None
            cols = {}
            for key in ("open", "high", "low", "close", "volume"):
                series = list(q.get(key) or [])
                series = series[: len(ts)] + [None] * max(0, len(ts) - len(series))
                cols[key] = pd.to_numeric(pd.Series(series), errors="coerce").to_numpy(dtype=float)
            idx = pd.to_datetime(np.asarray(ts, dtype="int64"), unit="s", utc=True).tz_convert(
                "America/New_York"
            )
            frame = pd.DataFrame(cols, index=idx)
            frame = frame[~frame.index.duplicated(keep="last")].dropna(subset=["close"]).sort_index()
            if len(frame) < 30:
                return None
            return frame
        except Exception:  # noqa: BLE001 - network/JSON hiccup, retry
            time.sleep(1.0 * (attempt + 1))
    return None


def session_resample(frame: pd.DataFrame, minutes_per_bin: int) -> pd.DataFrame:
    """Hourly bars -> fixed-size bins counted from the 09:30 ET open.

    120 minutes gives 2H bars at 09:30 / 11:30 / 13:30 / 15:30, 240 gives 4H
    bars at 09:30 / 13:30 - the same split a TradingView intraday chart uses.
    Bins are taken from the local clock, so US daylight saving cannot shift them.
    """
    minutes = frame.index.hour * 60 + frame.index.minute
    day = pd.Series([d for d in frame.index.date], index=frame.index)
    bin_id = pd.Series((minutes - SESSION_OPEN_MIN) // minutes_per_bin, index=frame.index)
    grouped = frame.groupby([day, bin_id])
    out = pd.DataFrame({
        "open": grouped["open"].first(),
        "high": grouped["high"].max(),
        "low": grouped["low"].min(),
        "close": grouped["close"].last(),
        "volume": grouped["volume"].sum(),
    })
    labels = [
        pd.Timestamp(d).tz_localize("America/New_York")
        + pd.Timedelta(minutes=SESSION_OPEN_MIN + minutes_per_bin * int(b))
        for d, b in out.index
    ]
    out.index = pd.DatetimeIndex(labels)
    return out.sort_index().dropna(subset=["close"])


def weekly_from_daily(frame: pd.DataFrame) -> pd.DataFrame:
    """Daily OHLCV -> weekly bars, week starting Monday."""
    return (
        frame.resample("W-MON", label="left", closed="left")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["close"])
    )


def unbroken_levels(frame: pd.DataFrame, cmp: float, rv_len: int = 10,
                    rv_thr: float = 2.0, skip_last: int = 1,
                    lookback: int = 0) -> tuple:
    """Nearest unbroken high-volume level above and below CMP.

    Returns (level_above, bars_ago_above, level_below, bars_ago_below), where
    bars_ago is counted in bars of this timeframe back from the latest bar.

    Levels are both lines the CV Alert script draws: the high and the low of a
    bar whose volume is more than rv_thr
    times the rv_len-bar average - the same bars the CV Alert script draws
    lines on. It counts as broken once any later bar trades beyond it, so a
    wick above the level is enough. The most recent `skip_last` bars do not
    create levels, so a still-forming bar cannot supply a trivial target, though
    it still counts when testing whether an older level was broken; `lookback`
    limits how many bars back a level may come from (0 = all).
    """
    n = len(frame)
    if n < rv_len + 2:
        return None, None, None, None
    vol = frame["volume"].to_numpy(dtype=float)
    hi = frame["high"].to_numpy(dtype=float)
    lo = frame["low"].to_numpy(dtype=float)
    avg = pd.Series(vol).rolling(rv_len).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        rv = np.where(avg > 0, vol / avg, np.nan)
    # only these bars may create a level; the newest skip_last bars may not,
    # but they still count when testing whether an older level was broken
    first = max(0, n - lookback) if lookback else 0
    last = n - 1 - max(0, skip_last)
    above, below = [], []
    for i in range(first, last + 1):
        if not np.nan_to_num(rv[i], nan=0.0) > rv_thr:
            continue
        bars_ago = (n - 1) - i
        for level in (hi[i], lo[i]):
            if not np.isfinite(level):
                continue
            if level > cmp:
                later = hi[i + 1:]
                if later.size == 0 or not np.isfinite(later).any() or np.nanmax(later) <= level:
                    above.append((float(level), bars_ago))
            elif level < cmp:
                later = lo[i + 1:]
                if later.size == 0 or not np.isfinite(later).any() or np.nanmin(later) >= level:
                    below.append((float(level), bars_ago))
    best_up = min(above, key=lambda x: x[0]) if above else (None, None)
    best_dn = max(below, key=lambda x: x[0]) if below else (None, None)
    return best_up[0], best_up[1], best_dn[0], best_dn[1]


_EARN_LOCK = threading.Lock()
_EARN_STATE = {"session": None, "crumb": ""}


def _earnings_session():
    """Yahoo session plus the crumb that quoteSummary requires."""
    with _EARN_LOCK:
        if _EARN_STATE["session"] is None:
            session = requests.Session()
            session.headers.update(HEADERS)
            try:
                session.get("https://fc.yahoo.com", timeout=20)
            except Exception:  # noqa: BLE001 - the crumb call below will fail if this did
                pass
            try:
                r = session.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=20)
                if r.status_code == 200:
                    _EARN_STATE["crumb"] = r.text.strip()
            except Exception:  # noqa: BLE001
                pass
            _EARN_STATE["session"] = session
        return _EARN_STATE["session"], _EARN_STATE["crumb"]


_EARN_CACHE: dict = {}


def next_earnings(symbol: str):
    """(date, is_estimate) of the next earnings date, or (None, None)."""
    if symbol in _EARN_CACHE:
        return _EARN_CACHE[symbol]
    result = (None, None)
    session, crumb = _earnings_session()
    if crumb:
        with _EARN_LOCK:
            try:
                r = session.get(
                    "https://query1.finance.yahoo.com/v10/finance/quoteSummary/"
                    + quote(yahoo_ticker(symbol), safe=""),
                    params={"modules": "calendarEvents", "crumb": crumb}, timeout=25)
                if r.status_code == 200:
                    ev = r.json()["quoteSummary"]["result"][0]["calendarEvents"]["earnings"]
                    today = pd.Timestamp.now(tz="America/New_York").date()
                    dates = []
                    for item in ev.get("earningsDate") or []:
                        raw = item.get("raw")
                        if raw:
                            d = pd.Timestamp(raw, unit="s", tz="UTC").tz_convert("America/New_York").date()
                            if d >= today:
                                dates.append(d)
                    if dates:
                        result = (min(dates), bool(ev.get("isEarningsDateEstimate")))
            except Exception:  # noqa: BLE001 - earnings are optional context
                result = (None, None)
    _EARN_CACHE[symbol] = result
    return result


_VAL_CACHE: dict = {}


def valuation(symbol: str) -> dict:
    """PE, forward PE, price-to-book and market cap from Yahoo quoteSummary."""
    if symbol in _VAL_CACHE:
        return _VAL_CACHE[symbol]
    out = {"PE": None, "FwdPE": None, "PB": None, "MktCapB": None}
    session, crumb = _earnings_session()
    if crumb:
        with _EARN_LOCK:
            try:
                r = session.get(
                    "https://query1.finance.yahoo.com/v10/finance/quoteSummary/"
                    + quote(yahoo_ticker(symbol), safe=""),
                    params={"modules": "summaryDetail,defaultKeyStatistics,price",
                            "crumb": crumb}, timeout=25)
                if r.status_code == 200:
                    res = r.json()["quoteSummary"]["result"][0]
                    sd = res.get("summaryDetail") or {}
                    ks = res.get("defaultKeyStatistics") or {}
                    pr = res.get("price") or {}

                    def raw(block, key):
                        v = block.get(key)
                        return v.get("raw") if isinstance(v, dict) else v

                    out["PE"] = raw(sd, "trailingPE") or raw(ks, "trailingPE")
                    out["FwdPE"] = raw(sd, "forwardPE") or raw(ks, "forwardPE")
                    out["PB"] = raw(ks, "priceToBook")
                    cap = raw(sd, "marketCap") or raw(pr, "marketCap")
                    out["MktCapB"] = round(cap / 1e9, 1) if cap else None
            except Exception:  # noqa: BLE001 - valuation is optional context
                pass
    for k in ("PE", "FwdPE", "PB"):
        v = out[k]
        out[k] = round(float(v), 2) if v else None   # Yahoo sometimes returns 0
    _VAL_CACHE[symbol] = out
    return out


def level_scan(symbol: str, rv_len: int = 10, rv_thr: float = 2.0,
               tfs: list[str] | None = None, skip_last: int = 1,
               lookback: int = 0, months: int = 6) -> dict:
    """Unbroken-level targets for one symbol across the requested timeframes."""
    tfs = tfs or LEVEL_TFS
    hourly = fetch_ohlcv(symbol, "1h", "2y")
    daily = fetch_ohlcv(symbol, "1d", "10y")
    empty = {"Symbol": symbol, "CMP": None, "Target": None, "TargetTF": "",
             "BarsAgo": None, "PctToTarget": None, "Support": None,
             "LevelNote": "no price data"}
    for tf in tfs:
        empty[f"Lvl_{tf}"] = None
    if hourly is None or daily is None:
        return empty

    frames = {
        "1H": hourly,
        "2H": session_resample(hourly, 120),
        "4H": session_resample(hourly, 240),
        "D": daily,
    }
    if months and months > 0:
        for tf in list(frames):
            frame = frames[tf]
            if frame is None or frame.empty:
                continue
            frames[tf] = frame[frame.index >= frame.index[-1] - pd.DateOffset(months=int(months))]

    cmp = float(hourly["close"].iloc[-1])
    # some tickers have no hourly history (Yahoo then returns daily bars for a
    # 1h request); those must not be labelled as intraday levels
    intraday_ok = len(hourly) / max(1, hourly.index.normalize().nunique()) >= 2
    ups, downs, levels, ages = {}, [], {}, {}
    for tf in tfs:
        if tf in ("1H", "2H", "4H") and not intraday_ok:
            levels[tf] = None
            continue
        frame = frames.get(tf)
        if frame is None or len(frame) < 15:
            levels[tf] = None
            continue
        up, up_ago, down, _ = unbroken_levels(frame, cmp, rv_len, rv_thr,
                                              skip_last, lookback)
        levels[tf] = up
        ages[tf] = up_ago
        if up is not None:
            ups[tf] = up
        if down is not None:
            downs.append(down)

    close = daily["close"]
    sma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else None
    sma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else None
    hi52 = float(daily["high"].tail(252).max())
    lo52 = float(daily["low"].tail(252).min())
    val = valuation(symbol)
    ern, _ = next_earnings(symbol)
    target_tf = max(ups, key=ups.get) if ups else ""
    target = ups[target_tf] if ups else None
    support = max(downs) if downs else None

    row = {
        "Symbol": symbol,
        "CMP": round(cmp, 2),
        "Target": round(target, 2) if target is not None else None,
        "TargetTF": target_tf,
        "BarsAgo": ages.get(target_tf) if target is not None else None,
        "PctToTarget": round((target / cmp - 1) * 100, 2) if target is not None else None,
        "Support": round(support, 2) if support is not None else None,
        "LevelNote": "" if target is not None else "no unbroken level",
        "D2Ern": (ern - pd.Timestamp.now(tz=TZ_NAME).date()).days if ern else None,
        "SMA50": round(sma50, 2) if sma50 else None,
        "SMA200": round(sma200, 2) if sma200 else None,
        "PctVs50": round((cmp / sma50 - 1) * 100, 2) if sma50 else None,
        "PctVs200": round((cmp / sma200 - 1) * 100, 2) if sma200 else None,
        "High52": round(hi52, 2) if np.isfinite(hi52) else None,
        "Low52": round(lo52, 2) if np.isfinite(lo52) else None,
        "From52High": round((cmp / hi52 - 1) * 100, 2) if np.isfinite(hi52) and hi52 else None,
        "PE": val["PE"], "FwdPE": val["FwdPE"], "PB": val["PB"], "MktCapB": val["MktCapB"],
    }
    for tf in tfs:
        row[f"Lvl_{tf}"] = round(levels[tf], 2) if levels.get(tf) is not None else None
    return row


def print_level_table(df: pd.DataFrame, limit: int) -> None:
    """Second table: CMP, target, % to target, support, per-timeframe levels."""
    cols = [c for c in ["Symbol", "CMP", "Target", "TargetTF", "BarsAgo", "PctToTarget", "Support",
                        "Lvl_1H", "Lvl_2H", "Lvl_4H", "Lvl_D", "LevelNote", "D2Ern"]
            if c in df.columns]
    if df.empty or not cols:
        return
    view = df.head(limit)[cols].copy()
    for c in cols:
        if c in ("Symbol", "TargetTF", "LevelNote"):
            view[c] = view[c].fillna("").astype(str)
        elif c in ("BarsAgo", "D2Ern"):
            view[c] = view[c].apply(lambda v: "" if pd.isna(v) else str(int(v)))
        else:
            view[c] = view[c].apply(lambda v: "" if pd.isna(v) else f"{float(v):.2f}")
    headers = list(view.columns)
    widths = {h: max(len(h), *(len(str(v)) for v in view[h])) for h in headers}
    line = "  ".join(h.ljust(widths[h]) for h in headers)
    print("\n" + line)
    print("-" * len(line))
    for _, row in view.iterrows():
        print("  ".join(str(row[h]).ljust(widths[h]) for h in headers))


def run_screen(tf: str = "D", mode: str = "buy", prior_bars: int = 2,
               red_low: float = 45.0, rise_bars: int = 1, max_bars: int = 1,
               min_turnover: float = 0.0, workers: int = 6, limit: int = 0,
               level_months: int = 6, rv_thr: float = 2.0, rv_len: int = 10,
               skip_last: int = 1, lookback: int = 0, levels: bool = True,
               level_tfs: list | None = None, out_dir: str = "output",
               cache: str | None = None, progress=None) -> dict:
    """Programmatic entry point used by the Streamlit app.

    Runs the screen, the level scan, the DMA/valuation pass, then writes the CSV
    and the Markdown report into `out_dir` and returns everything as a dict.
    """
    def tick(stage, done, total):
        if progress:
            try:
                progress(stage, done, total)
            except Exception:  # noqa: BLE001 - progress must never break a scan
                pass

    tf = normalize_tf(tf)
    period = "10y" if tf == "W" else "2y"
    tfs = [t.strip().upper() for t in (level_tfs or LEVEL_TFS)]
    os.makedirs(out_dir, exist_ok=True)
    cache = cache or os.path.join(out_dir, CACHE_FILE)

    t0 = time.time()
    uni = fetch_constituents(cache)
    symbols = uni["Symbol"].dropna().astype(str).tolist()
    if limit:
        symbols = symbols[:limit]
    names = dict(zip(uni["Symbol"].astype(str), uni.get("Company Name", pd.Series(dtype=str)).astype(str)))
    industries = dict(zip(uni["Symbol"].astype(str), uni.get("Industry", pd.Series(dtype=str)).astype(str)))

    rows, failed, done = [], [], 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(fetch_close, s, tf, period): s for s in symbols}
        for fut in as_completed(futures):
            sym = futures[fut]
            done += 1
            tick("Fetching prices", done, len(symbols))
            try:
                data = fut.result()
            except Exception:  # noqa: BLE001
                data = None
            rec = analyse(sym, data, rise_bars) if data is not None else None
            if rec is None:
                failed.append(sym)
                continue
            rec["Company"] = names.get(sym, "")
            rec["Industry"] = industries.get(sym, "")
            rows.append(rec)

    if not rows:
        raise RuntimeError("No symbol could be priced - check the network and the universe.")

    df = pd.DataFrame(rows)
    df["TF"] = tf
    df = df.sort_values("Symbol").reset_index(drop=True)
    screened = apply_screen(df, mode, max_bars, 50.0, min_turnover, red_low, prior_bars)

    if levels and not screened.empty:
        lv_rows = []
        done = 0
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(level_scan, s, rv_len, rv_thr, tfs, skip_last,
                                   lookback, level_months): s for s in screened["Symbol"]}
            for fut in as_completed(futures):
                done += 1
                tick("Scanning levels", done, len(screened))
                try:
                    lv_rows.append(fut.result())
                except Exception:  # noqa: BLE001
                    lv_rows.append({"Symbol": futures[fut], "LevelNote": "scan failed"})
        screened = screened.merge(pd.DataFrame(lv_rows), on="Symbol", how="left")
        screened = screened.sort_values("PctToTarget", ascending=False,
                                        na_position="last").reset_index(drop=True)

    stamp = pd.Timestamp.now(tz=TZ_NAME).strftime("%Y%m%d")
    base = os.path.join(out_dir, f"{MARKET_FILE}_{tf}_{mode}_{stamp}")
    cols = ["Symbol", "Company", "Industry"] + [c for c in COLS if c not in ("Symbol", "Company")]
    cols += [c for c in ("Cross50Today", "BarsSinceCross50", "PriorBarsBelow50", "WMA21Rising")
             if c in screened.columns]
    cols += [c for c in screened.columns if c.startswith("Lvl_")]
    cols += [c for c in ("CMP", "Target", "TargetTF", "BarsAgo", "PctToTarget", "Support",
                         "LevelNote", "D2Ern", "SMA50", "SMA200", "PctVs50", "PctVs200",
                         "High52", "Low52", "From52High", "PE", "FwdPE", "PB", "MktCapB")
             if c in screened.columns]
    seen, ordered = set(), []
    for c in cols:
        if c in screened.columns and c not in seen:
            seen.add(c)
            ordered.append(c)
    screened[ordered].to_csv(base + ".csv", index=False)

    md_path = base + ".md"
    write_markdown(md_path, screened, {
        "title": f"{MARKET_NAME} - Hilega-Milega buy screen + unbroken levels",
        "subtitle": f"Screen '{mode}' on {TF_LABEL[tf]}",
        "generated": pd.Timestamp.now(tz=TZ_NAME).strftime("%Y-%m-%d %H:%M %Z"),
        "tf": TF_LABEL[tf],
        "last_bar": str(df["LastBar"].mode().iat[0]),
        "analysed": len(df),
        "failed": len(failed),
        "rule": (f"RSI9 > 50; green line (EMA3 of RSI) above 50 after {prior_bars} bar(s) at "
                 f"or below 50; red line (WMA21 of RSI) above {red_low:g}, below the green "
                 f"line and rising. Levels on {','.join(tfs)}, last {level_months} months, "
                 f"RV > {rv_thr:g} vs {rv_len}-bar average, any wick breaks."),
    })

    return {
        "screened": screened,
        "frame": df,
        "analysed": len(df),
        "failed": failed,
        "last_bar": str(df["LastBar"].mode().iat[0]),
        "tf": tf,
        "csv": base + ".csv",
        "md": md_path,
        "elapsed": time.time() - t0,
        "market": MARKET_NAME,
    }


def write_markdown(path: str, df: pd.DataFrame, meta: dict) -> str:
    """Write the scan as a Markdown report (tables via pandas.to_markdown)."""
    def table(cols):
        present = [c for c in cols if c in df.columns]
        if not present or df.empty:
            return "_none_"
        view = df[present].copy()
        for c in view.columns:                      # blanks instead of nan
            if pd.api.types.is_float_dtype(view[c]):
                view[c] = view[c].map(lambda v: "" if pd.isna(v) else f"{v:.2f}")
            elif pd.api.types.is_integer_dtype(view[c]) and view[c].isna().any():
                view[c] = view[c].map(lambda v: "" if pd.isna(v) else f"{int(v)}")
        return view.to_markdown(index=False)

    lines = [
        f"# {meta['title']}",
        "",
        f"*{meta['subtitle']}*",
        "",
        f"- Generated: {meta['generated']}",
        f"- Timeframe: {meta['tf']}  |  Last bar: {meta['last_bar']}",
        f"- Universe: {meta['analysed']} analysed, {meta['failed']} without data",
        f"- Matches: {len(df)}",
        "",
        "## Rule",
        "",
        meta["rule"],
        "",
        f"## Signals ({len(df)})",
        "",
        table(["Symbol", "Company", "Industry", "Close", "Chg%", "TurnoverCr", "TurnoverM",
               "RSI9", "EMA3", "WMA21", "BarsSinceCross50", "PriorBarsBelow50", "LastBar"]),
        "",
        f"## Unbroken levels ({len(df)})",
        "",
        table(["Symbol", "CMP", "Target", "TargetTF", "BarsAgo", "PctToTarget", "Support",
               "Lvl_1H", "Lvl_2H", "Lvl_4H", "Lvl_D", "LevelNote", "D2Ern"]),
        "",
        "## Trend and valuation",
        "",
        table(["Symbol", "CMP", "SMA50", "SMA200", "PctVs50", "PctVs200", "High52", "Low52",
               "From52High", "PE", "FwdPE", "PB", "MktCapB"]),
        "",
        "## Notes",
        "",
        "- Levels are the high/low lines of bars whose volume exceeds the relative-volume "
        "threshold versus its 10-bar average, restricted to the lookback months. "
        "A level counts as broken once any later bar trades beyond it, wicks included.",
        "- Target is the highest of the nearest unbroken level above CMP across the scanned "
        "timeframes; BarsAgo is counted in bars of that timeframe.",
        "- D2Ern is calendar days to the next Yahoo earnings date (an estimate for most names).",
        "- PE, forward PE, price-to-book and market cap come from Yahoo; a blank cell means "
        "the field was not published.",
        "- Screener output, not investment advice.",
        "",
    ]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="S&P 500 screener for the Hilega-Milega (RSI9 / EMA3 / WMA21) indicator."
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    p.add_argument("--universe", default=None,
                   help="CSV with a 'Symbol' column (US tickers). Default: download the S&P 500 list.")
    p.add_argument("--refresh-universe", action="store_true",
                   help="Ignore the cached constituent list and download it again.")
    p.add_argument("--cache", default=None,
                   help="Where to cache the constituent list "
                        f"(default: <out-dir>/sp500_constituents.csv).")
    p.add_argument("--mode", default="buy",
                   choices=["buy", "bullish", "cross", "bearish", "all"],
                   help="buy (default) = RSI>50, green line above 50 after 2 bars at or below "
                        "50, red line above 45, below the green line and rising; "
                        "bullish = EMA3>WMA21 and RSI>50; cross = fresh EMA3/WMA21 cross-up; "
                        "bearish = EMA3<WMA21 and RSI<50; all = everything.")
    p.add_argument("--max-bars", type=int, default=1,
                   help="How many bars back the trigger cross may have happened; 1 = latest bar "
                        "only (default). Used by --mode buy (cross of 50) and --mode cross.")
    p.add_argument("--red-low", type=float, default=45.0,
                   help="--mode buy: the red line (WMA21 of RSI) must be above this (default 45).")
    p.add_argument("--prior-bars", type=int, default=2,
                   help="--mode buy: how many bars before today the green line must have stayed "
                        "at or below 50 (default 2; use 3 for a slower cross).")
    p.add_argument("--rise-bars", type=int, default=1,
                   help="--mode buy: the red line must be higher than it was this many bars ago "
                        "(default 1).")
    p.add_argument("--min-rsi", type=float, default=50.0,
                   help="Minimum RSI(9) for a match (default 50).")
    p.add_argument("--min-turnover-m", type=float, default=0.0,
                   help="Minimum 20-bar average turnover in USD millions: 20 sessions on D, "
                        "20 weeks on W (default 0 = no filter).")
    p.add_argument("--tf", default="D",
                   help="Timeframe: D = daily (default), 4H = 4-hour, W = weekly.")
    p.add_argument("--period", default=None,
                   help="Yahoo history range: default 2y for daily, 10y for weekly.")
    p.add_argument("--workers", type=int, default=6, help="Parallel downloads (default 6).")
    p.add_argument("--limit", type=int, default=0, help="Only screen the first N symbols (testing).")
    p.add_argument("--top", type=int, default=40, help="Rows to print on screen (default 40).")
    p.add_argument("--out-dir", default="output",
                   help="Directory for the CSV, the Markdown report and the constituent cache "
                        "(default: ./output, created if missing).")
    p.add_argument("--out", default=None, help="Output CSV path (default: sp500_hilega_milega_<TF>_<mode>_<date>.csv).")
    p.add_argument("--levels", dest="levels", action="store_true", default=True,
                   help="After the screen, scan unbroken high-volume levels on 1H/2H/4H/D/W and "
                        "sort by %% to the highest target (default: on).")
    p.add_argument("--no-levels", dest="levels", action="store_false",
                   help="Skip the unbroken-level scan and print the plain screen.")
    p.add_argument("--level-tfs", default="1H,2H,4H,D",
                   help="Timeframes for the level scan (default and supported: 1H,2H,4H,D).")
    p.add_argument("--level-months", type=int, default=6,
                   help="Only bars from the last N months on each timeframe may create levels "
                        "(default 6; 0 = all history).")
    p.add_argument("--rv-len", type=int, default=10,
                   help="Bars in the volume average for relative volume (default 10).")
    p.add_argument("--rv-thr", type=float, default=2.0,
                   help="Relative volume above this marks a level bar (default 2.0).")
    p.add_argument("--level-skip-last", type=int, default=1,
                   help="Newest N bars per timeframe do not create levels (default 1).")
    p.add_argument("--level-lookback", type=int, default=0,
                   help="Hard cap on bars back per timeframe, applied after --level-months "
                        "(0 = no bar cap, the default).")
    p.add_argument("--selftest", action="store_true", help="Run indicator self-tests and exit.")
    args = p.parse_args(argv)

    if args.selftest:
        return selftest()

    tf = normalize_tf(args.tf)
    os.makedirs(args.out_dir, exist_ok=True)
    if args.cache is None:
        args.cache = os.path.join(args.out_dir, CACHE_FILE)
    period = args.period or ("10y" if tf == "W" else "2y")

    print(f"Hilega-Milega screener v{VERSION} | tf={tf} ({TF_LABEL[tf]}) | mode={args.mode} | "
          f"RSI{RSI_LEN} / EMA{EMA_LEN} / WMA{WMA_LEN}", file=sys.stderr)

    if args.universe:
        uni = pd.read_csv(args.universe)
        if "Symbol" not in uni.columns:
            raise SystemExit(f"{args.universe}: no 'Symbol' column found.")
        uni["Symbol"] = uni["Symbol"].astype(str).str.strip()
        if "Company Name" not in uni.columns:
            uni["Company Name"] = ""
        if "Industry" not in uni.columns:
            uni["Industry"] = ""
        print(f"Universe: {len(uni)} symbols ({args.universe})", file=sys.stderr)
    else:
        uni = fetch_constituents(args.cache, refresh=args.refresh_universe)

    symbols = uni["Symbol"].dropna().astype(str).tolist()
    if args.limit:
        symbols = symbols[: args.limit]
    names = dict(zip(uni["Symbol"].astype(str), uni.get("Company Name", pd.Series(dtype=str)).astype(str)))
    industries = dict(zip(uni["Symbol"].astype(str), uni.get("Industry", pd.Series(dtype=str)).astype(str)))

    rows: list[dict] = []
    failed: list[str] = []
    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(fetch_close, s, tf, period): s for s in symbols}
        for fut in as_completed(futures):
            sym = futures[fut]
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(symbols)} downloaded ({time.time() - t0:.0f}s)",
                      file=sys.stderr)
            try:
                data = fut.result()
            except Exception:  # noqa: BLE001
                data = None
            if data is None:
                failed.append(sym)
                continue
            rec = analyse(sym, data, args.rise_bars)
            if rec is None:
                failed.append(sym)
                continue
            rec["Company"] = names.get(sym, "")
            rec["Industry"] = industries.get(sym, "")
            rows.append(rec)

    if not rows:
        print("No data could be analysed. Check the network / symbols.", file=sys.stderr)
        return 2

    df = pd.DataFrame(rows)
    df["TF"] = tf
    df = df.sort_values("Symbol").reset_index(drop=True)
    screened = apply_screen(df, args.mode, args.max_bars, args.min_rsi, args.min_turnover_m,
                            args.red_low, args.prior_bars)

    level_cols = ["CMP", "Target", "TargetTF", "BarsAgo", "PctToTarget", "Support",
                  "LevelNote", "D2Ern", "SMA50", "SMA200", "PctVs50", "PctVs200",
                  "High52", "Low52", "From52High", "PE", "FwdPE", "PB", "MktCapB"] + \
        [f"Lvl_{t}" for t in LEVEL_TFS]
    level_cols += [c for c in screened.columns if c.startswith("Lvl_") and c not in level_cols]
    if args.levels and not screened.empty:
        tfs = [t.strip().upper() for t in args.level_tfs.split(",") if t.strip()]
        bad = [t for t in tfs if t not in LEVEL_TFS]
        if bad:
            raise SystemExit(f"unknown --level-tfs {bad}; choose from {LEVEL_TFS}")
        print(f"\nScanning unbroken volume levels for {len(screened)} symbols on "
              f"{','.join(tfs)}, last {args.level_months} months of bars "
              f"(RV>{args.rv_thr:g} vs {args.rv_len}-bar average) ...", file=sys.stderr)
        lv_rows = []
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {pool.submit(level_scan, s, args.rv_len, args.rv_thr, tfs,
                                   args.level_skip_last, args.level_lookback,
                                   args.level_months): s
                       for s in screened["Symbol"]}
            for fut in as_completed(futures):
                try:
                    lv_rows.append(fut.result())
                except Exception:  # noqa: BLE001 - one bad symbol must not stop the run
                    lv_rows.append({"Symbol": futures[fut], "LevelNote": "scan failed"})
        lv = pd.DataFrame(lv_rows)
        screened = screened.merge(lv, on="Symbol", how="left")
        screened = screened.sort_values("PctToTarget", ascending=False,
                                        na_position="last").reset_index(drop=True)

    out = args.out or os.path.join(
        args.out_dir, f"sp500_hilega_milega_{tf}_{args.mode}_{pd.Timestamp.now():%Y%m%d}.csv")
    cols = ["Symbol", "Company", "Industry"] + [c for c in COLS if c not in ("Symbol", "Company")]
    cols += [c for c in ("Cross50Today", "BarsSinceCross50", "PriorBarsBelow50",
                         "WMA21Rising") if c in screened.columns]
    cols += [c for c in level_cols if c in screened.columns]
    screened[[c for c in cols if c in screened.columns]].to_csv(out, index=False)
    md_path = os.path.splitext(out)[0] + ".md"
    write_markdown(md_path, screened, {
        "title": f"{MARKET_NAME} — Hilega-Milega buy screen + unbroken levels",
        "subtitle": f"Screen '{args.mode}' on {TF_LABEL[tf]}",
        "generated": pd.Timestamp.now(tz=TZ_NAME).strftime("%Y-%m-%d %H:%M %Z"),
        "tf": TF_LABEL[tf],
        "last_bar": str(df["LastBar"].mode().iat[0]),
        "analysed": len(df),
        "failed": len(failed),
        "rule": (f"RSI9 > 50; green line (EMA3 of RSI) above 50 after {args.prior_bars} "
                 f"bar(s) at or below 50; red line (WMA21 of RSI) above {args.red_low:g}, "
                 f"below the green line and rising. Levels scanned on "
                 f"{','.join(args.level_tfs.split(','))}, last {args.level_months} months, "
                 f"RV > {args.rv_thr:g} vs {args.rv_len}-bar average, any wick breaks."),
    })
    print(f"Markdown report: {md_path}")

    print(f"\nAnalysed {len(df)} symbols on {TF_LABEL[tf]}, {len(failed)} had no usable data, "
          f"in {time.time() - t0:.0f}s. Last bar: {df['LastBar'].mode().iat[0]}")
    if tf == "W":
        print("Weekly mode: LastBar is the Monday that starts the week; the current week is "
              "partial. Chg% is week-over-week, TurnoverM is average weekly turnover.")
    if tf == "4H":
        print("4-hour mode: bars start 09:30 and 13:30 ET; the 13:30 bar is still forming "
              "until 16:00, so today's signal can still change.")
    if args.mode == "buy":
        if tf == "W":
            print("Note: this buy rule was written for the daily timeframe; on weekly it is "
                  "applied to weekly bars, which is a different signal.")
        print(f"Buy rule: RSI9>50, green line above 50 after {args.prior_bars} bar(s) at or "
              f"below 50, red line >{args.red_low:g} and below the green line, rising over "
              f"{args.rise_bars} bar(s)")
    print(f"Screen '{args.mode}': {len(screened)} match(es). CSV written to {out}")
    print_table(screened, args.top)
    if args.levels and "Target" in screened.columns and not screened.empty:
        print(f"\nUnbroken volume levels, last {args.level_months} months "
              f"(nearest above CMP per timeframe; target = highest of them; broken by any wick)")
        print_level_table(screened, args.top)
    if failed:
        shown = ", ".join(failed[:15])
        print(f"\nNo data ({len(failed)}): {shown}{' ...' if len(failed) > 15 else ''}")
    print("\nNot investment advice. Verify signals on your TradingView chart before acting.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
