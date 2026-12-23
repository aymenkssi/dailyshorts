"""Infographie quotidienne pour le public américain : une donnée officielle (U.S. Census Bureau, ACS 5 ans)
par État, présentée en carte colorée ou en classement.

Aucune donnée n'est inventée : les chiffres sont téléchargés chez le Census Bureau, contrôlés (51 États,
valeurs plausibles) puis dessinés. Les textes sont écrits d'avance dans le catalogue ci-dessous.

    python -m shorts.infographic --check            # télécharge et affiche haut/bas de chaque jeu de données
    python -m shorts.infographic 2026-11-26 sortie/ # génère l'image du jour dans un dossier
"""
import time
import datetime as dt
import json
import re
import os
import sys
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "assets" / "fonts" / "Poppins-Bold.ttf"
GEO = ROOT / "assets" / "us_states.json"
CENSUS = "https://api.census.gov/data/{year}/acs/acs5"
YEARS = [int(y) for y in os.environ.get("CENSUS_YEARS", "2024,2023,2022").split(",")]
W, H = 1080, 1350

ABBR = {"01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC",
        "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
        "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT",
        "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
        "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
        "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY"}

money = lambda v: f"${v:,.0f}"  # noqa: E731
pct = lambda v: f"{v:.1f}%"  # noqa: E731


def short_num(v):
    return f"{v / 1e9:.2f}B" if v >= 1e9 else f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}K"


def short_money(v):
    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${v / 1e3:.0f}K"


def _ratio(num, den):
    return lambda g: 100.0 * sum(g(c) for c in num) / sum(g(c) for c in den)


# key, variables, calcul, format, plage plausible (sinon on refuse le jeu de données), textes.
# head/pill : titre ; sub : sous-titre ; tags : hashtags.
CATALOG = [
    dict(key="income", vars=["B19013_001E"], calc=lambda g: g("B19013_001E"), fmt=money, rng=(40e3, 150e3),
         head="THE TYPICAL HOUSEHOLD INCOME", pill="IN YOUR STATE", sub="Median household income, by state", tags="#income #money"),
    dict(key="age", vars=["B01002_001E"], calc=lambda g: g("B01002_001E"), fmt=lambda v: f"{v:.1f} yrs", rng=(28, 50),
         head="HOW OLD IS THE MEDIAN RESIDENT", pill="IN YOUR STATE?", sub="Median age, by state", tags="#age #demographics"),
    dict(key="rent", vars=["B25064_001E"], calc=lambda g: g("B25064_001E"), fmt=money, rng=(600, 2800),
         head="THE MEDIAN MONTHLY RENT", pill="IN YOUR STATE", sub="Median gross rent per month, by state", tags="#rent #housing"),
    dict(key="commute", vars=["B08013_001E", "B08301_001E", "B08301_021E"],
         calc=lambda g: g("B08013_001E") / (g("B08301_001E") - g("B08301_021E")), fmt=lambda v: f"{v:.0f} min", rng=(12, 40),
         head="THE AVERAGE COMMUTE TO WORK", pill="IN YOUR STATE", sub="Average one-way commute time, by state", tags="#commute #traffic"),
    dict(key="wfh", vars=["B08301_021E", "B08301_001E"], calc=_ratio(["B08301_021E"], ["B08301_001E"]), fmt=pct, rng=(1, 50),
         head="WHO WORKS FROM HOME THE MOST", pill="ACROSS AMERICA", sub="Share of workers who work from home, by state", tags="#remotework #wfh"),
    dict(key="homevalue", vars=["B25077_001E"], calc=lambda g: g("B25077_001E"), fmt=short_money, rng=(80e3, 1.5e6),
         head="THE MEDIAN HOME VALUE", pill="IN YOUR STATE", sub="Median value of owner-occupied homes, by state", tags="#realestate #homes"),
    dict(key="transit", vars=["B08301_010E", "B08301_001E"], calc=_ratio(["B08301_010E"], ["B08301_001E"]), fmt=pct, rng=(0, 40),
         head="WHO TAKES PUBLIC TRANSIT THE MOST", pill="ACROSS AMERICA", sub="Share of workers commuting by public transportation", tags="#publictransit #commute"),
    dict(key="bachelors", vars=["B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E", "B15003_001E"],
         calc=_ratio(["B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E"], ["B15003_001E"]), fmt=pct, rng=(10, 70),
         head="THE MOST EDUCATED STATES", pill="IN AMERICA", sub="Adults 25+ with a bachelor's degree or higher", tags="#education #college"),
    dict(key="native", vars=["B05002_003E", "B05002_001E"], calc=_ratio(["B05002_003E"], ["B05002_001E"]), fmt=pct, rng=(15, 90),
         head="WHO STAYS PUT: BORN AND LIVING", pill="IN THE SAME STATE", sub="Share of residents born in the state where they live", tags="#hometown #migration"),
    dict(key="homeowners", vars=["B25003_002E", "B25003_001E"], calc=_ratio(["B25003_002E"], ["B25003_001E"]), fmt=pct, rng=(30, 90),
         head="WHERE MOST PEOPLE OWN THEIR HOME", pill="IN AMERICA", sub="Homeownership rate, by state", tags="#homeownership #housing"),
    dict(key="foreign", vars=["B05002_013E", "B05002_001E"], calc=_ratio(["B05002_013E"], ["B05002_001E"]), fmt=pct, rng=(0.5, 40),
         head="SHARE OF RESIDENTS BORN ABROAD", pill="IN YOUR STATE", sub="Foreign-born population, by state", tags="#immigration #demographics"),
    dict(key="novehicle", vars=["B25044_003E", "B25044_010E", "B25044_001E"],
         calc=_ratio(["B25044_003E", "B25044_010E"], ["B25044_001E"]), fmt=pct, rng=(1, 40),
         head="HOUSEHOLDS WITHOUT A CAR", pill="IN YOUR STATE", sub="Share of households with no vehicle available", tags="#cars #transportation"),
    dict(key="poverty", vars=["B17001_002E", "B17001_001E"], calc=_ratio(["B17001_002E"], ["B17001_001E"]), fmt=pct, rng=(4, 30),
         head="THE POVERTY RATE", pill="IN YOUR STATE", sub="Share of people living below the poverty line", tags="#poverty #economy"),
    dict(key="spanish", vars=["B16001_003E", "B16001_001E"], calc=_ratio(["B16001_003E"], ["B16001_001E"]), fmt=pct, rng=(0.5, 55),
         head="WHERE PEOPLE SPEAK SPANISH AT HOME", pill="ACROSS AMERICA", sub="Share of residents (5+) who speak Spanish at home", tags="#spanish #language"),
    dict(key="pci", vars=["B19301_001E"], calc=lambda g: g("B19301_001E"), fmt=money, rng=(20e3, 90e3),
         head="INCOME PER PERSON", pill="IN YOUR STATE", sub="Per capita income in the past 12 months, by state", tags="#income #economy"),
    dict(key="veterans", vars=["B21001_002E", "B21001_001E"], calc=_ratio(["B21001_002E"], ["B21001_001E"]), fmt=pct, rng=(3, 20),
         head="THE MOST VETERANS", pill="PER STATE", sub="Veterans as a share of the adult civilian population", tags="#veterans #military"),
    dict(key="hhsize", vars=["B25010_001E"], calc=lambda g: g("B25010_001E"), fmt=lambda v: f"{v:.2f}", rng=(1.5, 4),
         head="THE BIGGEST HOUSEHOLDS", pill="IN AMERICA", sub="Average household size, by state", tags="#family #households"),
    dict(key="alone", vars=["B11001_008E", "B11001_001E"], calc=_ratio(["B11001_008E"], ["B11001_001E"]), fmt=pct, rng=(15, 60),
         head="WHO LIVES ALONE THE MOST", pill="IN YOUR STATE", sub="Share of households with one person living alone", tags="#livingalone #households"),
    dict(key="internet", vars=["B28002_002E", "B28002_001E"], calc=_ratio(["B28002_002E"], ["B28002_001E"]), fmt=pct, rng=(60, 99),
         head="HOUSEHOLDS WITH INTERNET AT HOME", pill="IN YOUR STATE", sub="Share of households with an internet subscription", tags="#internet #broadband"),
    dict(key="drivealone", vars=["B08301_003E", "B08301_001E"], calc=_ratio(["B08301_003E"], ["B08301_001E"]), fmt=pct, rng=(15, 92),
         head="WHO DRIVES TO WORK ALONE", pill="ACROSS AMERICA", sub="Share of workers who drive alone to work", tags="#driving #commute"),
    dict(key="gini", vars=["B19083_001E"], calc=lambda g: g("B19083_001E"), fmt=lambda v: f"{v:.3f}", rng=(0.3, 0.6),
         head="THE MOST UNEQUAL STATES", pill="IN AMERICA", sub="Gini index of income inequality (0 = equal, 1 = unequal)", tags="#inequality #economy"),
    dict(key="year", vars=["B25035_001E"], calc=lambda g: g("B25035_001E"), fmt=lambda v: f"{v:.0f}", rng=(1940, 2015),
         head="HOW OLD IS THE HOUSING", pill="IN YOUR STATE?", sub="Median year homes were built, by state", tags="#housing #history"),
    dict(key="pop", vars=["B01003_001E"], calc=lambda g: g("B01003_001E"), fmt=short_num, rng=(3e5, 5e7),
         head="THE MOST POPULATED STATES", pill="IN AMERICA", sub="Total population, by state", tags="#population #usa"),
    dict(key="married", vars=["B11001_003E", "B11001_001E"], calc=_ratio(["B11001_003E"], ["B11001_001E"]), fmt=pct, rng=(10, 70),
         head="MARRIED-COUPLE HOUSEHOLDS", pill="IN YOUR STATE", sub="Share of households headed by a married couple", tags="#marriage #family"),
    dict(key="bikewalk", vars=["B08301_018E", "B08301_019E", "B08301_001E"],
         calc=_ratio(["B08301_018E", "B08301_019E"], ["B08301_001E"]), fmt=pct, rng=(0.5, 15),
         head="WHO BIKES OR WALKS TO WORK", pill="IN YOUR STATE", sub="Share of workers commuting by bicycle or on foot", tags="#walking #cycling"),
]
assert len(CATALOG) % 2 == 1, "catalogue : nombre impair requis (carte et classement alternent d'un tour à l'autre)"


SCOPES = ["usa", "europe", "world", "china", "americas"]
PILLS = {"europe": "IN EUROPE", "world": "IN THE WORLD", "china": "CHINA VS THE WORLD", "americas": "IN THE AMERICAS"}
SCOPE_TAGS = {"usa": "USA Maps Census", "europe": "Europe EU", "world": "World Global", "china": "China Economy", "americas": "Americas"}
WB = "https://api.worldbank.org/v2"
EUROPE = set("ALB AND AUT BLR BEL BIH BGR HRV CYP CZE DNK EST FIN FRA DEU GRC HUN ISL IRL ITA XKX LVA LIE LTU LUX MLT MDA MCO "
              "MNE NLD MKD NOR POL PRT ROU RUS SMR SRB SVK SVN ESP SWE CHE UKR GBR".split())
AMERICAS_REGIONS = {"NAC", "LCN"}
NAMES = {"Korea, Rep.": "South Korea", "Korea, Dem. People's Rep.": "North Korea", "Russian Federation": "Russia",
         "Egypt, Arab Rep.": "Egypt", "Iran, Islamic Rep.": "Iran", "Turkiye": "Turkey", "Venezuela, RB": "Venezuela",
         "Hong Kong SAR, China": "Hong Kong", "Macao SAR, China": "Macao", "Slovak Republic": "Slovakia",
         "Czechia": "Czechia", "Bahamas, The": "Bahamas", "Gambia, The": "Gambia", "Yemen, Rep.": "Yemen",
         "Congo, Dem. Rep.": "DR Congo", "Congo, Rep.": "Congo", "Syrian Arab Republic": "Syria", "Lao PDR": "Laos",
         "Kyrgyz Republic": "Kyrgyzstan", "Micronesia, Fed. Sts.": "Micronesia", "St. Lucia": "Saint Lucia",
         "Viet Nam": "Vietnam", "Brunei Darussalam": "Brunei", "Cabo Verde": "Cape Verde", "Cote d'Ivoire": "Ivory Coast",
         "Gambia": "Gambia", "West Bank and Gaza": "Palestine", "Curacao": "Curaçao"}
_WB_CACHE = {}


def trillions(v):
    return f"${v / 1e12:.1f}T" if v >= 1e12 else f"${v / 1e9:.0f}B" if v >= 1e9 else f"${v / 1e6:.0f}M"


def _wb_cat(key, code, head, sub, fmt, rng, tags):
    return dict(key=key, code=code, head=head, sub=sub, fmt=fmt, rng=rng, tags=tags, src="wb")


WB_CATALOG = [
    _wb_cat("gdp_pc", "NY.GDP.PCAP.CD", "THE HIGHEST INCOME PER PERSON", "GDP per capita, current US$", money, (800, 80e3), "#gdp #economy"),
    _wb_cat("gdp", "NY.GDP.MKTP.CD", "THE BIGGEST ECONOMIES", "Gross domestic product, current US$", trillions, (1e9, 6e12), "#gdp #economy"),
    _wb_cat("wpop", "SP.POP.TOTL", "THE MOST POPULATED COUNTRIES", "Total population", short_num, (1e6, 2e8), "#population"),
    _wb_cat("life", "SP.DYN.LE00.IN", "THE LONGEST LIFE EXPECTANCY", "Life expectancy at birth, years", lambda v: f"{v:.1f} yrs", (50, 85), "#health #lifeexpectancy"),
    _wb_cat("unemp", "SL.UEM.TOTL.ZS", "THE HIGHEST UNEMPLOYMENT", "Unemployment, % of the labor force", pct, (1, 20), "#jobs #unemployment"),
    _wb_cat("infl", "FP.CPI.TOTL.ZG", "THE HIGHEST INFLATION", "Consumer price inflation, annual %", pct, (-2, 30), "#inflation #prices"),
    _wb_cat("wnet", "IT.NET.USER.ZS", "THE MOST CONNECTED COUNTRIES", "Individuals using the internet, % of population", pct, (10, 100), "#internet #tech"),
    _wb_cat("co2", "EN.GHG.CO2.PC.CE.AR5", "THE BIGGEST CO2 EMISSIONS PER PERSON", "CO2 emissions, metric tons per capita", lambda v: f"{v:.1f} t", (0.1, 30), "#climate #co2"),
    _wb_cat("wurban", "SP.URB.TOTL.IN.ZS", "THE MOST URBANIZED COUNTRIES", "Urban population, % of total", pct, (20, 100), "#cities #urban"),
    _wb_cat("educ", "SE.XPD.TOTL.GD.ZS", "THE BIGGEST SPENDERS ON EDUCATION", "Government spending on education, % of GDP", pct, (1, 10), "#education"),
    _wb_cat("health", "SH.XPD.CHEX.GD.ZS", "THE BIGGEST HEALTH SPENDING", "Health expenditure, % of GDP", pct, (2, 12), "#healthcare"),
    _wb_cat("fert", "SP.DYN.TFRT.IN", "THE HIGHEST BIRTH RATES", "Babies per woman (fertility rate)", lambda v: f"{v:.2f}", (1, 6), "#birthrate #population"),
    _wb_cat("old", "SP.POP.65UP.TO.ZS", "THE OLDEST POPULATIONS", "Population aged 65 and above, % of total", pct, (2, 25), "#aging #population"),
    _wb_cat("exports", "NE.EXP.GNFS.ZS", "THE MOST EXPORT-DRIVEN ECONOMIES", "Exports of goods and services, % of GDP", pct, (10, 150), "#trade #exports"),
    _wb_cat("renew", "EG.ELC.RNEW.ZS", "THE MOST RENEWABLE ELECTRICITY", "Renewable electricity output, % of total", pct, (1, 95), "#energy #renewables"),
    _wb_cat("infant", "SP.DYN.IMRT.IN", "THE HIGHEST INFANT MORTALITY", "Deaths per 1,000 live births", lambda v: f"{v:.1f}", (2, 60), "#health"),
    _wb_cat("mobile", "IT.CEL.SETS.P2", "THE MOST MOBILE PHONES", "Mobile subscriptions per 100 people", lambda v: f"{v:.0f}", (40, 180), "#mobile #tech"),
    _wb_cat("forest", "AG.LND.FRST.ZS", "THE MOST FORESTED COUNTRIES", "Forest area, % of land area", pct, (1, 70), "#forests #nature"),
    _wb_cat("growth", "NY.GDP.MKTP.KD.ZG", "THE FASTEST-GROWING ECONOMIES", "GDP growth, annual %", pct, (0, 8), "#growth #economy"),
    _wb_cat("military", "MS.MIL.XPND.GD.ZS", "THE BIGGEST MILITARY SPENDING", "Military expenditure, % of GDP", pct, (0.5, 5), "#defense"),
    _wb_cat("density", "EN.POP.DNST", "THE MOST CROWDED COUNTRIES", "People per square kilometer", lambda v: f"{v:,.0f}/km²", (10, 500), "#population #density"),
    _wb_cat("popgrow", "SP.POP.GROW", "THE FASTEST-GROWING POPULATIONS", "Population growth, annual %", pct, (0, 4), "#population #growth"),
]


def enabled_scopes():
    on = lambda v: os.environ.get(v, "true").lower() in ("1", "true", "yes")  # noqa: E731
    out = [sc for sc in SCOPES if on(f"INFO_{sc.upper()}")]
    return out or ["usa"]


def choose(day, shift=0):
    """(zone, jeu de données) du jour : cycle fixe États-Unis → Europe → Monde → Chine → Amériques."""
    n = dt.date.fromisoformat(day).toordinal() + shift  # shift > 0 : « autre image » demandée depuis l'admin
    scopes = enabled_scopes()
    sc = scopes[n % len(scopes)]
    cycle = n // len(scopes)
    if sc == "usa":
        return sc, CATALOG[cycle % len(CATALOG)]
    return sc, WB_CATALOG[(cycle * 3 + SCOPES.index(sc) * 5) % len(WB_CATALOG)]


# ---------------- données ----------------
def census_fetch(ds):
    """{fips: valeur} pour 50 États + DC, avec l'année la plus récente disponible. Lève RuntimeError si douteux."""
    last = None
    if not os.environ.get("CENSUS_API_KEY"):
        raise RuntimeError("clé Census manquante : CENSUS_API_KEY dans .env (gratuite : https://api.census.gov/data/key_signup.html)")
    for year in YEARS:
        try:
            params = {"get": "NAME," + ",".join(ds["vars"]), "for": "state:*"}
            if os.environ.get("CENSUS_API_KEY"):
                params["key"] = os.environ["CENSUS_API_KEY"]
            r = requests.get(CENSUS.format(year=year), params=params, timeout=60,
                             headers={"User-Agent": "Mozilla/5.0 (compatible; dailyshorts/1.0)", "Accept": "application/json"})
            if "missing_key" in r.url or "Invalid Key" in r.text[:600] or "Missing Key" in r.text[:600]:
                raise RuntimeError("clé Census refusée : vérifie CENSUS_API_KEY (activée par le lien reçu par e-mail ?)")
            if not r.ok or not r.text.strip().startswith("["):
                last = (last + " | " if last else "") + f"{year} : HTTP {r.status_code} {r.text.strip()[:120]!r}"
                continue
            rows = r.json()
            head = rows[0]
            out = {}
            for row in rows[1:]:
                rec = dict(zip(head, row))
                fips = rec["state"]
                if fips not in ABBR:
                    continue
                vals = {v: float(rec[v]) for v in ds["vars"]}
                if any(x < 0 for x in vals.values()):  # codes « donnée absente » du Census
                    raise RuntimeError(f"valeur manquante pour {fips}")
                out[fips] = ds["calc"](lambda c: vals[c])
            if len(out) != 51:
                raise RuntimeError(f"{len(out)} États au lieu de 51")
            lo, hi = ds["rng"]
            bad = [k for k, v in out.items() if not lo <= v <= hi]
            if bad:
                raise RuntimeError(f"valeurs hors de la plage plausible {ds['rng']} : {[ABBR[b] for b in bad][:5]}")
            return year, out
        except (requests.RequestException, ValueError, KeyError, ZeroDivisionError, RuntimeError) as e:
            if "clé Census" in str(e):
                raise
            last = (last + " | " if last else "") + f"{year} : {e}"
    raise RuntimeError(f"jeu de données « {ds['key']} » indisponible ({last})")


def _get(url, params):
    err = None
    for attempt in range(3):  # la Banque mondiale expire parfois : nouveaux essais
        try:
            r = requests.get(url, params=params, timeout=60, headers={"User-Agent": "Mozilla/5.0 (compatible; dailyshorts/1.0)"})
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise err


def wb_countries():
    """{iso3: {name, region}} des vrais pays (agrégats exclus) ayant au moins 1 million d'habitants."""
    if "countries" in _WB_CACHE:
        return _WB_CACHE["countries"]
    meta = _get(f"{WB}/country", {"format": "json", "per_page": 400})[1]
    base = {c["id"]: {"name": NAMES.get(c["name"], c["name"].split(",")[0]), "region": c["region"]["id"]}
            for c in meta if c["region"]["id"] != "NA"}
    pop = wb_latest("SP.POP.TOTL")
    out = {k: v for k, v in base.items() if k in pop and pop[k][0] >= 1e6}
    _WB_CACHE["countries"] = out
    return out


def wb_latest(code):
    """{iso3: (valeur, année)} : dernière valeur connue sur les 8 dernières années."""
    key = "ind:" + code
    if key in _WB_CACHE:
        return _WB_CACHE[key]
    y1 = dt.date.today().year
    data = _get(f"{WB}/country/all/indicator/{code}", {"format": "json", "per_page": 20000, "date": f"{y1 - 8}:{y1}"})
    if not isinstance(data, list) or len(data) < 2 or not data[1]:
        raise RuntimeError(f"indicateur {code} : réponse vide de la Banque mondiale")
    best = {}
    for row in data[1]:
        iso, v, yr = row.get("countryiso3code"), row.get("value"), row.get("date")
        if iso and v is not None and yr and (iso not in best or int(yr) > best[iso][1]):
            best[iso] = (float(v), int(yr))
    _WB_CACHE[key] = best
    return best


def wb_board(ds, scope):
    """Classement de pays pour une zone (europe, americas, world ou china = monde avec la Chine mise en avant)."""
    countries = wb_countries()
    vals = wb_latest(ds["code"])
    ids = [k for k in countries if k in vals]
    if scope == "europe":
        ids = [k for k in ids if k in EUROPE]
    elif scope == "americas":
        ids = [k for k in ids if countries[k]["region"] in AMERICAS_REGIONS]
    if not ids:
        raise RuntimeError(f"{ds['key']} : aucun pays")
    ymax = max(vals[k][1] for k in ids)
    ids = [k for k in ids if vals[k][1] >= ymax - 2]  # années comparables
    need = {"world": 60, "china": 60, "europe": 20, "americas": 15}[scope]
    if len(ids) < need:
        raise RuntimeError(f"{ds['key']} ({scope}) : {len(ids)} pays seulement (minimum {need})")
    data = {k: vals[k][0] for k in ids}
    med = sorted(data.values())[len(data) // 2]
    lo, hi = ds["rng"]
    if not lo <= med <= hi:
        raise RuntimeError(f"{ds['key']} : médiane {med:.3g} hors de la plage plausible {ds['rng']}")
    if scope == "china" and "CHN" not in data:
        raise RuntimeError(f"{ds['key']} : pas de valeur pour la Chine")
    years = sorted({vals[k][1] for k in ids})
    ylabel = str(years[-1]) if years[0] == years[-1] else f"{years[0]}–{years[-1]}"
    n = len(data)
    where = {"europe": "EUROPEAN", "americas": "AMERICAN"}.get(scope, "")
    return {"values": data, "names": {k: countries[k]["name"] for k in ids}, "entity": "country", "plural": "countries",
            "pill": PILLS[scope], "highlight": "CHN" if scope == "china" else None, "scope": scope, "year": ymax,
            "median_note": f"Median country (of {n} countries)",
            "source": f"SOURCE: WORLD BANK, WORLD DEVELOPMENT INDICATORS ({ds['code']}), {ylabel}. COUNTRIES WITH 1M+ PEOPLE.",
            "source_text": f"World Bank, World Development Indicators ({ds['code']}), {ylabel}; countries with 1M+ people.",
            "tags": SCOPE_TAGS[scope] + " " + where,
            "groups": {k: WB_GROUP.get(countries[k]["region"], "Other") for k in ids}, "group_colors": GROUP_COLORS}


CENSUS_REGION = {r: [x for x in fips.split()] for r, fips in {
    "Northeast": "09 23 25 33 44 50 34 36 42", "Midwest": "17 18 26 39 55 19 20 27 29 31 38 46",
    "South": "10 11 12 13 24 37 45 51 54 01 21 28 47 05 22 40 48", "West": "04 08 16 30 32 35 49 56 02 06 15 41 53"}.items()}
WB_GROUP = {"EAS": "Asia-Pacific", "SAS": "Asia-Pacific", "ECS": "Europe & C. Asia", "LCN": "Americas", "NAC": "Americas",
            "MEA": "Mid. East & N. Africa", "SSF": "Sub-Saharan Africa"}
GROUP_COLORS = {"Northeast": "#1C70B0", "Midwest": "#248C60", "South": "#BE2440", "West": "#E88C1E",
                "Asia-Pacific": "#BE2440", "Europe & C. Asia": "#248C60", "Americas": "#1C70B0",
                "Mid. East & N. Africa": "#1F4E79", "Sub-Saharan Africa": "#E88C1E"}


def census_board(ds):
    year, data = census_fetch(ds)
    geo = json.loads(GEO.read_text())
    return {"values": data, "names": {k: v["name"] for k, v in geo.items()}, "entity": "state", "plural": "states",
            "pill": ds["pill"], "highlight": None, "scope": "usa", "year": year,
            "median_note": "Median state (of 50 states + DC)",
            "source": f"SOURCE: U.S. CENSUS BUREAU, AMERICAN COMMUNITY SURVEY 5-YEAR ESTIMATES ({year - 4}–{year}).",
            "source_text": f"U.S. Census Bureau, ACS 5-Year Estimates ({year - 4}–{year}).", "tags": SCOPE_TAGS["usa"],
            "groups": {f: r for r, fl in CENSUS_REGION.items() for f in fl}, "group_colors": GROUP_COLORS}


def fetch(ds, scope="usa"):
    """Tableau de données prêt à dessiner, pour une zone et un jeu de données. Lève RuntimeError si douteux."""
    try:
        return census_board(ds) if scope == "usa" else wb_board(ds, scope)
    except requests.RequestException as e:
        raise RuntimeError(f"jeu de données « {ds['key']} » ({scope}) indisponible : {e}") from e


# ---------------- dessin ----------------
def font(size):
    return ImageFont.truetype(str(FONT), size)


def wrap(d, text, f, width):
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if d.textlength(t, font=f) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


PALETTE = ["#DCE9FB", "#A9C8F5", "#6FA0EA", "#3C72D6", "#1E4BAF"]


def header(img, ds):
    d = ImageDraw.Draw(img)
    for y in range(H):  # fond bleu très clair, dégradé vertical
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(226 + 29 * t), int(238 + 17 * t), 255))
    f = font(62)
    y = 60
    for line in wrap(d, ds["head"], f, W - 120):
        d.text((60, y), line, font=f, fill="#101828")
        y += 76
    fp = font(62)
    tw = d.textlength(ds["pill"], font=fp)
    d.rounded_rectangle((60, y + 2, 60 + tw + 44, y + 84), radius=10, fill="#2B63D9")
    d.text((82, y + 43), ds["pill"], font=fp, fill="white", anchor="lm")
    y += 110
    fs = font(28)
    d.text((60, y), ds["sub"], font=fs, fill="#475467")
    return d, y + 50


def footer(d, year):
    f = font(20)
    d.text((60, H - 46), f"Source: U.S. Census Bureau, American Community Survey 5-Year Estimates ({year - 4}–{year}).",
           font=f, fill="#667085")


def legend(d, y, ds, vals, bins):
    f = font(22)
    lo, hi = ds["fmt"](min(vals)), ds["fmt"](max(vals))
    d.text((60, y + 13), lo, font=f, fill="#344054", anchor="lm")
    x = 60 + int(d.textlength(lo, font=f)) + 16
    for c in PALETTE:
        d.rectangle((x, y - 2, x + 56, y + 28), fill=c)
        x += 56
    d.text((x + 16, y + 13), hi, font=f, fill="#344054", anchor="lm")


def quantile_bins(vals):
    s = sorted(vals)
    return [s[min(len(s) - 1, round(len(s) * q / 5))] for q in range(1, 5)]


def bin_of(v, bins):
    return sum(v >= b for b in bins)


def draw_map(ds, data, year):
    img = Image.new("RGB", (W, H))
    d, y0 = header(img, ds)
    geo = json.loads(GEO.read_text())
    vals = list(data.values())
    bins = quantile_bins(vals)
    S = 2  # supersampling pour des bords lisses
    area_w, area_h = W - 80, 600
    sc = min(area_w / 1015, area_h / 595)
    ox, oy = 40 + (area_w - 1015 * sc) / 2 + 57.6 * sc, y0 + 10 - 13 * sc
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    labels = []
    for fips, g in geo.items():
        col = PALETTE[bin_of(data[fips], bins)]
        for ring in g["rings"]:
            pts = [(ox + x * sc, oy + y * sc) for x, y in ring]
            ld.polygon([(x * S, y * S) for x, y in pts], fill=col, outline="white")
            ld.line([(x * S, y * S) for x, y in pts + pts[:1]], fill="white", width=2 * S)
        biggest = max(g["rings"], key=lambda r: (max(p[0] for p in r) - min(p[0] for p in r)) * (max(p[1] for p in r) - min(p[1] for p in r)))
        xs = [ox + p[0] * sc for p in biggest]
        ys = [oy + p[1] * sc for p in biggest]
        labels.append((fips, (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs)))
    img.paste(layer.resize((W, H), Image.LANCZOS), (0, 0), layer.resize((W, H), Image.LANCZOS))
    d = ImageDraw.Draw(img)
    fl = font(17)
    for fips, cx, cy, w in labels:
        if w < 34:
            continue
        dark = bin_of(data[fips], bins) >= 3
        d.text((cx, cy), ABBR[fips], font=fl, fill="white" if dark else "#101828", anchor="mm")
    y = y0 + 10 + int(595 * sc) + 20
    legend(d, y, ds, vals, bins)
    top = sorted(data.items(), key=lambda kv: -kv[1])
    y += 62
    names = {k: v["name"] for k, v in geo.items()}
    for col, (title, items) in enumerate([("HIGHEST", top[:3]), ("LOWEST", top[::-1][:3])]):
        x = 60 + col * 500
        d.text((x, y), title, font=font(22), fill="#2B63D9")
        for i, (fips, v) in enumerate(items):
            d.text((x, y + 36 + i * 34), f"{i + 1}. {names[fips]}", font=font(24), fill="#101828")
            d.text((x + 440, y + 36 + i * 34), ds["fmt"](v), font=font(24), fill="#101828", anchor="ra")
    footer(d, year)
    return img


def draw_bars(ds, data, year):
    img = Image.new("RGB", (W, H))
    d, y0 = header(img, ds)
    geo = json.loads(GEO.read_text())
    names = {k: v["name"] for k, v in geo.items()}
    top = sorted(data.items(), key=lambda kv: -kv[1])
    shown = top[:10]
    lo, hi = min(data.values()), max(data.values())
    base = lo * 0.6 if lo > 0 and (hi - lo) / hi < 0.5 else 0  # axe tronqué quand les valeurs sont proches
    y = y0 + 20
    row = 62
    x0, bw = 330, 560
    for i, (fips, v) in enumerate(shown):
        yy = y + i * row
        d.text((60, yy + 24), f"{i + 1}", font=font(26), fill="#667085", anchor="lm")
        d.text((100, yy + 24), names[fips], font=font(25), fill="#101828", anchor="lm")
        w = max(12, int(bw * (v - base) / (hi - base)))
        d.rounded_rectangle((x0 + 40, yy + 6, x0 + 40 + w, yy + 42), radius=8, fill="#2B63D9" if i else "#1E4BAF")
        d.text((x0 + 40 + w + 10, yy + 24), ds["fmt"](v), font=font(23), fill="#101828", anchor="lm")
    y += 10 * row + 20
    d.line([(60, y), (W - 60, y)], fill="#C7D7F5", width=2)
    d.text((60, y + 18), "AND AT THE BOTTOM", font=font(22), fill="#2B63D9")
    for i, (fips, v) in enumerate(top[::-1][:3]):
        yy = y + 58 + i * 36
        d.text((60, yy), f"{len(top) - i}. {names[fips]}", font=font(25), fill="#101828")
        d.text((560, yy), ds["fmt"](v), font=font(25), fill="#101828", anchor="ra")
    d.text((60, H - 78), "50 states + DC · Where does yours land?", font=font(22), fill="#2B63D9")
    footer(d, year)
    return img


# ---------------- classement « pastilles » (style des infographies à barres en capsule) ----------------
RANK_COLORS = ["#B3203A", "#C62F3C", "#D84B3C", "#E8683A", "#F0853A", "#F4A03A", "#F5B33C", "#F5C242", "#F5CC52", "#F5D668"]


def _palette(n):
    """n couleurs réparties sur le dégradé rouge → jaune (classements de moins ou de plus de 10 lignes)."""
    out = []
    for i in range(n):
        x = i / max(n - 1, 1) * (len(RANK_COLORS) - 1)
        k = min(int(x), len(RANK_COLORS) - 2)
        out.append("#%02x%02x%02x" % _lerp(RANK_COLORS[k], RANK_COLORS[k + 1], x - k))
    return out


def _lerp(c1, c2, t):
    a, b = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (c1, c2)]
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_ranking_legacy(ds, board, rows=10):
    """Ancien style (1080 × 1350, crème et rose), gardé en référence. Top 10 en barres capsule (rouge → jaune), valeur dans une pastille blanche, bulle d'info, illustration du thème."""
    from . import decor
    S = 2
    img = Image.new("RGB", (W * S, H * S))
    d = ImageDraw.Draw(img)
    for y in range(H * S):  # fond crème → pêche
        t = y / (H * S)
        d.line([(0, y), (W * S, y)], fill=(int(255 - 6 * t), int(243 - 32 * t), int(232 - 24 * t)))
    f = lambda n: font(n * S)  # noqa: E731
    R = lambda box, r, **kw: d.rounded_rectangle([v * S for v in box], radius=r * S, **kw)  # noqa: E731
    T = lambda xy, txt, fn, fill, anchor="la": d.text((xy[0] * S, xy[1] * S), txt, font=fn, fill=fill, anchor=anchor)  # noqa: E731

    data, names, entity = board["values"], board["names"], board["entity"]
    top = sorted(data.items(), key=lambda kv: -kv[1])
    rank = {k: i + 1 for i, (k, _) in enumerate(top)}
    hl = board["highlight"]
    shown = top[:rows]
    if hl and hl not in [k for k, _ in shown]:
        shown = top[:rows - 1] + [(hl, data[hl])]  # le pays mis en avant apparaît toujours, avec son vrai rang
    dark = "#2A0F1F"

    # titre (largeur réservée à gauche de la bulle d'info) + mot clé dans une pastille
    ft = f(64)
    y = 52
    for line in wrap(d, ds["head"], ft, 640 * S):
        T((56, y), line, ft, dark)
        y += 74
    pill = board["pill"]
    fpill = ft
    for sz in range(64, 35, -4):  # la pastille reste à gauche de la bulle d'info
        fpill = f(sz)
        if d.textlength(pill, font=fpill) / S <= 640 - 46:
            break
    tw = d.textlength(pill, font=fpill) / S
    R((56 + 3, y + 8, 56 + tw + 46 + 3, y + 90 + 4), 12, fill=(200, 170, 165))  # ombre
    R((56, y + 4, 56 + tw + 46, y + 90), 12, fill="#B3203A")
    T((79, y + 47), pill, fpill, "white", "lm")
    y += 112
    T((58, y), ds["sub"].upper(), f(22), "#6B5A5E")
    y_bars = max(y + 52, 380)

    # bulle d'information (faits réels : meilleur, plus bas, écart)
    (hf, hv), (lf, lv) = top[0], top[-1]
    ratio = hv / lv if lv else 0
    if hl:
        lines = [f"{names[hl]} ranks #{rank[hl]} of {len(data)} countries ({ds['fmt'](data[hl])}).",
                 f"Top: {names[hf]} ({ds['fmt'](hv)})."]
        if "USA" in data and hl != "USA":
            lines.append(f"United States: #{rank['USA']} ({ds['fmt'](data['USA'])}).")
    else:
        lines = [f"{names[hf]} leads at {ds['fmt'](hv)}.", f"Lowest: {names[lf]} ({ds['fmt'](lv)})."]
        if ratio >= 1.3 and not ds.get("no_ratio"):
            lines.append(f"The top {entity} is {ratio:.1f}x the bottom one.")
    ai = board.get("ai")
    if ai:  # phrase rédigée par l'IA (nombres vérifiés) : remplace les lignes standard, le rang de la Chine reste
        lines = lines[:1] + [ai["fact"]] if hl else [ai["fact"]]
    bx0, by0, bx1 = 720, 56, W - 40
    wrapped = [w for ln in lines for w in wrap(d, ln, f(21), (bx1 - bx0 - 40) * S)]
    bh = 62 + 28 * len(wrapped)
    R((bx0 + 3, by0 + 5, bx1 + 3, by0 + bh + 5), 12, fill=(222, 196, 190))
    R((bx0, by0, bx1, by0 + bh), 12, fill="white")
    R((bx0, by0, bx0 + 8, by0 + bh), 4, fill="#B3203A")
    T((bx0 + 26, by0 + 16), "Did you know?", f(23), "#B3203A")
    for i, ln in enumerate(wrapped):
        T((bx0 + 26, by0 + 52 + 28 * i), ln, f(21), "#3A2A2E")

    # barres
    row_h, x0, x1 = (72 if rows <= 10 else 64), 108, W - 44
    pal = RANK_COLORS if rows == 10 else _palette(rows)
    lo, hi = min(v for _, v in shown), max(v for _, v in shown)
    zero = 0 if lo <= 0 or (hi - lo) / hi > 0.55 else lo - (hi - lo) * 0.9  # axe tronqué si les valeurs sont proches
    for i, (fips, v) in enumerate(shown):
        yy = y_bars + i * row_h
        col = pal[i]
        R((x0 - 8, yy, x1, yy + 54), 27, fill=(250, 226, 224))  # piste
        if fips == hl:
            R((x0 - 14, yy - 5, x1 + 6, yy + 59), 32, outline="#F2A900", width=5 * S)  # pays mis en avant
        frac = 0.40 + 0.60 * ((v - zero) / (hi - zero))
        xe = x0 + (x1 - x0 - 40) * frac
        c2 = pal[min(i + 1, rows - 1)]
        R((x0 - 8, yy, xe, yy + 54), 27, fill=col)
        R((x0 - 8, yy, xe, yy + 24), 27, fill=tuple(min(255, int(c + 22)) for c in _lerp(col, c2, 0)))  # reflet
        R((x0 - 8, yy + 14, xe, yy + 54), 27, fill=col)
        # rang
        d.ellipse([(56) * S, (yy + 2) * S, (104) * S, (yy + 50) * S], fill="white", outline=col, width=4 * S)
        T((80, yy + 26), str(rank[fips]), f(30 if rank[fips] < 10 else 26), col, "mm")
        # nom
        T((x0 + 16, yy + 27), names[fips], f(33), "white" if i < round(rows * 0.6) else "#2A0F1F", "lm")
        # pastille valeur
        label = ds["fmt"](v)
        vw = d.textlength(label, font=f(32)) / S + 36
        R((xe - vw + 14, yy - 2, xe + 14, yy + 56), 29, fill="white", outline=col, width=4 * S)
        T((xe - vw / 2 + 14, yy + 27), label, f(32), "#2A0F1F", "mm")

    # repère de comparaison : l'État médian (calculé sur les 51 valeurs)
    ys = y_bars + rows * row_h + 18
    med = board.get("median_value", sorted(data.values())[len(data) // 2])
    T((58, ys), "FOR COMPARISON", f(22), dark)
    R((56, ys + 40, 56 + 440, ys + 88), 24, fill=(176, 168, 176))
    mlabel = ds.get("median_fmt", ds["fmt"])(med)
    R((56 + 440 - 150, ys + 38, 56 + 440 + 8, ys + 90), 26, fill="white", outline=(176, 168, 176), width=4 * S)
    T((56 + 440 - 71, ys + 64), mlabel, f(25), dark, "mm")
    T((58, ys + 104), board["median_note"], f(19), "#6B5A5E")

    # illustration du thème, en bas à droite
    size = 330
    ic = decor.render(ds["key"], size * S)
    img.paste(ic, ((W - size - 20) * S, (H - size - 40) * S), ic)
    T((58, H - 36), board["source"], f(17), "#6B5A5E")
    return img.resize((W, H), Image.LANCZOS)


def draw_ranking(ds, board, rows=10):
    """Style « Closing Ranks » (1440 × 1800) : voir shorts/chart2.py."""
    from . import chart2
    return chart2.draw_ranking(ds, board, rows)


def _facts_text(ds, board):
    """Les seuls faits que l'IA a le droit d'utiliser : tous calculés par le code."""
    data, names = board["values"], board["names"]
    top = sorted(data.items(), key=lambda kv: -kv[1])
    (_, hv), (lf, lv) = top[0], top[-1]
    fm = ds["fmt"]
    gap = ds.get("gap_fmt", fm)
    out = [f"Topic: {ds['head']} ({ds['sub']}). Scope: {board['pill'].lower()}. Year: {board['year']}.",
           f"Entities ranked: {len(data)} {board['plural']}.",
           "Top 5: " + "; ".join(f"#{i + 1} {names[k]} {fm(v)}" for i, (k, v) in enumerate(top[:5])) + ".",
           f"Lowest: {names[lf]} {fm(lv)}.",
           f"Gap between highest and lowest: {gap(abs(hv - lv))}."]
    if lv and hv / lv >= 1.3 and not ds.get("no_ratio"):
        out.append(f"Highest is {hv / lv:.1f} times the lowest.")
    out += board.get("facts_extra", [])
    hl = board["highlight"]
    if hl and hl in data:
        out.append(f"China ranks #{[k for k, _ in top].index(hl) + 1} of {len(data)} at {fm(data[hl])}.")
    return "\n".join(out)


def _numbers(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def ai_texts(ds, board):
    """Accroche de la légende + phrase « Did you know? » rédigées par l'IA à partir des seuls faits calculés.
    Tout nombre cité doit figurer dans ces faits ; sinon (ou en cas d'échec) None et le texte standard est gardé."""
    if os.environ.get("INFO_AI", "true").lower() not in ("1", "true", "yes"):
        return None
    try:
        from shorts import script_writer as sw
        facts = _facts_text(ds, board)
        system = ("You write punchy English captions for a daily data-ranking post on social media. "
                  "Never give investment advice, never say to buy or sell, never predict prices. Use ONLY the facts provided: never add outside knowledge, comparisons, causes or any number that is not in the facts. "
                  'Reply with JSON only: {"hook": "...", "fact": "..."}. '
                  "hook: one curious, scroll-stopping sentence, max 90 characters, may start with one fitting emoji. "
                  "fact: one plain sentence for an on-image box, max 110 characters, no emoji.")
        last = None
        for ep in [e for e in sw._endpoints("write") for _ in range(2)]:  # 2 essais par source
            try:
                txt = re.sub(r"^```(?:json)?|```$", "", sw._chat(ep, system, facts, temperature=0.7, max_tokens=400).strip(), flags=re.M)
                data = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
                hook, fact = str(data["hook"]).strip(), str(data["fact"]).strip()
                if not (10 <= len(hook) <= 110 and 10 <= len(fact) <= 130):
                    raise ValueError("longueur")
                extra = (_numbers(hook) | _numbers(fact)) - _numbers(facts)
                if extra:
                    raise ValueError(f"nombres hors faits : {sorted(extra)}")
                return {"hook": hook, "fact": fact}
            except Exception as e:  # noqa: BLE001
                last = e
                print(f"  texte IA infographie ({ep[0]}) : refusé ({str(e)[:120]})")
        print(f"  texte IA infographie indisponible : {last}")
    except Exception as e:  # noqa: BLE001
        print(f"  texte IA infographie ignoré : {e}")
    return None


def caption(ds, board):
    data, names, entity = board["values"], board["names"], board["entity"]
    top = sorted(data.items(), key=lambda kv: -kv[1])
    (hf, hv), (lf, lv) = top[0], top[-1]
    title = f"{ds['head'].capitalize()} {board['pill'].lower()}"
    ai = board.get("ai")
    lines = ([ai["hook"], ""] if ai else []) + [f"{ds['sub']}.", "", f"🥇 Highest: {names[hf]} ({ds['fmt'](hv)})", f"🔻 Lowest: {names[lf]} ({ds['fmt'](lv)})"]
    hl = board["highlight"]
    if hl:
        rk = [k for k, _ in top].index(hl) + 1
        lines.append(f"🇨🇳 China: #{rk} of {len(data)} ({ds['fmt'](data[hl])})")
    lines += ["", "Where does your country land? Tell us in the comments 👇" if entity == "country"
              else "Where does your state land? Tell us in the comments 👇", "", f"Source: {board['source_text']}"]
    tags = ["Data", "Maps"] + board["tags"].split() + ds["tags"].replace("#", "").split()
    return {"title": title, "description": "\n".join(lines), "hashtags": [t for t in tags if t]}


def generate(day, out_dir, shift=0):
    """Crée l'image du jour (PNG + JPEG) et ses textes dans out_dir. Essaie d'autres jeux de données, puis d'autres zones."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scope, ds0 = choose(day, shift)
    order = [(scope, ds0)]
    cat = CATALOG if scope == "usa" else WB_CATALOG
    order += [(scope, ds) for ds in cat if ds is not ds0]
    order += [(sc, ds) for sc in enabled_scopes() if sc != scope for ds in (CATALOG if sc == "usa" else WB_CATALOG)[:3]]
    errors = []
    for sc, ds in order:
        try:
            board = fetch(ds, sc)
        except RuntimeError as e:
            errors.append(str(e))
            continue
        board["ai"] = ai_texts(ds, board)
        img = draw_ranking(ds, board)
        img.save(out_dir / "infographic.png")
        img.save(out_dir / "infographic.jpg", quality=93)
        meta = caption(ds, board) | {"dataset": ds["key"], "style": "ranking", "scope": sc, "year": board["year"],
                                     "ai": bool(board["ai"])}
        (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        return meta
    raise RuntimeError("aucun jeu de données utilisable : " + " | ".join(errors[:3]))


def check():
    """Contrôle de bout en bout (à lancer sur le VPS) : chaque jeu de données, avec son haut et son bas."""
    bad = 0
    jobs = [(ds, "usa") for ds in CATALOG] + [(ds, "world") for ds in WB_CATALOG]
    for ds, sc in jobs:
        try:
            b = fetch(ds, sc)
            t = sorted(b["values"].items(), key=lambda kv: -kv[1])
            nm = b["names"]
            extra = ""
            if sc == "world":
                eu, am = fetch(ds, "europe"), fetch(ds, "americas")
                rk = [k for k, _ in t].index("CHN") + 1
                extra = f" · Chine #{rk} · Europe {len(eu['values'])} pays · Amériques {len(am['values'])} pays"
            print(f"OK   {sc:5} {ds['key']:10} {b['year']}  haut {nm[t[0][0]]} {ds['fmt'](t[0][1])} · bas {nm[t[-1][0]]} {ds['fmt'](t[-1][1])}{extra}")
        except (RuntimeError, ValueError) as e:
            bad += 1
            print(f"ECHEC {sc:5} {ds['key']:10} {e}")
    return bad


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        sys.exit(1 if check() else 0)
    print(json.dumps(generate(sys.argv[1], sys.argv[2]), ensure_ascii=False, indent=1))
