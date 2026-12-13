"""EBOPS-based service categories for dashboard selection and comparison.

Stored service categories are EBOPS numeric codes (see
``data/reference/ebops_categories.csv``).  Thirteen of them form a
partition of total services (``partition=1`` in the reference table):
they are mutually exclusive and sum to ``TOTAL``.

Services have exactly one categorisation level -- these 13 detailed
categories.  (An earlier two-level scheme with an 11-group overview
level was removed at the user's request; the level selector in
the sidebar now applies to goods only, and services are always shown
at this detailed level, including in the pooled Együtt view.)  The
only trace of the old overview level is
``_LEGACY_OVERVIEW_LABELS`` below, used solely to remap stored widget
selections made under the old scheme onto the detailed categories
they covered, so an old selection never silently resets or widens.
"""

# Partition codes in EBOPS 2010 main-group order (SA/SB, SC, SD, SE,
# SF, SG, SH, SI, SJ, SK, SL); within SI, telecommunications (247)
# precedes computer and information services (262).
SERVICE_PARTITION_CODES = (
    "001", "004", "205", "236", "249", "253", "261", "893",
    "247", "262", "268", "287", "291",
)

# Display labels by partition code: the
# data/reference/ebops_categories.csv names, lightly cleaned
# ("Turizmus (aggregátum)" -> "Turizmus").
SERVICE_CATEGORY_NAMES_BY_CODE = {
    "001": "Javítási és karbantartási szolgáltatások",
    "004": "Bérmunka szolgáltatási díj",
    "205": "Szállítás",
    "236": "Turizmus",
    "249": "Építési-szerelési szolgáltatások",
    "253": "Biztosítási szolgáltatások",
    "261": "Pénzügyi szolgáltatások",
    "893": "Szellemi tulajdon használatáért kapott/fizetett díjak",
    "247": "Távközlési szolgáltatások",
    "262": "Számítástechnikai és információs szolgáltatások",
    "268": "Egyéb üzleti szolgáltatások",
    "287": "Személyes, kulturális és szórakoztatási szolgáltatások",
    "291": "Máshova nem sorolt kormányzati szolgáltatások",
}

# Legacy overview-level labels -> the partition codes they pooled.
# NOT a categorisation level any more: this exists only so stored
# selections from before the overview level was removed can be
# expanded to the detailed categories they covered.  Singleton groups
# that reused their detailed label need no entry (they already are
# detailed labels); only pooled or renamed groups are listed.
_LEGACY_OVERVIEW_LABELS = {
    # SA + SB pooled.
    "Gyártáshoz kapcsolódó szolgáltatások": ("001", "004"),
    # SH renamed at the overview level.
    "Szellemi tulajdon használatának díjai": ("893",),
    # SI recombined from its two stored partition codes.
    "Távközlési, számítástechnikai és információs szolgáltatások": (
        "247", "262"),
    # SL renamed at the overview level.
    "Kormányzati szolgáltatások": ("291",),
}

# Common examples per display label.  Plain-Hungarian,
# semicolon-separated, in the style of KN2_PRODUCT_EXAMPLES, for the
# methodology table.
SERVICE_CATEGORY_EXAMPLES = {
    "Javítási és karbantartási szolgáltatások":
        "Repülőgép-, hajó- és gépjavítás; berendezések karbantartása",
    "Bérmunka szolgáltatási díj":
        "Külföldi tulajdonú alapanyag feldolgozása bérmunkában; "
        "összeszerelés; csomagolás",
    "Szállítás":
        "Légi, közúti, vasúti és vízi személy- és áruszállítás; "
        "postai és futárszolgálat",
    "Turizmus":
        "Külföldi utazók szállása, étkezése és helyi közlekedése; "
        "üzleti és magánutazások költése",
    "Építési-szerelési szolgáltatások":
        "Épületek, utak és ipari létesítmények kivitelezése; szerelési munkák",
    "Biztosítási szolgáltatások":
        "Élet- és nem életbiztosítás; viszontbiztosítás; "
        "szállítmánybiztosítás; nyugdíjalap-szolgáltatások",
    "Pénzügyi szolgáltatások":
        "Banki és befektetési szolgáltatások díjai; "
        "értékpapír-kereskedelem jutalékai; pénzügyi közvetítés (FISIM)",
    "Szellemi tulajdon használatáért kapott/fizetett díjak":
        "Szabadalmak, védjegyek és szerzői jogok licencdíjai; franchise-díjak",
    "Távközlési szolgáltatások":
        "Mobil- és internetszolgáltatás; nemzetközi hívások; hálózatüzemeltetés",
    "Számítástechnikai és információs szolgáltatások":
        "Szoftverfejlesztés és IT-támogatás; felhőszolgáltatások; "
        "adatbázisok és hírügynökségi szolgáltatások",
    "Egyéb üzleti szolgáltatások":
        "Jogi, számviteli és tanácsadási szolgáltatások; "
        "kutatás-fejlesztés; hirdetés; operatív lízing",
    "Személyes, kulturális és szórakoztatási szolgáltatások":
        "Film- és zenei szolgáltatások; oktatás; egészségügyi ellátás; "
        "kulturális és sportprogramok",
    "Máshova nem sorolt kormányzati szolgáltatások":
        "Követségek és konzulátusok működési kiadásai; "
        "katonai kirendeltségek szolgáltatásai",
}


def service_categories():
    """The 13 detailed service category labels, in taxonomy order."""
    return [SERVICE_CATEGORY_NAMES_BY_CODE[code]
            for code in SERVICE_PARTITION_CODES]


def service_category_names():
    """Map partition codes to their detailed display names."""
    return {code: SERVICE_CATEGORY_NAMES_BY_CODE[code]
            for code in SERVICE_PARTITION_CODES}


def expand_legacy_service_label(label):
    """Detailed labels covered by one (possibly legacy) label.

    A detailed label expands to itself; a removed overview-level
    label expands to the detailed categories it pooled; anything
    else expands to nothing.
    """
    if label in SERVICE_CATEGORY_NAMES_BY_CODE.values():
        return [label]
    codes = _LEGACY_OVERVIEW_LABELS.get(label)
    if codes:
        return [SERVICE_CATEGORY_NAMES_BY_CODE[code] for code in codes]
    return []


def normalize_service_selection(selected):
    """Remap a stored service selection onto the detailed categories.

    Accepts a list of labels or a single label (returned in kind).
    Legacy overview labels expand to their detailed constituents, so
    the selected partition codes are preserved exactly; unknown
    labels are dropped.  A single legacy label that pooled several
    categories (a comparison pick) maps to its first constituent in
    taxonomy order, since a single-select cannot hold both.  List
    results are de-duplicated in taxonomy order.
    """
    single = isinstance(selected, str)
    labels = [selected] if single else list(selected or [])
    expanded = []
    for label in labels:
        expanded.extend(expand_legacy_service_label(label))
    if single:
        return expanded[0] if expanded else selected
    wanted = set(expanded)
    return [category for category in service_categories()
            if category in wanted]


def service_codes_for_categories(selected_categories):
    """Expand selected display categories to their partition codes.

    Legacy overview labels are accepted and expand to the codes they
    pooled, so a not-yet-remapped stored selection still selects the
    same data.
    """
    if isinstance(selected_categories, str):
        selected_categories = [selected_categories]
    labels = set(normalize_service_selection(list(selected_categories)))
    return {
        code
        for code, label in service_category_names().items()
        if label in labels
    }


def map_service_categories(df, source_column="category"):
    """Add a display category column without changing the source codes."""
    names = service_category_names()
    result = df.copy()
    result["szolgaltataskategoria"] = result[source_column].map(names)
    return result
