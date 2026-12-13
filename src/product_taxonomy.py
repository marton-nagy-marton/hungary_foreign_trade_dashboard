"""KN2-based product groupings for dashboard selection and comparison.

KN2 chapters are numerically the HS chapters (01-97 excl. 77, plus 99);
the COMEXT confidential bucket 00 has no KSH counterpart and is dropped
(KSH-authoritative filtering), so it is not part of the taxonomy.
"""

from src.reference import KN2_NAMES

_SECOND_LEVEL_GROUPS = {
    "Élő állatok, állati termékek": ("01", "02", "03", "04", "05"),
    "Növényi termékek": ("06", "07", "08", "09", "10", "11", "12", "13", "14"),
    "Zsírok és olajok": ("15",),
    "Feldolgozott élelmiszerek, italok és dohány": tuple(f"{code:02d}" for code in range(16, 25)),
    "Ásványi termékek, tüzelőanyagok, áram": ("25", "26", "27"),
    "Vegyi termékek": tuple(f"{code:02d}" for code in range(28, 39)),
    "Műanyag- és gumiáruk": ("39", "40"),
    "Bőr-, szőrmeáruk és nyergek": ("41", "42", "43"),
    "Fa-, parafa- és szalmaáruk": ("44", "45", "46"),
    "Papíripari termékek és nyomtatványok": ("47", "48", "49"),
    "Textilanyagok": tuple(f"{code:02d}" for code in range(50, 61)),
    "Ruházat és kész textiláruk": ("61", "62", "63"),
    "Lábbeli, fejfedők és tolláruk": ("64", "65", "66", "67"),
    "Kő-, üveg- és kerámiatermékek": ("68", "69", "70"),
    "Nemesfémek és drágakövek": ("71",),
    "Vas- és acéltermékek": ("72", "73"),
    "Színesfémek": ("74", "75", "76", "78", "79", "80", "81"),
    "Fémáruk és szerszámok": ("82", "83"),
    "Mechanikus és elektromos gépek, berendezések": ("84", "85"),
    "Vasúti és közúti járművek": ("86", "87"),
    "Légi járművek és hajók": ("88", "89"),
    "Optikai, mérő- és orvosi műszerek": ("90",),
    "Órák és hangszerek": ("91", "92"),
    "Fegyverek és lőszerek": ("93",),
    "Bútorok, játékok és feldolgozott áruk": ("94", "95", "96"),
    "Művészeti és egyéb termékadatok": ("97", "99"),
}

TAXONOMY_LEVELS = ("Áttekintő szint", "Részletes (KN2)")
# Legacy level name; accepted everywhere a stored level is read.
_LEGACY_LEVEL_ALIASES = {"Részletes (HS2)": "Részletes (KN2)"}


def normalize_taxonomy_level(level):
    return _LEGACY_LEVEL_ALIASES.get(level, level)

KN2_PRODUCT_EXAMPLES = {
    "01": "Szarvasmarha; sertés; juh; élő baromfi",
    "02": "Marha- és sertéshús; baromfihús; bárányhús",
    "03": "Lazac; tőkehal; garnélarák; kagyló",
    "04": "Tej; sajt; vaj; tojás; méz",
    "05": "Állati belek; csontok; tollak; természetes szivacs",
    "06": "Vágott virág; virághagyma; palánta; dísznövény",
    "07": "Burgonya; paradicsom; hagyma; sárgarépa",
    "08": "Alma; banán; citrusfélék; szőlő; mandula",
    "09": "Kávé; tea; fekete bors; paprika",
    "10": "Búza; kukorica; árpa; rizs",
    "11": "Liszt; maláta; keményítő; glutén",
    "12": "Szójabab; napraforgómag; repcemag; vetőmagok",
    "13": "Természetes mézga; gyanta; sellak; növényi kivonatok",
    "14": "Bambusz; rattan; fonható növényi anyagok",
    "15": "Napraforgóolaj; olívaolaj; szójaolaj; állati zsiradék",
    "16": "Kolbász; húskonzerv; halkonzerv; kész rákféle",
    "17": "Cukor; édesség; karamella; cukorszirup",
    "18": "Csokoládé; kakaópor; kakaóvaj",
    "19": "Kenyér; tészta; reggelizőpehely; péksütemény",
    "20": "Lekvár; konzervzöldség; savanyúság; gyümölcslé",
    "21": "Szósz; leves; fagylalt; élesztő; készétel-alapanyag",
    "22": "Ásványvíz; sör; bor; szeszes ital; ecet",
    "23": "Korpa; olajpogácsa; takarmány; élelmiszeripari maradék",
    "24": "Dohánylevél; cigaretta; szivar; nikotintartalmú termék",
    "25": "Só; kén; cement; márvány; kavics",
    "26": "Vasérc; rézérc; kohósalak; hamu",
    "27": "Szén; nyers kőolaj; földgáz; finomított üzemanyag; elektromos áram",
    "28": "Oxigén; marónátron; ammónia; szervetlen sók",
    "29": "Metanol; etilén; ecetsav; szerves oldószerek",
    "30": "Gyógyszer; vakcina; kötszer; diagnosztikai reagens",
    "31": "Nitrogénműtrágya; foszfátműtrágya; káliumműtrágya",
    "32": "Festék; pigment; textilfesték; nyomdafesték",
    "33": "Parfüm; illóolaj; kozmetikum; sampon",
    "34": "Szappan; mosószer; mosogatószer; tisztítószer",
    "35": "Zselatin; kazein; enzim; albumin",
    "36": "Tűzijáték; gyufa; hajtóanyag; robbanóanyag",
    "37": "Fényképészeti film; fotólemez; instant film; fotóvegyszer",
    "38": "Növényvédő szer; fertőtlenítőszer; ragasztó; fagyálló",
    "39": "Műanyag-granulátum; fólia; cső; csomagolóanyag",
    "40": "Gumiabroncs; gumitömlő; gumikesztyű; tömítés",
    "41": "Nyers bőr; cserzett bőr; kikészített bőrlemez",
    "42": "Kézitáska; pénztárca; bőrönd; nyereg",
    "43": "Nyers szőrme; szőrmekabát; műszőrmeáru",
    "44": "Fűrészáru; rétegelt lemez; parketta; fa csomagolóanyag",
    "45": "Parafa dugó; parafatábla; parafa padlóburkolat",
    "46": "Fonott kosár; bambuszszőnyeg; fonott áru",
    "47": "Fapépből készült papírrost; újrahasznosított papírrost",
    "48": "Kartondoboz; toalettpapír; füzet; papírzacskó",
    "49": "Nyomtatott könyv; újság; térkép; nyomtatott címke",
    "50": "Selyemfonal; selyemszövet; selyemhulladék",
    "51": "Gyapjúfonal; kasmír; moher; gyapjúszövet",
    "52": "Pamutfonal; pamutszövet; pamutvatta",
    "53": "Len; juta; kender; növényi rostból készült szövet",
    "54": "Nylon végtelen filament; poliészter fonal; műszálas cérna",
    "55": "Poliészter vágott szál; akril vágott szál; szintetikus fonal",
    "56": "Nemez; nem szőtt textília; vatta; kötél; zsineg",
    "57": "Szőnyeg; futószőnyeg; szőnyeglap; lábtörlő",
    "58": "Csipke; hímzés; falikárpit; keskeny szövet",
    "59": "Bevonatos textília; gumiabroncs-kord; ponyva; műszaki textília",
    "60": "Kötött kelme; jersey; gépi hurkolt szövet",
    "61": "Póló; pulóver; zokni; kötött ruha",
    "62": "Öltöny; kabát; nadrág; szövött ing",
    "63": "Ágynemű; függöny; textilzsák; használt ruházat",
    "64": "Cipő; csizma; szandál; papucs",
    "65": "Sapka; kalap; védősisak; fejfedő",
    "66": "Esernyő; sétabot; bot; ostor",
    "67": "Tolláru; pehelypaplan; művirág; paróka",
    "68": "Kőlap; betonáru; gipszkarton; csiszolókő",
    "69": "Kerámialap; porcelánedény; szaniteráru; tégla",
    "70": "Üvegpalack; síküveg; tükör; üvegszál",
    "71": "Aranyékszer; ezüstáru; gyémánt; gyöngy",
    "72": "Acéltekercs; vasrúd; acéllemez; fémhulladék",
    "73": "Acélcső; csavar; fémszerkezet; fémtartály",
    "74": "Rézhuzal; rézcső; rézlemez; rézötvözet",
    "75": "Nikkelöntvény; nikkellemez; nikkelötvözet",
    "76": "Alumíniumprofil; alufólia; italosdoboz; alumíniumlemez",
    "78": "Ólomlemez; ólomtömb; ólomcső; ólomhulladék",
    "79": "Cinköntvény; cinklemez; horganyzott termék",
    "80": "Óntömb; ónfólia; ónozott lemez",
    "81": "Titán; kobalt; volfrám; molibdén",
    "82": "Villáskulcs; fűrész; kés; evőeszköz; fúrószár",
    "83": "Zár; pánt; fémszerelvény; csavar; páncélszekrény",
    "84": "Motor; szivattyú; szerszámgép; számítógép; háztartási gép",
    "85": "Villanymotor; akkumulátor; kábel; transzformátor; telefon",
    "86": "Vasúti mozdony; vasúti kocsi; sín; váltó",
    "87": "Személyautó; autóbusz; teherautó; motorkerékpár; autóalkatrész",
    "88": "Repülőgép; helikopter; repülőgépmotor; légijármű-alkatrész",
    "89": "Teherhajó; komp; csónak; jacht; úszó létesítmény",
    "90": "Szemüveg; orvosi műszer; mérőeszköz; fényképezőgép",
    "91": "Karóra; falióra; óraszerkezet",
    "92": "Gitár; zongora; hegedű; dob; hangszeralkatrész",
    "93": "Sportlőfegyver; vadászpuska; lőszer; fegyveralkatrész",
    "94": "Szék; asztal; ágy; matrac; előre gyártott épület",
    "95": "Játék; baba; társasjáték; sporteszköz; videojáték-konzol",
    "96": "Toll; ecset; gomb; cipzár; öngyújtó; háztartási cikk",
    "97": "Festmény; szobor; régiség; gyűjtői tárgy",
    "99": "Más fejezet alá nem sorolt vagy részletesen nem azonosított áruk",
}


def product_categories(level):
    """Return display labels in the selected taxonomy level."""
    level = normalize_taxonomy_level(level)
    if level == "Áttekintő szint":
        return list(_SECOND_LEVEL_GROUPS)
    if level == "Részletes (KN2)":
        codes = [code for code in KN2_NAMES if code != "TOTAL"]
        return [KN2_NAMES[code] for code in codes]
    raise ValueError(f"Unknown product taxonomy level: {level}")


def product_category_names(level):
    """Map product codes to display names at the selected level."""
    level = normalize_taxonomy_level(level)
    if level == "Részletes (KN2)":
        return {code: name for code, name in KN2_NAMES.items() if code != "TOTAL"}

    names = {}
    if level != "Áttekintő szint":
        raise ValueError(f"Unknown product taxonomy level: {level}")

    for label, codes in _SECOND_LEVEL_GROUPS.items():
        names.update({code: label for code in codes})
    return names


def product_codes_for_categories(level, selected_categories):
    """Expand selected display categories to their underlying KN2 codes."""
    names = product_category_names(level)
    return {
        code
        for code, label in names.items()
        if label in selected_categories
    }


def remap_product_categories(selected_categories, source_level, target_level):
    """Keep the selected KN2 codes while changing their display taxonomy."""
    if isinstance(selected_categories, str):
        selected_categories = [selected_categories]
    selected_codes = product_codes_for_categories(source_level, selected_categories)
    target_names = product_category_names(target_level)
    mapped_names = {
        target_names[code]
        for code in selected_codes
        if code in target_names
    }
    return [
        category
        for category in product_categories(target_level)
        if category in mapped_names
    ]


def map_product_categories(df, level, source_column="product"):
    """Add a display category column without changing the source product codes."""
    names = product_category_names(level)
    result = df.copy()
    result["termekkategoria"] = result[source_column].map(names)
    return result

