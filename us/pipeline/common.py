"""Shared helpers for the United States scripts (read in place, no network)."""
import glob, io, json, os, re, zipfile

EPA_PAGES = "raw/us/epa/page-*.geojson"
STATE_ZIP = "../RiskMapData/raw/census/cb_2021_us_state_20m.zip"
COUNTY_ZIP = "../RiskMapData/raw/census/cb_2021_us_county_20m.zip"
ZCTA_ZIP = "raw/us/census/cb_2020_us_zcta520_500k.zip"
WORK = "raw/us/work"

# two-letter codes that are US states, DC and territories (PWSID prefixes)
STATES = set("""AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM
NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP""".split())


def epa_features():
    """Yield every feature from the downloaded EPA pages, in page order."""
    files = sorted(glob.glob(EPA_PAGES))
    if not files:
        raise SystemExit("no EPA pages in raw/us/epa/: run 01_download.py first")
    for path in files:
        for f in json.load(open(path))["features"]:
            yield f


def read_shapefile(zpath, base=None):
    """Yield (record dict, geo_interface) from a zipped shapefile."""
    import shapefile
    z = zipfile.ZipFile(zpath)
    if base is None:
        base = [n for n in z.namelist() if n.endswith(".shp")][0][:-4]
    r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")),
                         shx=io.BytesIO(z.read(base + ".shx")))
    for sr in r.iterShapeRecords():
        yield sr.record.as_dict(), sr.shape.__geo_interface__


# ---------- display names ----------
# kept in capitals: utility and legal acronyms seen in EPA names
ACRONYMS = set("""MUD PWS LLC LLP LP WSC SUD PUD WD RWD CWD PSD WSD MHP MHC HOA USA US USDA KOA RV WTP WWTP
FWSD PWSD MWD UD WCID MSD GID MUA SD CSD CDP IRWD LADWP NYC DC DOD DOC VA USAF AFB USMC USN NAS NPS BLM
USFS USCG TVA FCWA WSSC DEP DPW DPU BPU PUC PUB REA REMC CCSD CSA CWA MWA WA ID UTIL II III IV VI VII VIII IX
XI XII ESD SSD MHPS HUD YMCA YWCA BSA LDS KOAS NE NW SE SW USPS WTR PW ISD WSA WUA WS SWD RUD CUD PCSD
PWA PWD DWID MWRA RRA POA SID WUD WWD CCWD MCWD MDWASA WASA DCWASA
""".split())
# short words with no vowel that are NOT acronyms (title case them)
NOT_ACRONYM = set("""ST MT FT DR JR SR CT LN RD BLVD PKWY HWY TWP TWNSHP MTN CNTY CTY PL PLZ MGMT DEPT BR CRK
SPGS SPRGS PK HTS HGTS VLY TR TRL CIR XING BLDG BLDGS DIST DST MKT CTR CNTR PRK GRDNS SHRS SVC SVCS SYS
WTRWKS BRG LNDG FRST CMTY CMNTY""".split())
SMALL = {"OF", "THE", "AND", "AT", "IN", "ON", "FOR", "BY", "TO", "A", "AN", "OR", "DE", "LA", "DEL"}
STATE_WORDS = STATES  # two-letter state codes stay in capitals
VOWEL = re.compile(r"[AEIOUY]")


def _word(w, first, whole=True):
    if not w:
        return w
    core = re.sub(r"[^A-Z0-9']", "", w)
    if core in ACRONYMS or core in STATE_WORDS - {"IN", "ME", "OR", "OH", "HI", "AS", "DE", "LA", "MA", "CO", "AL", "ID", "OK", "GA"}:
        return w
    if core and core not in NOT_ACRONYM and not VOWEL.search(core) and core.isalpha() and len(core) <= 5:
        return w  # no vowel: almost always an abbreviation such as WSC, MHP, NBR
    if not first and whole and core in SMALL:
        return w.lower()
    if re.match(r"^\d", w):
        return w.lower()  # 1ST -> 1st, 2ND -> 2nd
    out = w[0].upper() + w[1:].lower()
    out = re.sub(r"^Mc([a-z])", lambda m: "Mc" + m.group(1).upper(), out) if len(core) > 3 else out
    out = re.sub(r"^O'([a-z])", lambda m: "O'" + m.group(1).upper(), out)
    out = re.sub(r"'S$", "'s", out)
    return out


def display_name(raw):
    """Light clean for display: squeeze spaces; ALL-CAPS names get title case,
    acronyms (MUD, PWS, LLC, WSC ...) and state codes kept in capitals.
    A name that already has lower-case letters is left as EPA wrote it."""
    s = " ".join((raw or "").split())
    if not s or re.search(r"[a-z]", s):
        return s
    out = []
    for i, tok in enumerate(s.split(" ")):
        parts = re.split(r"([-/(),.&#])", tok)
        whole = sum(1 for p in parts if p and p not in "-/(),.&#") == 1
        out.append("".join(_word(p, i == 0 and j == 0, whole) if p and p not in "-/(),.&#" else p
                           for j, p in enumerate(parts)))
    return " ".join(out)
