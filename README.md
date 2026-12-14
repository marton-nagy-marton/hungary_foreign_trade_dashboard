# Magyar külkereskedelem — KSH Statinfo dashboard

Magyarország termék- és szolgáltatás-külkereskedelme egy Streamlit
alkalmazásban: három adatkör (Termékek / Szolgáltatások / Teljes külkereskedelem),
hat oldal (Áttekintés, Földrajzi bontás, Termék-/kategóriabontás,
Összehasonlítás, Lekérdezés, Módszertan), havi/negyedéves/éves bontás,
folyó áras, változatlan árakon, GDP %-ában és forgalmi
arány nézetek. Szezonális kiigazítás nincs: minden sor nyers.

## Adatforrások

Minden adat a KSH Statinfo rendszeréből származik (a
[kshstatinfo](https://pypi.org/project/kshstatinfo/) csomaggal lekérve),
kivéve a GDP STADAT-tábláját és az MNB-árfolyamot. A láncolt táblák
szakaszai és az átfedés-ellenőrzések számai a
`data/reference/*_chain_validation.json` és `data/vintage/*.json`
metaadataiban élnek; a felület szövegei ezekből származnak, nem
beégetett évszámokból. Az alábbi táblázat a jelenlegi láncot írja le:

| Adatkészlet | Forrás | Lefedettség | Fájl |
| --- | --- | --- | --- |
| Termékforgalom | KSH KN-táblák láncolva: `KA0110` (2010–2014) + `KA0120` (2015–2021) + `KA0130` (2022-től) | havi, 2010-01-től, partner × KN2-fejezet, EUR | `data/goods_monthly.parquet` |
| Szolgáltatásforgalom, negyedéves | KSH `KDA12` (kategóriák) + partnerek láncolva: `KDA22` (2010Q1–2018Q4) + `KDA42` (2019Q1-től), marginálisok | negyedéves, 2010Q1-től, EUR | `data/services_quarterly.parquet` |
| Szolgáltatásforgalom, éves keresztbontás | KSH `KDA02_W` (2017–2018) + `KDA32_W` (2019-től) | éves, 2017-től, partner × EBOPS-kategória, EUR | `data/services_annual_cross.parquet` |
| Termékárindexek | KSH `KE1003 → KE1009 → KE1011 → KE1013` lánc (SITC-csoportok) | havi, 2010-01-től | `data/price_indices_goods.parquet` |
| Szolgáltatási kibocsátási árak | KSH `SG` táblák (TEÁOR-ágazatok) | negyedéves, 2010Q1-től | `data/price_indices_services.parquet` |
| GDP | KSH STADAT `21.2.1.3.` (folyó áron, forintban) + MNB-árfolyam | negyedéves, 2010Q1-től, EUR-ra átszámítva | `data/gdp_quarterly.parquet` |
| EUR/HUF középárfolyam | MNB hivatalos napi középárfolyam (SOAP) | napi, 2010-01-04-től | `data/mnb_eur_huf_daily.parquet` |

Minden adatkészlethez tartozik egy `data/vintage/<id>.json` rekord
(legfrissebb időszak, várható következő időszak és ablak, tartalom-hash,
validálási eredmények). A referencia- és megfeleltetési táblák
(partnerek, KN2, EBOPS, deflátortérképek) a `data/reference/` alatt
vannak; a KN-táblák átfedés-ellenőrzése ott JSON-ban is rögzítve van
(`kn_chain_validation.json`).

Fontos módszertani pontok (részletek a Módszertan oldalon):

- **KN-táblák láncolása:** a termékforgalom minden időszakban KSH-adat
  (KA0110 2010–2014, KA0120 2015–2021, KA0130 2022-től; átfedésben a
  frissebb tábla nyer). A táblák partner-/KN2-/EUR-szerkezete azonos;
  az átfedéseket (2015, 2022–2025) összesen/KN2/partner szinten
  ellenőriztük (`data/reference/kn_chain_validation.json`). A történeti
  táblák statikusak: frissítéskor csak a KA0130-szakasz kérődik újra,
  a láncolás csak bootstrapkor (nincs meglévő állomány) történik.
- **Változatlan árakon:** a bázis egyetlen, termékekre és
  szolgáltatásokra közös alapnegyedév (a legutóbbi negyedév, amelyre
  mindkét árindex elérhető; a felületen mindig kiírva).
  Az árindexek forintalapúak, ezért az átszámítás az árfolyamhatást is
  kiszűri (MNB időszaki átlagárfolyamokkal). Ha a forgalmi időszak
  frissebb az árindexnél, az utolsó index viszi tovább az értéket, és az
  alkalmazás előzetesként jelöli.
- **GDP csak forintban van** (KSH STADAT 21.2.1.3., részletes
  adatközlés, kb. két hónappal a negyedév vége után); euróra az MNB napi
  középárfolyamának negyedéves/éves átlagával számítjuk át. Forintérték
  az alkalmazásban sehol nem jelenik meg.
- **Szolgáltatásoknál** negyedévente csak külön kategória- és
  partnerbontás (marginális) létezik; partner × kategória keresztbontás
  csak évente, 2017-től (KDA02_W 2017–2018, KDA32_W 2019-től;
  partnernegyedévek KDA22 2010Q1–2018Q4 + KDA42 2019Q1-től;
  átfedésben a frissebb tábla nyer, ellenőrzés:
  `data/reference/services_chain_validation.json`). Az éves
  keresztbontás partneruniverzuma csonkolt, ezért az összesenek és
  országcsoportok (kontinensek) nem a részletezett partnerek
  összegéből jönnek. A kontinensek származtatott sorok (`CT_*`,
  `fetchers.add_continent_rows`): ahol a forrástáblában van
  közzétett kontinensösszesen, azt használjuk — a kódok jelentése
  táblánként eltér (Ázsia: F2 a régebbi, S1 az újabb táblákban;
  Afrika: XQ, illetve F1; a régebbi táblákban F1 Dél-Amerika) —,
  ahol nincs, az országlista összegét. Az „Egyéb és nem
  részletezett országok" (`CT_RES`) a pontos maradék, így a
  kontinensek és ez a csoport együtt minden időszakban a világ
  összesen értékét adják; ugyanígy EU + EU-n kívüli = világ
  összesen (az EU-n kívüli érték tartalmazza az EU-országok
  szerint nem részletezett szolgáltatásforgalmat is).
  Az éves összesen és kategóriarangsor a negyedéves
  marginálisokból 2010-től elérhető, a keresztbontás csak a bontási
  oldalakat korlátozza 2017-től. A rangsorokban csak országok
  szerepelnek, a maradék „Egyéb / meg nem nevezett”, a részesedés
  nevezője a teljes forgalom.
- **Partnerösszesenek:** a közzétett KSH partnerösszesenek (product
  TOTAL sorok) az irányadók; a fejezetcellák összege ezekkel egyezik.
  A QY/QZ bizalmas parkolókódok nem adódnak hozzá az összesenekhez
  (kétszer számolnának), de külön kiválaszthatók.
- **EU-összetétel:** minden időszakban EU-27 rögzített összetétel
  (EU-27_2020 tagság, HU nélkül), termékekre és szolgáltatásokra
  egyaránt: az Egyesült Királyság mindig EU-n kívüli, Horvátország
  mindig EU-n belüli. A szolgáltatások EU-értéke a 26 tagország
  összegéből számított származtatott sor (`EU27`), nem a közzétett
  B6 (EU-intézményekkel) vagy D1 (EU-28) összesen; az EU-n kívüli
  forgalom TOTAL − EU27, így EU + EU-n kívüli = világ összesen.
  A felület egyszerűen „EU"-t ír; az összetételt a
  Módszertan oldal országcsoport-szakasza részletezi. (A
  termékárindex EU-bontása a KSH akkori tagság szerinti indexe;
  ez csak a változatlan áras értékeket érinti kismértékben.)
- **Lekérdezés:** legfeljebb 200 000 sor; a sorbecslés DuckDB
  COUNT-tal történik, anyagiasítás előtt. Csak megfigyelt cellák
  szerepelnek (nincs kitalált nulla), a negyedéves
  szolgáltatásbontások sorai nem adhatók össze. A teljes külkereskedelem nézetben a
  termékek és szolgáltatások külön táblázatban jelennek meg és külön
  fájlként letölthetők; az együttes letöltés közös + külön
  munkalapokat tartalmaz. Minden export részletes fejlécet (adatkör,
  bontás, időszak, értéktípus/alapnegyedév, kiválasztott országok,
  kategóriák, forgalom, sorszám, letöltési idő) és soronkénti pontos
  Forrás oszlopot (Statinfo tábla + időszak) tartalmaz.
- **Változatlan árakon:** az átszámítás natív hónap/negyedév szinten,
  DuckDB-ben történik, és csak utána összesítünk (kivétel a
  szolgáltatások éves keresztbontása: éves átlagindex).


## Projektstruktúra

```
app.py                          # Streamlit dashboard (magyar nyelvű)
src/
  data_access.py                # DuckDB-alapú, memóriakorlátos adatelérés
  analysis.py                   # Adatkör/időbontás/értéktípus szabályok
  datasets.py                   # Adatkészlet-definíciók, validálás, vintage
  deflators.py                  # KE/SG deflátorláncok
  mnb.py                        # MNB SOAP kliens
  overview.py                   # KPI-k, rangsorok
  product_taxonomy.py           # KN2 + 26 csoportos áttekintő taxonómia
  reference.py                  # Országok, KN2, EBOPS, aggregátumok
  ui_state.py                   # Widget-állapot és időszak-átszámítás
  service_taxonomy.py           # 13 részletes szolgáltatáskategória
scripts/
  update_dataset.py             # Adatkészletenkénti probe + frissítés (CLI)
  fetchers.py, _fetch.py        # Statinfo-lekérések kshstatinfo-val
  chain_kn_history.py           # KA0110+KA0120 történeti láncolás + ellenőrzés
  build_reference.py            # data/reference/ táblák regenerálása
  backfill.py                   # Egyszeri történeti feltöltés
data/
  *.parquet                     # Adatkészletek (lásd fent)
  vintage/<id>.json             # Adatkészletenkénti vintage rekord
  reference/                    # Megfeleltetési és referencia táblák
.github/workflows/
  data-update.yml               # Munkanapi gate + adatkészletenkénti frissítés
  annual-review-reminder.yml    # Éves módszertani felülvizsgálat emlékeztető
tests/                          # Offline tesztek (pytest)
```

## Telepítés és futtatás

> **Sorrend:** a `pyproject.toml` `kshstatinfo>=0.8.2`-t kér. Amíg a
> 0.8.2 nem jelenik meg a PyPI-n, az `uv lock` / `uv sync --locked` nem
> fog lefutni (a `uv.lock` még a korábbi állapotot rögzíti). Előbb a
> kshstatinfo 0.8.2 kiadását kell publikálni, utána ebben a repóban
> `uv lock`, és csak ezután működik a telepítés és a frissítő workflow.
> Helyi útvonalra mutató függőség-felülírást ne commitolj.

```bash
uv python install
uv lock            # csak a kshstatinfo 0.8.2 PyPI-kiadása után
uv sync --locked --no-dev --no-install-project
uv run --no-sync streamlit run app.py
```

## Adatfrissítés

A frissítés adatkészletenként, egymástól függetlenül történik
(`.github/workflows/data-update.yml`):

1. **Gate** (munkanapokon 08:15 UTC, stdlib-only Python, telepítés
   nélkül): a vintage rekordok és a közzétételi ablakok alapján csak
   azokat az adatkészleteket próbálja (probe), amelyek ablaka nyitva
   van vagy lejárt, plusz hétfői könnyű ellenőrzés. Eseménytelen
   munkanapon nulla hálózati kérés, egy rövid job.
2. **Update** jobok: csak a jelölt adatkészletekre, mátrixban,
   hibaszigetelten; mindegyik csak a saját parquet + vintage fájlját
   commitolja. Első kiadások (first release) nem kerülnek be: csak a
   Statinfo részletes kockáiban megjelent adat számít. Havi teljes
   újralekérés (első hétfő) és revíziós szezononkénti újralekérés
   rögzíti a visszamenőleges revíziókat, mert a Statinfo nem verzióz.
3. **Missed-release** riasztás: ha egy várható időszak ablaka lejárt és
   az adat nem érkezett meg, dedupolt GitHub issue nyílik; sikeres
   frissítéskor automatikusan záródik. A dashboard végig az utolsó jó
   parquet-et szolgálja.

Helyi frissítés ugyanazzal a CLI-vel:

```bash
# Probe: van-e új időszak? (stdlib-only, telepítés nélkül is fut)
python3 scripts/update_dataset.py --dataset goods_monthly --probe

# Frissítés (uv sync után)
uv run --no-sync python scripts/update_dataset.py \
    --dataset goods_monthly --update --mode incremental \
    --summary-file /tmp/summary.json
```

Minden kshstatinfo-hívás `allow_unknown=True`-val fut: a dashboard
gyorsabban frissül, mint a csomag beépített taxonómiája, ezért új
tábla-/tagkódok nem akaszthatják meg a frissítést — az ismeretlen
kódok megmaradnak, naplózódnak, és a vintage rekordban
(`unknown_members`) is megjelennek.

## Tesztek

```bash
uv run --no-sync python -m pytest tests/ -q
```

## Megjegyzések a dashboard logikájához

- Aggregátumok (EU, V4, szomszédok, kontinensek, világ) a részletezett
  országadatokból számítódnak; ha a felhasználó egy aggregátumot és
  annak egy tagországát is kiválasztja, a dashboard az uniót veszi.
- Az időbontás határozza meg a választható időszakokat; szolgáltatások
  és a Teljes külkereskedelem adatkör csak negyedéves/éves bontásban érhető el, havi
  bontás csak termékeknél van. GDP %-ában csak negyedéves/éves nézetben.
  Bontásváltáskor finomabb bontásban a kezdő időszak az elejétől indul
  (évesről negyedévesre Q1-től, évesről havira januártól, negyedévesről
  havira a negyedév első hónapjától), a záró időszak a legfrissebb
  elérhető időszak lesz; durvább bontásban mindkét vég a kiválasztott
  időszakot tartalmazó negyedév/év lesz (a választható időszakokra
  korlátozva).
- Nem teljes záró időszaknál az alkalmazás figyelmeztet, és az év/év
  változást ugyanazon hónapok/negyedévek előző évi értékéhez viszonyítja.
- A termékbontás alapértelmezésben KN2-fejezeteket mutat; az áttekintő
  szint 26 kézzel kialakított fejezetcsoport. A szintválasztó csak a
  termékekre vonatkozik: szolgáltatásoknál mindig a 13 részletes
  EBOPS-kategória szerepel, a teljes külkereskedelem nézetben is.
- Halmozott oszlopdiagramok: Viridis-paletta, nagyság szerint csökkenő
  sorrend, a további kategóriákat összesítő „Egyéb” mindig a rúd végén,
  szürkével (#9E9E9E). Valódi kategória (pl. Egyéb üzleti
  szolgáltatások, Egyéb termékek) sosem szürke a neve miatt.
  A Lekérdezés oldal milliárd euróban, kerekítés nélkül mutat és
  exportál, részletes fejléccel és soronkénti pontos forrással.
- A memóriahasználat Streamlit Community korlátaihoz igazított: a
  termékforgalom sosem töltődik be teljes egészében pandasba, minden
  olvasás DuckDB-lekérdezés a parquet-en, aggregálással.
