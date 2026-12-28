"""Who wrote it, who published it, when? – reads the lines of a title page.

Title pages have followed the same pattern for centuries: the title in the
largest letters, "von" and the author, the edition, and at the foot place,
publisher and year. :func:`analyse` applies these rules to the lines the
browser recognised on a photo. No external service is involved.

``analyse(lines)`` takes ``[{'text', 'height', 'confidence'}]`` from top to
bottom and returns ``{attribute: {'value': str, 'lines': [indexes]}}`` with
attributes of :data:`lookup_providers.ATTRIBUTES`. The recognition misreads
letters, so every pattern works on a simplified spelling (see ``_plain``).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher, get_close_matches

from .text_match import clean_text, fold, similarity, telling_words

MAX_LINES = 80
MAX_LINE_LENGTH = 300


def _plain(text: str) -> str:
    """Lower case without accents: 'Göttingen,' -> 'gottingen,'."""
    text = unicodedata.normalize('NFD', text.lower().replace('ß', 'ss'))
    return ''.join(c for c in text if not unicodedata.combining(c))


# --- Vocabulary ----------------------------------------------------------------

_CITIES = '''Aachen Aarau Altenburg Altona Amsterdam Ansbach Antwerpen Arnstadt Augsburg Aurich
Baden-Baden Bamberg Barmen Basel Bautzen Bayreuth Berlin Bern Bielefeld Bonn Boston Brandenburg
Braunschweig Bremen Breslau Brünn Brüssel Budapest Budissin Chemnitz Chicago Chur Cincinnati Coburg
Colmar Cöln Cöthen Danzig Darmstadt Dessau Detmold Dorpat Dortmund Dresden Duisburg Düsseldorf
Edinburgh Eisenach Elberfeld Emden Erfurt Erlangen Essen Flensburg Florenz Frankfurt Frauenfeld Freiberg
Freiburg Freyburg Fürth Genf Gera Gießen Glogau Görlitz Gotha Göttingen Graz Greifswald Grimma
Gütersloh Halberstadt Halle Hamburg Hamm Hannover Heidelberg Heilbronn Helmstedt Helmstädt Hildburghausen
Hildesheim Hof Innsbruck Jena Karlsruhe Carlsruhe Kassel Cassel Kempten Kiel Klagenfurt Koblenz Coblenz
Köln Königsberg Konstanz Constanz Kopenhagen Köthen Krakau Kreuznach Kronstadt Lancaster Landshut Langensalza
Lausanne Leiden Leipzig Lemberg Lemgo Lindau Linz London Lübeck Ludwigsburg Lüneburg Luzern Magdeburg
Mailand Mainz Mannheim Marburg Meiningen Meissen Memmingen Merseburg Metz Milwaukee Minden Mitau Moskau
Mühlhausen München Münster Naumburg Neubrandenburg Neuwied Nordhausen Nördlingen Nürnberg Offenbach
Oldenburg Olmütz Osnabrück Oxford Paderborn Paris Passau Pesth Pest Petersburg Philadelphia Pirna Plauen
Posen Potsdam Prag Preßburg Quedlinburg Ravensburg Regensburg Reutlingen Reval Riga Rom Rostock Rotterdam
Rudolstadt Saarbrücken Salzburg Schaffhausen Schleswig Schwerin Solothurn Sondershausen Speyer Stade
Stettin Stralsund Straßburg Stuttgart Sulzbach Tübingen Trier Triest Ulm Utrecht Venedig Warschau
Weimar Wesel Wien Wiesbaden Wismar Wittenberg Wolfenbüttel Worms Würzburg Zeitz Zittau Zürich Zwickau
Cambridge Dublin Glasgow Philadelphia Baltimore Toronto Washington'''.split()
_CITY = {_plain(name): name for name in _CITIES} | {
    'wienn': 'Wien', 'zurch': 'Zürich', 'munster': 'Münster', 'new york': 'New York',
    'st. gallen': 'St. Gallen', 'st. petersburg': 'St. Petersburg', 'st. louis': 'St. Louis',
    'den haag': 'Den Haag', 'vienna': 'Wien'}
# "Frankfurt am Main", "Halle a. d. S.", "Freiburg im Breisgau"
_CITY_ADDITION = r'(?:\s+(?:am|an der|a\.?\s?/?\s?[mo]\.?|a\.?\s?d\.?|im|i\.?\s?/?\s?b[r.]*)\s*(?:main|mayn|oder|saale|breisgau|preisgan|[so]\.)?)?'

_FIRST_NAMES = frozenset('''adalbert adam adelbert adolf adolph agnes albert albrecht aldous alexander alfred
alois aloys amalie andreas anna annette anton antonie arnold arthur artur august auguste balthasar benedikt
benno bernard bernhard berthold bertha bettina bruno carl caroline charles charlotte christian christiane christine
christof christoph clara clemens conrad cornelius daniel david detlev dietrich dorothea eberhard edgar edmund eduard
edward egon elisabeth elise emanuel emil emma engelbert erich ernst erwin eugen eva felix ferdinand florian franz
frederick friederike friedr friedrich fritz gabriel georg george gerhard gerhart gertrud gottfried gotthilf gotthold
gottlieb gottlob guido gustav hans harald hedwig heinr heinrich heinz helene henriette henry herbert hermann hieronymus
hugo ida ignaz immanuel isaak jacob jakob james jeremias joachim joh johann johanna johannes john jonathan josef
joseph josua julie julius jurgen justinus justus karl kaspar caspar katharina klaus konrad kurt lazarus leo leonhard
leonh leopold levin lorenz louis louise ludwig ludw luise lukas lydia malwida margarete maria marie martin mary matthias
max maximilian melchior michael moritz moriz nathan nikolaus nicolaus norbert oskar oscar oswald otto ottilie paul paula
peter philipp rainer ralph reinhard reinhold ricarda richard robert roderich rosa rudolf rudolph ruth samuel sebastian
siegfried siegmund sigmund sigismund simon sophie stefan stephan theodor therese thomas thomasius tileman tobias ulrich
ursula valentin victor viktor vincenz volkmar walter walther werner wilhelm wilhelmine wilh william willibald willy
wolf wolfgang'''.split())

_NUMBER = (r'(?:erste|zwe[iy]te|dritte|vierte|funfte|sechste|siebente|siebte|achte|neunte|zehnte|elfte|eilfte|'
           r'zwolfte|[a-z]+zehnte|[a-z]+zigste|letzte|first|second|third|fourth|fifth|sixth|\d{1,3}\.?|[ivxl]+\.)[rsnm]?')
_EDITION = re.compile(
    rf'^(?:{_NUMBER}|neue|neueste|verbesserte|vermehrte|durchgesehene|wohlfeile|revised|new)\b.*'
    rf'\b(?:auf[li]a[gq]e|aufl|ausgabe|ausg|edition|tausend)\b|^\d+[.\s-]+.*\b(?:aufl|tausend)')
_VOLUME = re.compile(
    rf'^(?:{_NUMBER}\s*(?:und\s+\w+\s+)?(?:u?band|bd|t[hb]?e[il]+l|abt[hb]?eilung|lieferung|heft|buch|bandchen|jahrgang|half?te|volume)\b'
    r'|(?:band|t[hb]?eil|heft|jahrgang|lieferung|volume|vol\.?|bd\.?)\s+(?:[ivxl]+|\d+)\b)')
_BY = re.compile(r'^(?:v[o0ce][nxryu]|yon|ron|von herrn|vom verfasser|by|per|par|durch|verfasst von|verfasser|author)[.:]?$')
_BY_PREFIX = re.compile(r'^(?:von|by|verfasst von|dargestellt von|geschrieben von|written by)\s+(?=\S)', re.I)
_WORK_OF = re.compile(r'\b(?:dargestellt|verfasst|entworfen|bearbeitet|ausgearbeitet|gesammelt|geordnet|erklart|erlautert|'
                      r'beschrieben|erzahlt|zusammengestellt|written|vorgetragen|abgehandelt)(?:\s+(?:von|by))?[.:]?$')
_EDITOR = re.compile(r'\b(?:herausg\w*|heransg\w*|hrsg|hg|redigi?e?rt|edited|redaction|redaktion|editor|besorgt)\b')
_TRANSLATOR = re.compile(r'\b(?:[ub]+bersetzt|ubersetzung|ubertragen|verteutscht|verdeutscht|translated|nachgedichtet)\b'
                         r'|^aus dem \w+(?:schen|n)\b.*\bvon\b|^in[s\']* deutsche\b')
_CREDENTIAL = re.compile(
    r'\b(?:pro[fps]\w{0,4}ss?[eo]r\w*|prof\.|mit[gs]lied\w*|doctor|doktor|director|direktor|bibliothekar|custos|pastor|prediger|'
    r'pfarrer|lehrer|\w*rath|universitat|univerfitat|akademie|gymnasium|ritter|ordentl\w*|ausserordentl\w*|privatdocent|hofrath|'
    r'gesellschaft der|arzt)\b|^o\.\s?[oo0]?\.?\s?pro')
_EQUIPMENT = re.compile(r'^(?:mit|nebst|with)\s.*(?:abb[il]+dung|tafel|karte|kupfer|holzschnitt|figuren|illustration|portrait|'
                        r'bildnis|plan[e ]|steindruck|titelbild|privileg|freiheit|frey?heit|approbation|vorwort|vorrede|register)')
_PRINTER = re.compile(r'\b(?:ged[r]?ruckt|druck|drnck|printed|buchdruckerei|officin)\b')
_PUBLISHER = re.compile(
    r'\b(?:\w*ver[li]ag\w*|buchhandl\w*|\w*buchh\b|\w+buchhandlung\w*|\w*commission\w*|publish\w*|\w+presse?|press|'
    r'typographisch\w*|comptoir|industrie-?comptoir|gedruckt|druck|verein\w*|& (?:sohn|co|sons?|comp)\w*)\b'
    r'|^(?:be[iy]|bev|dey|ben)\s+(?:[a-z]\.?\s?){0,3}[a-z]{3,}')
_ADDRESS = re.compile(r'\b(?:strasse|street|str\.|no\.|nro\.|adresse|zweigniederlass\w*|unter den linden)\b')
_NOISE = re.compile(r'digiti[sz]ed|g[o0]+gle|loogle|internet archive|\blibrary\b|university.?of|ex libris|bibliotheca')
_CONNECTING = frozenset(  # a line ending or starting with one of these goes on
    'der die das des dem den ein eine einer eines und oder in im zu zum zur fur von vom nach uber unter durch an am auf '
    'aus bei beim mit seine seinen ihre ihrer ihren the of and a for in on to with u. sowie wie auch dessen deren sein'.split())
_SUBTITLE = re.compile(r'^(?:oder|nebst|enthaltend\w*|worin\w*|ein(?:e)?\s|roman\b|novelle|erzahlung|gedichte\b|vortrag|drama|\w+s drama|'
                       r'schauspiel|lustspiel|trauerspiel|beitrag|handbuch fur|auswahl|proben|verzeichni|einfuhrung|sammlung|zugleich|'
                       r'nachrichten|versuch|abriss|bis zum|bis zur|welche[mrns]?\b|quellen|in ihrem|in verbindung|unter mitwirkung|mit\s)')
_SERIES = re.compile(r'\b(?:bibliothek|sammlung|collection|series|library|classics|beitrage zur|monographien|schriften der)\b')

_ROMAN = re.compile(r'^m[mdclxvi]{3,}$')
_YEAR = re.compile(r'(?<![\d.])(1[4-9]\d\d|20[0-4]\d)(?!\d)')
# Titles before a name: "Dr. phil. W. Koner", "Geh. Reg.-Rat Dr. A. Miethe"
_NAME_TITLES = re.compile(
    r"^(?:(?:geh\w*\.?|reg\.?[-\s]?rat\w*|med\w*\.?[-\s]?rat\w*|hofrat\w*|d[*'°ra][.,]?|df\.|dr,|dk\.?|du\.|d\.(?=\s?(?:dr|[a-z]{3,}))|"
    r'prof\w*\.?|jur\.|phil\.|med\.|theol\.|hrn?\.?|herrn?|freiherrn?|weiland|weil\.|lic\.|mag\.|m\.(?=\s?[a-z]{4,})|sir|the late|den?|dem)\s*)+', re.I)
_PARTICLES = frozenset('von van de der den zu zur vom und u. & of la le du di y im'.split())


# --- Helpers -------------------------------------------------------------------

def _tidy(text: str) -> str:
    """Remove what the recognition adds around a text (stains, rules)."""
    text = re.sub(r'\s+([,.;:!?])', r'\1', text)
    text = re.sub(r'(?<=[a-zäöüß])\.(?=[A-ZÄÖÜ][a-zäöü])', '. ', text)
    text = re.sub(r'^[^\w„“"»(]+', '', text)
    return re.sub(r'[\s,;:/|*=~^_<>„»«\\–—-]+$', '', text).strip()


def _drop_stop(text: str) -> str:
    """'Geschichte der Kirche.' -> without the full stop; 'u. s. w.' keeps it."""
    return re.sub(r'(?<=\w{4})\.$', '', text)


def _normal_case(text: str, title: bool) -> str:
    """'GESCHICHTE DER RÖMISCHEN KIRCHE' -> 'Geschichte der römischen Kirche'."""
    letters = [c for c in text if c.isalpha()]
    whole = len(letters) >= 4 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)
    if not whole and not title:
        return text
    words = text.split()
    result = []
    for i, word in enumerate(words):
        plain = _plain(word.strip('.,;:()'))
        # Single capitalised lines between others: "Bayerische / SAGEN UND BRÄUCHE"
        if not whole and not (len(plain) > 2 and word.isupper() and not re.fullmatch(r'[ivxlcdm]+', plain)):
            result.append(word)
            continue
        small = plain in _CONNECTING if title else plain in _PARTICLES
        followed = title and i + 1 < len(words) and _plain(words[i + 1]) not in _CONNECTING
        adjective = followed and re.search(r'(?:isch|lich)e[nrsm]?$', plain) or (
            followed and i and _plain(words[i - 1]) in _CONNECTING
            and re.search(r'(?:ig|sam|bar|haft|er|st|t)e[nrsm]?$', plain))
        if i and (small or adjective):
            result.append(word.lower())
        elif re.fullmatch(r'(?:[^\W\d_]\.)+', word) or plain in ('ii', 'iii', 'iv', 'vi'):
            result.append(word)
        else:
            result.append(re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)?", lambda m: m.group(0).capitalize(), word))
    return ' '.join(result)


def _sentence(edition: str) -> str:
    """'ZWEITE UMGEARBEITETE AUFLAGE' -> 'Zweite umgearbeitete Auflage'."""
    if edition != edition.upper():
        return edition
    words = [w if re.search(r'^(?:auf|aus|abb|tau)', _plain(w)) else w.lower() for w in _normal_case(edition, title=True).split()]
    return words[0].capitalize() + ' ' + ' '.join(words[1:])


def _join(texts: list[str]) -> str:
    return clean_text('\n'.join(texts))


def _cities(text: str) -> list[tuple[int, int, str]]:
    """Places named in the line: ``(start, end, name as printed)``."""
    plain = _plain(text)
    if len(plain) != len(text):      # ß -> ss moved the positions
        text = text.replace('ß', 'ss')
        plain = _plain(text)
    if len(plain) != len(text):
        return []
    found = []
    for match in re.finditer(r"(?:st\. |new |den )?[a-z][a-z-]{2,}", plain):
        word = match.group(0)
        name = _CITY.get(word)
        if name is None and len(word) >= 6 and not match.start():
            close = get_close_matches(word, _CITY, n=1, cutoff=0.86)
            name = _CITY[close[0]] if close else None
        if name is None:
            continue
        addition = re.match(_CITY_ADDITION, plain[match.end():])
        end = match.end() + (addition.end() if addition else 0)
        extra = text[match.end():end].strip()
        extra = re.sub(r'(?i)preisgan', 'Breisgau', extra)
        if extra.isupper():
            extra = ' '.join(w.lower() if _plain(w) in ('am', 'an', 'der', 'im') else w.capitalize() for w in extra.split())
        found.append((match.start(), end, f'{name} {extra}'.strip()))
    return found


def _year(text: str, latest: int) -> int | None:
    """The last year in the line, also as "1 8 2 6", "I806" or MDCCCXXVI."""
    if re.search(r'\d{3}\s*[—–-]+\s*\d{3}', text):
        return None     # "1574 — 1623": the period the book is about
    compact = re.sub(r'(?<=\d)[ .](?=\d)', '', text) if re.fullmatch(r'[\d\s.,]+', text) else text
    compact = re.sub(r'(?<!\w)[IlJı](?=[5-9]\d\d\b)', '1', compact)
    years = [int(y) for y in _YEAR.findall(compact) if int(y) <= latest]
    if years:
        return years[-1]
    roman = re.sub(r'[\s.,]', '', _plain(text))
    if _ROMAN.match(roman):
        values = [{'m': 1000, 'd': 500, 'c': 100, 'l': 50, 'x': 10, 'v': 5, 'i': 1}[c] for c in roman]
        year = sum(-v if v < max(values[i + 1:], default=0) else v for i, v in enumerate(values))
        if 1450 <= year <= latest:
            return year
    return None


def _person(text: str) -> str:
    """The name in 'Dr. JOSEPH LANGEN, Professor in Bonn' – or ''."""
    text = _BY_PREFIX.sub('', _tidy(text))
    text = _NAME_TITLES.sub('', text)
    text = re.split(r',|;|\(|\bProf|\baus\b|\bin\b', text)[0]
    text = re.sub(r'\.(?=[^\W\d_]{3}|[A-ZÄÖÜ]\.)', '. ', _tidy(text))
    text = _drop_stop(_normal_case(text, title=False))
    words = text.split()
    if words and _plain(words[0]) not in _FIRST_NAMES and len(words[0]) >= 5 and len(words) > 1:
        close = get_close_matches(_plain(words[0]), _FIRST_NAMES, n=1, cutoff=0.82)     # "lOSEPH", "ammanuel"
        if close and not words[0].endswith('.'):
            words[0] = close[0].capitalize()
            text = ' '.join(words)
    names = [w for w in words if _plain(w) not in _PARTICLES]
    if not 1 <= len(names) <= 5 or len(words) > 8 or len(text) > 70 or re.search(r'\d', text):
        return ''
    if not any(len(re.sub(r'\W', '', w)) >= 3 for w in names):
        return ''
    if sum(w[0].isupper() for w in names) < len(names):
        return ''
    return text


def _sure_person(text: str) -> str:
    """A name that is recognisable without "von" before it."""
    name = _person(text)
    parts = re.split(r'[\s.]+', name)
    words = [_plain(p) for p in parts if p]
    if len(words) < 2 or any(w in _CONNECTING and w not in _PARTICLES for w in words):
        return ''
    initials = re.match(r'(?:[^\W\d_]\.\s?)+[^\W\d_]{3,}', name)
    return name if initials or words[0] in _FIRST_NAMES and len(words) <= 4 else ''


def _publisher_name(text: str) -> str:
    """'VERLAG VON MAX COHEN & SOHN (FR. COHEN)' -> 'Max Cohen & Sohn'."""
    text = re.sub(r'^\W*[©®€]\.?\s', 'S. ', text)      # a Fraktur S
    text = re.sub(r'\(.*$|[,;]\s*(?:\d|N[or]o?\.).*$|;.*$', '', _tidy(text))
    text = _YEAR.sub('', text)
    cities = _cities(text)
    if cities and cities[0][0] <= 1 and len(text) - cities[0][1] > 5:      # "Braunschweig. Verlag von …"
        text = text[cities[0][1]:].lstrip(' .,:;')
    text = re.sub(r"(?i)^(?:(?:herausgegeben|ged[r]?ruckt|druck|auf kosten|printed|im|in|kommissions-?|commissions-?)\s*(?:und|u\.|&|and)?\s*)?"
                  r"(?:(?:selbst)?verlage?|commission|eigenthum)?[.\s]*(?:\b(?:von|vom|der|des|bei|bey|bev|dey|ben|by|for|für|the)\b\s*)*"
                  r"(?:den\s+)?", '', text, count=1)
    # The place at the end: "im Insel-Verlag zu Leipzig", "Piper, München"
    for start, end, _name in reversed(_cities(text)):
        if start > 3 and not re.sub(r'[\s.,]', '', text[end:]):
            text = re.sub(r'(?i)[\s,]*(?:\b(?:in|zu)\b)?[\s,]*$', '', text[:start])
    text = _normal_case(_tidy(text), title=False)
    text = re.sub(r',\s*Verlag$|(?<=[Vv]erlag)e\b|(?<=\w{4})\.+$', '', text)
    text = re.sub(r"(?i)(sch)en(?=\s+\w*(?:buch|verlag|hof|universit|soc))", r'\1e', text)
    return _drop_stop(text)


# --- Analysis ------------------------------------------------------------------

class _Line:
    def __init__(self, index: int, raw: dict):
        self.index = index
        self.text = _tidy(clean_text(str(raw.get('text') or ''))[:MAX_LINE_LENGTH])
        # "v o n" and "H a n d b u c h": spaced words that were not closed up
        if re.fullmatch(r'(?:[^\W\d_] ){2,}[^\W\d_][.,]?', self.text):
            self.text = self.text.replace(' ', '')
        self.text = re.sub(r'(?<=[a-zäöüß]{2})(?=[A-ZÄÖÜ][a-zäöü]{2})', ' ', self.text)     # "DasBuchJesaia"
        self.plain = _plain(self.text).strip(' .,:;')
        self.height = _number(raw.get('height'))
        self.confidence = _number(raw.get('confidence'), 100)
        letters = re.findall(r'[^\W\d_]{2,}', self.text)
        self.letters = sum(map(len, letters))
        self.cities = _cities(self.text)

    def usable(self) -> bool:
        if _NOISE.search(self.plain):
            return False
        if re.search(r'\d{4}', self.text) or self.cities or _year(self.text, 2100):
            return self.confidence >= 30
        if self.plain in _CONNECTING or _BY.match(self.plain):
            return self.confidence >= (40 if _BY.match(self.plain) else 80 if len(self.plain) < 3 else 60)
        dense = self.letters >= 0.5 * len(self.text.replace(' ', ''))
        least = 30 if self.letters >= 12 else 55 if self.letters >= 4 else 85
        return dense and self.letters >= 2 and self.confidence >= least


def _number(value, default: float = 0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if 0 <= number < 100000 else default


def analyse(raw_lines, *, latest_year: int | None = None) -> dict:
    latest = latest_year or date.today().year + 1
    lines = [_Line(i, raw) for i, raw in enumerate(raw_lines[:MAX_LINES]) if isinstance(raw, dict)]
    lines = [line for line in lines if line.text and line.usable()]
    result: dict = {}

    def put(attribute: str, value: str, used: list[_Line]) -> None:
        if value and attribute not in result:
            result[attribute] = {'value': value, 'lines': [line.index for line in used]}

    if not lines:
        return result
    foot = _imprint(lines, latest, put)
    body = lines[:foot]
    persons = _persons(body, put)
    _title(body, persons, put)
    return result


def _imprint(lines: list[_Line], latest: int, put) -> int:
    """Place, publisher and year at the foot; returns where the foot starts."""
    count = len(lines)
    start = count
    # The foot begins with the first line of the lower part that names a place
    # or a publisher and is followed by nothing but such lines.
    for i in range(count - 1, max(0, count // 3) - 1, -1):
        line = lines[i]
        words = len(line.text.split())
        place = line.cities and line.cities[0][0] <= 3 and words <= 6 and not _CREDENTIAL.search(line.plain)
        firm = _PUBLISHER.search(line.plain) and not _EDITOR.search(line.plain) and not _CREDENTIAL.search(line.plain) \
            and not _BY_PREFIX.match(line.plain) and words <= 12
        if place or firm:
            if i and _BY.match(lines[i - 1].plain):
                break       # "von / Karl Verlag"
            start = i
        elif _EDITION.search(line.plain) or _VOLUME.search(line.plain) or _EQUIPMENT.search(line.plain) or _BY.match(line.plain):
            if start < count:
                break
        elif start < count and i < start - 3:
            break
    foot = lines[start:]

    # The year stands alone or after the place; the lowest one counts.
    years = [(line, _year(line.text, latest)) for line in lines[max(0, start - 3):]] if foot else \
        [(line, _year(line.text, latest)) for line in lines[count // 2:] if len(line.text) <= 14]
    if any(year and line in foot for line, year in years):
        years = [entry for entry in years if entry[0] in foot]
    years = [(line, year) for line, year in years if year and not _EDITION.search(line.plain)]
    alone = [entry for entry in years if len(entry[0].text) <= 12]
    if years:
        line, year = (alone or years)[-1]
        put('year', str(year), [line])
        if start == count:
            start = lines.index(line)
    if not foot:
        return start

    for line in foot:
        if not line.cities or _ADDRESS.search(line.plain):
            continue
        first = line.cities[0]
        names = [first[2]]
        for previous, city in zip(line.cities, line.cities[1:]):
            between = _plain(line.text.replace('ß', 'ss')[previous[1]:city[0]]).strip(' .,;:&')
            if between in ('und', 'u', '', 'and', '-'):
                names.append(city[2])
        put('place', ' und '.join(names) if len(names) == 2 else ', '.join(names), [line])
        break

    def only_place(line):
        rest = line.text[line.cities[-1][1]:] if line.cities and line.cities[0][0] <= 3 else line.text
        return len(re.findall(r'[^\W\d_]', rest)) < 5

    firms = [line for line in foot if not only_place(line) and 'eigent' not in line.plain
             and (_PUBLISHER.search(line.plain) or _EDITOR.search(line.plain))]
    best = [line for line in firms if not _PRINTER.search(line.plain) or 'verlag' in line.plain] or firms
    if not best:   # "Christian Kaiser" below the place
        best = [line for line in foot if not only_place(line) and not _ADDRESS.search(line.plain)
                and 'eigent' not in line.plain and line.letters >= 5 and not _EDITION.search(line.plain) and line.confidence >= 60]
    for line in best:
        name = _publisher_name(line.text)
        if len(re.findall(r'[^\W\d_]', name)) >= 3:
            put('publisher', name, [line])
            break
    return start


def _name_after(body: list[_Line], i: int) -> tuple[str, list[_Line]]:
    """The name that follows a "von" or "herausgegeben von" in line ``i``."""
    inline = re.search(r'(?i)\b(?:von|by)\s+(.+)$', body[i].text)
    if inline and not _plain(inline.group(1)) in _CONNECTING:
        name = _person(inline.group(1))
        if name:
            return name, [body[i]]
    for line in body[i + 1:i + 4]:
        if _BY.match(line.plain) or line.plain in _CONNECTING:
            continue
        name = _person(line.text)
        if name and not _VOLUME.search(line.plain) and not _EDITION.search(line.plain):
            return name, [line]
        if line.letters > 10:
            break
    return '', []


def _persons(body: list[_Line], put) -> list[tuple[int, str]]:
    """Author, editor, translator. Returns ``(position, role)`` of the lines
    where the title cannot go on."""
    marks: list[tuple[int, str]] = []
    appendix = False       # "Nebst einem Anhang … von …" names someone else
    done_until = -1
    for i, line in enumerate(body):
        if i <= done_until:
            continue
        if re.match(r'(?:nebst|mit) (?:einem|einer) (?:anhang|vorwort|vorrede|einleitung|nach)', line.plain) and marks:
            appendix = True
        role = None
        if _EDITOR.search(line.plain):
            role = 'editor'
        elif _TRANSLATOR.search(line.plain):
            # "Übersetzt und erklärt von" is the work of a commentator.
            role = 'authors' if re.search(r'erklart|erlautert|bearbeitet', line.plain) else 'translator'
        elif _BY.match(line.plain) or _WORK_OF.search(line.plain):
            role = 'authors'
        elif _BY_PREFIX.match(line.text) and _sure_person(line.text):
            role = 'authors'
        if role is None:
            continue
        # "Herausgegeben / von / Karl Müllenhoff"
        name, used = _name_after(body, i)
        if not name:
            if role != 'authors':
                marks.append((i, role))
            continue
        marks.append((i, role))
        done_until = body.index(used[0])
        if role == 'translator' or appendix:
            continue
        put(role, name, used)

    if not any(role == 'authors' for _i, role in marks):
        # The name stands above or below the title without "von".
        for i, line in enumerate(body):
            if any(used <= i for used, _role in marks):
                break
            name = _sure_person(line.text)
            if name and not _SUBTITLE.match(line.plain):
                following = body[i + 1].plain.split()[:1] if i + 1 < len(body) else []
                if not i and re.search(r'[a-z]{4,}s$', name) and name.split()[-1].lower() not in _FIRST_NAMES \
                        and following and following[0] not in _CONNECTING:
                    name = name[:-1]        # "Paul Flemings / Lateinische Gedichte"
                put('authors', name, [line])
                marks.append((i, 'authors'))
                break
    return sorted(marks)


def _title(body: list[_Line], persons: list[tuple[int, str]], put) -> None:
    edition = next((line for line in body if _EDITION.search(line.plain)), None)
    if edition:
        text = edition.text
        put('edition', _drop_stop(_sentence(text)), [edition])
    volume = next((line for line in body if _VOLUME.search(line.plain)), None)
    if volume:
        text = re.sub(r'(?i)\bübt?and\b', 'Band', volume.text)       # Fraktur B
        put('volume', _drop_stop(_normal_case(text, title=True)), [volume])

    ends = {i for i, _role in persons}
    named = set()
    for i, _role in persons:           # the names themselves are no title
        named.update(range(i, min(len(body), i + 1)))
    blocks: list[list[_Line]] = [[]]
    after_author = False
    skip = 0
    for i, line in enumerate(body):
        stop = i in ends or _EDITION.search(line.plain) or _VOLUME.search(line.plain) or _EQUIPMENT.search(line.plain) \
            or _BY.match(line.plain) or _WORK_OF.search(line.plain)
        if stop:
            if blocks[-1]:
                blocks.append([])
            skip = 3 if i in ends and _name_after(body, i)[0] and (_BY.match(line.plain) or _EDITOR.search(line.plain)
                                                                or _TRANSLATOR.search(line.plain) or _WORK_OF.search(line.plain)) else 0
            if (i, 'authors') in persons and any(blocks[:-1]):
                after_author = True
            continue
        if after_author:
            break
        if line.letters < 2:
            continue
        if skip and (_person(line.text) or _CREDENTIAL.search(line.plain)):
            skip -= 1
            continue
        skip = 0
        if _CREDENTIAL.search(line.plain) and (not blocks[-1] or i - 1 in ends):
            continue
        blocks[-1].append(line)
    blocks = [b for b in blocks if sum(line.letters for line in b) >= 4]
    if not blocks:
        return
    # A series comes first: "Handkommentar …, herausgegeben von …" – the title
    # is the block right before the author.
    author_at = next((i for i, role in persons if role == 'authors'), None)
    block = blocks[0]
    if author_at is not None and len(blocks) > 1 and author_at > body.index(blocks[1][-1]):
        block = [b for b in blocks if body.index(b[-1]) < author_at][-1]
        if max(line.height for line in block) < 0.4 * max(line.height for b in blocks for line in b):
            block = blocks[0]
    if len(block) > 1 and _SERIES.search(block[0].plain) and block[0].plain.split()[-1] not in _CONNECTING \
            and block[1].plain.split()[0] not in _CONNECTING:
        block = block[1:]

    main, rest = _split_title(block)
    texts = [line.text for line in main]
    for i, following in enumerate(main[1:]):      # "Geschichte. / des / …"
        if following.plain.split()[:1] and following.plain.split()[0] in _CONNECTING:
            texts[i] = texts[i].rstrip('.')
    title = _tidy(_join(texts))
    if author_at is not None:      # "… Erfindungen von / Samuel Thomson"
        title = re.sub(r'\s(?:von|by)$', '', title)
    title = _drop_stop(_normal_case(title, title=True))
    if title[:1].islower():
        title = title[0].upper() + title[1:]
    put('title', title[:250], main)
    if rest:
        put('subtitle', _drop_stop(_normal_case(_tidy(_join([line.text for line in rest])), title=True))[:400], rest)


def _split_title(block: list[_Line]) -> tuple[list[_Line], list[_Line]]:
    """Main title and the rest: the title goes on while the sentence does."""
    biggest = max(range(len(block)), key=lambda i: block[i].height * min(1, block[i].letters / 4)
                  * (1 if block[i].confidence >= 60 else 0.3))
    # Remains of stamps above the title
    first = 0
    while first < biggest and block[first].confidence < 60 and block[first].letters < 8:
        first += 1
    end = biggest
    for i in range(first, len(block) - 1):
        line, following = block[i], block[i + 1]
        last_word = line.plain.split()[-1] if line.plain.split() else ''
        first_word = following.plain.split()[0] if following.plain.split() else ''
        if i < biggest and not (_SUBTITLE.match(following.plain) and line.height > 0.8 * block[biggest].height):
            continue
        goes_on = last_word in _CONNECTING or line.text.endswith('-') or (
            first_word in _CONNECTING and not _SUBTITLE.match(following.plain)) or (
            following.height >= 0.8 * line.height and not _SUBTITLE.match(following.plain)
            and not line.text.endswith(('.', ';')))
        length = sum(len(entry.text) + 1 for entry in block[first:i + 2])
        end = i
        if not goes_on or length > 170:
            break
        end = i + 1
    return block[first:end + 1], block[end + 1:]


# --- Comparison with library catalogues ----------------------------------------

def surname_of(name: str) -> str:
    """'Joh. Fried. Blumenbach' -> 'Blumenbach'."""
    words = re.findall(r'[^\W\d_]{3,}(?:-[^\W\d_]+)*', name.split(',')[0])
    return words[-1] if words else ''


def _alike(a: str, b: str) -> float:
    """How far two texts are the same, whatever their spelling (0…1)."""
    keys = [' '.join(fold(w) for w in re.findall(r'\w+', clean_text(text))) for text in (a, b)]
    return SequenceMatcher(None, *keys, autojunk=False).ratio() if all(keys) else 0.0


def _same_surname(a: str, b: str) -> float:
    """'Hammer' and 'Hammer-Purgstall' are the same person."""
    return max(_alike(x, y) for x in {a, *a.split('-')} for y in {b, *b.split('-')} if len(x) > 2 and len(y) > 2) \
        if len(a) > 2 and len(b) > 2 else 0.0


def _same_work(facts: dict, page_text: str, record: dict) -> str:
    """'sure', 'likely' (the author is only mentioned on the page) or ''."""
    title = facts['title']['value'] if 'title' in facts else ''
    record_title = str(record.get('title') or '')
    names = [surname_of(name) for key in ('authors', 'editor') for name in str(record.get(key) or '').split(', ')]
    names = [n for n in names if n]
    if not title or not names:
        return ''
    likeness = max(_alike(title, record_title), _alike(title, _main_title(record)), similarity(title, record_title))
    known = [surname_of(facts[key]['value']) for key in ('authors', 'editor') if key in facts]
    if any(_same_surname(name, other) >= 0.8 for name in names for other in known):
        return 'sure' if likeness >= 0.7 else ''
    # "Goethes Gedichte": the author is named somewhere else on the page.
    on_page = any(fold(word).startswith(fold(name)) for name in names if len(name) >= 5
                  for word in re.findall(r'[^\W\d_]{5,}', page_text))
    return 'likely' if on_page and likeness >= 0.8 else ''


def _main_title(record: dict) -> str:
    """The title without its author, subtitle and volume."""
    title = re.split(r'\s+/\s+|\. (?=[A-ZÄÖÜ])| : | ; ', str(record.get('title') or ''))[0]
    return _without_names(title, record)


def _without_names(title: str, record: dict) -> str:
    names = [re.escape(surname_of(n)) for n in str(record.get('authors') or '').split(', ') if surname_of(n)]
    title = re.split(r'(?i)\s(?:von|durch|by)\s(?=(?:\S+\s){0,4}?(?:' + '|'.join(names or ['$^']) + r'))', title)[0]
    title = re.sub(r'(?i)[\s,.;]+(?:' + _NUMBER + r')\s+(?:band|t[h]?eil)\W*$', '', title)
    return title.strip(' =/:;,.-–')


def compare(facts: dict, page_text: str, records: list[dict], oldest: list[dict]) -> dict:
    """Correct and complete the facts read on the page with catalogue records
    of the same work. What stands on the page wins; the catalogue corrects
    misread letters and adds what the page does not say.

    Returns the facts with ``source`` ("page" or "catalogue") and, for
    corrected values, ``read`` (what was recognised).
    """
    result = {key: {**fact, 'source': 'page'} for key, fact in facts.items()}
    judged = [(r, _same_work(facts, page_text, r)) for r in [*records, *oldest]]
    same = [r for r, verdict in judged if verdict == 'sure']
    sure = bool(same)
    same = same or [r for r, verdict in judged if verdict]
    if not same:
        return result

    def value(key: str) -> str:
        return facts[key]['value'] if key in facts else ''

    def use(key: str, new, corrected: bool = False) -> None:
        if new in (None, '') or str(new) == value(key):
            return
        entry = {'value': str(new), 'lines': facts.get(key, {}).get('lines', []), 'source': 'catalogue'}
        if corrected:
            entry['read'] = value(key)
        result[key] = entry

    # Title: the record spelled most like the page.
    if sure:
        candidates = [text for r in same for text in (_main_title(r), _without_names(str(r['title']), r)) if text]
        best = max(candidates, key=lambda text: _alike(text, value('title')), default='')
        if _alike(best, value('title')) < 0.8:
            # Part of the title was not recognised as such, but is on the page.
            words = {fold(w) for w in re.findall(r'\w{4,}', clean_text(page_text))}

            def on_page(text):
                wanted = [fold(w) for w in re.findall(r'\w{4,}', text)]
                found = sum(w in words or bool(get_close_matches(w, words, 1, 0.8)) for w in wanted)
                return len(wanted) > 1 and found >= 0.8 * len(wanted)
            best = max((text for text in candidates if len(text) <= 200 and on_page(text)), key=len, default='')
        if best and _alike(best, value('title')) < 1:
            use('title', best[:250], corrected=True)

    # Author: the full name instead of "B. Langenbeck", spelled as on the page.
    year = value('year')
    read = value('authors')
    page_words = {fold(w) for w in re.findall(r'[^\W\d_]{3,}', clean_text(page_text))}
    names = []
    for r in same:
        for name in str(r.get('authors') or '').split(', '):
            surname = surname_of(name)
            if read:
                fits = _same_surname(surname, surname_of(read)) >= 0.75 and fold(name)[:1] == fold(read)[:1]
            else:     # not the editor, and not someone of another edition
                fits = _same_surname(surname, surname_of(value('editor'))) < 0.75 and (
                    any(w.startswith(fold(surname)) for w in page_words) or bool(year) and str(r.get('year')) == year)
            if surname and fits:
                names.append(name)
    if names:
        reference = surname_of(read)
        use('authors', max(set(names), key=lambda n: (
            round(_same_surname(surname_of(n), reference), 1) if read else 0, names.count(n), len(n))), corrected=bool(read))
    if not sure:
        return result

    # The very edition: same year.
    edition = [r for r in same if year and str(r.get('year') or '') == year]
    for key in ('place', 'publisher', 'edition'):
        found = [str(r[key]) for r in edition if r.get(key) and 'nicht ermittel' not in str(r[key])]
        if key == 'publisher':
            found = [name for name in map(_publisher_name, found) if name]
        if found and not value(key):
            use(key, max(set(found), key=found.count))
        elif found and key == 'publisher':
            close = max(found, key=lambda name: _alike(name, value(key)))
            if 0.9 <= _alike(close, value(key)) < 1:
                use(key, close, corrected=True)
    if 'volume' not in facts:
        # Reprints often carry the year of the original: no ISBN before 1965.
        for key in ('pages', 'categories', 'description', *(('isbn',) if year and int(year) >= 1965 else ())):
            use(key, next((r[key] for r in edition if r.get(key)), None))
    use('language', next((r['language'] for r in same if r.get('language')), None))

    # First published: the oldest edition any catalogue knows. A later edition
    # whose first edition no catalogue has gets no suggestion.
    title = result['title']['value']
    years = sorted(int(r['year']) for r in same if _alike(_main_title(r), title) >= 0.8 and str(r.get('year') or '').isdigit()
                   and int(r['year']) >= max(1450, int(r.get('author_born') or 0) + 14))
    if len(years) > 2 and years[1] - years[0] > 50:
        years.pop(0)        # one record far off the others: a typing error
    if years and (not year or years[0] <= int(year)):
        first = years[0]
        later = _EDITION.search(_plain(value('edition'))) and not re.match(r'erste|first|1\.', _plain(value('edition')))
        if not (later and str(first) == year):
            use('first_year', first)
    return result


# --- Fields of a collection ----------------------------------------------------

# Attributes shown for a title page, in this order.
SHOWN = ('title', 'subtitle', 'authors', 'editor', 'publisher', 'place', 'year', 'first_year', 'edition',
         'volume', 'pages', 'language', 'isbn', 'categories', 'description')
# Labels of fields that nobody mapped to an attribute, in simplified spelling.
_LABELS = {
    'title': 'titel buchtitel title name', 'subtitle': 'untertitel subtitle',
    'authors': 'autor autoren autorin verfasser verfasserin author authors',
    'editor': 'herausgeber herausgeberin hrsg editor', 'publisher': 'verlag verleger publisher',
    'place': 'erscheinungsort verlagsort druckort publikationsort', 'year': 'erscheinungsjahr jahr druckjahr year',
    'first_year': 'ersterscheinungsjahr ersterscheinung erstausgabe erstauflage', 'edition': 'auflage ausgabe edition',
    'volume': 'band bandnummer volume', 'pages': 'seitenzahl seiten pages', 'language': 'sprache language',
}
# What a click on "create fields" adds when the collection has no such field.
CREATABLE = ('authors', 'editor', 'publisher', 'place', 'year', 'first_year', 'edition', 'volume')
_FILLABLE = ('text', 'textarea', 'number', 'year', 'isbn', 'barcode')


def fields_for(definitions) -> dict:
    """``{attribute: field}``: by the field's mapping, otherwise by its label."""
    from .rendering import LOCATION_KEYS     # "Ort" is where the item is kept
    usable = [fd for fd in definitions if fd.field_type in _FILLABLE]
    result: dict = {}
    for fd in usable:
        attribute = (fd.config or {}).get('lookup_attribute')
        if attribute in SHOWN:
            result.setdefault(attribute, fd)
    for fd in usable:
        if (fd.config or {}).get('lookup_attribute') or fd.key in LOCATION_KEYS:
            continue
        words = re.findall(r'[a-z]+', _plain(re.sub(r'\(.*?\)', '', str(fd.label))))
        for attribute, labels in _LABELS.items():
            if attribute not in result and any(word in labels.split() for word in words):
                result[attribute] = fd
                break
    return result
