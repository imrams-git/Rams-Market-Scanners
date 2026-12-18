# ============================================================================
# BUILD 2026-12-09  |  R:R ranking + active-criteria block + trend filters
# ----------------------------------------------------------------------------
# If this line says 2026-12-09, you have the build with:
#   - R:R ranking (target% / 1.5 x ATR%), tables sorted best-first
#   - ACTIVE CRITERIA block at the top of the run and in the packet
#   - trend filters inside the script (ANALYSIS_FILTERS=0 disables)
#   - no tier summary
# ============================================================================
"""
India (NSE) Quantitative Scanner  (rev 3 -- mirrors the US scanner)

Runs a multi-timeframe unmitigated-imbalance / squeeze scan over an NSE equity
universe, then produces a tiered summary (deterministic in pandas) and a
handoff packet you can paste into the chat for a top-5 buy recommendation.

USAGE
    pip install yfinance pandas numpy pytz   # streamlit optional
    python 1_india_matching.py
    streamlit run 1_india_matching.py

    At the end of a run the script writes output/AI_PACKET_<ts>.md. Attach or
    paste that file into the chat to get the top-5 buy recommendation. There is
    no API key and no external AI call in this script.

MARKET DIFFERENCES FROM THE US SCANNER (2_US_matching.py)
    - timezone Asia/Kolkata; session 09:15-15:30 = 375 minutes for the RVOL pro-rata
    - normalize_symbol() keeps .NS / .BO suffixes instead of rewriting dots
    - liquidity gates in rupees: MIN_PRICE 20, MIN_DOLLAR_VOL 5 crore
    - output files are India_Matching_<ts>.csv and AI_PACKET_<ts>.md
    Everything else -- the scan, the quality gates, the ranking, the packet --
    is the same code as the US version.

--------------------------------------------------------------------------
WHAT CHANGED FROM THE PREVIOUS VERSION
--------------------------------------------------------------------------
1.  SECURITY  The hard-coded API key that was in this file is gone entirely
    (the Gemini call was
    removed). If you never revoked that key, revoke it now -- it was stored in
    plaintext and this file was shared.

2.  '4Hr' TIME FRAME NOW WORKS.  yfinance has no "4h" interval (valid:
    1m,2m,5m,15m,30m,60m,90m,1h,1d,5d,1wk,1mo,3mo). The old code sent "4h"
    to Yahoo, got an empty frame back and silently skipped the whole
    time frame. Now 1h bars are fetched and resampled to 4h.

3.  FUNDAMENTALS FIXED.  `yf.Ticker(sym, session=self.session)` referenced
    a `session` attribute that does not exist on the class, so every PE and
    Days2Earn was "N/A" -- which also disabled the earnings filter and one
    of the TopPick gates. Now fetched properly (and in parallel).

4.  BEARISH SIDE REACHABLE.  The early `return []` when price <= 50DMA made
    `is_steady_bear` permanently False, so ImbLow rows could only ever come
    from the squeeze bypass. The trend gate is now applied after both flags
    are computed.

5.  RVOL NO LONGER EXPLODES ON HOLIDAYS.  The time-of-day pro-rata assumed
    the last daily bar was *today's* partial bar. On a market holiday (or
    before Yahoo posts the new bar) it compared a full session's volume to
    ~8% of the average, producing 10-15x readings for every symbol. The
    pro-rata is now applied only when the last bar really is today.

6.  ROLLING AVERAGES EXCLUDE THE BAR BEING TESTED.  `Volume / mean(20)` with
    the tested bar inside the window caps a genuine 2x spike at ~1.8x.
    Baselines now use shift(1).

7.  PER-TIMEFRAME DISTANCE FLOOR.  A flat 1.5% floor fought the 5x-intraday-
    ATR cap on 30m bars, so 30m contributed almost nothing. Floors are now
    scaled per time frame.

8.  DETERMINISTIC TIERS.  The four tiers are computed in pandas and added as a
    `Tier` column, so the ranking is reproducible rather than a model's opinion.
    Same output formatting rules as before.

9.  SPEED + VISIBILITY.  Batch downloads run with a thread pool (was
    threads=False, ~2,160 serial requests), failed batches are retried and
    then *reported* instead of being silently skipped, daily indicators are
    computed once per symbol instead of once per symbol per time frame, the
    unbroken-level check is vectorised, and the bare `except:` clauses that
    also swallowed Ctrl+C are gone.

10. "POSSIBLY DELISTED" FLOOD FIXED.  Two causes, both addressed:
    a) yfinance keeps a sqlite cookie jar (cookies.db) in a user cache
       directory. If that folder is missing or read-only, every request dies
       with OperationalError('unable to open database file') and Yahoo then
       reports live tickers (RELIANCE, INFY, ...) as "possibly delisted". The
       cache is now pinned to a writable "cache" folder we create next to the
       script (override with YF_CACHE_DIR).
    b) 8 concurrent threads x 4 time frames x 540 tickers was enough to get
       throttled. Concurrency defaults to 4 (set YF_WORKERS=1 for fully serial,
       which is now viable because the request count halved), gaps between
       batches are jittered, failed batches back off (2s, 4s), and -- biggest
       win -- each batch now
       downloads 30m ONCE and derives 1h and 4h locally, while the 1d scan
       reuses the 90d frame already in memory. That is ~2 requests per symbol
       instead of ~4, roughly 1,070 instead of 2,140.
    yfinance's per-ticker ERROR logging is silenced (set YF_VERBOSE=1 to get it
    back); a compact coverage line reports exactly which symbols came back empty.

11. RATE LIMITS SURVIVED, NOT FOUGHT.  Yahoo throttles per IP, and a cold scan
    is ~1,600 requests, so a run can die halfway through and look like a
    filtering problem. Now:
    a) Every downloaded bar is cached on disk under cache/bars/<interval>/ and
       reused while still fresh (long TTL when the market is closed, because
       the bars cannot change). A second run on the same session is free.
    b) YF_MAX_REQUESTS caps requests per run (0 = unlimited). When the cap is
       hit the run finishes with what it has and tells you to run again --
       the cache makes the next run continue rather than restart.
    c) Three consecutive empty batches abort the phase with a clear
       rate-limit message instead of grinding through hundreds of failures.
    d) A "Filter funnel" table shows, per time frame, how many symbols clear
       each stage, so "too strict?" is answerable from the output.

12. SERIAL BY DEFAULT (this was my mistake).  The original script used
    threads=False; I changed it to 4 concurrent downloads and that burst is
    what got the intraday phase refused while the daily phase still worked.
    Downloads are serial again -- `threads=False` is passed explicitly because
    an integer is interpreted differently across yfinance releases -- and the
    curl-level retry (yf.set_config(retries=2)) is gone, since it re-sends
    requests with no backoff exactly when Yahoo is already refusing them.
    YF_WORKERS=4 raises concurrency if your IP tolerates it.

13. QUALITY TRIM.  The raw scan emits ~100 rows over ~60 symbols, with the same
    name repeated across time frames. Now, after the scan:
      - hard gates on every row: price >= MIN_PRICE (Rs 20), 20d traded value >=
        MIN_DOLLAR_VOL (Rs 5 crore), 0 < PE <= MAX_PE (60), no earnings inside
        MIN_DAYS_EARN (5) days, RVOL_3D >= MIN_RVOL_D (0.5), and the target no
        further than MAX_TARGET_ATR (4) x that time frame's ATR;
      - one row per symbol per direction, chosen by most time frames agreeing,
        then nearest level, then oldest unbroken level;
      - a symbol that fires both ways is dropped as chopping;
      - two separate ranked lists (LONG / SHORT) instead of one mixed table;
      - every dropped row keeps its reason in the CSV "Status" column, and the
        terminal prints a count per reason, so nothing is hidden.
    All thresholds are overridable by the environment variables in brackets.

14. NO EXTERNAL AI CALL.  The Gemini integration is gone: no google-genai
    dependency, no API key, no network call to a model. Instead every run
    writes output/AI_PACKET_<timestamp>.md -- the ranked long and short tables
    plus sector, trend context, the exclusion counts and a legend. Attach or
    paste that file into the chat to get the top-5 buy recommendation.

15. RSI-H / RSI-D / RSI-W AND COILED Y/N.  Every row now carries RSI(14) on the
    hourly, daily and weekly charts next to the signal time frame's own RSI.
    The weekly series is resampled from the same 1y of daily data already
    fetched, so the three extra columns cost no additional requests; it covers
    roughly the last year (about 50 weekly bars). `Is_Coiled` is printed as
    Y/N rather than True/False.

16. A DATA OUTAGE MUST NOT EMPTY THE LIST.  Yahoo's fundamentals endpoint
    (quoteSummary) refuses requests from shared cloud IPs such as Streamlit
    Community Cloud, so PE, sector and earnings dates can all come back empty.
    The PE gate used to reject every row in that case and the UI just said
    "none passed the quality gates". Now the PE and earnings gates are only
    applied when those columns actually carry data (>=50% coverage), MAX_PE=0
    disables the PE gate outright, and every degradation is reported as a
    warning in the terminal, the browser UI and the AI packet.

17. MARKET CONTEXT HEADER.  Every run now opens with the trend of the relevant
    indices, computed with the same 50DMA slope the scan uses: NIFTY 50, NIFTY
    Midcap 50 and India VIX. It prints in the terminal, leads the AI packet and
    is exposed as last_run["market"]. Three extra requests per run, fetched with
    retries=0 so a dead Yahoo cannot burn retries on a header.
18. LIVE PROGRESS.  Every phase now reports "done/total" with elapsed time and an
    ETA, so a 500-symbol scan is not a blank wait: "Intraday scan: 160/533 (30%)
    1m12s elapsed, ~2m48s left". Terminal updates in place with a carriage
    return when stdout is a tty, and prints every 10% when it is not (logs,
    containers). In a browser the same text drives st.progress, with one bar for
    the whole run so it never resets to zero between phases. Fundamentals are
    counted from the worker threads but only printed to the terminal -- Streamlit
    elements are not thread-safe.
19. THREE TARGETS.  Each row now carries Tgt1 / Tgt2 / Tgt3. Tgt1 is the
    imbalance level the trade is built on (unchanged). Tgt2 and Tgt3 are the
    next untouched swing pivots in the direction of travel -- resistance above
    for longs, support below for shorts -- taken from a +/-3 bar pivot scan of
    the same timeframe, so a target two rungs up is still reported when it is
    beyond the ATR cap. n/a means the chart has no further unbroken pivot.
    The terminal table now pads Symbol to a fixed 15 characters so every column
    lines up regardless of ticker length."""

import yfinance as yf
import pandas as pd
import numpy as np
from typing import List
import warnings
import os
import time
import sys
import random
import logging
import tempfile
import pickle
import pytz
from datetime import datetime
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

# Safely import streamlit without forcing browser execution context
try:
    import streamlit as st
    HAS_STREAMLIT = True
except ImportError:
    HAS_STREAMLIT = False

warnings.filterwarnings("ignore")

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
RESET = "\033[0m"

# Intervals Yahoo actually serves. Anything else must be resampled locally.
# Yahoo serves 4h even though it is not in yfinance's documented list, so it
# is requested natively and only resampled from 30m if Yahoo returns nothing.
YF_INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "4h",
                "1d", "5d", "1wk", "1mo", "3mo"}
RESAMPLE_MAP = {}                    # requested -> fetched, then resampled
RESAMPLE_RULE = {"30m": "30min", "1Hr": "1h", "4Hr": "4h", "1d": "1D"}
MARKET_TZ = pytz.timezone("Asia/Kolkata")
SESSION_OPEN = (9, 15)      # NSE regular session, IST
SESSION_CLOSE = (15, 30)
SESSION_MINUTES = 375.0     # 09:15 -> 15:30

# NSE F&O underlyings, from nsearchives fo_mktlots.csv. Only these can be
# shorted beyond intraday (futures, options or SLB). Refresh when NSE revises
# the segment - the list changes a few times a year.
FO_SYMBOLS = frozenset({
    "360ONE", "ABB", "ABCAPITAL", "ACUTAAS", "ADANIENSOL", "ADANIENT", "ADANIGREEN", "ADANIPORTS", "ADANIPOWER", "ALKEM",
    "AMBER", "AMBUJACEM", "ANANDRATHI", "ANGELONE", "APARINDS", "APLAPOLLO", "APOLLOHOSP", "ASHOKLEY", "ASIANPAINT", "ASTRAL",
    "ATHERENERG", "AUBANK", "AUROPHARMA", "AXISBANK", "BAJAJ-AUTO", "BAJAJFINSV", "BAJFINANCE", "BANDHANBNK", "BANKBARODA", "BANKINDIA",
    "BDL", "BEL", "BHARATFORG", "BHARTIARTL", "BHEL", "BIOCON", "BLUESTARCO", "BOSCHLTD", "BPCL", "BRITANNIA",
    "BSE", "CAMS", "CANBK", "CDSL", "CGPOWER", "CHOLAFIN", "CIPLA", "COALINDIA", "COCHINSHIP", "COFORGE",
    "COLPAL", "CONCOR", "COROMANDEL", "CROMPTON", "CUB", "CUMMINSIND", "DABUR", "DATAPATTNS", "DELHIVERY", "DIVISLAB",
    "DIXON", "DLF", "DMART", "DRREDDY", "EICHERMOT", "ENRIN", "ETERNAL", "FEDERALBNK", "FINNIFTY", "FORCEMOT",
    "FORTIS", "GAIL", "GLENMARK", "GMRAIRPORT", "GODFRYPHLP", "GODREJCP", "GODREJPROP", "GRASIM", "GVT&D", "HAL",
    "HAVELLS", "HCLTECH", "HDFCAMC", "HDFCBANK", "HDFCLIFE", "HEROMOTOCO", "HINDALCO", "HINDPETRO", "HINDUNILVR", "HINDZINC",
    "HYUNDAI", "ICICIBANK", "ICICIGI", "ICICILIFE", "IDEA", "IDFCFIRSTB", "INDHOTEL", "INDIANB", "INDIGO", "INDUSINDBK",
    "INDUSTOWER", "INFY", "INOXWIND", "IOC", "IRFC", "ITC", "JINDALSTEL", "JIOFIN", "JSWENERGY", "JSWSTEEL",
    "JUBLFOOD", "KALYANKJIL", "KARURVYSYA", "KAYNES", "KEI", "KFINTECH", "KOTAKBANK", "KPITTECH", "LAURUSLABS", "LICHSGFIN",
    "LICI", "LODHA", "LT", "LTF", "LTM", "LUPIN", "M&M", "MAHABANK", "MANAPPURAM", "MANKIND",
    "MARICO", "MARUTI", "MAXHEALTH", "MAZDOCK", "MCX", "MFSL", "MIDCPNIFTY", "MOTHERSON", "MOTILALOFS", "MPHASIS",
    "MUTHOOTFIN", "NAM-INDIA", "NATIONALUM", "NAUKRI", "NAVINFLUOR", "NBCC", "NESTLEIND", "NHPC", "NIFTYFPI", "NIFTYNXT50",
    "NMDC", "NTPC", "NYKAA", "OBEROIRLTY", "OFSS", "OIL", "ONGC", "PAGEIND", "PATANJALI", "PAYTM",
    "PERSISTENT", "PETRONET", "PFC", "PGEL", "PHOENIXLTD", "PIDILITIND", "PIIND", "PNB", "PNBHOUSING", "POLICYBZR",
    "POLYCAB", "POWERGRID", "POWERINDIA", "PREMIERENE", "PRESTIGE", "RADICO", "RBLBANK", "RECLTD", "RELIANCE", "RVNL",
    "SAGILITY", "SAIL", "SBICARD", "SBILIFE", "SBIN", "SHREECEM", "SHRIRAMFIN", "SIEMENS", "SOLARINDS", "SONACOMS",
    "SRF", "SUNPHARMA", "SUPREMEIND", "SUZLON", "SWIGGY", "SYRMA", "TATACONSUM", "TATAELXSI", "TATAPOWER", "TATASTEEL",
    "TCS", "TECHM", "TIINDIA", "TITAN", "TMPV", "TORNTPHARM", "TRENT", "TVSMOTOR", "UJJIVANSFB", "ULTRACEMCO",
    "UNIONBANK", "UNITDSPR", "UNOMINDA", "UPL", "VBL", "VEDL", "VMM", "VOLTAS", "WAAREEENER", "WIPRO",
    "YESBANK", "ZYDUSLIFE",
})

MARKET_INDICES = {"NIFTY 50": "^NSEI", "MIDCAP 50": "^NSEMDCP50",
                  "INDIA VIX": "^INDIAVIX"}
REGIME_INDEX = "MIDCAP 50"   # the scan trades midcaps, so this sets the regime
CURRENCY = "\u20b9"


def _market_open_now() -> bool:
    """True only during the NSE regular session (used for cache freshness)."""
    now = datetime.now(MARKET_TZ)
    if now.weekday() >= 5:
        return False
    open_t = now.replace(hour=SESSION_OPEN[0], minute=SESSION_OPEN[1],
                         second=0, microsecond=0)
    close_t = now.replace(hour=SESSION_CLOSE[0], minute=SESSION_CLOSE[1] + 5,
                          second=0, microsecond=0)
    return open_t <= now <= close_t


class BarCache:
    """Per-symbol OHLCV on disk, so re-runs do not re-hit Yahoo.

    This is the difference between a scan you can iterate on and one that gets
    you rate-limited: a second run on the same session costs zero requests.
    Freshness is TTL-based, and the TTL is long when the market is closed
    because the bars cannot change until the next session.
    """

    def __init__(self, root: str):
        self.root = root

    def _path(self, key: str, symbol: str) -> str:
        return os.path.join(self.root, key, f"{symbol}.pkl")

    @staticmethod
    def _fresh(ts: float, interval: str) -> bool:
        age = time.time() - ts
        if interval == "1d":
            return age < (3600 if _market_open_now() else 12 * 3600)
        return age < (300 if _market_open_now() else 12 * 3600)

    def load(self, key: str, symbols: List[str], interval: str = None) -> dict:
        interval = interval or key.split("_")[0]
        out = {}
        for sym in symbols:
            try:
                with open(self._path(key, sym), "rb") as fh:
                    blob = pickle.load(fh)
                if self._fresh(blob["ts"], interval) and not blob["df"].empty:
                    out[sym] = blob["df"]
            except Exception:            # corrupt/foreign pickle: just refetch
                continue
        return out

    def store(self, key: str, frame) -> int:
        if frame is None or getattr(frame, "empty", True):
            return 0
        if not isinstance(frame.columns, pd.MultiIndex):
            return 0
        try:
            os.makedirs(os.path.join(self.root, key), exist_ok=True)
        except OSError:
            return 0
        written = 0
        for sym in frame.columns.get_level_values(0).unique():
            sub = frame[sym].dropna(how="all")
            if sub.empty:
                continue
            try:
                with open(self._path(key, sym), "wb") as fh:
                    pickle.dump({"ts": time.time(), "df": sub}, fh)
                written += 1
            except OSError:
                pass
        return written


EXCHANGE_SUFFIXES = (".NS", ".BO", ".NSE", ".BSE")


def normalize_symbol(sym: str) -> str:
    """Yahoo writes US class shares as BRK-B but Indian listings as .NS/.BO.

    The US script turned every dot into a dash, which would turn RELIANCE.NS
    into RELIANCE-NS and make the whole universe look delisted.
    """
    out = str(sym).strip().upper()
    if out.endswith(EXCHANGE_SUFFIXES):
        return out
    return out.replace(".", "-")


def _configure_yfinance():
    """Point yfinance's cookie/tz cache at a writable folder.

    yfinance keeps a sqlite cookie jar (cookies.db) in a user cache directory.
    If that folder is missing or read-only, every request fails with
    OperationalError('unable to open database file') and Yahoo then reports
    perfectly live tickers as "possibly delisted". That single failure mode
    accounts for most of a scan where half the universe 'looks delisted'.
    """
    candidates = []
    if os.environ.get("YF_CACHE_DIR"):
        candidates.append(os.environ["YF_CACHE_DIR"])
    try:
        candidates.append(os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "cache"))
    except NameError:
        pass
    candidates.append(os.path.join(os.path.expanduser("~"), "cache"))
    candidates.append(os.path.join(tempfile.gettempdir(), "cache"))

    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, ".probe")
            with open(probe, "w") as fh:
                fh.write("ok")
            os.remove(probe)
        except OSError:
            continue
        try:
            if hasattr(yf, "set_tz_cache_location"):
                yf.set_tz_cache_location(path)      # 0.2.4x and 1.x
            elif hasattr(yf, "set_cache_location"):
                yf.set_cache_location(path)
            return path
        except Exception:
            continue
    return None


YF_CACHE_DIR = _configure_yfinance()

# NOTE: deliberately no yf.set_config(retries=N) here. A curl-level retry has no
# backoff and multiplies requests precisely when Yahoo is already refusing them;
# get_batch_data() does its own paced retry instead.

# yfinance logs one ERROR line per failed ticker plus a "Failed downloads"
# block. We compute our own coverage summary instead, so keep it quiet unless
# YF_VERBOSE is set.
if not os.environ.get("YF_VERBOSE"):
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    logging.getLogger("peewee").setLevel(logging.CRITICAL)


class VolumeAlertChecker:
    def __init__(
        self,
        length: int = 10,
        high_volume_threshold: float = 2.0,
        imbalance_threshold: float = 0.70,
        min_body_ratio: float = 0.60,
        min_distance_pct: float = 1.5,
        trend_lookback: int = 5,
        rsi_period: int = 14,
        atr_period: int = 14,
        atr_multiplier: float = 5.0,
        squeeze_length: int = 20,
        squeeze_multiplier: float = 1.5,
        min_distance_by_tf: dict = None,
        max_workers: int = None,
        fundamentals_workers: int = 4,
        base_intraday: str = "30m",
        daily_period: str = "1y",
        cache_dir: str = None,
        max_requests: int = None
    ):
        self.length = length
        self.high_volume_threshold = high_volume_threshold
        self.imbalance_threshold = imbalance_threshold
        self.min_body_ratio = min_body_ratio
        self.min_distance_pct = min_distance_pct
        self.trend_lookback = trend_lookback
        self.rsi_period = rsi_period
        self.atr_period = atr_period
        self.atr_multiplier = atr_multiplier
        self.timeframes = {"30m": "30m", "1Hr": "1h", "4Hr": "4h", "1d": "1d"}
        self.squeeze_length = squeeze_length
        self.squeeze_multiplier = squeeze_multiplier
        # A 1.5% floor is unreachable inside a 5x-ATR cap on 30m bars, so the
        # floor is scaled per time frame.
        self.min_distance_by_tf = min_distance_by_tf or {
            "30m": 0.6, "1Hr": 0.9, "4Hr": 1.2, "1d": 1.5
        }

        # ---- quality gates applied to the FINAL list (see build_lists) ----
        def _env_float(name, default):
            try:
                return float(os.environ.get(name, default))
            except (TypeError, ValueError):
                return float(default)

        self.min_price = _env_float("MIN_PRICE", 20.0)         # rupees per share
        self.min_dollar_vol = _env_float("MIN_DOLLAR_VOL", 5.0e7)  # 20d rupee value (5 cr)
        self.max_pe = _env_float("MAX_PE", 0.0)   # 0 = PE not gated
        self.min_rvol_d = _env_float("MIN_RVOL_D", 0.5)
        # Target distance in ATRs. 6.0 approximates a two-week horizon
        # at roughly one ATR of travel per session.
        self.min_atrx = _env_float("MIN_ATRX", 1.5)
        self.max_atrx = _env_float("MAX_ATRX", 6.0)
        # R:R is capped so a distant target cannot outrank a clean
        # close one purely by being far away (R:R == ATRx / 1.5).
        self.max_rr = _env_float("MAX_RR", 3.0)
        # REQUIRE_FO=1 hides shorts on names with no derivatives, which
        # can only be shorted intraday. Longs are never affected.
        self.require_fo = os.environ.get("REQUIRE_FO", "1").strip().lower() \
            not in ("0", "false", "no", "off")
        # VIX distance from its own 50DMA that marks a stressed tape
        self.vix_hot = _env_float("VIX_HOT", 15.0)
        # ANALYSIS_FILTERS=0 gives the raw setup list without the trend rules
        self.analysis_filters = os.environ.get("ANALYSIS_FILTERS", "1").strip().lower() \
            not in ("0", "false", "no", "off")
        self.min_days_to_earnings = _env_float("MIN_DAYS_EARN", 5)
        # Must track MAX_ATRX: a lower value here would silently cap the ATRx window
        self.max_target_atr = _env_float("MAX_TARGET_ATR", 6.0)
        # keep the handoff packet small enough to paste into a chat
        self.max_packet_rows = int(_env_float("MAX_PACKET_ROWS", 40))
        # SERIAL by default. Concurrency is what trips Yahoo's limiter: the
        # original script downloaded one ticker at a time and worked, while
        # 4-at-a-time bursts got the whole intraday phase refused. The request
        # count is already halved elsewhere, so serial is affordable.
        # Raise it with YF_WORKERS=4 only if your IP tolerates it.
        if max_workers is None:
            try:
                max_workers = int(os.environ.get("YF_WORKERS", 1))
            except ValueError:
                max_workers = 1
        self.max_workers = max(1, int(max_workers))
        self.fundamentals_workers = fundamentals_workers
        # One intraday download per batch feeds every intraday time frame,
        # which cuts Yahoo requests by ~3x versus fetching each separately.
        self.base_intraday = base_intraday
        # 90d left only ~12 valid 50DMA readings, so the slope was always NaN
        self.daily_period = daily_period
        self._daily_cache = {}
        self._failed = Counter()
        self._scanned = Counter()
        self._missing = {}
        self._last_error = None
        self._funnel = Counter()
        self._rsi_cache = {}
        self._weekly_cache = {}
        self._run_notes = []
        self.market_context = []
        self._st_bar = None
        self._t0 = None
        self._progress_open = False
        self._last_pct = -1.0
        self._last_label = None
        self._phase_t0 = None
        self._phase_i = 0
        self._fund_done = 0
        self._fund_total = 0
        self._hourly_frame = None
        self.last_run = {}
        # None = unknown, True = Yahoo serves 4h, False = derive it from 30m.
        # YF_NATIVE_4H=0 skips the extra 4h request (cuts a cold scan by a third).
        self._allow_native_4h = os.environ.get("YF_NATIVE_4H", "1") != "0"
        self.native_4h = None if self._allow_native_4h else False

        # On-disk bar cache: the same session is never fetched twice.
        if cache_dir is None:
            try:
                cache_dir = os.path.join(
                    os.path.dirname(os.path.abspath(__file__)), "cache", "bars")
            except NameError:
                cache_dir = os.path.join(tempfile.gettempdir(), "bars")
        try:
            os.makedirs(cache_dir, exist_ok=True)
            self.cache = BarCache(cache_dir)
        except OSError:
            self.cache = None
        self.cache_dir = cache_dir

        # Yahoo rate-limits per IP. Cap requests per run so a scan degrades
        # gracefully instead of being blocked halfway through; the cache means
        # the next run picks up where this one stopped.
        if max_requests is None:
            try:
                max_requests = int(os.environ.get("YF_MAX_REQUESTS", 0))
            except ValueError:
                max_requests = 0
        self.max_requests = max(0, int(max_requests))
        self._requests_made = 0
        self._cache_hits = 0
        self._fail_streak = 0
        self._budget_stop = False

    # ------------------------------------------------------------------ utils
    def get_time_adjusted_rvol(self, current_vol, avg_vol, bar_date=None):
        """Relative volume, pro-rated by elapsed session time.

        Only pro-rates when `bar_date` is today's session; otherwise the last
        daily bar is a *complete* prior session and must be compared to a full
        average (this is what blew up to 10-15x on market holidays).
        """
        if avg_vol is None or not np.isfinite(avg_vol) or avg_vol <= 0:
            return 0.0
        raw = float(current_vol) / float(avg_vol)
        now_et = datetime.now(MARKET_TZ)
        today = now_et.date()

        if bar_date is None or bar_date != today:
            return raw
        if now_et.weekday() >= 5:
            return raw

        market_open = now_et.replace(hour=SESSION_OPEN[0], minute=SESSION_OPEN[1],
                                     second=0, microsecond=0)
        market_close = now_et.replace(hour=SESSION_CLOSE[0], minute=SESSION_CLOSE[1],
                                      second=0, microsecond=0)
        if now_et < market_open or now_et >= market_close:
            # Today's bar cannot be partial yet (or the session is over).
            return raw

        elapsed_minutes = (now_et - market_open).total_seconds() / 60.0
        fraction = min(max(elapsed_minutes / SESSION_MINUTES,
                         1.0 / SESSION_MINUTES), 1.0)
        pro_rated_avg_vol = avg_vol * fraction
        return float(current_vol) / pro_rated_avg_vol if pro_rated_avg_vol > 0 else 0.0

    def calculate_rsi(self, series, period=14):
        delta = series.diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(100)

    def calculate_atr(self, df, period=14):
        high_low = df['High'] - df['Low']
        high_cp = np.abs(df['High'] - df['Close'].shift())
        low_cp = np.abs(df['Low'] - df['Close'].shift())
        tr = pd.concat([high_low, high_cp, low_cp], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()

    def _resample_to(self, df: pd.DataFrame, rule: str) -> pd.DataFrame:
        """Aggregate intraday OHLCV to a coarser bar (e.g. 1h -> 4h)."""
        agg = {"Open": "first", "High": "max", "Low": "min",
               "Close": "last", "Volume": "sum"}

        def _one(sub: pd.DataFrame) -> pd.DataFrame:
            if not isinstance(sub.index, pd.DatetimeIndex):
                return sub
            cols = {k: v for k, v in agg.items() if k in sub.columns}
            try:
                out = sub.resample(rule, origin="start", label="left",
                                   closed="left").agg(cols)
            except (TypeError, ValueError):
                out = sub.resample(rule, label="left", closed="left").agg(cols)
            # empty bins get Volume=0 and NaN OHLC -- drop them, not just all-NaN
            if "Close" in out.columns:
                out = out[out["Close"].notna()]
            return out.dropna(how="all")

        if isinstance(df.columns, pd.MultiIndex):
            out = {}
            for sym in df.columns.get_level_values(0).unique():
                sub = df[sym].dropna(how="all")
                if sub.empty:
                    continue
                agg_df = _one(sub)
                if not agg_df.empty:
                    out[sym] = agg_df
            if not out:
                return pd.DataFrame()
            return pd.concat(out, axis=1)
        return _one(df)

    _PROGRESS_PHASES = ("Daily data", "Intraday scan", "Fundamentals")

    @staticmethod
    def _fmt_dur(sec: float) -> str:
        sec = max(float(sec), 0.0)
        return f"{sec:.0f}s" if sec < 60 else f"{sec // 60:.0f}m{sec % 60:02.0f}s"

    def _progress(self, done, total, label, ui=True, done_all=False):
        """Live 'x/y' progress: in-place in a terminal, st.progress in a browser."""
        total = max(int(total), 1)
        done = max(0, min(int(done), total))
        pct = done / total
        if label != self._last_label:
            self._last_pct = -1.0
            self._last_label = label
            if label in self._PROGRESS_PHASES:
                self._phase_i = self._PROGRESS_PHASES.index(label)
        # one bar for the whole run, so it never jumps back to zero
        overall = min((self._phase_i + pct) / len(self._PROGRESS_PHASES), 1.0)
        if self._t0 is None:
            self._t0 = time.time()
        elapsed = time.time() - self._t0
        phase_elapsed = time.time() - (self._phase_t0 or self._t0)
        msg = f"{label}: {done}/{total} ({pct:.0%})  {self._fmt_dur(elapsed)} elapsed"
        if 0.02 < pct < 1.0:
            # ETA from this phase's own rate, not the whole run's
            msg += f", ~{self._fmt_dur(phase_elapsed / pct - phase_elapsed)} left"

        if ui and HAS_STREAMLIT and st.runtime.exists():
            try:
                if self._st_bar is None:
                    self._st_bar = st.progress(0.0)
                try:
                    self._st_bar.progress(overall, text=msg)
                except TypeError:                  # older streamlit: no text=
                    self._st_bar.progress(overall)
            except Exception:
                self._st_bar = None

        try:
            if sys.stdout.isatty():
                print("\r" + msg.ljust(78), end="", flush=True)
                self._progress_open = True
                if done_all:
                    print()
                    self._progress_open = False
            else:
                # not a terminal (log file, container, streamlit console):
                # print on each 10% step rather than on every batch
                if done_all or (pct < 1.0 and pct - self._last_pct >= 0.10):
                    print("  " + msg, flush=True)
                    self._last_pct = pct
        except Exception:
            pass
        if done_all:
            self._phase_t0 = time.time()

    def _clear_progress(self):
        if self._st_bar is not None:
            try:
                self._st_bar.empty()
            except Exception:
                pass
            self._st_bar = None
        try:
            if self._progress_open:
                print()
                self._progress_open = False
        except Exception:
            pass

    @staticmethod
    def _pause(base: float = 0.35):
        """Small randomised gap between batches (fixed sleeps look like a bot)."""
        time.sleep(base + random.uniform(0, base))

    @staticmethod
    def _symbols_with_data(frame, requested) -> set:
        """Which of the requested symbols actually came back with prices."""
        if frame is None or getattr(frame, "empty", True):
            return set()
        try:
            if isinstance(frame.columns, pd.MultiIndex):
                present = set(frame.columns.get_level_values(0).unique())
                out = set()
                for sym in requested:
                    if sym in present and frame[sym]["Close"].notna().any():
                        out.add(sym)
                return out
            return set(requested) if frame["Close"].notna().any() else set()
        except (KeyError, AttributeError):
            return set()

    def _budget_left(self) -> int:
        if not self.max_requests:
            return 10 ** 9
        return max(0, self.max_requests - self._requests_made)

    def get_batch_data(self, symbols: List[str], timeframe: str,
                       period: str = "60d", retries: int = 2):
        fetch_tf = RESAMPLE_MAP.get(timeframe, timeframe)
        if fetch_tf not in YF_INTERVALS:
            raise ValueError(
                f"interval '{timeframe}' is not served by Yahoo; add it to "
                f"RESAMPLE_MAP instead of passing it through")
        symbols = list(dict.fromkeys(symbols))

        # 1. serve whatever we already have on disk (zero requests)
        cache_key = f"{fetch_tf}_{period}"
        cached = self.cache.load(cache_key, symbols, fetch_tf) if self.cache else {}
        self._cache_hits += len(cached)
        missing = [s for s in symbols if s not in cached]

        # 2. fetch only what is missing, within the per-run request budget
        fetched = {}
        if missing:
            budget = self._budget_left()
            if budget <= 0:
                self._budget_stop = True
                missing = []
            else:
                missing = missing[:budget]

        if missing:
            # Do not retry into a wall: if the previous batch came back empty,
            # one attempt is enough before the caller's fail-streak aborts.
            if self._fail_streak > 0:
                retries = 0
            for attempt in range(retries + 1):
                try:
                    data = yf.download(
                        tickers=missing, period=period, interval=fetch_tf,
                        group_by="ticker",
                        # bool False = truly serial on every yfinance version;
                        # an int is interpreted differently across releases.
                        threads=(self.max_workers if self.max_workers > 1 else False),
                        progress=False
                    )
                except Exception as exc:           # not bare: Ctrl+C still works
                    # Keep the reason: a swallowed exception looks exactly like
                    # "Yahoo has no data" and is impossible to debug otherwise.
                    self._last_error = f"{type(exc).__name__}: {exc}"
                    data = pd.DataFrame()
                self._requests_made += len(missing)

                if data is not None and not data.empty:
                    have = self._symbols_with_data(data, missing)
                    if have:
                        if self.cache:
                            self.cache.store(cache_key, data)
                        for sym in have:
                            try:
                                fetched[sym] = data[sym].dropna(how="all")
                            except KeyError:
                                pass
                        break
                if attempt < retries:
                    # exponential backoff + jitter: 2s, 4s
                    time.sleep((2.0 * (2 ** attempt)) + random.uniform(0, 1.5))
            if not fetched and not self._last_error:
                self._last_error = (f"{fetch_tf}/{period}: Yahoo returned no rows for "
                                    f"{len(missing)} symbols (no exception raised)")

        merged = dict(cached)
        merged.update(fetched)
        if not merged:
            return pd.DataFrame()
        out = pd.concat(merged, axis=1)
        out.columns.names = ["Ticker", "Price"]
        if fetch_tf != timeframe:
            out = self._resample_to(out, timeframe)
        return out

    # ------------------------------------------------------------- indicators
    def is_coiled_squeeze(self, df_d: pd.DataFrame) -> bool:
        """Bollinger Bands inside Keltner Channels on the daily chart."""
        if df_d is None or len(df_d) < self.squeeze_length:
            return False
        close = df_d['Close']
        ma = close.rolling(window=self.squeeze_length).mean()
        std = close.rolling(window=self.squeeze_length).std()
        bb_upper = ma + (2 * std)
        bb_lower = ma - (2 * std)

        high_low = df_d['High'] - df_d['Low']
        high_cp = (df_d['High'] - close.shift()).abs()
        low_cp = (df_d['Low'] - close.shift()).abs()
        tr = pd.concat([high_low, high_cp, low_cp], axis=1).max(axis=1)
        atr = tr.rolling(window=self.squeeze_length).mean()

        kc_upper = ma + (self.squeeze_multiplier * atr)
        kc_lower = ma - (self.squeeze_multiplier * atr)

        try:
            current_squeeze = (bb_upper.iloc[-1] < kc_upper.iloc[-1]) and \
                              (bb_lower.iloc[-1] > kc_lower.iloc[-1])
        except IndexError:
            return False
        return bool(current_squeeze)

    def _daily_context(self, daily_data: pd.DataFrame, symbol: str):
        """Daily features, computed once per symbol (not once per time frame)."""
        if symbol in self._daily_cache:
            return self._daily_cache[symbol]

        ctx = None
        try:
            if isinstance(daily_data.columns, pd.MultiIndex):
                if symbol not in daily_data.columns.levels[0]:
                    self._daily_cache[symbol] = None
                    return None
                df_d = daily_data[symbol].copy().dropna()
            else:
                df_d = daily_data.copy().dropna()

            if len(df_d) < 55:
                self._daily_cache[symbol] = None
                return None

            close = df_d['Close']
            volume = df_d['Volume']
            dma50 = float(close.rolling(window=50).mean().iloc[-1])
            # Baseline excludes the bar being measured -> no self-inclusion bias
            avg_vol = volume.shift(1).rolling(window=20).mean()

            last_ts = df_d.index[-1]
            last_date = last_ts.date() if hasattr(last_ts, "date") else last_ts

            def _ratio(i):
                base = avg_vol.iloc[i]
                if not np.isfinite(base) or base <= 0:
                    return 0.0
                return float(volume.iloc[i]) / float(base)

            dollar_vol = (close * volume).shift(1).rolling(window=20).mean()
            # Daily ATR as a % of price. Stops must be sized off THIS, not off
            # the row's own timeframe: a 1-hour ATR is ~0.6% of price, which
            # makes a 1.5x stop a fraction of a daily range and inflates R:R.
            if 'High' in df_d.columns and 'Low' in df_d.columns:
                _rng = (df_d['High'] - df_d['Low']).tail(14)
                atr_pct_daily = float(_rng.mean() / close.iloc[-1] * 100.0) \
                    if len(_rng) and close.iloc[-1] else float("nan")
            else:
                atr_pct_daily = float("nan")
            dma50_series = close.rolling(window=50).mean()
            prev_dma50 = float(dma50_series.iloc[-21]) if len(dma50_series) > 21 else float("nan")
            ctx = {
                "dma50": dma50,
                "pct_50dma": float((close.iloc[-1] / dma50 - 1.0) * 100.0)
                if np.isfinite(dma50) and dma50 else float("nan"),
                "slope_50dma": float((dma50 / prev_dma50 - 1.0) * 100.0)
                if np.isfinite(dma50) and np.isfinite(prev_dma50) and prev_dma50
                else float("nan"),
                "close": float(close.iloc[-1]),
                "adv20": float(dollar_vol.iloc[-1])
                if np.isfinite(dollar_vol.iloc[-1]) else float("nan"),
                "rvol_today": self.get_time_adjusted_rvol(
                    volume.iloc[-1], avg_vol.iloc[-1], last_date),
                "rvol_d_1": _ratio(-2),
                "rvol_d_2": _ratio(-3),
                "rvol_d_3": _ratio(-4),
                # Mean RVOL over the last 3 COMPLETED sessions. Today's partial
                # session is excluded on purpose: comparing an hour of volume to
                # a full-day average makes every name look dead early in the day.
                "rvol_3d": self._median_rvol(_ratio(-2), _ratio(-3), _ratio(-4)),
                "atr_pct_daily": atr_pct_daily,
                "is_coiled": self.is_coiled_squeeze(df_d),
            }
        except Exception:
            ctx = None

        self._daily_cache[symbol] = ctx
        return ctx

    def fetch_market_context(self) -> list:
        """Headline index trend, computed exactly like the scan's 50DMA slope."""
        if not MARKET_INDICES:
            return []
        try:
            # retries=0: a cosmetic header must never burn retries when Yahoo is down
            frame = self.get_batch_data(list(MARKET_INDICES.values()), "1d", "1y",
                                         retries=0)
        except Exception:
            return []
        if frame is None or getattr(frame, "empty", True):
            return []
        out = []
        for name, ticker in MARKET_INDICES.items():
            try:
                if isinstance(frame.columns, pd.MultiIndex):
                    if ticker not in frame.columns.levels[0]:
                        continue
                    sub = frame[ticker].dropna(how="all")
                else:
                    sub = frame
                if sub is None or len(sub) < 55 or "Close" not in sub.columns:
                    continue
                close = sub["Close"].dropna()
                sma = close.rolling(50).mean()
                if len(close) < 55 or not np.isfinite(sma.iloc[-1]) or sma.iloc[-1] <= 0:
                    continue
                slope = (sma.iloc[-1] / sma.iloc[-21] - 1.0) * 100.0
                out.append({
                    "name": name,
                    "close": float(close.iloc[-1]),
                    "vs50": float((close.iloc[-1] / sma.iloc[-1] - 1.0) * 100.0),
                    "slope": float(slope),
                    "rsi": float(self.calculate_rsi(close, self.rsi_period).iloc[-1]),
                    "trend": ("rising" if slope > 0.25 else
                              "falling" if slope < -0.25 else "flat"),
                })
            except Exception:
                continue
        return out

    def regime_multiplier(self, side):
        """How much to size a trade given the index regime.

        Returns 1.0 in a supportive tape, 0.5 when the index is working
        against the trade. It never returns 0 - both sides are still screened
        every run, this only sizes the risk.

        Long is hostile when the index sits below its 50DMA, that average is
        falling, and VIX is well above its own average. Short is the mirror.
        """
        regime = next((m for m in self.market_context
                       if m.get("name") == REGIME_INDEX), None)
        if regime is None:
            return 1.0
        vix = next((m for m in self.market_context
                    if "VIX" in str(m.get("name", "")).upper()), None)
        vix_hot = vix is not None and vix["vs50"] >= self.vix_hot
        vix_calm = vix is not None and vix["vs50"] <= -self.vix_hot
        below = regime["vs50"] < 0
        falling = regime["slope"] < 0
        # The index direction alone decides which side is fighting the tape.
        # VIX only adds stress to the long side - requiring a *calm* VIX before
        # flagging shorts was too strict: it left shorts at full size in an
        # obviously rising market.
        if side == "long":
            hostile = (below and falling) or vix_hot
        else:
            hostile = (not below) and (not falling)
        return 0.5 if hostile else 1.0

    def regime_summary(self):
        """One line describing what the tape means for position size."""
        regime = next((m for m in self.market_context
                       if m.get("name") == REGIME_INDEX), None)
        if regime is None:
            return "Regime unknown - size at 1.0x"
        long_x = self.regime_multiplier("long")
        short_x = self.regime_multiplier("short")
        return (f"Size: longs {long_x:.1f}x, shorts {short_x:.1f}x  "
                f"({REGIME_INDEX} {regime['vs50']:+.2f}% vs 50DMA, "
                f"slope {regime['slope']:+.2f}%)")

    def print_market_context(self):
        if not self.market_context:
            return
        print("\nMarket context (1y daily, 50DMA slope over 20 sessions)")
        for m in self.market_context:
            print(f"  {m['name']:<14} {m['close']:>11,.2f}  "
                  f"{m['vs50']:>+6.2f}% vs 50DMA   "
                  f"slope {m['slope']:>+5.2f}%   RSI {m['rsi']:>4.1f}   {m['trend']}")
        regime = next((m for m in self.market_context
                       if m["name"] == REGIME_INDEX), None)
        if regime:
            print(f"  Regime: {REGIME_INDEX} 50DMA {regime['trend']} "
                  f"({regime['slope']:+.2f}% over 20 sessions)")
        print("  " + self.regime_summary())

    def _mtf_rsi(self, symbol, hourly_frame, daily_frame) -> dict:
        """RSI on the 1Hr, daily and weekly charts for one symbol.

        Weekly bars are resampled from the daily history we already hold, so
        this costs no extra requests. Memoised per symbol per run.
        """
        if symbol in self._rsi_cache:
            return self._rsi_cache[symbol]

        out = {"RSI_H": np.nan, "RSI_D": np.nan, "RSI_W": np.nan}
        need = self.rsi_period + 2

        def _last_rsi(frame):
            try:
                if frame is None or len(frame) < need:
                    return np.nan
                close = frame["Close"] if "Close" in frame.columns else frame
                close = close.dropna()
                if len(close) < need:
                    return np.nan
                value = float(self.calculate_rsi(close, self.rsi_period).iloc[-1])
                return value if np.isfinite(value) else np.nan
            except Exception:
                return np.nan

        def _slice(frame):
            if frame is None or getattr(frame, "empty", True):
                return None
            try:
                if isinstance(frame.columns, pd.MultiIndex):
                    if symbol not in frame.columns.levels[0]:
                        return None
                    return frame[symbol].dropna(how="all")
                return frame
            except Exception:
                return None

        out["RSI_H"] = _last_rsi(_slice(hourly_frame))

        daily = _slice(daily_frame)
        out["RSI_D"] = _last_rsi(daily)
        if daily is not None and "Close" in daily.columns:
            try:
                weekly = daily["Close"].resample("W-FRI").last().dropna()
                out["RSI_W"] = _last_rsi(weekly.to_frame("Close"))
            except (TypeError, ValueError):
                pass

        self._rsi_cache[symbol] = out
        return out

    # --------------------------------------------------------------- analysis
    def _rate_limit_note(self) -> str:
        return ("\n!! Three batches in a row returned nothing -- that is Yahoo "
                "rate-limiting this IP, not a bad symbol list.\n"
                "   Stop here, wait 15-60 minutes, and run again: everything already\n"
                "   downloaded is cached, so the next run only fetches what is missing.\n"
                "   Set YF_MAX_REQUESTS=400 to stay under the limit in one go.")

    def _count(self, tf_name, stage, n=1):
        self._funnel[f"{tf_name}|{stage}"] += n

    @staticmethod
    def _median_rvol(*vals):
        """Median RVOL over completed sessions, ignoring missing ones.

        Median rather than mean on purpose: one block-trade or index-rebalance
        day should not make a quiet stock look active.
        """
        good = [float(v) for v in vals if np.isfinite(v) and v > 0]
        return float(np.median(good)) if good else float("nan")

    def _weekly_levels(self, daily_data, symbol):
        """Next unbroken WEEKLY pivots for a symbol, cached per run.

        Resampled from the daily frame already in memory, so this costs no
        extra Yahoo requests. The scanner only ever traded levels found on
        30m/1Hr/4Hr/1d; a weekly level is a much bigger resistance and was
        invisible to it.
        """
        if not WEEKLY_LEVELS:
            return {"highs": [], "lows": []}
        if symbol in self._weekly_cache:
            return self._weekly_cache[symbol]
        out = {"highs": [], "lows": []}
        try:
            if isinstance(daily_data.columns, pd.MultiIndex):
                if symbol not in daily_data.columns.levels[0]:
                    self._weekly_cache[symbol] = out
                    return out
                d = daily_data[symbol].dropna(how="all")
            else:
                d = daily_data
            if len(d) >= 60:
                w = d.resample("W-FRI").agg({"High": "max", "Low": "min"}).dropna()
                if len(w) >= 8:
                    fmax = w["High"][::-1].cummax()[::-1].shift(-1)
                    fmin = w["Low"][::-1].cummin()[::-1].shift(-1)
                    piv = 2
                    hi = w["High"].values.astype(float)
                    lo = w["Low"].values.astype(float)
                    n = len(w)
                    hs, ls = set(), set()
                    for i in range(n):
                        a, b = max(0, i - piv), min(n, i + piv + 1)
                        lab = w.index[i]
                        if hi[i] >= hi[a:b].max() and not (fmax.loc[lab] > hi[i]):
                            hs.add(round(float(hi[i]), 2))
                        if lo[i] <= lo[a:b].min() and not (fmin.loc[lab] < lo[i]):
                            ls.add(round(float(lo[i]), 2))
                    out = {"highs": sorted(hs), "lows": sorted(ls, reverse=True)}
        except Exception:
            pass
        self._weekly_cache[symbol] = out
        return out

    def analyze_symbol(self, intraday_data: pd.DataFrame, daily_data: pd.DataFrame,
                       symbol: str, n_bars: int, tf_name: str = None):
        if isinstance(intraday_data.columns, pd.MultiIndex):
            if symbol not in intraday_data.columns.levels[0]:
                return []
            df = intraday_data[symbol].copy().dropna()
        else:
            df = intraday_data.copy().dropna()

        if len(df) < 20:
            self._count(tf_name, "short")
            return []

        ctx = self._daily_context(daily_data, symbol)
        if ctx is None:
            self._count(tf_name, "no_daily")
            return []

        cmp_price = float(df['Close'].iloc[-1])
        dma50 = ctx["dma50"]
        is_coiled = ctx["is_coiled"]

        has_trend = np.isfinite(dma50)
        vol_ok = (ctx["rvol_d_1"] >= 1.0) and (ctx["rvol_d_2"] >= 1.0)
        # Both flags are computed before any early return, so the bearish
        # branch is actually reachable.
        is_steady_bull = has_trend and (cmp_price >= dma50) and vol_ok
        is_steady_bear = has_trend and (cmp_price <= dma50) and vol_ok

        if not (is_steady_bull or is_steady_bear or is_coiled):
            self._count(tf_name, "daily_gate")
            return []
        self._count(tf_name, "passed_daily")

        df = df.copy()
        df['RSI'] = self.calculate_rsi(df['Close'], self.rsi_period)
        df['ATR'] = self.calculate_atr(df, self.atr_period)
        df['AvgVol'] = df['Volume'].shift(1).rolling(self.length).mean()
        df['RVOL_H'] = df['Volume'] / df['AvgVol']

        current_rsi = float(df['RSI'].iloc[-1])
        current_atr = float(df['ATR'].iloc[-1])
        current_rvol_h = float(df['RVOL_H'].iloc[-1])
        if not np.isfinite(current_atr) or current_atr <= 0:
            return []

        # Vectorised "was this level breached afterwards?"
        # future_max[t] = max High strictly after bar t; future_min[t] = min Low.
        future_max = df['High'][::-1].cummax()[::-1].shift(-1)
        future_min = df['Low'][::-1].cummin()[::-1].shift(-1)

        min_dist = self.min_distance_by_tf.get(tf_name, self.min_distance_pct)

        # ---- Tgt2 / Tgt3 ladder: unbroken swing pivots on this timeframe.
        # Tgt1 is the imbalance level the trade is built on; the next two rungs
        # are the following untouched pivots in the direction of travel, which
        # is what a trader means by "next resistance / next support".
        _piv = 3
        _hi = df["High"].values.astype(float)
        _lo = df["Low"].values.astype(float)
        _n = len(df)
        _unbrk_highs, _unbrk_lows = set(), set()
        for _i in range(_n):
            _a, _b = max(0, _i - _piv), min(_n, _i + _piv + 1)
            _lab = df.index[_i]
            if _hi[_i] >= _hi[_a:_b].max() and not (future_max.loc[_lab] > _hi[_i]):
                _unbrk_highs.add(round(float(_hi[_i]), 2))
            if _lo[_i] <= _lo[_a:_b].min() and not (future_min.loc[_lab] < _lo[_i]):
                _unbrk_lows.add(round(float(_lo[_i]), 2))
        ladder = {"ImbHigh": sorted(_unbrk_highs),
                  "ImbLow": sorted(_unbrk_lows, reverse=True)}

        recent_bars = df.iloc[-n_bars:]
        high_vol_indices = recent_bars[recent_bars["RVOL_H"] > self.high_volume_threshold].index
        self._count(tf_name, "bars", len(high_vol_indices))

        valid_levels = []
        for i in reversed(high_vol_indices):
            row = df.loc[i]
            rng = row["High"] - row["Low"]
            if not np.isfinite(rng) or rng == 0:
                self._count(tf_name, "zero_range")
                continue

            color = "ImbLow" if row["Close"] >= row["Open"] else "ImbHigh"

            # Squeeze names bypass the strict trend gate
            if not is_coiled:
                if color == "ImbHigh" and not is_steady_bull:
                    self._count(tf_name, "trend")
                    continue
                if color == "ImbLow" and not is_steady_bear:
                    self._count(tf_name, "trend")
                    continue

            # Momentum safety check
            if color == "ImbHigh" and not (55 <= current_rsi <= 68):
                self._count(tf_name, "rsi")
                continue
            if color == "ImbLow" and not (25 <= current_rsi <= 45):
                self._count(tf_name, "rsi")
                continue

            buy_p = (row["Close"] - row["Low"]) / rng
            if color == "ImbLow" and buy_p < self.imbalance_threshold:
                self._count(tf_name, "imbalance")
                continue
            if color == "ImbHigh" and (1 - buy_p) < self.imbalance_threshold:
                self._count(tf_name, "imbalance")
                continue

            # RULE 1: unbroken level
            level = row["High"] if color == "ImbHigh" else row["Low"]
            if color == "ImbHigh" and (future_max.loc[i] > level):
                self._count(tf_name, "broken")
                continue
            if color == "ImbLow" and (future_min.loc[i] < level):
                self._count(tf_name, "broken")
                continue

            dist = abs(level - cmp_price)
            if dist > (current_atr * self.atr_multiplier):
                self._count(tf_name, "atr_cap")
                continue
            pct_diff = (dist / cmp_price) * 100
            if pct_diff < min_dist:
                self._count(tf_name, "too_close")
                continue

            self._count(tf_name, "kept")

            bars_ago = len(df) - df.index.get_loc(i) - 1
            _wl = self._weekly_levels(daily_data, symbol)
            if color == "ImbHigh":
                _up = [x for x in _wl["highs"] if x > cmp_price]
                wk1 = _up[0] if len(_up) > 0 else np.nan
                wk2 = _up[1] if len(_up) > 1 else np.nan
            else:
                _dn = [x for x in _wl["lows"] if x < cmp_price]
                wk1 = _dn[0] if len(_dn) > 0 else np.nan
                wk2 = _dn[1] if len(_dn) > 1 else np.nan
            atr_pct = (current_atr / cmp_price) * 100.0
            mtf = self._mtf_rsi(symbol, self._hourly_frame, daily_data)
            valid_levels.append([
                symbol, color, round(cmp_price, 2), round(float(level), 2),
                round(pct_diff, 2), round(atr_pct, 2), int(bars_ago),
                round(current_rsi, 2),
                round(mtf["RSI_H"], 2), round(mtf["RSI_D"], 2), round(mtf["RSI_W"], 2),
                round(current_rvol_h, 2), round(ctx["rvol_today"], 2),
                round(ctx.get("rvol_3d", np.nan), 2), is_coiled,
                wk1, wk2
            ])

        # ---- Tgt2 / Tgt3: the next unmitigated levels beyond this one, in the
        # direction of travel (up through resistance for longs, down through
        # support for shorts). Computed from every unbroken level on this
        # timeframe, not just the ones that passed the distance filters, so a
        # target two rungs up is still reported when it is far away.
        for entry in valid_levels:
            _color, _lv = entry[1], entry[3]
            _seq = ladder.get(_color, [])
            _later = [_x for _x in _seq
                      if (_x > _lv if _color == "ImbHigh" else _x < _lv)]
            entry.extend([round(_later[0], 2) if len(_later) > 0 else np.nan,
                          round(_later[1], 2) if len(_later) > 1 else np.nan])
        return valid_levels

    # ----------------------------------------------------------- fundamentals
    def _fundamentals_one(self, sym: str) -> dict:
        try:
            self._fund_done += 1
            self._progress(self._fund_done, max(self._fund_total, 1),
                           "Fundamentals", ui=False)
        except Exception:
            pass
        pe_str, days_to_earn, sector = "N/A", "N/A", "N/A"
        for attempt in range(2):
            try:
                ticker = yf.Ticker(sym)          # no bogus `session=` kwarg
                info = ticker.info or {}
                pe = info.get('trailingPE') or info.get('forwardPE')
                if pe and pe > 0:
                    pe_str = f"{pe:.1f}"
                sector = info.get('sector') or "N/A"

                calendar = ticker.calendar
                if isinstance(calendar, dict) and calendar.get('Earnings Date'):
                    dates = calendar['Earnings Date']
                    if len(dates) > 0:
                        next_date = dates[0].date() if hasattr(dates[0], 'date') else dates[0]
                        days_to_earn = (next_date - datetime.now(MARKET_TZ).date()).days
                return {"PE": pe_str, "Days2Earn": days_to_earn, "Sector": sector}
            except Exception:
                time.sleep(0.5 * (attempt + 1))
        return {"PE": pe_str, "Days2Earn": days_to_earn, "Sector": sector}

    def add_fundamentals(self, df: pd.DataFrame) -> pd.DataFrame:
        unique_symbols = list(df['Symbol'].unique())
        fund_data = {}

        if unique_symbols:
            print(f"\nFetching Fundamental Data for {len(unique_symbols)} matched symbols...")
            time.sleep(2.0)      # let a throttled IP cool before the quoteSummary burst
            self._fund_total = len(unique_symbols)
            self._fund_done = 0
            self._progress(0, self._fund_total, "Fundamentals")
            with ThreadPoolExecutor(max_workers=self.fundamentals_workers) as pool:
                results = list(pool.map(self._fundamentals_one, unique_symbols))
            fund_data = dict(zip(unique_symbols, results))
            resolved = sum(1 for v in fund_data.values() if v.get("PE") != "N/A")
            print(f"  PE resolved for {resolved}/{len(unique_symbols)} symbols")
            if resolved == 0:
                note = ("Fundamentals came back empty for every symbol. Yahoo's "
                        "quoteSummary endpoint refuses these requests on shared cloud "
                        "IPs, so PE and the earnings window are unknown. The PE gate "
                        "is skipped rather than emptying the list.")
                print("  !! " + note)
                self._run_notes.append(note)

        df = df.copy()
        df['PE'] = df['Symbol'].map(lambda x: fund_data.get(x, {}).get('PE', 'N/A'))
        df['Days2Earn'] = df['Symbol'].map(lambda x: fund_data.get(x, {}).get('Days2Earn', 'N/A'))
        df['Sector'] = df['Symbol'].map(lambda x: fund_data.get(x, {}).get('Sector', 'N/A'))
        return df

    # ---------------------------------------------------------------- tiers
    @staticmethod
    def _lvl(v) -> str:
        """Price for a target column, or n/a when no further level exists."""
        try:
            f = float(v)
            return f"{f:.2f}" if np.isfinite(f) else "n/a"
        except (TypeError, ValueError):
            return "n/a"

    @staticmethod
    def _yn(value) -> str:
        try:
            if value is None or (isinstance(value, float) and not np.isfinite(value)):
                return "-"
            return "Y" if bool(value) else "N"
        except (TypeError, ValueError):
            return "-"

    @staticmethod
    def _fmt(value, digits: int = 1) -> str:
        try:
            out = float(value)
            return f"{out:.{digits}f}" if np.isfinite(out) else "-"
        except (TypeError, ValueError):
            return "-"

    @staticmethod
    def _num(value, default=np.nan):
        try:
            out = float(value)
            return out if np.isfinite(out) else default
        except (TypeError, ValueError):
            return default

    def assign_tiers(self, df: pd.DataFrame) -> pd.DataFrame:
        """Deterministic replacement for the tier rules that were only in the
        LLM prompt. 1 = highest conviction, 4 = rejected / chopping."""
        if df.empty:
            return df.assign(Tier=pd.Series(dtype="int64"))

        d = df.copy()
        if "Days2Earn" in d.columns:
            d["_earn_safe"] = d["Days2Earn"].map(
                lambda v: True if str(v) == "N/A"
                else (self._num(v) > 15 or self._num(v) < -2)
            )
        else:                      # tiers can be built before fundamentals land
            d["_earn_safe"] = True

        agg = d.groupby("Symbol").agg(
            n_tf=("TF", "nunique"),
            has_low=("Imb", lambda s: (s == "ImbLow").any()),
            has_high=("Imb", lambda s: (s == "ImbHigh").any()),
            max_ago=("Ago", "max"),
            max_rvol_d=("RVOL_D", "max"),
            any_coiled=("Is_Coiled", "any"),
            earn_safe=("_earn_safe", "all"),
        )

        tier = pd.Series(4, index=agg.index, dtype="int64")

        t2 = (agg["max_ago"] > 5) & (agg["max_rvol_d"] > 0.8) & \
             agg["earn_safe"] & (~agg["has_low"])
        tier[t2] = 2

        t1 = t2 & (agg["max_ago"] > 20) & (agg["n_tf"] >= 2) & \
             (agg["any_coiled"] | (agg["max_rvol_d"] > 1.0))
        tier[t1] = 1

        t3 = (tier == 4) & (agg["max_rvol_d"] > 3.0) & agg["earn_safe"] & (~agg["has_low"])
        tier[t3] = 3

        # Mixed signals in the same name = chopping -> reject
        tier[agg["has_low"] & agg["has_high"]] = 4

        d["Tier"] = d["Symbol"].map(tier).astype("int64")
        return d.drop(columns=["_earn_safe"])

    # ------------------------------------------------------------------ run
    def run(self, symbols: List[str], n_bars: int = 100):
        self.print_criteria()
        rows = []
        batch_size = 40
        self._daily_cache = {}
        self._failed = Counter()
        self._scanned = Counter()
        self._missing = {tf: [] for tf in self.timeframes}
        self._last_error = None
        self._funnel = Counter()
        self._run_notes = []
        self.native_4h = None if self._allow_native_4h else False
        self._requests_made = 0
        self._cache_hits = 0
        self._fail_streak = 0
        self._budget_stop = False

        try:
            import yfinance as _yf
            print(f"yfinance {_yf.__version__} | cache {self.cache_dir}")
        except Exception:
            print(f"cache {self.cache_dir}")

        if YF_CACHE_DIR:
            print(f"yfinance cache: {YF_CACHE_DIR}")
        else:
            print("WARNING: no writable cache folder found; yfinance will keep "
                  "failing with 'unable to open database file'. Set YF_CACHE_DIR.")

        print(f"workers={self.max_workers} | request budget="
              f"{self.max_requests or 'unlimited'} | native 4h="
              f"{self._allow_native_4h} | cache={self.cache_dir}")
        self.market_context = self.fetch_market_context()
        self.print_market_context()

        print("Fetching Daily Data and filtering delisted tickers...")
        fixed_symbols = list(dict.fromkeys(normalize_symbol(sym) for sym in symbols))
        self._t0 = time.time()
        self._st_bar = None
        self._progress(0, len(fixed_symbols), "Daily data")
        self._fail_streak = 0

        daily_data_chunks = []
        have_daily = set()

        for i in range(0, len(fixed_symbols), batch_size):
            batch = fixed_symbols[i: i + batch_size]
            batch_df = self.get_batch_data(batch, "1d", self.daily_period)

            if batch_df is None or batch_df.empty:
                self._failed["1d"] += 1
                if self._budget_stop:
                    break
                self._fail_streak += 1
                if self._fail_streak >= 3:
                    print(self._rate_limit_note())
                    break
                continue
            self._fail_streak = 0

            daily_data_chunks.append(batch_df)
            have_daily |= self._symbols_with_data(batch_df, batch)
            self._progress(len(have_daily), len(fixed_symbols), "Daily data")
            self._pause()

        valid_symbols = [s for s in fixed_symbols if s in have_daily]
        self._progress(len(valid_symbols), len(fixed_symbols), "Daily data",
                       done_all=True)
        missing_daily = [s for s in fixed_symbols if s not in have_daily]

        if not daily_data_chunks:
            print("Failed to fetch any baseline daily data.")
            print("  Check the cache folder above and that Yahoo is reachable.")
            return pd.DataFrame()

        full_daily_data = pd.concat(daily_data_chunks, axis=1)
        print(f"{len(valid_symbols)} of {len(fixed_symbols)} symbols returned daily data "
              f"({len(missing_daily)} missing).")
        if missing_daily:
            shown = ", ".join(missing_daily[:12])
            print(f"  missing: {shown}" + (" ..." if len(missing_daily) > 12 else ""))

        # ---- Intraday: ONE download per batch feeds every intraday time frame
        intraday_tfs = [tf for tf in self.timeframes if tf != "1d"]
        base_tf = self.base_intraday
        print(f"Scanning intraday ({base_tf} base -> {', '.join(intraday_tfs)})...")
        self._fail_streak = 0

        intra_done = 0
        for i in range(0, len(valid_symbols), batch_size):
            batch = valid_symbols[i: i + batch_size]
            base = self.get_batch_data(batch, base_tf)

            if base is None or base.empty:
                self._failed[base_tf] += 1
                for tf in intraday_tfs:
                    self._missing[tf].extend(batch)
                if self._budget_stop:
                    break
                self._fail_streak += 1
                if self._fail_streak >= 3:
                    print(self._rate_limit_note())
                    break
                self._pause(1.0)
                continue
            self._fail_streak = 0

            frames = {}
            for tf in intraday_tfs:
                if tf == base_tf:
                    frames[tf] = base
                elif tf == "4Hr" and self.native_4h is not False:
                    # Prefer Yahoo's own 4h bars; its grid is denser than a
                    # 30m->4h resample and matches the original script.
                    native = self.get_batch_data(batch, "4h", retries=1)
                    if native is not None and not native.empty:
                        frames[tf] = native
                        self.native_4h = True
                    else:
                        frames[tf] = self._resample_to(base, RESAMPLE_RULE[tf])
                        if self.native_4h is None:
                            self.native_4h = False
                            print("  (Yahoo returned no native 4h bars - "
                                  "deriving 4Hr from 30m instead)")
                else:
                    frames[tf] = self._resample_to(base, RESAMPLE_RULE.get(tf, tf))

            self._hourly_frame = frames.get("1Hr")
            for sym in batch:
                # compute once here so the 1d pass (which has no hourly frame)
                # still reports RSI-H from the cache
                self._mtf_rsi(sym, self._hourly_frame, full_daily_data)

            for tf in intraday_tfs:
                data = frames[tf]
                have = self._symbols_with_data(data, batch)
                self._scanned[tf] += len(have)
                self._missing[tf].extend([s for s in batch if s not in have])
                for sym in batch:
                    if sym not in have:
                        continue
                    for res in self.analyze_symbol(
                            data, full_daily_data, sym, n_bars, tf):
                        rows.append([res[0], tf] + res[1:])
            intra_done += len(batch)
            self._progress(intra_done, len(valid_symbols), "Intraday scan")
            self._pause()

        self._progress(len(valid_symbols), max(len(valid_symbols), 1),
                       "Intraday scan", done_all=True)

        # ---- Daily time frame reuses the 90d frame we already hold
        if "1d" in self.timeframes:
            print("Scanning 1d...")
            have = self._symbols_with_data(full_daily_data, valid_symbols)
            self._scanned["1d"] = len(have)
            self._missing["1d"].extend([s for s in valid_symbols if s not in have])
            for sym in valid_symbols:
                if sym not in have:
                    continue
                for res in self.analyze_symbol(
                        full_daily_data, full_daily_data, sym, n_bars, "1d"):
                    rows.append([res[0], "1d"] + res[1:])

        # Silent gaps were the worst part of the old version -- report them.
        print("\nCoverage: " + ", ".join(
            f"{tf}={self._scanned.get(tf, 0)}/{len(valid_symbols)}"
            for tf in self.timeframes))
        gaps = {tf: len(set(v)) for tf, v in self._missing.items() if v}
        if gaps:
            print("Symbols missing data: " + ", ".join(
                f"{tf}={n}" for tf, n in gaps.items()))
            worst = max(gaps, key=gaps.get)
            sample = sorted(set(self._missing[worst]))[:12]
            print(f"  e.g. {worst}: {', '.join(sample)}")
            if worst in (base_tf, "1d") and gaps[worst] > 0.2 * max(len(valid_symbols), 1):
                print("  Over 20% missing -> Yahoo is throttling or the cookie cache "
                      "is broken. Try a smaller batch (max_workers=2) or wait a few "
                      "minutes between runs.")
        if self._failed:
            print("Batches with NO data: " + ", ".join(
                f"{tf}={n}" for tf, n in self._failed.items()))
        if self._last_error:
            print(f"Last download exception: {self._last_error}")
        if self._budget_stop:
            print(f"Request budget of {self.max_requests} reached. Progress is cached -- "
                  "run again to continue where this stopped.")
        print(f"Yahoo requests: {self._requests_made} | served from cache: "
              f"{self._cache_hits} symbols")
        self.print_funnel()

        if not rows:
            # Still write a packet and publish artefacts: "nothing matched" is a
            # result, and the browser UI needs to show that the scan completed.
            print("No stocks matched.")
            self._clear_progress()
            output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
            os.makedirs(output_dir, exist_ok=True)
            timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
            empty = pd.DataFrame(columns=["Symbol", "TF", "Imb", "CMP", "Unbrk",
                                          "%Diff", "ATR%", "Ago", "RSI",
                                          "RSI_H", "RSI_D", "RSI_W", "RVOL_H",
                                          "RVOL_D", "RVOL_3D", "Is_Coiled", "Wk1", "Wk2", "Tgt2", "Tgt3", "Tier", "PE",
                                          "Days2Earn", "Sector", "Status"])
            packet = self.write_ai_packet(empty, empty, empty, Counter(),
                                          output_dir, timestamp_str)
            self.last_run = {"longs": empty, "shorts": empty, "annotated": empty,
                             "exclusions": Counter(), "csv": "", "packet": packet,
                             "coverage": {tf: f"0/{len(valid_symbols)}"
                                          for tf in self.timeframes},
                             "requests": self._requests_made,
                             "cache_hits": self._cache_hits,
                             "funnel": dict(self._funnel),
                             "notes": list(self._run_notes)}
            if packet:
                print(f"AI packet written: {packet}")
            return empty

        df = pd.DataFrame(rows, columns=["Symbol", "TF", "Imb", "CMP", "Unbrk",
                                         "%Diff", "ATR%", "Ago", "RSI",
                                         "RSI_H", "RSI_D", "RSI_W",
                                         "RVOL_H", "RVOL_D", "RVOL_3D", "Is_Coiled",
                                         "Wk1", "Wk2", "Tgt2", "Tgt3"])
        df = df.drop_duplicates()
        # Fundamentals must land before tiering (tiers use the earnings window)
        df = self.add_fundamentals(df)
        self._clear_progress()
        df = self.assign_tiers(df)

        # Earnings proximity: downgrade instead of dropping, so the name stays visible
        def downgrade_earnings_risk(row):
            days = self._num(row.get('Days2Earn'))
            if np.isfinite(days) and 0 <= days <= 7 and row['Tier'] <= 3:
                return 4
            return row['Tier']

        df['Tier'] = df.apply(downgrade_earnings_risk, axis=1)

        longs, shorts, annotated, exclusions = self.build_lists(df)
        annotated = annotated.sort_values(
            ["Status", "Confl", "%Diff"], ascending=[True, False, True])

        output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
        os.makedirs(output_dir, exist_ok=True)
        timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
        filepath = os.path.join(output_dir, f"India_Matching_{timestamp_str}.csv")
        annotated.to_csv(filepath, index=False)

        # Terminal Print Output
        self.print_ranked(longs, "LONG SETUPS  (ImbHigh, one row per symbol)", GREEN)
        self.print_ranked(shorts, "SHORT SETUPS  (ImbLow, one row per symbol)", RED)
        self.print_top(longs, shorts)
        self.print_exclusions(exclusions, len(df), len(longs) + len(shorts))
        for note in self._run_notes:
            print(f"  !! {note}")
        print(f"\nResults saved to {filepath}")

        # Streamlit Browser Render Output
        # ==================================================
        # AI HANDOFF PACKET (no API key, no external call)
        # ==================================================
        packet = self.write_ai_packet(annotated, longs, shorts, exclusions,
                                      output_dir, timestamp_str)
        self.last_run = {
            "longs": longs, "shorts": shorts, "annotated": annotated,
            "exclusions": exclusions, "csv": filepath, "packet": packet,
            "coverage": {tf: f"{self._scanned.get(tf, 0)}/{len(valid_symbols)}"
                         for tf in self.timeframes},
            "requests": self._requests_made, "cache_hits": self._cache_hits,
            "funnel": dict(self._funnel), "notes": list(self._run_notes),
            "market": self.market_context,
        }
        if packet:
            print(f"\nAI packet written: {packet}")
            print("  Attach that file (or paste its contents) into the chat and ask")
            print("  for the top 5 buys.")

        return annotated

    # ------------------------------------------------------------- printing
    # ------------------------------------------------------------- AI handoff
    @staticmethod
    def _packet_table(frame) -> str:
        """Markdown table of the ranked rows -- everything needed to rank them."""
        if frame is None or frame.empty:
            return "_none_"
        cols = [("Symbol", "Symbol"), ("Sector", "Sector"), ("FO", "F&O"), ("TF", "TF"),
                ("CMP", "CMP"), ("Unbrk", "Tgt1"), ("Tgt2", "Tgt2"), ("Tgt3", "Tgt3"),
                ("Wk1", "Wk1"), ("Wk2", "Wk2"), ("%Diff", "%Diff"), ("RR", "R:R"), ("Stop", "Stop"), ("Size", "Size"),
                ("ATRx", "ATRx"), ("Ago", "Ago"), ("RSI", "RSI"),
                ("RSI_H", "RSI-H"), ("RSI_D", "RSI-D"), ("RSI_W", "RSI-W"),
                ("RVOL_D", "RVOL_D"), ("RVOL_3D", "RVOL_3D"), ("Confl", "Confl"), ("PE", "PE"),
                ("Days2Earn", "D2Earn"), ("Pct50", "%vs50DMA"),
                ("Slope50", "50DMA slope%"), ("Is_Coiled", "Coiled")]
        head = "| " + " | ".join(h for _, h in cols) + " |"
        sep = "|" + "|".join("---" for _ in cols) + "|"
        lines = [head, sep]
        for _, r in frame.iterrows():
            atr_pct = r.get("ATR%")
            try:
                atrx = f"{float(r['%Diff']) / float(atr_pct):.1f}" if atr_pct else "n/a"
            except (TypeError, ValueError, ZeroDivisionError):
                atrx = "n/a"
            cells = []
            for key, _ in cols:
                if key == "ATRx":
                    cells.append(atrx)
                elif key == "Is_Coiled":
                    cells.append(VolumeAlertChecker._yn(r.get(key)))
                elif key in ("RSI", "RSI_H", "RSI_D", "RSI_W"):
                    cells.append(VolumeAlertChecker._fmt(r.get(key)))
                elif key in ("Tgt2", "Tgt3", "Wk1", "Wk2"):
                    cells.append(VolumeAlertChecker._lvl(r.get(key)))
                elif key in ("%Diff", "CMP", "Unbrk", "RVOL_D", "RVOL_3D", "Pct50", "Slope50"):
                    try:
                        cells.append(f"{float(r[key]):.2f}")
                    except (TypeError, ValueError):
                        cells.append("n/a")
                else:
                    cells.append(str(r.get(key, "n/a")))
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)

    def write_ai_packet(self, annotated, longs, shorts, exclusions,
                        output_dir, timestamp_str) -> str:
        """Write the handoff file to paste into the chat for a top-5 pick."""
        path = os.path.join(output_dir, f"AI_PACKET_{timestamp_str}.md")
        now_et = datetime.now(MARKET_TZ).strftime("%Y-%m-%d %H:%M IST")
        state = "open" if _market_open_now() else "closed"
        L = []
        A = L.append
        A(f"# Quant scan packet - {now_et} (NSE market {state})")
        A("")
        A(f"- Universe with daily data: {self._scanned.get('1d', 0)} symbols")
        A(f"- Rows produced by the scan: {len(annotated)}")
        A(f"- After quality gates: {len(longs) + len(shorts)} "
          f"({len(longs)} long, {len(shorts)} short)")
        A("")
        A("## Active criteria")
        A("")
        A("```")
        for _ln in self.criteria_lines():
            A(_ln)
        A("```")
        A("")
        def _trim(frame):
            if frame is None or frame.empty or len(frame) <= self.max_packet_rows:
                return frame, ""
            return (frame.head(self.max_packet_rows),
                    f"_showing the top {self.max_packet_rows} of {len(frame)}_\n")

        longs_t, note_l = _trim(longs)
        shorts_t, note_s = _trim(shorts)

        if self.market_context:
            A("## Market context")
            A("")
            A("| Index | Close | vs 50DMA | 50DMA slope (20d) | RSI(D) | Trend |")
            A("|---|---|---|---|---|---|")
            for m in self.market_context:
                A(f"| {m['name']} | {m['close']:,.2f} | {m['vs50']:+.2f}% | "
                  f"{m['slope']:+.2f}% | {m['rsi']:.1f} | {m['trend']} |")
            A("")
            A(f"**{self.regime_summary()}**")
            A("")

        A("## LONG setups (ImbHigh - price above an unmitigated resistance level)")
        A("")
        A(note_l)
        A(self._packet_table(longs_t))
        A("")
        A("## SHORT setups (ImbLow - price above an unmitigated support level)")
        A("")
        A(note_s)
        A(self._packet_table(shorts_t))
        A("")
        _top = self._top_picks(longs_t, shorts_t)
        if _top is not None and not _top.empty:
            A("## Ranked shortlist - best R:R first")
            A("")
            A(f"R:R = target% / (1.5 x ATR%), capped at {self.max_rr:g}: reward per "
              f"unit of risk on a 1.5-ATR stop. Ties break on Confl, then slope, then "
              f"level age. Blk = a weekly level sits between "
              f"price and target and must be cleared first.")
            A("")
            A("| # | Symbol | Side | CMP | Tgt1 | R:R | Risk% | Stop | Size | Blk | 50DMA slope% | RVOL_3D |")
            A("|---|---|---|---|---|---|---|---|---|---|---|---|")
            for _i, (_, _r) in enumerate(_top.iterrows(), 1):
                _side = "LONG" if _r.get("Imb") == "ImbHigh" else "SHORT"
                try:
                    A(f"| {_i} | {_r['Symbol']} | {_side} | {float(_r['CMP']):,.2f} | "
                      f"{float(_r['Unbrk']):,.2f} | {float(_r['RR']):.2f} | "
                      f"{float(_r['Risk%']):.1f} | "
                      f"{float(_r.get('Stop', float('nan'))):,.2f} | "
                      f"{float(_r.get('Size', 1.0)):.1f}x | "
                      f"{_r.get('Blocked') or '-'} | "
                      f"{float(_r['Slope50']):+.1f} | {float(_r['RVOL_3D']):.2f} |")
                except (TypeError, ValueError, KeyError):
                    continue
            A("")

        # ---- sector concentration: three names in one sector is one bet
        _frames = [("LONGS", longs_t), ("SHORTS", shorts_t)]
        if any(f is not None and not f.empty for _, f in _frames):
            A("## Sector concentration")
            A("")
            for _label, _f in _frames:
                if _f is None or _f.empty or "Sector" not in _f.columns:
                    continue
                _vc = _f["Sector"].fillna("N/A").value_counts()
                A(f"- **{_label}:** " + ", ".join(f"{k} {v}" for k, v in _vc.items()))
                _crowded = [k for k, v in _vc.items() if v >= 3 and k not in ("N/A", "nan")]
                if _crowded:
                    A(f"  **Crowded:** {', '.join(_crowded)} - these are one sector "
                      f"bet, not separate ideas. Pick the best one.")
            A("")
        if exclusions:
            A("## Rows removed by the quality gates")
            A("")
            for reason, n in exclusions.most_common():
                A(f"- {n}: {reason}")
            A("")
        A("## Legend")
        A("")
        A("- **Confl** - number of time frames agreeing on the same direction (higher is stronger)")
        A("- **ATRx** - distance to target divided by that time frame's ATR "
          "(lower = closer, more likely to be reached soon)")
        A("- **Tgt1 / Tgt2 / Tgt3** - the nearest unmitigated level in the trade's "
          "direction, then the next two beyond it (n/a when the chart has no further "
          "unbroken level on that timeframe)")
        A("- **Wk1 / Wk2** - the next unbroken WEEKLY pivots in the trade's "
          "direction (resampled from the daily data, no extra requests). A weekly "
          "level is stronger resistance than an intraday one.")
        A("- **Ago** - bars since the unmitigated level formed; price has not traded through it since")
        A("- **RVOL_D** - today's volume vs its 20-day average. Biased low early in "
          "the session, because only part of the day has traded.")
        A("- **RVOL_3D** - mean volume over the last 3 COMPLETED sessions vs the 20-day "
          "average. This is the number the quality gate uses, because it has no "
          "part-of-day bias.")
        A("- **Pct50 / 50DMA slope%** - distance from the 50-day average, and that average's slope over 20 sessions")
        A("- **D2Earn** - days to earnings; negative means earnings already passed")
        A("- **RSI-H / RSI-D / RSI-W** - RSI(14) on the hourly, daily and weekly charts "
          "(weekly resampled from the same 1y of daily data, so it covers roughly the last year)")
        A("- **Coiled** - Y when Bollinger Bands sit inside Keltner Channels on the daily chart (a squeeze)")
        A("")
        A("## What I want back")
        A("")
        A("Read the market context first, then say what is actually worth doing - long,")
        A("short, or nothing. There is no target number of picks; zero is a valid answer.")
        A("")
        A("- Rank the LONG table when the index trend is up; the SHORT table when it is down.")
        A("- For each pick: the level to watch, one line of thesis, and the main risk.")
        A("- You may take two names from one sector, but say so and treat them as a single")
        A("  bet rather than two independent ideas. Correlation is what matters, not the label.")
        A("- If nothing qualifies, say so plainly and explain why.")
        A("")
        A("This is a screen, not investment advice.")
        A("")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(L))
        except OSError as exc:
            print(f"Could not write AI packet: {exc}")
            return ""
        return path

    def criteria_lines(self):
        """The active thresholds as text - one source of truth for the terminal,
        the Streamlit page and the packet header."""
        cur = CURRENCY
        if getattr(self, "analysis_filters", True):
            trend = "50DMA slope rising (long) / falling (short), price on the correct side"
        else:
            trend = "NOT ENFORCED (ANALYSIS_FILTERS=0) - raw setup list"
        rows = [
            ("Trend", trend),
            ("ATRx", f"{self.min_atrx:g} - {self.max_atrx:g}  (target distance in ATRs; below = too close, above = too far)"),
            ("RSI-D", "50-65 long / 25-45 short"),
            ("Extension", "max 15% above/below the 50DMA"),
            ("Volume", f"RVOL_3D >= {self.min_rvol_d:g} to survive the gate; "
                       f"used for RANKING, not filtering"),
            ("Price", f">= {cur}{self.min_price:g}, 20d traded value >= "
                      + (f"{cur}{self.min_dollar_vol / 1e7:g} cr" if cur == "\u20b9"
                         else f"{cur}{self.min_dollar_vol:,.0f}")),
            ("PE", "not gated" if self.max_pe <= 0 else f"<= {self.max_pe:g} where available"),
            ("F&O", "shorts must be F&O-eligible" if getattr(self, "require_fo", True)
                    else "not enforced (REQUIRE_FO=0)"),
            ("Earnings", f"no results within {self.min_days_to_earnings:g} days"),
            ("Target", f"<= {self.max_target_atr:g} x ATR away"),
            ("Ranking", f"R:R = target% / (1.5 x ATR%), capped at {self.max_rr:g}; "
                    f"ties break on Confl, then 50DMA slope, then level age"),
        ]
        return [f"{k:<11}{v}" for k, v in rows]

    def print_criteria(self):
        lines = self.criteria_lines()
        width = max(len(x) for x in lines) + 4
        print("\n" + "=" * width)
        print("ACTIVE CRITERIA")
        print("-" * width)
        for ln in lines:
            print("  " + ln)
        print("=" * width)

    def print_funnel(self):
        """Show where candidates drop out: the answer to 'is it too strict?'"""
        if not self._funnel:
            return
        cols = [("passed_daily", "daily"), ("bars", "bars"), ("trend", "trend"),
                ("rsi", "rsi"), ("imbalance", "imb"), ("broken", "brk"),
                ("atr_cap", "atr"), ("too_close", "dist"), ("kept", "kept")]
        header = f"{'TF':<5}{'syms':>6}" + "".join(f"{h:>7}" for _, h in cols)
        print("\nFilter funnel (where candidates drop out)")
        print(header)
        print("-" * len(header))
        for tf in self.timeframes:
            row = f"{tf:<5}{self._scanned.get(tf, 0):>6}"
            row += "".join(f"{self._funnel.get(tf + '|' + k, 0):>7}" for k, _ in cols)
            print(row)
        print("  daily = symbols passing the 50DMA/volume/squeeze gate; bars = bars with\n"
              "  RVOL > threshold in the last n_bars. Each bar then stops at the first\n"
              "  filter it fails: trend -> rsi -> imb -> brk -> atr -> dist -> kept")

    def _rank_frame(self, frame, side):
        """Add R:R and Blocked, then sort so the best trade is on top.

        R:R = target% / (1.5 x ATR%) - reward per unit of risk on a standard
        1.5-ATR stop. Ranking on this rather than on target size stops a big
        but distant target outranking a small clean one.

        Blocked is set when a weekly level sits between price and target, so
        the trade has to clear it first. It costs 0.25 of R:R.
        """
        if frame is None or getattr(frame, "empty", True):
            return frame
        out = frame.copy()
        pct = pd.to_numeric(out["%Diff"], errors="coerce")
        atrp = pd.to_numeric(out["ATR%"], errors="coerce")
        # Prefer the daily ATR so the stop is tradeable regardless of which
        # timeframe produced the row. Fall back to the row ATR if unavailable.
        _daily = [ (self._daily_cache.get(str(sym)) or {}).get("atr_pct_daily", np.nan)
                   for sym in out.get("Symbol", []) ]
        _daily = pd.Series(_daily, index=out.index, dtype="float64")
        risk = 1.5 * _daily.where(_daily.notna() & (_daily > 0), atrp)
        out["Risk%"] = risk.round(2)
        out["RR"] = (pct / risk.replace(0, np.nan)).round(2)
        out["RR"] = out["RR"].clip(upper=self.max_rr)
        # The stop the R:R is actually measured against, in price terms.
        # This is the number that must be traded, not a tighter manual level.
        cmp_ = pd.to_numeric(out.get("CMP"), errors="coerce")
        sign = 1.0 if side == "long" else -1.0
        out["Stop"] = (cmp_ * (1.0 - sign * risk / 100.0)).round(2)
        out["Size"] = self.regime_multiplier(side)
        blocked = pd.Series(False, index=out.index)
        if "Wk1" in out.columns and "Unbrk" in out.columns:
            wk1 = pd.to_numeric(out["Wk1"], errors="coerce")
            tgt = pd.to_numeric(out["Unbrk"], errors="coerce")
            blocked = (wk1 < tgt) if side == "long" else (wk1 > tgt)
            blocked = blocked.fillna(False).astype(bool)
        out["Blocked"] = np.where(blocked, "Wk1", "")
        score = out["RR"] - np.where(blocked, 0.25, 0.0)
        out["_sort"] = score
        # Confluence first among ties: how many time frames agree is a measure
        # of how real the level is, independent of how far away the target sits.
        # Slope and level age break the remaining ties.
        out["_confl"] = pd.to_numeric(out.get("Confl"), errors="coerce").fillna(0)
        out["_slope"] = pd.to_numeric(out.get("Slope50"), errors="coerce").fillna(-99)
        out["_ago"] = pd.to_numeric(out.get("Ago"), errors="coerce").fillna(0)
        out = out.sort_values(["_sort", "_confl", "_slope", "_ago"],
                              ascending=[False, False, False, False])
        return out.drop(columns=["_sort", "_confl", "_slope", "_ago"])

    def _apply_analysis_filters(self, d, reasons):
        """The judgement rules on top of the raw setup screen.

        Without these the long book fills with names sitting ABOVE a FALLING
        50-DMA - the pattern behind most of the losing trades. Set
        ANALYSIS_FILTERS=0 to disable and get the raw setup list back.
        """
        if "Status" not in d.columns:
            return d
        def num(col):
            return pd.to_numeric(d[col], errors="coerce") if col in d.columns \
                else pd.Series(np.nan, index=d.index)
        is_long = d["Imb"] == "ImbHigh"
        slope, pct, rsid = num("Slope50"), num("Pct50"), num("RSI_D")
        atrp, pctdiff = num("ATR%"), num("%Diff")
        atrx = pctdiff / atrp.replace(0, np.nan)

        def flag(mask, msg):
            hit = mask.fillna(False) & (d["Status"] == "")
            if hit.any():
                d.loc[hit, "Status"] = msg
                reasons[msg] += int(hit.sum())

        # Missing inputs skip the check rather than failing it: a data outage
        # must not silently empty the list (same rule as the PE gate).
        flag(is_long & slope.notna() & ~(slope > 0), "long: 50DMA slope not rising")
        flag(~is_long & slope.notna() & ~(slope < 0), "short: 50DMA slope not falling")
        flag(is_long & pct.notna() & ~(pct > 0), "long: price below its 50DMA")
        flag(~is_long & pct.notna() & ~(pct < 0), "short: price above its 50DMA")
        flag(atrx.notna() & ((atrx < self.min_atrx) | (atrx > self.max_atrx)),
             f"ATRx outside the {self.min_atrx:g}-{self.max_atrx:g} window")
        flag(is_long & rsid.notna() & ~rsid.between(50, 65), "long: RSI-D outside 50-65")
        flag(~is_long & rsid.notna() & ~rsid.between(25, 45),
             "short: RSI-D outside 25-45")
        flag(pct.notna() & (pct.abs() > 15), "more than 15% from its 50DMA")

        # F&O eligibility: a short on a cash-only name can only be held
        # intraday, so it cannot express a multi-day swing.
        bare = d["Symbol"].astype(str).str.replace(".NS", "", regex=False)
        d["FO"] = np.where(bare.isin(FO_SYMBOLS), "Y", "N")
        if getattr(self, "require_fo", True):
            flag(~is_long & (d["FO"] == "N"),
                 "short: not F&O eligible (intraday only)")
        return d

    def build_lists(self, df):
        """Hard quality gates, then one row per symbol per direction.

        Order is deliberately simple and predictable: most time frames agreeing
        first, then the nearest level, then the oldest unbroken level.
        Returns (longs, shorts, annotated_df, exclusion_counts).
        """
        reasons = Counter()
        if df.empty:
            return df, df, df, reasons

        d = df.copy()

        # A data outage must not silently empty the list: only gate on PE and the
        # earnings window when those columns actually carry data.
        pe_vals = (pd.to_numeric(d["PE"], errors="coerce")
                   if "PE" in d.columns else pd.Series(dtype=float, index=d.index))
        pe_cov = float(pe_vals.notna().mean()) if len(d) else 0.0
        pe_gate = self.max_pe > 0 and pe_cov >= 0.5
        if self.max_pe > 0 and not pe_gate and len(d):
            self._run_notes.append(
                f"PE available for only {pe_cov:.0%} of rows - the PE gate was skipped "
                f"for this run (MAX_PE=0 disables it permanently).")

        earn_vals = (pd.to_numeric(d["Days2Earn"], errors="coerce")
                     if "Days2Earn" in d.columns else pd.Series(dtype=float, index=d.index))
        earn_cov = float(earn_vals.notna().mean()) if len(d) else 0.0
        if earn_cov < 0.5 and len(d):
            self._run_notes.append(
                f"Earnings dates available for only {earn_cov:.0%} of rows - the "
                f"earnings blackout was not enforced for this run.")

        conf = d.groupby(["Symbol", "Imb"])["TF"].nunique().to_dict()
        d["Confl"] = [conf.get((sym, imb), 1) for sym, imb in zip(d["Symbol"], d["Imb"])]
        # Recompute from the daily cache when it has data; otherwise keep whatever
        # the caller supplied. An empty cache (offline tests, a cache miss) must
        # not blank these out, because the analysis filters read them.
        for _col, _key in (("Pct50", "pct_50dma"), ("Slope50", "slope_50dma")):
            _vals = [round((self._daily_cache.get(sym) or {}).get(_key, np.nan), 1)
                     for sym in d["Symbol"]]
            if any(np.isfinite(v) for v in _vals):
                d[_col] = _vals

        status = []
        for _, r in d.iterrows():
            ctx = self._daily_cache.get(r["Symbol"]) or {}
            price = ctx.get("close", np.nan)
            adv = ctx.get("adv20", np.nan)
            pe = self._num(r.get("PE"))
            days = self._num(r.get("Days2Earn"))
            atr_pct = self._num(r.get("ATR%"))
            pct = self._num(r.get("%Diff"))
            rvol_d = self._num(r.get("RVOL_3D"))

            reason = ""
            if not np.isfinite(price) or price < self.min_price:
                reason = f"price below {CURRENCY}{self.min_price:g}"
            elif not np.isfinite(adv) or adv < self.min_dollar_vol:
                reason = "20d traded value too thin"
            elif pe_gate and not (np.isfinite(pe) and 0 < pe <= self.max_pe):
                reason = f"PE missing or above {self.max_pe:g}"
            elif np.isfinite(days) and 0 <= days <= self.min_days_to_earnings:
                reason = f"earnings within {self.min_days_to_earnings:g} days"
            elif not np.isfinite(rvol_d) or rvol_d < self.min_rvol_d:
                reason = f"RVOL_3D below {self.min_rvol_d:g}"
            elif np.isfinite(atr_pct) and atr_pct > 0 and pct > self.max_target_atr * atr_pct:
                reason = f"target beyond {self.max_target_atr:g} x ATR"
            status.append(reason)

        d["Status"] = status
        for reason in status:
            if reason:
                reasons[reason] += 1

        if getattr(self, "analysis_filters", True):
            d = self._apply_analysis_filters(d, reasons)

        passed = d[d["Status"] == ""].copy()
        passed = passed.sort_values(["Confl", "%Diff", "Ago"],
                                    ascending=[False, True, False])
        picked = passed.drop_duplicates(subset=["Symbol", "Imb"], keep="first")

        dropped = set(passed.index) - set(picked.index)
        if dropped:
            reasons["duplicate time frames collapsed"] = len(dropped)
            d.loc[list(dropped), "Status"] = "duplicate (other time frame kept)"

        longs = self._rank_frame(picked[picked["Imb"] == "ImbHigh"], "long"
                                 ).reset_index(drop=True)
        shorts = self._rank_frame(picked[picked["Imb"] == "ImbLow"], "short"
                                  ).reset_index(drop=True)

        both = set(longs["Symbol"]) & set(shorts["Symbol"])
        if both:
            reasons["conflicting directions (chopping)"] = len(both)
            d.loc[d["Symbol"].isin(both) & (d["Status"] == ""), "Status"] = "conflicting directions"
            longs = longs[~longs["Symbol"].isin(both)].reset_index(drop=True)
            shorts = shorts[~shorts["Symbol"].isin(both)].reset_index(drop=True)

        keep = d["Status"] == ""
        d.loc[keep & (d["Imb"] == "ImbHigh"), "Status"] = "LONG"
        d.loc[keep & (d["Imb"] == "ImbLow"), "Status"] = "SHORT"
        return longs, shorts, d, reasons

    def print_exclusions(self, reasons, total, kept):
        if not reasons:
            return
        print(f"\nQuality gates: {kept} of {total} rows kept, "
              f"{total - kept} dropped")
        for reason, n in reasons.most_common():
            print(f"   {n:>4}  {reason}")

    def _top_picks(self, longs, shorts, limit=6):
        """Best trades across both sides, ranked by R:R."""
        frames = [f for f in (longs, shorts)
                  if f is not None and not getattr(f, "empty", True)]
        if not frames:
            return None
        merged = pd.concat(frames, ignore_index=True)
        if "RR" not in merged.columns:
            return None
        slope = pd.to_numeric(merged.get("Slope50"), errors="coerce").fillna(-99)
        merged = merged.assign(_s=slope).sort_values(["_s"], ascending=False)
        merged = merged.sort_values(["RR"], ascending=False, kind="mergesort")
        return merged.head(limit)

    def print_top(self, longs, shorts, limit=6):
        """The ranked shortlist - best risk/reward first, across both sides."""
        top = self._top_picks(longs, shorts, limit)
        if top is None or top.empty:
            return
        print(f"\nBEST R:R  (R:R = target% / 1.5 x ATR%, capped at {self.max_rr:g}; ties break on Confl, then slope, then age)")
        hdr = (f"{'#':>3} {'Symbol':<15} {'Side':<6} {'CMP':>9} {'Tgt1':>9} "
               f"{'R:R':>5} {'Risk%':>6} {'Stop':>9} {'Size':>5} {'Blk':>4} {'Slope':>7} {'RV3D':>5}")
        print(hdr)
        print("-" * len(hdr))
        for i, (_, r) in enumerate(top.iterrows(), 1):
            side = "LONG" if r.get("Imb") == "ImbHigh" else "SHORT"
            blk = r.get("Blocked") or "-"
            try:
                print(f"{i:>3} {str(r['Symbol'])[:15]:<15} {side:<6} "
                      f"{float(r['CMP']):>9.2f} {float(r['Unbrk']):>9.2f} "
                      f"{float(r['RR']):>5.2f} {float(r['Risk%']):>6.1f} "
                      f"{self._num(r.get('Stop')):>9.2f} {float(r.get('Size', 1.0)):>5.1f}x "
                      f"{str(blk):>4} "
                      f"{float(r['Slope50']):>+7.1f} {float(r['RVOL_3D']):>5.1f}")
            except (TypeError, ValueError, KeyError):
                continue
        print("  Blk = weekly level sits between price and target; it must be cleared first")

    def print_ranked(self, frame, title, color):
        if frame is None or frame.empty:
            print(f"\n{title}\n  (nothing passed the quality gates)")
            return
        print(f"\n{title}")
        header = (f"{'#':>3} {'Symbol':<15} {'TF':<4} {'CMP':>9} {'Tgt1':>9} "
                  f"{'Tgt2':>9} {'Tgt3':>9} {'%Diff':>6} {'R:R':>5} {'Stop':>9} {'Ago':>4} "
                  f"{'RSI-H':>5} {'RSI-D':>5} {'RSI-W':>5} "
                  f"{'RV(D)':>6} {'RV3D':>6} {'Coil':>4} {'Cf':>3} {'PE':>7} {'D2Ern':>6}")
        print(header)
        print("-" * len(header))
        for n, (_, r) in enumerate(frame.iterrows(), start=1):
            print(color + f"{n:>3} {str(r['Symbol'])[:15]:<15} {r['TF']:<4} "
                          f"{r['CMP']:>9.2f} {r['Unbrk']:>9.2f} "
                          f"{self._lvl(r.get('Tgt2')):>9} {self._lvl(r.get('Tgt3')):>9} "
                          f"{r['%Diff']:>6.2f} {self._num(r.get('RR')):>5.2f} "
                          f"{self._num(r.get('Stop')):>9.2f} "
                          f"{int(r['Ago']):>4} "
                          f"{self._fmt(r.get('RSI_H')):>5} {self._fmt(r.get('RSI_D')):>5} "
                          f"{self._fmt(r.get('RSI_W')):>5} {r['RVOL_D']:>6.1f} "
                          f"{self._num(r.get('RVOL_3D')):>6.1f} "
                          f"{self._yn(r.get('Is_Coiled')):>4} {int(r['Confl']):>3} "
                          f"{str(r['PE']):>7} {str(r['Days2Earn']):>6}" + RESET)
        print("  Cf = time frames agreeing; RSI-H/D/W = hourly, daily, weekly RSI; "
              "RV(D) = today's volume vs 20d average; RV3D = median of last 3 sessions")

# ==================================================
def _read_text(path):
    """Read a run artefact for download; empty string if it is missing."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, TypeError):
        return ""


def _display_frame(df):
    """Arrow-safe copy for Streamlit.

    st.dataframe() serialises through Arrow, which refuses a column holding
    mixed types. Days2Earn mixes ints with the string "N/A", so the whole
    table failed to render and the page showed nothing under "Long setups".
    Coerce object columns to text for DISPLAY only - the underlying frame
    keeps its numbers, because the earnings gate parses them with
    pd.to_numeric(..., errors="coerce").
    """
    if df is None or getattr(df, "empty", True):
        return df
    out = df.copy()
    for c in out.columns:
        if out[c].dtype == object:
            out[c] = out[c].map(
                lambda v: "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
    return out

def _render_app(checker, symbols):
    """Browser UI. Results live in session_state so widget clicks do not
    re-run a multi-minute scan."""
    try:
        st.set_page_config(page_title="NSE Quant Scanner", layout="wide")
    except Exception:
        pass

    st.title("India (NSE) Quantitative Scanner")
    st.caption("Unmitigated-level scan across 30m / 1Hr / 4Hr / 1d. "
               "First run fetches everything; later runs reuse the on-disk cache.")
    with st.expander("Active criteria - what has to pass", expanded=True):
        for _ln in checker.criteria_lines():
            st.text(_ln)

    if st.button("Run Scan", type="primary"):
        with st.spinner("Scanning... this can take a few minutes on a cold cache."):
            checker.run(symbols, n_bars=100)
        st.session_state["scan"] = dict(checker.last_run)

    scan = st.session_state.get("scan")
    if not scan:
        st.info("No results yet. Press Run Scan.")
        return

    longs, shorts = scan.get("longs"), scan.get("shorts")
    n_long = 0 if longs is None else len(longs)
    n_short = 0 if shorts is None else len(shorts)
    st.success(f"{n_long} long setups, {n_short} short setups after the quality gates.")
    for note in (scan.get("notes") or []):
        st.warning(note)

    exclusions = scan.get("exclusions") or {}
    if n_long == 0 and n_short == 0 and exclusions:
        top = ", ".join(f"{k} ({v})" for k, v in
                        sorted(exclusions.items(), key=lambda kv: -kv[1])[:3])
        st.warning(f"Nothing survived the quality gates. Main reasons: {top}")

    st.subheader("Long setups")
    if n_long:
        st.dataframe(_display_frame(longs), use_container_width=True, hide_index=True)
    else:
        st.write("None passed the gates.")

    st.subheader("Short setups")
    if n_short:
        st.dataframe(_display_frame(shorts), use_container_width=True, hide_index=True)
    else:
        st.write("None passed the gates.")

    col1, col2 = st.columns(2)
    packet_text = _read_text(scan.get("packet"))
    with col1:
        st.download_button(
            "Download AI packet (.md)", packet_text or "no packet",
            file_name=os.path.basename(scan.get("packet") or "AI_PACKET.md"),
            mime="text/markdown", disabled=not packet_text)
        st.caption("Attach this file to the chat for the top-5 pick.")
    with col2:
        csv_text = _read_text(scan.get("csv"))
        st.download_button(
            "Download full results (.csv)", csv_text or "no csv",
            file_name=os.path.basename(scan.get("csv") or "India_Matching.csv"),
            mime="text/csv", disabled=not csv_text)
        st.caption("Every row, including what was excluded and why.")

    if exclusions:
        with st.expander("Rows removed by the quality gates"):
            for reason, n in sorted(exclusions.items(), key=lambda kv: -kv[1]):
                st.write(f"{n} - {reason}")

    if packet_text:
        with st.expander("Preview the AI packet"):
            st.markdown(packet_text)


# ==================================================
# Weekly pivot levels (Wk1/Wk2). Set WEEKLY_LEVELS=0 to skip them: the
# resampling costs CPU, so this is the switch to pull if a run is tight.
WEEKLY_LEVELS = os.environ.get("WEEKLY_LEVELS", "1").strip().lower() \
    not in ("0", "false", "no", "off")

# The scan universe, at module level so a scheduler can slice it.
SYMBOLS = [
        'ADANIENT.NS', 'ADANIPORTS.NS', 'APOLLOHOSP.NS', 'ASIANPAINT.NS',
        'AXISBANK.NS', 'BAJAJ-AUTO.NS', 'BAJAJFINSV.NS', 'BAJFINANCE.NS',
        'BHARTIARTL.NS', 'BPCL.NS', 'BRITANNIA.NS', 'CIPLA.NS',
        'COALINDIA.NS', 'DIVISLAB.NS', 'DRREDDY.NS', 'EICHERMOT.NS',
        'GRASIM.NS', 'HCLTECH.NS', 'HDFCBANK.NS', 'HDFCLIFE.NS',
        'HEROMOTOCO.NS', 'HINDALCO.NS', 'HINDUNILVR.NS', 'ICICIBANK.NS',
        'INDUSINDBK.NS', 'INFY.NS', 'ITC.NS', 'JSWSTEEL.NS',
        'KOTAKBANK.NS', 'LT.NS', 'M&M.NS', 'MARUTI.NS',
        'NESTLEIND.NS', 'NTPC.NS', 'ONGC.NS', 'POWERGRID.NS',
        'RELIANCE.NS', 'SBIN.NS', 'SBILIFE.NS', 'SHREECEM.NS',
        'SUNPHARMA.NS', 'TATACONSUM.NS', 'TATASTEEL.NS',
        'TCS.NS', 'TECHM.NS', 'TITAN.NS', 'ULTRACEMCO.NS', 'UPL.NS', 'WIPRO.NS',
        'BANDHANBNK.NS', 'FEDERALBNK.NS', 'IDFCFIRSTB.NS', 'PNB.NS',
        'RBLBANK.NS', 'AUBANK.NS', 'MMTC.NS', 'HEG.NS', 'HFCL.NS', 'SCI.NS',
        'GRAPHITE.NS', 'HBLENGINE.NS', 'NTPCGREEN.NS', 'FORCEMOT.NS',
        'SAMMAANCAP.NS', 'HINDCOPPER.NS', 'NLCINDIA.NS', 'FACT.NS',
        'ASTRAZEN.NS', 'GPIL.NS', 'ANANDRATHI.NS', 'DEEPAKNTR.NS', 'SWANCORP.NS',
        'FINPIPE.NS', 'WELCORP.NS', 'SUNDARMFIN.NS', 'ACMESOLAR.NS', 'INOXINDIA.NS',
        'NCC.NS', 'USHAMART.NS', 'RCF.NS', 'MAHABANK.NS', 'LALPATHLAB.NS',
        'SAREGAMA.NS', 'ATUL.NS', 'GMDCLTD.NS', 'HUDCO.NS', 'CREDITACC.NS',
        'INDIACEM.NS', 'BIKAJI.NS', 'CRISIL.NS', 'HONASA.NS', 'MARICO.NS',
        'TATACOMM.NS', 'SAIL.NS', 'TITAGARH.NS', 'JINDALSTEL.NS', 'AIIL.NS',
        'COROMANDEL.NS', 'HINDPETRO.NS', 'CCL.NS', 'NAM-INDIA.NS', 'JUBLINGREA.NS',
        'JKCEMENT.NS', 'BALKRISIND.NS', 'BEML.NS', 'PGHH.NS', 'OIL.NS',
        'KPRMILL.NS', 'KEI.NS', 'SUMICHEM.NS', 'APLAPOLLO.NS', 'INDUSTOWER.NS',
        'INDIANB.NS', 'MANYAVAR.NS', 'NSLNISP.NS', 'SHYAMMETL.NS', 'IOC.NS',
        'GESHIP.NS', 'NEULANDLAB.NS', 'WHIRLPOOL.NS', 'VOLTAS.NS',
        'CHAMBLFERT.NS', 'WOCKPHARMA.NS', 'BERGEPAINT.NS', 'ENDURANCE.NS',
        'SWIGGY.NS', 'JUBLFOOD.NS', 'TEJASNET.NS', 'MAZDOCK.NS', 'SYNGENE.NS',
        'RKFORGE.NS', 'IGL.NS', 'POLYMED.NS', 'SCHAEFFLER.NS', 'SUPREMEIND.NS',
        'INDIGO.NS', 'TMPV.NS', 'IGIL.NS', 'BHARTIHEXA.NS', 'FLUOROCHEM.NS',
        'DCMSHRIRAM.NS', 'VIJAYA.NS', 'RAMCOCEM.NS', 'ZFCVINDIA.NS', 'JKTYRE.NS',
        'PIDILITIND.NS', 'COFORGE.NS', 'DALBHARAT.NS', 'MOTHERSON.NS', 'ESCORTS.NS',
        'HAL.NS', 'BAYERCROP.NS', 'NBCC.NS', 'BDL.NS', 'NH.NS',
        'INDHOTEL.NS', 'INDGN.NS', 'ETERNAL.NS', 'NAVINFLUOR.NS', 'KEC.NS',
        'MAHSCOOTER.NS', 'BANKBARODA.NS', 'MAHSEAMLES.NS', 'ABSLAMC.NS',
        'KFINTECH.NS', 'VMM.NS', 'GODREJPROP.NS', 'CANBK.NS', 'LTF.NS',
        'ICICIPRULI.NS', 'MCX.NS', 'VENTIVE.NS', 'VBL.NS', 'SOLARINDS.NS',
        'LLOYDSME.NS', 'AKUMS.NS', 'PVRINOX.NS', 'GLENMARK.NS', 'MANKIND.NS',
        'POONAWALLA.NS', 'JYOTHYLAB.NS', 'HYUNDAI.NS', 'GODREJCP.NS', 'ALKEM.NS',
        'PTCIL.NS', 'CHOLAFIN.NS', 'ABB.NS', 'IDBI.NS', 'HONAUT.NS', 'BSE.NS',
        'DABUR.NS', 'DMART.NS', 'FIRSTCRY.NS', 'THERMAX.NS', 'UNOMINDA.NS',
        'PIIND.NS', 'ABLBL.NS', 'MFSL.NS', 'BHARATFORG.NS', 'ALKYLAMINE.NS',
        'TATACHEM.NS', 'AJANTPHARM.NS', 'HOMEFIRST.NS', 'GVT&D.NS', 'IOB.NS',
        'CONCORDBIO.NS', 'LAURUSLABS.NS', 'BEL.NS', 'ABFRL.NS', 'PAYTM.NS',
        'SIGNATURE.NS', 'TRITURBINE.NS', 'POLICYBZR.NS', 'ASHOKLEY.NS',
        'CHOICEIN.NS', 'GLAXO.NS', 'GICRE.NS', 'GRSE.NS', 'ELECON.NS',
        'CANFINHOME.NS', 'POWERINDIA.NS', 'SRF.NS', 'INTELLECT.NS', 'ERIS.NS',
        'GLAND.NS', 'EIHOTEL.NS', 'BOSCHLTD.NS', 'AGARWALEYE.NS', 'TORNTPHARM.NS',
        '360ONE.NS', 'MOTILALOFS.NS', 'UCOBANK.NS', 'NYKAA.NS', 'HDFCAMC.NS',
        'NEWGEN.NS', 'NAVA.NS', 'LICI.NS', 'ICICIGI.NS', 'YESBANK.NS', 'PAGEIND.NS',
        'VEDL.NS', 'GAIL.NS', 'ZEEL.NS', 'BBTC.NS', 'IDEA.NS', 'ACC.NS',
        'BANKINDIA.NS', 'DELHIVERY.NS', 'LINDEINDIA.NS', 'VGUARD.NS',
        'OBEROIRLTY.NS', 'GODREJAGRO.NS', 'RECLTD.NS', 'SAPPHIRE.NS',
        'SHRIRAMFIN.NS', 'J&KBANK.NS', 'ECLERX.NS', 'SUZLON.NS', 'CONCOR.NS',
        'AMBUJACEM.NS', 'ASTERDM.NS', 'MAXHEALTH.NS', 'INDIAMART.NS', 'BLUEDART.NS',
        'JYOTICNC.NS', 'AWL.NS', 'BHEL.NS', 'TARIL.NS', 'AARTIIND.NS',
        'ZYDUSLIFE.NS', 'LATENTVIEW.NS', 'CERA.NS', 'BIOCON.NS', 'CAMS.NS',
        'NIACL.NS', 'CHALET.NS', 'MANAPPURAM.NS', 'LODHA.NS', 'CUB.NS',
        'PRESTIGE.NS', 'TBOTEK.NS', 'APARINDS.NS', 'SAGILITY.NS', 'ABCAPITAL.NS',
        'ATHERENERG.NS', 'LICHSGFIN.NS', 'RAINBOW.NS', 'NIVABUPA.NS', 'TIINDIA.NS',
        'ATGL.NS', 'PATANJALI.NS', 'FSL.NS', 'JIOFIN.NS', 'UNIONBANK.NS',
        'CHOLAHLDNG.NS', 'MRPL.NS', 'CENTURYPLY.NS', 'BLS.NS', 'TECHNOE.NS',
        'GODIGIT.NS', 'LTTS.NS', 'EXIDEIND.NS', 'DEEPAKFERT.NS', 'MGL.NS', 'UBL.NS',
        'HAPPSTMNDS.NS', 'JBCHEPHARM.NS', 'RHIM.NS', 'LUPIN.NS', 'TATAELXSI.NS',
        'WELSPUNLIV.NS', 'AEGISLOG.NS', 'GILLETTE.NS', 'AADHARHFC.NS', 'PFIZER.NS',
        'DATAPATTNS.NS', 'DLF.NS', 'CYIENT.NS', 'IRCTC.NS', 'ZENTEC.NS',
        'BLUEJET.NS', 'POLYCAB.NS', 'IIFL.NS', 'COLPAL.NS', 'REDINGTON.NS',
        'TATAPOWER.NS', 'BRIGADE.NS', 'CAPLIPOINT.NS', 'NAUKRI.NS', 'PFC.NS',
        'GMRAIRPORT.NS', 'CROMPTON.NS', 'COCHINSHIP.NS', 'PERSISTENT.NS',
        'CENTRALBK.NS', 'BAJAJHFL.NS', 'TATATECH.NS', '3MINDIA.NS', 'GODREJIND.NS',
        'SUNDRMFAST.NS', 'KPIL.NS', 'HSCL.NS', 'SKFINDIA.NS', 'TIMKEN.NS',
        'MUTHOOTFIN.NS', 'CARBORUNIV.NS', 'ZENSARTECH.NS', 'SIEMENS.NS', 'SBFC.NS',
        'BALRAMCHIN.NS', 'CGPOWER.NS', 'PPLPHARMA.NS', 'DOMS.NS', 'SAILIFE.NS',
        'ARE&M.NS', 'AFCONS.NS', 'VTL.NS', 'CDSL.NS', 'KALYANKJIL.NS', 'CESC.NS',
        'CEATLTD.NS', 'CHENNPETRO.NS', 'PNBHOUSING.NS', 'GSPL.NS', 'DEVYANI.NS',
        'BATAINDIA.NS', 'TVSMOTOR.NS', 'TRIDENT.NS', 'KPITTECH.NS', 'TATAINVEST.NS',
        'LEMONTREE.NS', 'AAVAS.NS', 'SOBHA.NS', 'JSWINFRA.NS', 'AFFLE.NS',
        'ADANIENSOL.NS', 'COHANCE.NS', 'HEXT.NS', 'IREDA.NS', 'ADANIPOWER.NS',
        'MRF.NS', 'UTIAMC.NS', 'INOXWIND.NS', 'NATCOPHARM.NS', 'OFSS.NS',
        'CLEAN.NS', 'JSWENERGY.NS', 'MSUMI.NS', 'MEDANTA.NS', 'KAJARIACER.NS',
        'IEX.NS', 'MPHASIS.NS', 'JSL.NS', 'ABREL.NS', 'SJVN.NS', 'SCHNEIDER.NS',
        'JINDALSAW.NS', 'GODFRYPHLP.NS', 'METROPOLIS.NS', 'ENRIN.NS', 'ADANIGREEN.NS',
        'TRENT.NS', 'JPPOWER.NS', 'ITCHOTELS.NS', 'IRB.NS', 'CGCL.NS', 'NUVAMA.NS',
        'APLLTD.NS', 'SONACOMS.NS', 'RAILTEL.NS', 'TORNTPOWER.NS', 'ALOKINDS.NS',
        'EIDPARRY.NS', 'NATIONALUM.NS', 'ABBOTINDIA.NS', 'RRKABEL.NS', 'KIMS.NS',
        'SBICARD.NS', 'PETRONET.NS', 'NMDC.NS', 'FORTIS.NS', 'AMBER.NS',
        'NUVOCO.NS', 'NHPC.NS', 'EMCURE.NS', 'FIVESTAR.NS', 'CAMPUS.NS',
        'CASTROLIND.NS', 'KSB.NS', 'ONESOURCE.NS', 'ELGIEQUIP.NS', 'ENGINERSIN.NS',
        'IPCALAB.NS', 'KIRLOSBROS.NS', 'PGEL.NS', 'NETWEB.NS', 'ITI.NS',
        'JUBLPHARMA.NS', 'MAPMYINDIA.NS', 'PREMIERENE.NS', 'THELEELA.NS',
        'RADICO.NS', 'AIAENG.NS', 'BSOFT.NS', 'SUNTV.NS', 'KARURVYSYA.NS',
        'M&MFIN.NS', 'MINDACORP.NS', 'AEGISVOPAK.NS', 'HINDZINC.NS', 'JBMA.NS',
        'GRANULES.NS', 'TRIVENI.NS', 'PRAJIND.NS', 'GRAVITA.NS', 'RITES.NS',
        'DIXON.NS', 'FINCABLES.NS', 'SONATSOFTW.NS', 'APTUS.NS', 'IFCI.NS',
        'ANANTRAJ.NS', 'OLAELEC.NS', 'IKS.NS', 'RPOWER.NS', 'CUMMINSIND.NS',
        'LTFOODS.NS', 'IRCON.NS', 'OLECTRA.NS', 'KAYNES.NS', 'TTML.NS',
        'SARDAEN.NS', 'ASTRAL.NS', 'DBREALTY.NS', 'WAAREEENER.NS', 'BLUESTARCO.NS',
        'STARHEALTH.NS', 'APOLLOTYRE.NS', 'EMAMILTD.NS', 'UNITDSPR.NS',
        'PHOENIXLTD.NS', 'AUROPHARMA.NS', 'HAVELLS.NS', 'BASF.NS', 'JMFINANCIL.NS',
        'BAJAJHLDNG.NS'
]

def main():
    symbols = SYMBOLS

    checker = VolumeAlertChecker()

    if HAS_STREAMLIT and st.runtime.exists():
        _render_app(checker, symbols)
    else:
        checker.run(symbols, n_bars=100)


# ==================================================
if __name__ == "__main__":
    main()
