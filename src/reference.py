# -*- coding: utf-8 -*-
"""Referencia tablak: orszagok, KN2, kontinensek, aggregatumok.
Partnerkodok: GR = Gorogorszag, GB = Egyesult Kiralysag, XS = Szerbia
(a KSH KN-tablak is ezeket hasznaljak).
"""

# Nyers orszagok (aggregatumok nelkul); HU nem partner.
PARTNER_CODES = [
    "AD","AE","AF","AG","AI","AL","AM","AN","AO","AQ","AR","AS","AT","AU","AW",
    "AZ","BA","BB","BD","BE","BF","BG","BH","BI","BJ","BL","BM","BN",
    "BO","BQ","BR","BS","BT","BV","BW","BY","BZ","CA","CC","CD","CF","CG",
    "CH","CI","CK","CL","CM","CN","CO","CR","CU","CV","CW","CX","CY","CZ",
    "DE","DJ","DK","DM","DO","DZ","EC","EE","EG","EH","ER","ES","ET","FI",
    "FJ","FK","FM","FO","FR","GA","GB","GD","GE","GH","GI","GL","GM",
    "GN","GQ","GR","GS","GT","GU","GW","GY","HK","HM","HN","HR","HT","ID",
    "IE","IL","IN","IO","IQ","IR","IS","IT","JM","JO","JP","KE",
    "KG","KH","KI","KM","KN","KP","KR","KW","KY","KZ","LA","LB","LC","LI",
    "LK","LR","LS","LT","LU","LV","LY","MA","MD","ME","MG","MH",
    "MK","ML","MM","MN","MO","MP","MQ","MR","MS","MT","MU","MV","MW","MX",
    "MY","MZ","NA","NC","NE","NF","NG","NI","NL","NO","NP","NR","NU","NZ",
    "OM","PA","PE","PF","PG","PH","PK","PL","PM","PN","PS","PT","PW",
    "PY","QA","RE","RO","RU","RW","SA","SB","SC","SD","SE","SG","SH",
    "SI","SJ","SK","SL","SM","SN","SO","SR","SS","ST","SV","SX","SY","SZ",
    "TC","TD","TF","TG","TH","TJ","TK","TL","TM","TN","TO","TR","TT","TV",
    "TW","TZ","UA","UG","UM","US","UY","UZ","VA","VC","VE","VG","VI","VN",
    "VU","WF","WS","XC","XK","XL","XS","YE","YT","ZA","ZM","ZW",
    # Services-only partners (absent from the goods tables):
    "AX","GF","GG","GP","IM","JE","MC","MF","PR",
]
# AN is retained: the KSH KN tables carry it as a partner.

COUNTRY_NAMES = {
    "AD": "Andorra", "AE": "Egyesült Arab Emírségek", "AF": "Afganisztán",
    "AG": "Antigua és Barbuda", "AL": "Albánia", "AM": "Örményország",
    "AN": "Holland Antillák",
    "AO": "Angola", "AR": "Argentína", "AS": "Amerikai Szamoa",
    "AT": "Ausztria", "AU": "Ausztrália", "AW": "Aruba",
    "AZ": "Azerbajdzsán", "BA": "Bosznia-Hercegovina", "BB": "Barbados",
    "BD": "Banglades", "BE": "Belgium", "BF": "Burkina Faso", "BG": "Bulgária",
    "BH": "Bahrein", "BI": "Burundi", "BJ": "Benin", "BM": "Bermuda",
    "BN": "Brunei", "BO": "Bolívia", "BQ": "Bonaire", "BR": "Brazília",
    "BS": "Bahama-szigetek", "BT": "Bhután", "BW": "Botswana",
    "BY": "Fehéroroszország", "BZ": "Belize", "CA": "Kanada",
    "CC": "Kókusz-szigetek", "CD": "Kongói Demokratikus Köztársaság",
    "CF": "Közép-afrikai Köztársaság", "CG": "Kongói Köztársaság",
    "CH": "Svájc", "CI": "Elefántcsontpart", "CK": "Cook-szigetek",
    "CL": "Chile", "CM": "Kamerun", "CN": "Kína", "CO": "Kolumbia",
    "CR": "Costa Rica", "CU": "Kuba", "CV": "Zöld-foki Köztársaság",
    "CW": "Curaçao", "CY": "Ciprus", "CZ": "Csehország",
    "DE": "Németország", "DJ": "Dzsibuti", "DK": "Dánia", "DM": "Dominika",
    "DO": "Dominikai Köztársaság", "DZ": "Algéria", "EC": "Ecuador",
    "EE": "Észtország", "EG": "Egyiptom", "GR": "Görögország",
    "ER": "Eritrea", "ES": "Spanyolország", "ET": "Etiópia",
    "FI": "Finnország", "FJ": "Fidzsi", "FK": "Falkland-szigetek",
    "FM": "Mikronézia", "FO": "Feröer", "FR": "Franciaország",
    "GA": "Gabon", "GD": "Grenada", "GE": "Grúzia",
    "GH": "Ghána", "GI": "Gibraltár", "GL": "Grönland", "GM": "Gambia",
    "GN": "Guinea", "GQ": "Egyenlítői-Guinea", "GT": "Guatemala",
    "GU": "Guam", "GW": "Bissau-Guinea", "GY": "Guyana",
    "HK": "Hongkong", "HN": "Honduras", "HR": "Horvátország",
    "HT": "Haiti", "ID": "Indonézia", "IE": "Írország", "IL": "Izrael",
    "IN": "India", "IO": "Brit Indiai-óceáni Terület",
    "IQ": "Irak", "IR": "Irán", "IS": "Izland", "IT": "Olaszország",
    "JM": "Jamaica", "JO": "Jordánia", "JP": "Japán",
    "KE": "Kenya", "KG": "Kirgizisztán", "KH": "Kambodzsa",
    "KI": "Kiribati", "KM": "Comore-szigetek", "KN": "Saint Kitts és Nevis",
    "KP": "Észak-Korea", "KR": "Dél-Korea", "KW": "Kuvait",
    "KY": "Kajmán-szigetek", "KZ": "Kazahsztán", "LA": "Laosz",
    "LB": "Libanon", "LC": "Saint Lucia", "LI": "Liechtenstein",
    "LK": "Srí Lanka", "LR": "Libéria", "LS": "Lesotho",
    "LT": "Litvánia", "LU": "Luxemburg", "LV": "Lettország",
    "LY": "Líbia", "MA": "Marokkó", "MD": "Moldova",
    "ME": "Montenegró", "MG": "Madagaszkár",
    "MH": "Marshall-szigetek", "MK": "Észak-Macedónia", "ML": "Mali",
    "MM": "Mianmar", "MN": "Mongólia", "MO": "Makaó",
    "MP": "Északi-Mariana-szigetek", "MQ": "Martinique",
    "MR": "Mauritánia", "MS": "Montserrat", "MT": "Málta",
    "MU": "Mauritius", "MV": "Maldív-szigetek", "MW": "Malawi",
    "MX": "Mexikó", "MY": "Malajzia", "MZ": "Mozambik",
    "NA": "Namíbia", "NC": "Új-Kaledónia", "NE": "Niger",
    "NF": "Norfolk-sziget", "NG": "Nigéria", "NI": "Nicaragua",
    "NL": "Hollandia", "NO": "Norvégia", "NP": "Nepál", "NR": "Nauru",
    "NU": "Niue", "NZ": "Új-Zéland", "OM": "Omán", "PA": "Panama",
    "PE": "Peru", "PF": "Francia Polinézia", "PG": "Pápua Új-Guinea",
    "PH": "Fülöp-szigetek", "PK": "Pakisztán", "PL": "Lengyelország",
    "PM": "Saint-Pierre és Miquelon", "PN": "Pitcairn-szigetek",
    "PS": "Palesztina", "PT": "Portugália",
    "PW": "Palau", "PY": "Paraguay", "QA": "Katar", "RE": "Réunion",
    "RO": "Románia", "RU": "Oroszország",
    "RW": "Ruanda", "SA": "Szaúd-Arábia", "SB": "Salamon-szigetek",
    "SC": "Seychelle-szigetek", "SD": "Szudán", "SE": "Svédország",
    "SG": "Szingapúr", "SH": "Szent Ilona", "SI": "Szlovénia",
    "SJ": "Svalbard és Jan Mayen", "SK": "Szlovákia",
    "SL": "Sierra Leone", "SM": "San Marino", "SN": "Szenegál",
    "SO": "Szomália", "SR": "Suriname", "SS": "Dél-Szudán",
    "ST": "São Tomé és Príncipe", "SV": "Salvador",
    "SX": "Sint Maarten", "SY": "Szíria", "SZ": "Eswatini",
    "TC": "Turks- és Caicos-szigetek", "TD": "Csád", "TG": "Togo",
    "TH": "Thaiföld", "TJ": "Tádzsikisztán", "TK": "Tokelau",
    "TL": "Kelet-Timor", "TM": "Türkmenisztán", "TN": "Tunézia",
    "TO": "Tonga", "TR": "Törökország", "TT": "Trinidad és Tobago",
    "TV": "Tuvalu", "TW": "Tajvan", "TZ": "Tanzánia",
    "UA": "Ukrajna", "UG": "Uganda", "GB": "Egyesült Királyság",
    "US": "Egyesült Államok", "UY": "Uruguay", "UZ": "Üzbegisztán",
    "VA": "Vatikán", "VC": "Saint Vincent és a Grenadine-szigetek",
    "VE": "Venezuela", "VG": "Brit Virgin-szigetek",
    "VI": "Amerikai Virgin-szigetek", "VN": "Vietnám", "VU": "Vanuatu",
    "WF": "Wallis és Futuna", "WS": "Szamoa", "YE": "Jemen",
    "YT": "Mayotte", "ZA": "Dél-afrikai Köztársaság", "ZM": "Zambia",
    "ZW": "Zimbabwe", "HU": "Magyarország",
    "AI": "Anguilla", "AQ": "Antarktisz", "BL": "Saint-Barthélemy",
    "BV": "Bouvet-sziget", "CX": "Karácsony-sziget", "EH": "Nyugat-Szahara",
    "GS": "Déli-Georgia és Déli-Sandwich-szigetek", "HM": "Heard-sziget és McDonald-szigetek",
    "TF": "Francia Déli Területek", "UM": "Amerikai Csendes-óceáni-szigetek",
    "XC": "Ceuta", "XK": "Koszovó", "XL": "Melilla", "XS": "Szerbia",
    "GG": "Guernsey", "IM": "Man-sziget", "JE": "Jersey", "MC": "Monaco",
    "AX": "Åland", "GF": "Francia Guyana", "GP": "Guadeloupe",
    "MF": "Saint-Martin", "PR": "Puerto Rico",
    "NB": "Országok szerint nem bontható összeg",
}

# Kontinens besorolas - minden nyers partner pontosan egy kontinenshez tartozik
CONTINENT_MEMBERS = {
    "Európa": ["AD","AL","AT","AX","BA","BE","BG","BY","CH","CY","CZ","DE","DK","EE","ES","FI","FO","FR","GB","GI","GR","HR","IE","IS","IT","LI","LT","LU","LV","MD","ME","MK","MT","NL","NO","PL","PT","RO","RU","SE","SI","SJ","SK","SM","UA","VA","XK","XS","GG","IM","JE","MC"],
    "Ázsia": ["AE","AF","AM","AZ","BH","BD","BN","BT","CN","GE","HK","ID","IL","IN","IO","IQ","IR","JO","JP","KG","KH","KP","KR","KW","KZ","LA","LB","LK","MM","MN","MO","MV","MY","NP","OM","PH","PK","PS","QA","SA","SG","SY","TH","TJ","TL","TM","TR","TW","UZ","VN","YE"],
    "Afrika": ["AO","BF","BI","BJ","BW","CD","CF","CG","CI","CM","CV","DJ","DZ","EG","EH","ER","ET","GA","GH","GM","GN","GQ","GW","KE","KM","LR","LS","LY","MA","MG","ML","MR","MU","MW","MZ","NA","NE","NG","RE","RW","SC","SD","SH","SL","SN","SO","SS","ST","SZ","TD","TG","TN","TZ","UG","XC","XL","YT","ZA","ZM","ZW"],
    "Észak-Amerika": ["AG","AI","AN","AS","AW","BB","BL","BM","BQ","BS","BZ","CA","CR","CU","CW","DM","DO","GD","GL","GP","GT","HN","HT","JM","KN","KY","LC","MF","MQ","MS","MX","NI","PA","PM","PR","SV","SX","TC","TT","US","VC","VG","VI"],
    "Dél-Amerika": ["AR","BO","BR","CL","CO","EC","FK","GF","GY","PE","PY","SR","UY","VE"],
    "Óceánia": ["AQ","AU","BV","CC","CK","CX","FJ","FM","GS","GU","HM","KI","MH","MP","NC","NF","NR","NU","NZ","PF","PG","PN","PW","SB","TF","TK","TO","TV","UM","VU","WF","WS"],
}

EU_MEMBERS_HU_NELKUL = ["AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","GR","IE","IT","LV","LT","LU","MT","NL","PL","PT","RO","SK","SI","ES","SE"]
V4_HU_NELKUL = ["CZ","SK","PL"]
SZOMSZEDOK = ["AT","SK","UA","RO","XS","HR","SI"]

# Kulonleges partnerkodok (GEONOM Miscellaneous) - a WORLD TOTAL reszei, de nem orszagok.
# QP = nyilt tenger, QQ/QR/QS = keszletek (hajo / repulogep), QU/QV/QW = meg nem nevezett,
# QX/QY/QZ = kereskedelmi / katonai okbol meg nem nevezett. A QP / QQ / QU / QX kodok
# az extra-EU zonaba tartoznak.
SPECIAL_PARTNER_CODES = ["QP","QQ","QR","QS","QU","QV","QW","QX","QY","QZ"]
SPECIAL_PARTNER_NAMES = {
    "QP": "Nyílt tenger", "QQ": "Készletek (hajó / repülőgép)",
    "QR": "Készletek, EU-n belül", "QS": "Készletek, EU-n kívül",
    "QU": "Meg nem nevezett ország", "QV": "Meg nem nevezett ország, EU-n belül",
    "QW": "Meg nem nevezett ország, EU-n kívül",
    "QX": "Meg nem nevezett (kereskedelmi / katonai ok)",
    "QY": "Meg nem nevezett (kereskedelmi / katonai ok), EU-n belül",
    "QZ": "Meg nem nevezett (kereskedelmi / katonai ok), EU-n kívül",
}

# Special-code EU assignment (audit C3): QR/QV/QY are explicitly
# intra-EU, QS/QW/QZ explicitly extra-EU, and QP/QQ/QU/QX belong to
# the extra-EU zone.  Every special code
# therefore has exactly one EU zone, in current and constant prices
# alike; none is silently dropped from the EU balance.
EU_SPECIAL_PARTNER_CODES = ["QR", "QV", "QY"]
NON_EU_SPECIAL_PARTNER_CODES = ["QP", "QQ", "QS", "QU", "QW", "QX", "QZ"]
EU_ZONE_BY_SPECIAL_CODE = {
    **{code: "EU-n belüli" for code in EU_SPECIAL_PARTNER_CODES},
    **{code: "EU-n kívüli" for code in NON_EU_SPECIAL_PARTNER_CODES},
}

# The EU aggregates use the CURRENT (EU-27, Hungary excluded as it is
# the reporter) composition for every year: the United Kingdom is out
# and Croatia is in even before 2013/2020.  The UI labels this
# "jelenlegi EU-összetétel" wherever the aggregate is offered/shown.
AGGREGATES = {
    "Világ összesen": list(PARTNER_CODES) + list(SPECIAL_PARTNER_CODES),
    "Európai Unió": list(EU_MEMBERS_HU_NELKUL) + list(EU_SPECIAL_PARTNER_CODES),
    "EU-n kívüli országok": [c for c in PARTNER_CODES + SPECIAL_PARTNER_CODES
                             if c not in EU_MEMBERS_HU_NELKUL
                             and c not in EU_SPECIAL_PARTNER_CODES],
    "V4": list(V4_HU_NELKUL),
    "Szomszédos országok": list(SZOMSZEDOK),
    "Európa": list(CONTINENT_MEMBERS["Európa"]),
    "Ázsia": list(CONTINENT_MEMBERS["Ázsia"]),
    "Afrika": list(CONTINENT_MEMBERS["Afrika"]),
    "Észak-Amerika": list(CONTINENT_MEMBERS["Észak-Amerika"]),
    "Dél-Amerika": list(CONTINENT_MEMBERS["Dél-Amerika"]),
    "Óceánia": list(CONTINENT_MEMBERS["Óceánia"]),
    "Különleges partnerkódok": list(SPECIAL_PARTNER_CODES),
    # Residual partition member: continents + this = Világ összesen
    # in both domains.  Goods codes are the special partners (the
    # continent lists are countries only); services reads the
    # derived CT_RES row (see SERVICES_PUBLISHED_AGGREGATES).
    "Egyéb és nem részletezett országok": list(SPECIAL_PARTNER_CODES),
}

# HS2/KN2 fejezetek (a 00 bizalmas osszesito kod az alkalmazasban
# nem szerepel).
HS2_NAMES = {
    "00": "Bizalmas partneradatok összesen",
    "01": "Élő állatok", "02": "Hús és húsrészek", "03": "Halak, rákfélék",
    "04": "Tejtermékek, tojás, méz", "05": "Más állati termékek",
    "06": "Élő növények", "07": "Zöldségfélék", "08": "Gyümölcs, diófélék",
    "09": "Kávé, tea, fűszerek", "10": "Gabonafélék",
    "11": "Malomipari termékek", "12": "Olajos magvak",
    "13": "Sellak, mézga, gyanta", "14": "Növényi nyersanyagok",
    "15": "Zsír, olaj", "16": "Hús-, halkészítmények",
    "17": "Cukor, cukoráruk", "18": "Kakaó", "19": "Gabonaalapú készítmények",
    "20": "Zöldség-, gyümölcskészítmények", "21": "Különféle élelmiszerek",
    "22": "Italok, szesz, ecet", "23": "Élelmiszeripari melléktermékek",
    "24": "Dohány", "25": "Só, kén, kövek, cement",
    "26": "Ércek, salak, hamu", "27": "Ásványi tüzelőanyagok, olajok, áram",
    "28": "Szervetlen vegyi anyagok", "29": "Szerves vegyi anyagok",
    "30": "Gyógyszeripari termékek", "31": "Trágyázószerek",
    "32": "Cserző-, színezőanyagok", "33": "Illóolajok, illatszerek",
    "34": "Szappan, felületaktív anyagok", "35": "Albuminoid anyagok",
    "36": "Robbanóanyagok", "37": "Fényképészeti termékek",
    "38": "Különféle vegyipari termékek", "39": "Műanyagok",
    "40": "Gumi", "41": "Nyersbőr, kikészített bőr",
    "42": "Bőráruk", "43": "Szőrme", "44": "Fa, faipari termékek",
    "45": "Parafa", "46": "Szalmaáruk", "47": "Papíripari rostanyag",
    "48": "Papír, karton", "49": "Könyvek, újságok, képek",
    "50": "Selyem", "51": "Gyapjú, állati szőr",
    "52": "Pamut", "53": "Más növényi textilrostok",
    "54": "Szintetikus végtelen szálak", "55": "Szintetikus vágott szálak",
    "56": "Vatta, nemez, nem szőtt textília", "57": "Szőnyegek",
    "58": "Különleges szövetek", "59": "Bevont textíliák",
    "60": "Kötött, hurkolt kelmék", "61": "Ruházat, kötött",
    "62": "Ruházat, nem kötött", "63": "Más kész textiláruk",
    "64": "Lábbeli", "65": "Kalap, fejfedők",
    "66": "Esernyők, sétabotok", "67": "Toll, pehely, művirág, hajtermékek",
    "68": "Kő-, gipsz-, cementáruk", "69": "Kerámia",
    "70": "Üveg", "71": "Gyöngy, drágakő, nemesfém",
    "72": "Vas és acél", "73": "Vas-, acéláruk",
    "74": "Réz", "75": "Nikkel", "76": "Alumínium",
    "78": "Ólom", "79": "Cink", "80": "Ón",
    "81": "Más nem nemesfém", "82": "Szerszámok, késművesáruk",
    "83": "Különféle fémáruk", "84": "Gépek, mechanikus berendezések",
    "85": "Elektromos gépek, felszerelések", "86": "Vasúti járművek",
    "87": "Járművek", "88": "Légi járművek, űrhajók",
    "89": "Hajók, csónakok", "90": "Optikai, mérőműszerek",
    "91": "Órák", "92": "Hangszerek", "93": "Fegyverek, lőszerek",
    "94": "Bútor, matrac, előre gyártott épület", "95": "Játékok, sporteszközök",
    "96": "Különféle feldolgozott áruk",
    "97": "Művészeti tárgyak, régiségek", "99": "Egyéb termékek",
    "TOTAL": "Összes termék",
}

HS2_CODES = [f"{i:02d}" for i in range(1, 100) if i not in (77, 98)]

# ---------------------------------------------------------------------------
# KSH-migracio (2026-12): KN2, EBOPS, deflator-terkepek, forrasleirasok.
# A fenti HS2-nevek a KN2-nevek alapjai (szam szerint azonos fejezetek);
# a 00 bizalmas kod nem fordul elo a KSH KN-tablakban.
# ---------------------------------------------------------------------------

# KN2-fejezetek: szam szerint azonosak a HS2-fejezetekkel (01-97, 77 nelkul,
# plusz 99); a 00 bizalmas kodnak nincs KSH-megfeleloje, ezert nem
# szerepel az alkalmazasban.
KN2_NAMES = {
    code: name for code, name in HS2_NAMES.items() if code != "00"
}
KN2_CODES = list(HS2_CODES)

# Partnerkod-aliasok a ket tartomany kozott: a termekforgalomban Szerbia
# XS, a szolgaltatasforgalomban RS koddal szerepel. A KSH-harmonizalt
# partnerkodok egyebkent a jelenlegi konvenciot kovetik (GR, GB).
PARTNER_ALIASES_SERVICES = {"XS": "RS"}
PARTNER_ALIASES_GOODS = {v: k for k, v in PARTNER_ALIASES_SERVICES.items()}
# Display-only alias codes.  EL/UK must NOT enter COUNTRY_NAMES: a
# naive name->code reversal would then map Görögország->EL and
# Egyesült Királyság->UK, neither of which exists in the stored data
# (GR/GB do), silently yielding zero rows (audit C1).  RS is the
# services code for Serbia and is kept for display; the canonical
# name->code maps below are domain-aware and explicit.
COUNTRY_NAMES.setdefault("RS", "Szerbia")
PARTNER_CODE_ALIASES = {"EL": "GR", "UK": "GB"}  # never stored codes

# Szolgaltatas-partner specialis kodok (KDA42/KDA32_W): aggregatumok es
# meg nem nevezett partnerek; rangsorokbol es elemzesi aggregatumokbol
# kimaradnak, a vilagosszesen reszei.
SERVICES_SPECIAL_PARTNER_CODES = [
    "QP", "QQ", "QR", "QS", "QU", "QV", "QW", "QX", "QY", "QZ", "XX",
]
# Osszesito (nem orszag) partnerkodok, amelyek barmely tartomanyban
# elofordulhatnak a tarolt adatokban.
TOTAL_PARTNER_CODES = ["TOTAL", "WORLD", "WLD", "EU27", "EU", "EA19", "EA20"]


def aggregate_partner_codes(name, domain="goods"):
    """Aggregate membership with domain-specific partner-code aliases applied."""
    codes = AGGREGATES[name]
    if domain == "services":
        return [PARTNER_ALIASES_SERVICES.get(code, code) for code in codes]
    return list(codes)


def partner_display_name(code):
    """Hungarian partner name, falling back to the stored code itself."""
    if code in COUNTRY_NAMES:
        return COUNTRY_NAMES[code]
    if code in SPECIAL_PARTNER_NAMES:
        return SPECIAL_PARTNER_NAMES[code]
    if code in SERVICES_RESIDUAL_NAMES:
        return SERVICES_RESIDUAL_NAMES[code]
    return str(code)


def partner_name_to_codes(domain="goods"):
    """Canonical {display name: [stored codes]} for one domain.

    Domain-aware (audit C1/H5): Görögország->GR and Egyesült
    Királyság->GB in both domains (never EL/UK); Szerbia->XS in
    goods, RS in services, both in the pooled Együtt view.  Special
    partner names map to their own codes so a selectable special
    partner can never resolve to an empty set.  ``domain`` accepts
    "goods"/"services"/"combined" or the Hungarian UI labels.
    """
    domain = {"Termékek": "goods", "Szolgáltatások": "services",
              "Együtt": "combined"}.get(domain, domain)
    result = {}
    for code, name in COUNTRY_NAMES.items():
        if code in ("HU", "RS", "XS"):
            continue
        result.setdefault(name, [])
        if code not in result[name]:
            result[name].append(code)
    if domain == "services":
        result["Szerbia"] = ["RS"]
    elif domain == "combined":
        result["Szerbia"] = ["XS", "RS"]
    else:
        result["Szerbia"] = ["XS"]
    for code, name in SPECIAL_PARTNER_NAMES.items():
        result[name] = [code]
    return result


# Published services aggregate partner rows (KDA42 quarterly /
# KDA32_W annual; KDA22/KDA02_W chained history).  Aggregate
# selections must read these rows (or a difference of them), never
# sum the truncated annual country list: the annual cross lists
# only ~45 countries, so a country sum understates the 2025 export
# total by ~11% (audit C2).  Values are (coefficient, code) terms.
# EU exception (Márton 2026-12-13): EU-27 fixed composition
# (EU-27_2020 membership) for ALL periods -- UK always non-EU,
# Croatia always EU.  "EU27" is a derived stored row = sum of the
# 26 member-country rows (fetchers.add_eu27_rows), NOT the
# published B6 (EU-27 incl. institutions/unspecified) nor D1
# (EU-28, older tables).  EU-n kívüli = TOTAL - EU27 exactly.
# Continent aggregates read derived CT_* partner rows
# (fetchers.add_continent_rows), never the raw published codes:
# KSH code meanings shift between the EU-28-era tables
# (KDA22/KDA02_W: Ázsia=F2, Észak-Amerika=E8, Dél-Amerika=F1,
# Afrika=XQ) and the EU-27_2020 tables (KDA42/KDA32_W: Ázsia=S1,
# Észak-Amerika=A2, Dél-Amerika=A7, Afrika=F1), and several
# published continent rows do not exist in the quarterly marginal
# at all.  Reading S1/A2/A7/F1 directly therefore returned zero
# (Ázsia, Észak-/Dél-Amerika) or the wrong continent (Afrika=F1 =
# Dél-Amerika) before 2019.  The derived rows use the published
# continent aggregate where the source table has one and the
# country-list sum otherwise; CT_RES is the exact remainder
# TOTAL - sum(continents), so continents + residual = world total
# by construction (audit 2026-12-14).
SERVICES_PUBLISHED_AGGREGATES = {
    "Világ összesen": ((1, "TOTAL"),),
    "Európai Unió": ((1, "EU27"),),
    "EU-n kívüli országok": ((1, "TOTAL"), (-1, "EU27")),
    "Európa": ((1, "CT_EUR"),),
    "Ázsia": ((1, "CT_ASI"),),
    "Afrika": ((1, "CT_AFR"),),
    "Észak-Amerika": ((1, "CT_NAM"),),
    "Dél-Amerika": ((1, "CT_SAM"),),
    "Óceánia": ((1, "CT_OCE"),),
    "Egyéb és nem részletezett országok": ((1, "CT_RES"),),
}
# Aggregates with no published row in either services source; these
# are summed over their (complete quarterly / truncated annual)
# country lists, with an availability warning on annual pages when
# members are missing from the cross.
SERVICES_SUMMED_AGGREGATES = ("V4", "Szomszédos országok")

# Overlapping geo selections are a UNION: every partner counts once,
# whatever the selection order (bug 2026-12-14: EU + non-EU gave
# non-EU alone in one order and world + EU in the other, because the
# signed terms were collapsed into a dict by partner code, the last
# coefficient winning).  The published aggregates above are unions of
# disjoint atoms -- EU, Europe-minus-EU, the other continents and
# the residual -- since every EU member is in the Europe list and
# continents + residual partition the world total.  The union of any
# selection of published aggregates is therefore the sum of the
# atoms it covers, expressed back in stored partner rows.
_SERVICES_ATOM_TERMS = {
    "EU": ((1, "EU27"),),
    "EUR_X_EU": ((1, "CT_EUR"), (-1, "EU27")),
    "ASI": ((1, "CT_ASI"),),
    "AFR": ((1, "CT_AFR"),),
    "NAM": ((1, "CT_NAM"),),
    "SAM": ((1, "CT_SAM"),),
    "OCE": ((1, "CT_OCE"),),
    "RES": ((1, "CT_RES"),),
}
_SERVICES_AGGREGATE_ATOMS = {
    "Világ összesen": frozenset(_SERVICES_ATOM_TERMS),
    "Európai Unió": frozenset({"EU"}),
    "EU-n kívüli országok": frozenset(
        set(_SERVICES_ATOM_TERMS) - {"EU"}),
    "Európa": frozenset({"EU", "EUR_X_EU"}),
    "Ázsia": frozenset({"ASI"}),
    "Afrika": frozenset({"AFR"}),
    "Észak-Amerika": frozenset({"NAM"}),
    "Dél-Amerika": frozenset({"SAM"}),
    "Óceánia": frozenset({"OCE"}),
    "Egyéb és nem részletezett országok": frozenset({"RES"}),
}


def combine_partner_terms(terms):
    """Sum signed (coefficient, code) terms by code, dropping zeros.

    Never collapse by overwriting: (1, EU27) + (-1, EU27) cancels,
    it does not become whichever term came last.
    """
    combined = {}
    for coefficient, code in terms:
        combined[code] = combined.get(code, 0) + coefficient
    return tuple(sorted(
        ((coefficient, code) for code, coefficient in combined.items()
         if coefficient),
        key=lambda term: term[1]))


def services_aggregate_union_terms(names):
    """Signed partner-row terms for the union of published aggregates.

    Order-independent and overlap-safe: EU + non-EU = world,
    world + EU = world, Európa + EU = Európa, Európa + non-EU =
    world, continents + residual = world.
    """
    atoms = frozenset().union(*(
        _SERVICES_AGGREGATE_ATOMS[name] for name in names
        if name in _SERVICES_AGGREGATE_ATOMS)) if names else frozenset()
    if not atoms:
        return ()
    if atoms == _SERVICES_AGGREGATE_ATOMS["Világ összesen"]:
        return ((1, "TOTAL"),)
    if atoms == _SERVICES_AGGREGATE_ATOMS["EU-n kívüli országok"]:
        return ((1, "TOTAL"), (-1, "EU27"))
    return combine_partner_terms(
        term for atom in atoms for term in _SERVICES_ATOM_TERMS[atom])


def services_aggregate_covers_code(name, code):
    """True when a detail partner code is already inside a published
    aggregate's stored row, so adding it separately would double-count.

    Based on what the rows actually contain: EU27 is the member-
    country sum (special codes are NOT inside it), non-EU is
    TOTAL - EU27 (every non-member, incl. NB and special codes, is
    inside), continents cover their country lists, and the residual
    covers everything in no continent list (NB, special codes).
    """
    if name == "Világ összesen":
        return True
    if name == "Európai Unió":
        return code in EU_MEMBERS_HU_NELKUL
    if name == "EU-n kívüli országok":
        return code not in EU_MEMBERS_HU_NELKUL
    if name in CONTINENT_MEMBERS:
        return code in aggregate_partner_codes(name, "services")
    if name == "Egyéb és nem részletezett országok":
        return all(
            code not in aggregate_partner_codes(continent, "services")
            for continent in CONTINENT_MEMBERS)
    return False

# Services residual ("nem részletezett") partner codes.  They are
# part of the published total but are NOT countries: they are never
# ranked as partners and never selectable individually; the gap
# between listed countries and the world total is shown as one
# explicit remainder (audit M1/M8).
SERVICES_RESIDUAL_NAMES = {
    "60": "Európai országok (nem részletezett)",
    "63": "Új EU-tagok (nem részletezett)",
    "65": "Amerikai országok (nem részletezett)",
    "66": "Ázsiai országok (nem részletezett)",
    "68": "EU-n kívüli európai országok (nem részletezett)",
    "69": "Egyéb országok (nem részletezett)",
    "70": "EU-14 (nem részletezett)",
    "99": "Egyéb nem részletezett országok összesen",
    "F2": "Egyéb afrikai országok összesen",
    "X3": "Egyéb közel- és közép-ázsiai országok összesen",
    "X4": "Egyéb ázsiai országok összesen",
    "X5": "Egyéb észak-amerikai országok összesen",
    "X6": "Egyéb dél-amerikai országok összesen",
    "X8": "Egyéb országok (nem részletezett) összesen",
    "XP": "Egyéb országok (nem részletezett)",
    "Z1": "Egyéb EU-országok összesen",
    "Z2": "Egyéb EU-n kívüli európai országok összesen",
    # Derived continent/residual rows (fetchers.add_continent_rows).
    "CT_EUR": "Európa", "CT_ASI": "Ázsia", "CT_AFR": "Afrika",
    "CT_NAM": "Észak-Amerika", "CT_SAM": "Dél-Amerika",
    "CT_OCE": "Óceánia",
    "CT_RES": "Egyéb és nem részletezett országok",
}
# Annual-cross additive partner set (verified exactly against the
# TOTAL row for every year/flow, 2019-2025): listed countries EXCEPT
# AU (Australia is already inside XP, XP = AU + X8) plus these
# residuals.  99 (= F1 + XP) and X8 (inside XP) must not be added.
SERVICES_ANNUAL_ADDITIVE_RESIDUALS = (
    "Z1", "Z2", "X3", "X4", "X5", "X6", "65", "66", "F2", "XP")
SERVICES_ANNUAL_OVERLAP_CODES = ("99", "X8", "AU")


# EBOPS 2010 szolgaltataskategoriak (eves bontas 28 kategoriaja korul;
# a tarolt kodokhoz tartozo magyar megnevezesek. Ha a tarolt kategoria
# mar magyar szoveg, az alkalmazas azt jeleniti meg valtozatlanul.)
EBOPS_NAMES = {
    "S": "Szolgáltatások összesen",
    "SA": "Gyártási szolgáltatások",
    "SB": "Karbantartási és javítási szolgáltatások",
    "SC": "Szállítási szolgáltatások",
    "SCA": "Tengeri szállítás",
    "SCB": "Légi szállítás",
    "SCC": "Egyéb szállítás",
    "SCD": "Postai és futárszolgáltatások",
    "SD": "Utazás",
    "SDA": "Üzleti utazás",
    "SDB": "Magánutazás",
    "SE": "Építési szolgáltatások",
    "SF": "Biztosítási és nyugdíjszolgáltatások",
    "SG": "Pénzügyi szolgáltatások",
    "SH": "Szellemi tulajdon használatáért fizetett díjak",
    "SI": "Távközlési, számítógépes és információs szolgáltatások",
    "SIA": "Távközlési szolgáltatások",
    "SIB": "Számítógépes szolgáltatások",
    "SIC": "Információs szolgáltatások",
    "SJ": "Egyéb üzleti szolgáltatások",
    "SJA": "Kutatás-fejlesztési szolgáltatások",
    "SJB": "Szakmai és menedzsment-tanácsadási szolgáltatások",
    "SJC": "Műszaki, kereskedelemhez kapcsolódó és egyéb üzleti szolgáltatások",
    "SK": "Személyes, kulturális és szórakoztató szolgáltatások",
    "SKA": "Audiovizuális és kapcsolódó szolgáltatások",
    "SKB": "Egyéb személyes, kulturális és szórakoztató szolgáltatások",
    "SL": "Kormányzati áruk és szolgáltatások",
    "TOTAL": "Szolgáltatások összesen",
}

# KN2-fejezet -> KE arindex SITC-alcsoport (beepitett tartalek-terkep;
# ha a data/reference/ alatt hivatalos terkepfajl van, az alkalmazas azt
# hasznalja). Alcsoportkodok a tervezesi dokumentum szerint: 10, 11, 22,
# 24, 33 (energiahordozok), 45, 46, 48, 57 (gepek es jarmuvek).
KN2_TO_SITC_SUBGROUP = {}
for _codes, _subgroup in [
    (range(1, 15), "10"),          # elo allatok, novenyi termekek, elelmiszer-alapanyag
    (range(15, 25), "11"),         # feldolgozott elelmiszer, ital, dohany, zsir/olaj
    ((25, 26), "22"),              # nyersanyagok (so, ercek)
    ((27,), "33"),                 # energiahordozok, aram
    (range(28, 39), "45"),         # vegyi termekek, gyogyszer
    (range(39, 68), "46"),         # feldolgozott termekek anyag szerint
    (range(68, 84), "48"),         # femek, femaruk
    (range(84, 90), "57"),         # gepek, jarmuvek, legi jarmuvek, hajok
    (range(90, 100), "48"),        # muszerek, butor, egyeb feldolgozott aruk
]:
    for _code in _codes:
        KN2_TO_SITC_SUBGROUP[f"{_code:02d}"] = _subgroup
del _codes, _subgroup, _code

# EBOPS-kategoria -> SG szolgaltatasi kibocsatasiar-index (TEAOR-agazat).
# None = nincs kozelito index, az SG-osszesen index hasznalt (Modszertan
# oldalon jelolve). Beepitett tartalek; hivatalos terkepfajl felulirja.
EBOPS_TO_SG_INDEX = {
    "SA": None, "SB": None,
    "SC": "49", "SCA": "50", "SCB": "51", "SCC": "49", "SCD": "53",
    "SD": "I", "SDA": "I", "SDB": "I",
    "SE": None, "SF": None, "SG": None, "SH": None,
    "SI": "62", "SIA": "61", "SIB": "62", "SIC": "63",
    "SJ": "M", "SJA": None, "SJB": "69", "SJC": "82",
    "SK": "59", "SKA": "59", "SKB": "90",
    "SL": None,
}

# Methodology source descriptions are generated in app.py
# (source_descriptions) from the chain-validation metadata and
# vintage files, so table codes, segment ranges and coverage in
# the texts always follow the stored data -- never hardcoded here.
