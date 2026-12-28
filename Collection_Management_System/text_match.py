"""Tolerant text matching for titles read from photos and old spellings.

Text recognised on a title page is rarely what a catalogue (or the user's own
collection) contains letter by letter: old prints use ``ſ`` and ``uͤ``, spell
"Theil" or "Cultur", and the recognition itself misreads single letters.

* :func:`clean_text`     – modern letters, joined line-break hyphenation
* :func:`query_variants` – the query strings to try in external databases
* :func:`similarity`     – 0…1, how well a query describes a record
* :func:`rank_similar`   – the best matching records, best first
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Letters of old prints and their modern form. The combining small "e" above a
# vowel is the predecessor of the umlaut dots.
_HISTORIC = str.maketrans({
    'ſ': 's', 'ꝛ': 'r', 'ꝑ': 'p', '⸗': '-', '\u00ad': '-', '\u200e': '', '\u200f': '', '\u0364': '\u0308',
    'ﬀ': 'ff', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬃ': 'ffi', 'ﬄ': 'ffl', 'ﬅ': 'st', 'ﬆ': 'st',
})
# "Kir⸗ / che" at a line end; "Kirchen- und …" keeps its hyphen.
_LINE_HYPHEN = re.compile(r'(\w)-[ \t]*\n[ \t]*(?!(?:und|oder|u)\b)(\w)')
_WORD = re.compile(r'[^\W_]+')

# Words that say nothing about a book – including the phrases of title pages.
_STOPWORDS = frozenset(
    'der die das des dem den ein eine einer eines einem einen und oder von vom zu zum zur '
    'im in ins an am auf aus bei beim mit nach für über unter durch als wie auch nebst '
    'dr prof verf verfasser hrsg herausgegeben bearbeitet verlag druck band bd theil teil '
    'auflage aufl verbesserte vermehrte the a an of and or by for to with de la le les du et '
    'der dritte erste erster zweite zweiter sr '
    'from his their which into upon being les des aux avec dans sur pour par une chez cum quae qui sive seu '
    'для изъ или его при что подъ надъ отъ '
    'του της των και τον την απο μετα περι εις προς '
    'של על עם את'.split())

# Spellings before the reforms of 1876/1901 -> today. Only patterns that are
# safe inside other words; "th" stays in Goethe, Theologie, Mathematik, ….
_MODERN_SPELLING = [(re.compile(pattern, re.IGNORECASE), modern) for pattern, modern in [
    (r'(?<=t)h(?=eil|ier(?!r)|ür(?!ing)|or\b|ore\b|al\b|äler|alern|at\b|aten\b|hum|um\b|ums\b|um[es]|üm|un\b|räne|au\b|ee\b)', ''),
    (r'(?<=\b[rnwm][oaeu]t)h(?!em)', ''), (r'(?<=\bw[ei]rt)h', ''), (r'(?<=l[uü]t)h(?!er)', ''),
    (r'(?<=[a-zäöü])niß\b', 'nis'), (r'\bsey(?=n|\b)', 'sei'), (r'\b(b|fr|dr|zw)ey', r'\1ei'),
    (r'(?<=[bcdfghklmnprstvwxz])ey(?=en\b|\b)', 'ei'),
    (r'(?<=[a-zäöü]{3})iren\b', 'ieren'), (r'\bgieb', 'gib'),
    (r'\bc(?=entr|irk|iv)', 'z'), 
    (r'\bc(?=ultur|lass|lavier|olon|om[mp]|on[cfgstv]|orresp|athol|anton|apit|atal|rit|redit)', 'k'), (r'(?<=[a-z])ct', 'kt'),
]]


_CYRILLIC = re.compile('[а-яё]', re.IGNORECASE)
# Letters abolished by the Russian spelling reform of 1918
_REFORMED = str.maketrans('ѣіѳѵѢІѲѴ', 'еифиЕИФИ')


def clean_text(text: str) -> str:
    """Modern letters and single spaces; the spelling itself stays as it is."""
    text = unicodedata.normalize('NFC', (text or '').translate(_HISTORIC))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = _LINE_HYPHEN.sub(lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), text)
    return ' '.join(text.split())


def modernise(text: str) -> str:
    """'Alterthümer der Cultur' -> 'Altertümer der Kultur', 'исторія' -> 'история'."""
    if _CYRILLIC.search(text):
        text = re.sub(r'(?<=\w)ъ\b', '', text.translate(_REFORMED), flags=re.IGNORECASE)
    def word(match):
        result = match.group(0)
        for pattern, modern in _MODERN_SPELLING:
            result = pattern.sub(modern, result)
        return result.capitalize() if match.group(0)[0].isupper() and not match.group(0).isupper() else result
    return _WORD.sub(word, text)


def _significant(text: str) -> list[str]:
    """The words worth searching for, in order and without repetitions."""
    words = list(dict.fromkeys(_WORD.findall(text)))
    useful = [w for w in words if len(w) > 2 and w.lower() not in _STOPWORDS]
    return useful or words


def telling_words(text: str, limit: int = 3) -> list[str]:
    """The words that identify a title best, the best one first."""
    words = [w for w in _significant(clean_text(text)) if len(w) > 3 and not w.isdigit()]
    return sorted(words, key=lambda w: (fold(w) in _GENERIC, -len(w)))[:limit]


def query_variants(query: str, limit: int = 6) -> list[str]:
    """Search strings for databases that want *every* word to match.

    The first one is the query itself; the following ones get more tolerant:
    significant words only, today's spelling, and finally pairs of the most
    distinctive words, so that a single misread word cannot spoil the search.
    """
    text = clean_text(query)
    words = _significant(text)
    variants = [text, ' '.join(words[:6]), modernise(' '.join(words[:6]))]
    telling = [w for w in words[:8] if not w.isdigit() and fold(w) not in _GENERIC]
    if len(telling) > 2:
        a, b, c = sorted(telling, key=len, reverse=True)[:3]
        variants += [f'{a} {b}', f'{a} {c}', f'{b} {c}']
    elif len(telling) == 2 and len(words) > 2:
        variants += [' '.join(w for w in words[:6] if w != dropped) for dropped in telling]
    return [v for v in dict.fromkeys(variants) if v][:limit]


# --- Similarity ----------------------------------------------------------------

_FOLDS = [(re.compile(pattern), replacement) for pattern, replacement in [
    ('ae|ä', 'a'), ('oe|ö', 'o'), ('ue|ü', 'u'), ('ß', 's'), ('th', 't'), ('ph', 'f'),
    ('dt', 't'), ('ck|c(?![eih])', 'k'), ('c(?=[ei])|tz', 'z'), ('ie|y|j', 'i'),
    (r'(.)\1', r'\1'),
]]


_LATIN_LETTERS = str.maketrans(dict(zip('абвгдеёжзийклмнопрстуфхцчшщыэюяѣіѳѵьъ', (
    'a b v g d e e z z i i k l m n o p r s t u f ch z c s sc i e iu ia e i f i').split() + ['', ''])) | dict(zip(
        'αβγδεζηθικλμνξοπρσςτυφχψω', 'a b g d e z e t i k l m n x o p r s s t y f ch ps o'.split())))


def _latin_letters(word: str) -> str:
    """'исторія' -> 'istoriia', 'ἱστορία' -> 'istoria'."""
    if not any('\u0370' <= c <= '\u052f' or '\u1f00' <= c <= '\u1fff' for c in word):
        return word
    plain = ''.join(c for c in unicodedata.normalize('NFD', word) if not unicodedata.combining(c))
    return plain.replace('ου', 'u').translate(_LATIN_LETTERS)


def name_forms(surname: str) -> list[str]:
    """A surname and what it may be in the nominative: Russian, Greek and Latin
    title pages say "of N. N.": 'Пыпина' -> 'Пыпин', 'Cari' -> 'Carus'."""
    forms = [surname]
    for ending, nominatives in (
            ('(?<=[оеиы]в)а|(?<=[иы]н)а|(?<=[бвгджзклмнпрстфхцчшщ])а', ['']), ('[оая]го', ['ий', 'ой', 'ый']), ('(?<=[лрн])я', ['ь', 'й']),
            ('ου', ['οσ', 'ησ']), ('(?<=[a-z]{3}[^aeiou])i', ['us']), ('(?<=[a-z]{3})ii', ['ius'])):
        match = re.search(rf'(?:{ending})$', surname.lower())
        if match:
            stem = surname[:match.start()]
            forms += [stem + (e.upper() if surname.isupper() else e).replace('σ', 'ς') for e in nominatives]
            break
    return forms


def fold(word: str) -> str:
    """Key under which spelling variants of a word are the same – also the
    transcription of Cyrillic and Greek letters that catalogues use."""
    word = clean_text(word).lower()
    if not word.isascii():
        word = _latin_letters(word)
    for pattern, replacement in _FOLDS:
        word = pattern.sub(replacement, word)
    return ''.join(c for c in unicodedata.normalize('NFD', word) if not unicodedata.combining(c))


# Words many books share: they are searched for, but identify nothing alone.
_GENERIC = frozenset(fold(w) for w in (
    'geschichte gedichte handbuch lehrbuch werke schriften roman erzählungen novellen '
    'allgemeine allgemeinen neue neuen kleine grosse sämtliche gesammelte ausgewählte '
    'deutsche deutschen history handbook poems works collected complete stories '
    'karl friedrich wilhelm heinrich ludwig johann johannes georg august franz joseph josef '
    'hans otto paul peter christian gottlieb ernst eduard hermann anton adolf theodor '
    'john william george james charles henry thomas robert '
    'histoire œuvres oeuvres nouvelle opera omnia libri история истории сочинения полное собрание ιστορια βιβλιον ספר').split())


def _folded_words(text: str) -> list[str]:
    return list(dict.fromkeys(fold(w) for w in _significant(clean_text(text))))


def _word_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    short, long = sorted((a, b), key=len)
    if len(short) < 4 or a.isdigit() or b.isdigit():
        return 0.0
    if long.startswith(short) and len(short) >= 5:
        return 0.85
    if len(long) - len(short) > 2 or len(set(a) & set(b)) < 0.6 * len(set(short)):
        return 0.0
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return ratio if ratio >= 0.8 else 0.0


def _weights(words: list[str]) -> list[float]:
    """Long words identify a book better than short ones, and half of all old
    books are a "Geschichte" or a "Handbuch" of something."""
    return [min(len(w), 10) * (0.4 if w in _GENERIC else 1) for w in words]


class _Query:
    """A folded query that remembers its word comparisons."""

    def __init__(self, text: str):
        self.words = _folded_words(text)
        self.weights = _weights(self.words)
        self._row_cache: dict[str, list[float]] = {}

    def _row(self, word: str) -> list[float]:
        if word not in self._row_cache:
            self._row_cache[word] = [_word_similarity(q, word) for q in self.words]
        return self._row_cache[word]

    def score(self, title: str, text: str = '') -> float:
        """The better of: share of the query found in the record, and share of
        the record's title found in the query (title pages say far more than
        the title that was once typed in)."""
        if not self.words:
            return 0.0
        title_words = _folded_words(title)
        rows = [self._row(w) for w in dict.fromkeys(title_words + _folded_words(text))]
        best = [max(column) for column in zip(*rows)] if rows else [0.0]
        in_record = sum(w * b for w, b in zip(self.weights, best)) / sum(self.weights)

        title_weights = _weights(title_words)
        total = sum(title_weights)
        in_query = (sum(w * max(self._row(t)) for w, t in zip(title_weights, title_words)) / total
                    if total else 0.0)
        if len(title_words) == 1:  # a title of one word is weak evidence
            in_query *= 0.4 if title_words[0] in _GENERIC else 0.7
        return max(in_record, in_query * 0.95)


def similarity(query: str, title: str, text: str = '') -> float:
    return _Query(query).score(title, text)


def rank_similar(query: str, records, *, threshold: float = 0.65, limit: int = 20) -> list:
    """``records`` yields ``(key, title, further text)``; returns the keys of
    the similar ones, best first."""
    matcher = _Query(query)
    scored = []
    for key, title, text in records:
        score = matcher.score(title, text)
        if score >= threshold:
            scored.append((score, key))
    scored.sort(key=lambda entry: -entry[0])
    return [key for _score, key in scored[:limit]]
