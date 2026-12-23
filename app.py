import streamlit as st
import importlib
import importlib.util
import os
import pandas as pd

# 1. Page Configuration (Called ONCE at the absolute top)
st.set_page_config(page_title="Trading Algorithm Dashboard", layout="wide")

# 2. Sidebar Navigation for selecting the script
st.sidebar.header("Select Strategy")
selected_script = st.sidebar.selectbox(
    "Choose an analysis tool:",
    [
        "India Hilega-Milega + Levels",
        "US Hilega-Milega + Levels",
        "NIFTY / BANKNIFTY Intraday",
        "India Volume Matching", 
        "US Volume Matching", 
        "India DIY Coiled & Breakout Screener",
        "US DIY Coiled & Breakout Screener",
        "India SMA200 And Matching",
        "US SMA200 And Matching",
        "India High-Prob EMA Breakout",
        "US High-Prob EMA Breakout",
        "M US stock Analyser",
        "M India stock Analyser",
    ]
)

st.sidebar.markdown("---")
st.sidebar.info(f"Active Script Configuration: **{selected_script}**")

# Main Title Area
st.title("🎛️ Algorithmic Trading Command Center")

# Shared Universal Symbol List
US_SYMBOLS = [
    "A", "AAL", "AAP", "AAPL", "ABBV", "ABNB", "ABT", "ACI", "ACN", "ADBE", "ADI", "ADM", "ADP", "ADSK", "AEE",
    "AEP", "AFL", "AFRM", "AGIO", "AIG", "AIZ", "AJG", "AKAM", "ALAB", "ALB", "ALGN", "ALK", "ALL", "ALLE", "ALLY",
    "ALNY", "AMAT", "AMC", "AMD", "AME", "AMGN", "AMN", "AMP", "AMT", "AMZN", "ANET", "AON", "AOS", "APA", "APD",
    "APH", "APP", "APTV", "ARE", "ARM", "ARNA", "ASGN", "ASML", "ATO", "AVB", "AVGO", "AVY", "AWK", "AXP", "AZN",
    "AZO", "BA", "BABA", "BAC", "BALL", "BAX", "BBAI", "BBBY", "BBY", "BDX", "BEN", "BIDU", "BIIB", "BILI", "BIO",
    "BJ", "BK", "BKNG", "BKR", "BLK", "BLMN", "BLUE", "BMRN", "BMY", "BR", "BRK.B", "BRO", "BSX", "BWA", "BX",
    "BXP", "C", "CAH", "CAKE", "CARR", "CAT", "CB", "CBOE", "CBRE", "CCI", "CCL", "CDAY", "CDNS", "CDW", "CE",
    "CEG", "CF", "CFG", "CHD", "CHH", "CHRW", "CHTR", "CI", "CINF", "CINT", "CL", "CLX", "CMA", "CMCSA", "CME",
    "CMG", "CMI", "CMS", "CNC", "CNP", "COF", "COIN", "COO", "COST", "COTY", "CPB", "CPRT", "CPT", "CRL", "CRM",
    "CRWD", "CSCO", "CSX", "CTAS", "CTLT", "CTRA", "CTSH", "CTVA", "CUBE", "CVS", "CVX", "CZR", "D", "DAL", "DASH",
    "DD", "DDOG", "DE", "DFS", "DG", "DHR", "DIS", "DKNG", "DLR", "DLTR", "DOCU", "DOV", "DOW", "DPZ", "DRI",
    "DTE", "DUK", "DVA", "DVN", "DXC", "DXCM", "EA", "EAT", "EBAY", "ECL", "ED", "EFX", "EL", "ELV", "EMN",
    "EMR", "ENPH", "EOG", "EPAM", "EQIX", "EQR", "EQT", "ES", "ESS", "ETN", "EW", "EXAS", "EXC", "EXPD", "EXPE",
    "EXR", "F", "FAST", "FBHS", "FCX", "FDS", "FDX", "FE", "FFIV", "FGEN", "FIS", "FITB", "FLS", "FMC", "FOX",
    "FOXA", "FRSH", "FRT", "FSLR", "FTI", "FTNT", "GD", "GE", "GEHC", "GEN", "GEV", "GGG", "GILD", "GIS", "GL",
    "GLD", "GLPG", "GLW", "GM", "GME", "GNRC", "GOOG", "GOOGL", "GPC", "GPS", "GRMN", "GS", "GWW", "H", "HAL",
    "HAS", "HBAN", "HCA", "HD", "HES", "HIG", "HII", "HLT", "HOLX", "HON", "HOOD", "HP", "HPE", "HPQ", "HST",
    "HSY", "HUBB", "HUM", "HUN", "HWM", "IBM", "ICE", "IDXX", "IFF", "ILMN", "INCY", "INSU", "INTC", "INTU", "INVH",
    "IP", "IR", "IRM", "ISRG", "ITW", "IVZ", "IWM", "JBHT", "JCI", "JD", "JKHY", "JNJ", "JNPR", "JPM", "K",
    "KDP", "KEY", "KEYS", "KFY", "KHC", "KIM", "KLAC", "KMB", "KMI", "KMX", "KNX", "KO", "KR", "L", "LCID",
    "LDOS", "LHX", "LIN", "LLY", "LMT", "LNT", "LOW", "LRCX", "LULU", "LUV", "LVS", "LYB", "LYV", "MA", "MAA",
    "MAN", "MAR", "MAS", "MAT", "MCD", "MCHP", "MCK", "MCO", "MDLZ", "MDT", "MELI", "MET", "META", "MGM", "MKC",
    "MKTX", "MLM", "MMC", "MMM", "MNST", "MO", "MOH", "MOS", "MPC", "MPWR", "MRK", "MRNA", "MRO", "MRVL", "MS",
    "MSCI", "MSFT", "MSTR", "MTB", "MTCH", "MTD", "MU", "MYOV", "NBR", "NCLH", "NDAQ", "NEE", "NEM", "NET", "NFLX",
    "NKE", "NMIH", "NNN", "NOC", "NOV", "NOW", "NRG", "NSC", "NTAP", "NTRS", "NU", "NUE", "NVDA", "NWS", "NWSA",
    "NXPI", "O", "ODFL", "OGN", "OKE", "OKTA", "ORCL", "ORLY", "OTIS", "OXY", "PANW", "PARA", "PAYC", "PAYX", "PBI",
    "PCAR", "PDD", "PEAK", "PEG", "PENN", "PEP", "PFE", "PFG", "PG", "PGR", "PH", "PKG", "PKI", "PLD", "PLTR",
    "PM", "PNC", "PNR", "PODD", "POOL", "PPG", "PRU", "PSA", "PSX", "PTC", "PTON", "PYPL", "QCOM", "QD", "QQQ",
    "QSR", "RAD", "RBLX", "RCL", "RDW", "REG", "REGN", "RF", "RGNX", "RHI", "RIVN", "RL", "RMD", "RNG", "ROK",
    "ROKU", "ROL", "ROP", "ROST", "RS", "RSG", "RTX", "SAGE", "SBAC", "SBUX", "SCHW", "SEDG", "SEE", "SFM", "SHOP",
    "SHW", "SIRI", "SJM", "SLB", "SLG", "SMCI", "SNA", "SNAP", "SNOW", "SNPS", "SO", "SPG", "SPGI", "SPY", "SRE",
    "SRPT", "STE", "STLD", "STT", "STX", "STZ", "SWK", "SWKS", "SYF", "SYK", "SYM", "SYY", "T", "TDG", "TEAM",
    "TECH", "TEL", "TEM", "TER", "TFC", "TGT", "TJX", "TMO", "TMUS", "TPR", "TRGP", "TRI", "TRIP", "TRMB", "TROW",
    "TRV", "TSCO", "TSLA", "TSM", "TT", "TTWO", "TWLO", "TXN", "TXRH", "TXT", "TYL", "U", "UA", "UAA", "UAL",
    "UDR", "UHS", "ULTA", "UNH", "UNM", "UNP", "UPS", "UPST", "URI", "V", "VFC", "VICI", "VLO", "VMC", "VNO",
    "VRSK", "VRSN", "VRT", "VRTX", "VTR", "VTRS", "VZ", "WAT", "WBA", "WBD", "WDAY", "WDC", "WEC", "WELL", "WFC",
    "WH", "WHR", "WM", "WMB", "WMT", "WPC", "WRB", "WRK", "WST", "WTW", "WY", "WYNN", "X", "XEL", "XOM",
    "XRAY", "XRX", "XYL", "YUM", "ZBH", "ZBRA", "ZION", "ZM", "ZS", "ZTS", "SPCX"
]

INDIA_SYMBOLS = [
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
        'JYOTICNC.NS', 'AWL.NS', 'BHEL.NS', 'TARIL.NS', 'GUJGASLTD.NS', 'AARTIIND.NS',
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

# Helper to import files with numeric or special names dynamically
def load_module_from_file(module_name: str, file_name: str):
    if os.path.exists(file_name):
        spec = importlib.util.spec_from_file_location(module_name, file_name)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    return None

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

# Renders a completed VolumeAlertChecker run (tables, downloads, packet preview)
def render_volume_scan(scan, key_prefix="us"):
    longs = scan.get("longs")
    shorts = scan.get("shorts")
    n_long = 0 if longs is None else len(longs)
    n_short = 0 if shorts is None else len(shorts)

    for note in (scan.get("notes") or []):
        st.warning(note)

    coverage = scan.get("coverage") or {}
    stats = [f"{n_long} long", f"{n_short} short"]
    if coverage:
        stats.append("coverage " + ", ".join(f"{k} {v}" for k, v in coverage.items()))
    if scan.get("requests") is not None:
        stats.append(f"{scan['requests']} requests")
    st.caption(" | ".join(stats))

    exclusions = scan.get("exclusions") or {}
    if n_long == 0 and n_short == 0 and exclusions:
        top = ", ".join(f"{k} ({v})" for k, v in
                        sorted(exclusions.items(), key=lambda kv: -kv[1])[:3])
        st.warning(f"Nothing survived the quality gates. Main reasons: {top}")

    st.subheader("Long setups")
    if n_long:
        st.dataframe(_display_frame(longs), hide_index=True, use_container_width=True)
    else:
        st.write("None passed the quality gates.")

    st.subheader("Short setups")
    if n_short:
        st.dataframe(_display_frame(shorts), hide_index=True, use_container_width=True)
    else:
        st.write("None passed the quality gates.")

    def read(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return fh.read()
        except (OSError, TypeError):
            return ""

    packet_text = read(scan.get("packet"))
    csv_text = read(scan.get("csv"))
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("Download AI packet (.md)", packet_text or "no packet",
                           file_name=os.path.basename(scan.get("packet") or "AI_PACKET.md"),
                           mime="text/markdown", disabled=not packet_text,
                           key=f"{key_prefix}_packet_dl")
        st.caption("Attach this file to the chat for the top-5 pick.")
    with c2:
        st.download_button("Download full results (.csv)", csv_text or "no csv",
                           file_name=os.path.basename(scan.get("csv") or "US_Matching.csv"),
                           mime="text/csv", disabled=not csv_text,
                           key=f"{key_prefix}_csv_dl")
        st.caption("Every row, including what was excluded and why.")

    if exclusions:
        with st.expander("Rows removed by the quality gates"):
            for reason, n in sorted(exclusions.items(), key=lambda kv: -kv[1]):
                st.write(f"{n} - {reason}")

    if packet_text:
        with st.expander("Preview the AI packet"):
            st.markdown(packet_text)


def render_hilega_scan(core, market_label, key_prefix):
    """Sidebar controls, run, tables and downloads for a Hilega-Milega screen.

    `core` is one of the screener modules (Sl_India_hilega_milega_screener.py or
    sp500_hilega_milega_screener.py); it exposes run_screen(...) which returns the
    screened frame plus the CSV and Markdown report paths.
    """
    with st.sidebar:
        st.markdown(f"**{market_label} settings**")
        tf = st.selectbox("Timeframe", ["D", "4H"], index=0, key=f"{key_prefix}_tf")
        prior = st.slider("Bars green stayed at/below 50", 1, 5, 2, key=f"{key_prefix}_prior")
        red_low = st.number_input("Red line floor", 40.0, 55.0, 45.0, 0.5, key=f"{key_prefix}_redlow")
        rise = st.slider("Red rising over N bars", 1, 5, 1, key=f"{key_prefix}_rise")
        months = st.slider("Level window (months)", 1, 12, 6, key=f"{key_prefix}_months")
        rv_thr = st.slider("Relative volume threshold", 1.0, 5.0, 2.0, 0.5, key=f"{key_prefix}_rv")
        workers = st.slider("Parallel downloads", 2, 12, 6, key=f"{key_prefix}_workers")
        limit = st.number_input("Limit symbols (0 = all)", 0, 600, 0, 10, key=f"{key_prefix}_limit")

    st.markdown(
        "Buy rule: **RSI(9) > 50**, the green line (EMA3 of RSI) above 50 after a run at or "
        "below 50, and the red line (WMA21 of RSI) above the floor, below the green line and "
        "rising. Each match is then scanned for the nearest **unbroken high-volume level** on "
        "1H/2H/4H/D and sorted by % from CMP to the highest of those targets. "
        "DMA, 52-week range, PE/PB and days-to-earnings are shown for context."
    )

    if st.button("Run Hilega-Milega scan", type="primary", key=f"{key_prefix}_run"):
        bar = st.progress(0.0, text="Starting...")
        note = st.empty()

        def progress(stage, done, total):
            frac = (done / total) if total else 0.0
            bar.progress(min(1.0, frac), text=f"{stage}  {done}/{total}")
            if stage == "Fetching prices":
                note.caption(f"{done} of {total} symbols priced")

        try:
            res = core.run_screen(tf=tf, prior_bars=prior, red_low=red_low, rise_bars=rise,
                                  level_months=months, rv_thr=rv_thr, workers=int(workers),
                                  limit=int(limit), out_dir="output", progress=progress)
            st.session_state[f"{key_prefix}_hilega"] = res
            bar.progress(1.0, text=f"Done in {res['elapsed']:.1f}s")
            note.empty()
        except Exception as exc:                       # noqa: BLE001
            bar.empty()
            note.empty()
            st.error(f"Scan failed: {exc}")
            return

    res = st.session_state.get(f"{key_prefix}_hilega")
    if not res:
        st.info("Press **Run Hilega-Milega scan** to build today's list.")
        return

    df = res["screened"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Last bar", res["last_bar"])
    c2.metric("Names priced", res["analysed"])
    c3.metric("Matches", len(df))
    c4.metric("Run time", f"{res['elapsed']:.0f}s")
    if res["failed"]:
        st.caption(f"{len(res['failed'])} symbols had no usable data: "
                   + ", ".join(res["failed"][:12]))

    if df.empty:
        st.warning("No stock passed the buy rule on these settings. Loosen the prior-bars or "
                   "red-line floor, or switch timeframe.")
        return

    signal_cols = [c for c in ["Symbol", "Company", "Close", "Chg%", "TurnoverCr", "TurnoverM",
                               "RSI9", "EMA3", "WMA21", "BarsSinceCross50",
                               "PriorBarsBelow50"] if c in df.columns]
    level_cols = [c for c in ["Symbol", "CMP", "Target", "TargetTF", "BarsAgo", "PctToTarget",
                              "Support", "Lvl_1H", "Lvl_2H", "Lvl_4H", "Lvl_D", "LevelNote",
                              "D2Ern"] if c in df.columns]
    trend_cols = [c for c in ["Symbol", "CMP", "SMA50", "SMA200", "PctVs50", "PctVs200",
                              "High52", "Low52", "From52High", "PE", "FwdPE", "PB",
                              "MktCapB"] if c in df.columns]

    t1, t2, t3 = st.tabs(["Signals + levels", "Trend & valuation", "Full table"])
    with t1:
        st.caption("Sorted by % from CMP to the unbroken-level target, highest first.")
        st.dataframe(_display_frame(df[level_cols]), hide_index=True, use_container_width=True)
    with t2:
        st.caption("DMA and valuation from Yahoo. Blank PE/PB means the field was not published.")
        st.dataframe(_display_frame(df[trend_cols]), hide_index=True, use_container_width=True)
    with t3:
        st.dataframe(_display_frame(df[signal_cols]), hide_index=True, use_container_width=True)

    def read(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return fh.read()
        except (OSError, TypeError):
            return ""

    md_text = read(res["md"])
    csv_text = read(res["csv"])
    d1, d2 = st.columns(2)
    with d1:
        st.download_button("Download AI packet (.md)", md_text or "no report",
                           file_name=os.path.basename(res["md"]),
                           mime="text/markdown", disabled=not md_text,
                           key=f"{key_prefix}_hilega_md")
        st.caption("Attach this file in the chat for the deeper buy/sell analysis.")
    with d2:
        st.download_button("Download results (.csv)", csv_text or "no csv",
                           file_name=os.path.basename(res["csv"]),
                           mime="text/csv", disabled=not csv_text,
                           key=f"{key_prefix}_hilega_csv")
        st.caption("Every match, with levels, DMA, valuation and earnings countdown.")

    with st.expander("Preview the AI packet"):
        st.markdown(md_text or "no report")


# ==========================================
# ROUTING LOGIC BASED ON USER SELECTION
# ==========================================

# --- SCRIPT 1: INDIA VOLUME MATCHING ---
if selected_script == "India Volume Matching":
    st.subheader("📈 Institutional Volume Magnetism Scanner (India)")
    st.markdown("Scans for high-volume momentum candles and checks if support/resistance levels remain unbroken.")

    india_matching = None
    try:
        india_matching = importlib.import_module("Sl_India_matching")
    except Exception:
        india_matching = load_module_from_file("Sl_India_matching", "Sl_India_matching.py")

    if india_matching is None:
        st.error("⚠️ Could not load `Sl_India_matching.py`. Save `1_india_matching.py` as "
                 "`Sl_India_matching.py` in this folder.")
    else:
        n_bars = st.slider("Lookback Bars", min_value=20, max_value=200, value=100)

        if st.button("Execute Volume Scan", type="primary"):
            checker = india_matching.VolumeAlertChecker()
            with st.spinner("Scanning... a cold cache takes a few minutes; later runs reuse it."):
                checker.run(INDIA_SYMBOLS, n_bars=n_bars)
            st.session_state["india_volume_scan"] = dict(checker.last_run)

        scan = st.session_state.get("india_volume_scan")
        if scan is None:
            st.info("No results yet. Press Execute Volume Scan.")
        else:
            if (scan.get("longs") is None or scan["longs"].empty) and \
               (scan.get("shorts") is None or scan["shorts"].empty):
                st.warning("No levels matched current parameters.")
            else:
                st.success("Scan Complete!")
            render_volume_scan(scan, key_prefix="india")

# --- SCRIPT 2: US Volume Matching ---
elif selected_script == "US Volume Matching":
    st.subheader("📈 Institutional Volume Magnetism Scanner (US)")
    st.markdown("Scans for high-volume momentum candles and checks if support/resistance levels remain unbroken.")

    us_matching = None
    try:
        us_matching = importlib.import_module("Sl_US_matching")
    except Exception:
        us_matching = load_module_from_file("Sl_US_matching", "Sl_US_matching.py")

    if us_matching is None:
        st.error("⚠️ Could not load `Sl_US_matching.py`. Save `2_US_matching.py` as "
                 "`Sl_US_matching.py` in this folder.")
    else:
        n_bars = st.slider("Lookback Bars", min_value=20, max_value=200, value=100)

        if st.button("Execute Volume Scan", type="primary"):
            checker = us_matching.VolumeAlertChecker()
            with st.spinner("Scanning... a cold cache takes a few minutes; later runs reuse it."):
                checker.run(US_SYMBOLS, n_bars=n_bars)
            st.session_state["us_volume_scan"] = dict(checker.last_run)

        scan = st.session_state.get("us_volume_scan")
        if scan is None:
            st.info("No results yet. Press Execute Volume Scan.")
        else:
            if (scan.get("longs") is None or scan["longs"].empty) and \
               (scan.get("shorts") is None or scan["shorts"].empty):
                st.warning("No levels matched current parameters.")
            else:
                st.success("Scan Complete!")
            render_volume_scan(scan)

# --- SCRIPT 3: India DIY COILED & BREAKOUT SCREENER ---
elif selected_script == "India DIY Coiled & Breakout Screener":
    st.subheader("India Coiled & Bollinger Band Breakout (BBB) Screener")
    st.markdown("Filters for **Coiled** consolidation (BB inside Keltner Channels) with **≥20 Technical Confirmations** and flags active **Bollinger Band Breakouts (BBB)**.")

    india_diy_mod = load_module_from_file("diy_screener", "Sl_India_DIY.py")
    if diy_mod is None:
        try:
            india_diy_mod = importlib.import_module("Sl_India_DIY")
        except Exception:
            india_diy_mod = None

    if india_diy_mod is None:
        st.error("⚠️ Could not load `8_US_DIY.py`. Please make sure the file exists in the current working directory.")
    else:
        with st.sidebar:
            st.markdown("---")
            st.header("⚙️ DIY Screener Settings")
            min_sigs = st.slider("Minimum Buy/Sell Confirmations:", min_value=1, max_value=30, value=20)

        initial_stocks = ", ".join(diy_mod.US_STOCKS)
        stock_input = st.text_area("Stocks to Scan (comma separated):", initial_stocks, height=140)

        if st.button("🚀 Run Coiled & BBB Screener", type="primary", use_container_width=True):
            tickers = [t.strip().upper() for t in stock_input.split(",") if t.strip()]
            progress_bar = st.progress(0.0)
            status_text = st.empty()

            def update_ui(current, total):
                progress_bar.progress(current / total)
                status_text.text(f"Scanning {current}/{total} US stocks...")

            with st.spinner("Processing technical indicators and squeeze breakouts..."):
                buys_list, sells_list = india_diy_mod.run_screener(tickers, min_signals=min_sigs, progress_callback=update_ui)
                status_text.empty()
                progress_bar.empty()

            combined_csv = india_diy_mod.save_results_to_csv(buys_list, sells_list)
            if combined_csv:
                st.info(f"✅ Results automatically saved to `{combined_csv}`")

            def style_buy_row(row):
                count = int(row['Buy Signals'].split(' / ')[0])
                color = 'background-color: rgba(0, 255, 0, 0.2); color: #00FF00' if count >= 20 else ''
                return [color] * len(row)

            def style_sell_row(row):
                count = int(row['Sell Signals'].split(' / ')[0])
                color = 'background-color: rgba(255, 0, 0, 0.2); color: #FF0000' if count >= 20 else ''
                return [color] * len(row)

            c1, c2 = st.columns(2)
            with c1:
                st.subheader("🟢 BUY Candidates (Coiled)")
                if buys_list:
                    df_b = pd.DataFrame([{
                        'Stock': i['Clean Ticker'],
                        'CMP ($)': i['Price ($)'],
                        'BBB': i.get('BBB', 'N'),
                        'Buy Signals': f"{i['Buy Signals']} / {i['Total Indicators']}",
                        'RSI(1H)': i['RSI (1H)'],
                        'RSI(D)': i['RSI (Daily)'],
                        'RSI(W)': i['RSI (Weekly)']
                    } for i in buys_list])
                    st.dataframe(df_b.style.apply(style_buy_row, axis=1), use_container_width=True)
                else:
                    st.warning(f"No coiled stocks with ≥ {min_sigs} Buy signals.")

            with c2:
                st.subheader("🔴 SELL Candidates (Coiled)")
                if sells_list:
                    df_s = pd.DataFrame([{
                        'Stock': i['Clean Ticker'],
                        'CMP ($)': i['Price ($)'],
                        'BBB': i.get('BBB', 'N'),
                        'Sell Signals': f"{i['Sell Signals']} / {i['Total Indicators']}",
                        'RSI(1H)': i['RSI (1H)'],
                        'RSI(D)': i['RSI (Daily)'],
                        'RSI(W)': i['RSI (Weekly)']
                    } for i in sells_list])
                    st.dataframe(df_s.style.apply(style_sell_row, axis=1), use_container_width=True)
                else:
                    st.warning(f"No coiled stocks with ≥ {min_sigs} Sell signals.")

# --- SCRIPT 4: US DIY COILED & BREAKOUT SCREENER ---
elif selected_script == "US DIY Coiled & Breakout Screener":
    st.subheader("🇺🇸 US Coiled & Bollinger Band Breakout (BBB) Screener")
    st.markdown("Filters for **Coiled** consolidation (BB inside Keltner Channels) with **≥20 Technical Confirmations** and flags active **Bollinger Band Breakouts (BBB)**.")

    diy_mod = load_module_from_file("diy_screener", "Sl_US_DIY.py")
    if diy_mod is None:
        try:
            diy_mod = importlib.import_module("Sl_US_DIY")
        except Exception:
            diy_mod = None

    if diy_mod is None:
        st.error("⚠️ Could not load `8_US_DIY.py`. Please make sure the file exists in the current working directory.")
    else:
        with st.sidebar:
            st.markdown("---")
            st.header("⚙️ DIY Screener Settings")
            min_sigs = st.slider("Minimum Buy/Sell Confirmations:", min_value=1, max_value=30, value=20)

        initial_stocks = ", ".join(diy_mod.US_STOCKS)
        stock_input = st.text_area("Stocks to Scan (comma separated):", initial_stocks, height=140)

        if st.button("🚀 Run Coiled & BBB Screener", type="primary", use_container_width=True):
            tickers = [t.strip().upper() for t in stock_input.split(",") if t.strip()]
            progress_bar = st.progress(0.0)
            status_text = st.empty()

            def update_ui(current, total):
                progress_bar.progress(current / total)
                status_text.text(f"Scanning {current}/{total} US stocks...")

            with st.spinner("Processing technical indicators and squeeze breakouts..."):
                buys_list, sells_list = diy_mod.run_screener(tickers, min_signals=min_sigs, progress_callback=update_ui)
                status_text.empty()
                progress_bar.empty()

            combined_csv = diy_mod.save_results_to_csv(buys_list, sells_list)
            if combined_csv:
                st.info(f"✅ Results automatically saved to `{combined_csv}`")

            def style_buy_row(row):
                count = int(row['Buy Signals'].split(' / ')[0])
                color = 'background-color: rgba(0, 255, 0, 0.2); color: #00FF00' if count >= 20 else ''
                return [color] * len(row)

            def style_sell_row(row):
                count = int(row['Sell Signals'].split(' / ')[0])
                color = 'background-color: rgba(255, 0, 0, 0.2); color: #FF0000' if count >= 20 else ''
                return [color] * len(row)

            c1, c2 = st.columns(2)
            with c1:
                st.subheader("🟢 BUY Candidates (Coiled)")
                if buys_list:
                    df_b = pd.DataFrame([{
                        'Stock': i['Clean Ticker'],
                        'CMP ($)': i['Price ($)'],
                        'BBB': i.get('BBB', 'N'),
                        'Buy Signals': f"{i['Buy Signals']} / {i['Total Indicators']}",
                        'RSI(1H)': i['RSI (1H)'],
                        'RSI(D)': i['RSI (Daily)'],
                        'RSI(W)': i['RSI (Weekly)']
                    } for i in buys_list])
                    st.dataframe(df_b.style.apply(style_buy_row, axis=1), use_container_width=True)
                else:
                    st.warning(f"No coiled stocks with ≥ {min_sigs} Buy signals.")

            with c2:
                st.subheader("🔴 SELL Candidates (Coiled)")
                if sells_list:
                    df_s = pd.DataFrame([{
                        'Stock': i['Clean Ticker'],
                        'CMP ($)': i['Price ($)'],
                        'BBB': i.get('BBB', 'N'),
                        'Sell Signals': f"{i['Sell Signals']} / {i['Total Indicators']}",
                        'RSI(1H)': i['RSI (1H)'],
                        'RSI(D)': i['RSI (Daily)'],
                        'RSI(W)': i['RSI (Weekly)']
                    } for i in sells_list])
                    st.dataframe(df_s.style.apply(style_sell_row, axis=1), use_container_width=True)
                else:
                    st.warning(f"No coiled stocks with ≥ {min_sigs} Sell signals.")

# --- SCRIPT 5: INDIA SMA200 And MATCHING ---
elif selected_script == "India SMA200 And Matching":
    st.subheader("📈 Stocks bouncing off SMA200 with Volume Scanner (India)")
    st.markdown("Scans for stocks bouncing off 200 SMA and having volume momentum candles and checks if support/resistance levels remain unbroken.")
    n_bars = st.slider("Lookback Bars", min_value=20, max_value=200, value=100)
    
    if st.button("Execute SMA200 Volume Scan", type="primary"):
        with st.spinner("Processing SMA200 and volume imbalances..."):
            india_matching = importlib.import_module("Sl_India_SMA_matching") 
            checker = india_matching.VolumeAlertChecker()
            result_df = checker.run(INDIA_SYMBOLS, n_bars=n_bars)
            
            if result_df is not None and not result_df.empty:
                st.success("Scan Complete!")
            else:
                st.warning("No levels matched current parameters.")

# --- SCRIPT 6: US SMA200 And MATCHING ---
elif selected_script == "US SMA200 And Matching":
    st.subheader("📈 Stocks bouncing off SMA200 with Volume Scanner (US)")
    st.markdown("Scans for stocks bouncing off 200 SMA and having volume momentum candles and checks if support/resistance levels remain unbroken.")
    n_bars = st.slider("Lookback Bars", min_value=20, max_value=200, value=100)
    
    if st.button("Execute SMA200 Volume Scan", type="primary"):
        with st.spinner("Processing SMA200 and volume imbalances..."):
            us_matching = importlib.import_module("Sl_US_SMA_matching") 
            checker = us_matching.VolumeAlertChecker()
            result_df = checker.run(US_SYMBOLS, n_bars=n_bars)
            
            if result_df is not None and not result_df.empty:
                st.success("Scan Complete!")
            else:
                st.warning("No levels matched current parameters.")

# --- SCRIPT 7: INDIA EMA BREAKOUT ---
elif selected_script == "India High-Prob EMA Breakout":
    st.subheader("📈 High-Probability Breakout Screener (India)")
    st.markdown("Scans for EMA Crossovers, Volatility Contraction (Coil), and RSI Momentum.")

    if st.button("Execute EMA Breakout Scan", type="primary"):
        with st.spinner("Initializing EMA calculations..."):
            india_ema = importlib.import_module("Sl_India_EMA")
            
            result_df = india_ema.screen_stocks(INDIA_SYMBOLS)

            if result_df is not None and not result_df.empty:
                st.success(f"Successfully found {len(result_df)} high-probability candidates!")
                st.dataframe(result_df, hide_index=True, use_container_width=True)
            else:
                st.warning("No stocks currently match the strict breakout criteria.")

# --- SCRIPT 8: US EMA BREAKOUT ---
elif selected_script == "US High-Prob EMA Breakout":
    st.subheader("📈 High-Probability Breakout Screener (US)")
    st.markdown("Scans for EMA Crossovers, Volatility Contraction (Coil), and RSI Momentum.")

    if st.button("Execute EMA Breakout Scan", type="primary"):
        with st.spinner("Initializing EMA calculations..."):
            us_ema = importlib.import_module("Sl_US_EMA")

            result_df = us_ema.screen_stocks(US_SYMBOLS)

            if result_df is not None and not result_df.empty:
                st.success(f"Successfully found {len(result_df)} high-probability candidates!")
                st.dataframe(result_df, hide_index=True, use_container_width=True)
            else:
                st.warning("No stocks currently match the strict breakout criteria.")

# --- SCRIPT 9: M US stock Analyser ---
elif selected_script == "M US stock Analyser":
    st.subheader("📈 US Stock Quantitative Analyzer")
    st.markdown("Scores stocks via Sector-Normalized Z-Scores with real-time technical tracking.")

    us_analyzer = importlib.import_module("M_US_stock_analyzer")
    selected_sector = st.sidebar.selectbox("Select Universe / Sector Group", list(us_analyzer.US_SECTORS.keys()))
    top_n = st.sidebar.slider("Show Top N Stocks", min_value=5, max_value=30, value=10)

    if st.button("🚀 Run Analysis", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()

        def update_streamlit_progress(completed, total, text):
            pct = completed / total
            progress_bar.progress(pct)
            status_text.text(f"[{completed}/{total}] {text}...")

        df = us_analyzer.US_run_analysis(sector=selected_sector, top_n=top_n, progress_callback=update_streamlit_progress)

        progress_bar.empty()
        status_text.empty()

        if not df.empty:
            st.success(f"Analysis complete! Top {len(df)} stocks analyzed.")
            st.dataframe(df[["Ticker", "Name", "Sector", "Price", "PE", "PEG", "Rev_Pct", "Margin_Pct", "Total_Score", "RSI", "RVOL", "IV%"]], use_container_width=True)
            st.subheader("📊 Quant Scores Breakdown")
            st.bar_chart(df.set_index("Ticker")["Total_Score"])
        else:
            st.error("No valid stock data could be retrieved. Try again later.")

# --- SCRIPT 10: M India stock Analyser ---
elif selected_script == "M India stock Analyser":
    st.subheader("📈 India Stock Quantitative Analyzer")
    st.markdown("Scores stocks via Sector-Normalized Z-Scores with real-time technical tracking.")

    india_analyzer = importlib.import_module("M_India_stock_analyzer")
    selected_sector = st.sidebar.selectbox("Select Universe / Sector Group", list(india_analyzer.INDIAN_SECTORS.keys()))
    top_n = st.sidebar.slider("Show Top N Stocks", min_value=5, max_value=30, value=10)

    if st.button("🚀 Run Analysis", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()

        def update_streamlit_progress(completed, total, text):
            pct = completed / total
            progress_bar.progress(pct)
            status_text.text(f"[{completed}/{total}] {text}...")

        df = india_analyzer.India_run_analysis(sector=selected_sector, top_n=top_n, progress_callback=update_streamlit_progress)

        progress_bar.empty()
        status_text.empty()

        if not df.empty:
            st.success(f"Analysis complete! Top {len(df)} stocks analyzed.")
            st.dataframe(df[["Ticker", "Name", "Sector", "Price", "PE", "PEG", "Rev_Pct", "Margin_Pct", "Total_Score", "RSI", "RVOL", "IV%"]], use_container_width=True)
            st.subheader("📊 Quant Scores Breakdown")
            st.bar_chart(df.set_index("Ticker")["Total_Score"])
        else:
            st.error("No valid stock data could be retrieved. Try again later.")

# --- SCRIPT 11: NIFTY / BANK NIFTY INTRADAY CHECKLIST ---
elif selected_script == "NIFTY / BANKNIFTY Intraday":
    try:
        importlib.invalidate_caches()
        nbnf_mod = importlib.import_module("Sl_India_NiftyBNF")
    except Exception:
        nbnf_mod = load_module_from_file("Sl_India_NiftyBNF", "Sl_India_NiftyBNF.py")

    if nbnf_mod is None:
        st.error("⚠️ Could not load `Sl_India_NiftyBNF.py`. Please make sure the file exists in the current working directory.")
    else:
        # the module exposes render_streamlit(); older copies used render()
        render_fn = (getattr(nbnf_mod, "render_streamlit", None)
                     or getattr(nbnf_mod, "render", None))
        if render_fn is None:
            st.error("`Sl_India_NiftyBNF.py` loaded but has no render_streamlit() or "
                     "render() function — update the file.")
        else:
            render_fn()

# --- SCRIPT 12: INDIA HILEGA-MILEGA + LEVELS ---
elif selected_script == "India Hilega-Milega + Levels":
    st.subheader("🇮🇳 Hilega-Milega buy screen + unbroken volume levels (NIFTY 500)")
    try:
        hilega_in = importlib.import_module("Sl_India_hilega_milega_screener")
    except Exception:
        hilega_in = load_module_from_file("Sl_India_hilega_milega_screener",
                                          "Sl_India_hilega_milega_screener.py")
    if hilega_in is None:
        st.error("⚠️ Could not load `Sl_India__hilega_milega_screener.py`. Keep it in the same "
                 "folder as app.py.")
    else:
        render_hilega_scan(hilega_in, "NIFTY 500", "india")

# --- SCRIPT 13: US HILEGA-MILEGA + LEVELS ---
elif selected_script == "US Hilega-Milega + Levels":
    st.subheader("🇺🇸 Hilega-Milega buy screen + unbroken volume levels (S&P 500)")
    try:
        hilega_us = importlib.import_module("Sl_US_hilega_milega_screener")
    except Exception:
        hilega_us = load_module_from_file("Sl_US_hilega_milega_screener",
                                          "Sl_US_hilega_milega_screener.py")
    if hilega_us is None:
        st.error("⚠️ Could not load `Sl_US_hilega_milega_screener.py`. Keep it in the same "
                 "folder as app.py.")
    else:
        render_hilega_scan(hilega_us, "S&P 500", "us")
