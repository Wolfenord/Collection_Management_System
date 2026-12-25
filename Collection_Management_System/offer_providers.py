"""Live inline offers for the price search (ViaLibri-style aggregated listings).

Unlike :mod:`price_search` (which only builds deep *links* into platforms and
never contacts them), this module fetches **real offers** server-side and shows
them inline: title, condition, price, seller and a link to buy.

Responsible-use guardrails (this is opt-in and off by default):
  * Gated behind the ``live_offers_enabled`` runtime setting (staff toggle).
  * Discogs, eBay and Booklooker use their **official APIs** and stay off until
    the operator supplies their own credentials via runtime settings. API terms
    and rate limits apply. AbeBooks/ZVAB read the public result pages and have
    their own opt-in (``book_offers_enabled``).
  * Results are **cached** (see ``fetch_offers``) and the per-user call rate is
    throttled by the view, so the page can't be turned into a request cannon.
  * Every provider is fully defensive: any network/parse error yields ``[]`` and
    the link-out cards (price_search.PLATFORMS) remain as a fallback.
  * Prices are labelled "ohne Gewähr" in the UI and links open with
    ``rel="noopener noreferrer nofollow"``.

Adding a platform = one :class:`OfferProvider` in :data:`OFFER_PROVIDERS`. Each
receives a :class:`price_search.PriceQuery` and returns a list of :class:`Offer`.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Callable
from urllib.parse import quote, urlencode

from django.utils.translation import gettext_lazy as _

from . import lookup_providers
from .price_search import PriceQuery

log = logging.getLogger(__name__)


@dataclass
class Offer:
    """One concrete listing found on a platform."""

    title: str
    price: Decimal | None
    currency: str = 'EUR'
    condition: str = ''          # human text, '' if unknown
    seller: str = ''             # dealer / marketplace name
    url: str = ''                # link to the offer/listing
    cover: str = ''              # optional thumbnail URL
    platform: str = ''           # which site it was found on (Booklooker, …)
    # Rich bibliographic detail (filled where the source provides it).
    author: str = ''
    year: str = ''
    publisher: str = ''
    binding: str = ''            # Taschenbuch / Gebunden / …
    description: str = ''        # dealer's free-text note about the copy
    shipping: str = ''           # shipping cost note, e.g. "zzgl. 3,10 € Versand"
    category: str = ''           # coarse category (Buch, Musik, eBay category, …)
    # How well the offer matches the query text (0..1, filled by fetch_offers).
    relevance: float = 0.0
    # Other platforms the *same* offer was found on, as (platform, url) pairs
    # (filled by deduplication) — each is a link to the same offer elsewhere.
    also_on: list[tuple[str, str]] = field(default_factory=list)

    @property
    def price_display(self) -> str:
        if self.price is None:
            return ''
        return f'{self.price:.2f} {self.currency}'

    @property
    def meta_line(self) -> str:
        """Compact 'Autor · Verlag, Jahr · Einband' line for the UI."""
        parts = []
        if self.author:
            parts.append(self.author)
        pub = ', '.join(p for p in (self.publisher, self.year) if p)
        if pub:
            parts.append(pub)
        if self.binding:
            parts.append(self.binding)
        return ' · '.join(parts)


@dataclass(frozen=True)
class OfferProvider:
    """One platform we can fetch live offers from."""

    key: str
    label: str
    fetch: Callable[[PriceQuery, int], list[Offer]]
    kinds: tuple[str, ...] = ()   # () = every media kind
    needs_setting: str = ''       # runtime setting that must be truthy to run
    # Optional extra gate for providers needing more than one setting (eBay).
    ready: Callable[[], bool] | None = None

    def available(self) -> bool:
        if self.needs_setting and not _setting(self.needs_setting):
            return False
        if self.ready is not None and not self.ready():
            return False
        return True

    def matches(self, query: PriceQuery) -> bool:
        # No category chosen (kind == '') → search everything (ViaLibri style).
        if not query.kind:
            return True
        return not self.kinds or query.kind in self.kinds


def _setting(key: str):
    """Read a runtime setting, tolerating a REGISTRY that doesn't know the key
    yet (e.g. a partially deployed release) — a provider must never 500 the
    page just because its setting is missing."""
    from .runtime_settings import REGISTRY, get_setting
    if key not in REGISTRY:
        log.warning('Runtime setting %r unknown to this deployment — provider stays off', key)
        return None
    return get_setting(key)


def _to_decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


# --- Discogs (music): official API, operator-supplied personal token ----------

_DISCOGS_API = 'https://api.discogs.com'
_DISCOGS_RELEASES = 4  # how many top releases to price-check per search


def _discogs_token() -> str:
    return (_setting('discogs_token') or '').strip()


def _discogs(query: PriceQuery, limit: int) -> list[Offer]:
    token = _discogs_token()
    if not token:
        return []
    # Prefer an exact barcode search when we have a code, else free text.
    params = {'type': 'release', 'token': token, 'per_page': _DISCOGS_RELEASES}
    if query.digits:
        params['barcode'] = query.digits
    elif query.q.strip():
        params['q'] = query.q.strip()
    else:
        return []

    search = lookup_providers._http_get_json(f'{_DISCOGS_API}/database/search?{urlencode(params)}')
    if not isinstance(search, dict):
        return []

    offers: list[Offer] = []
    for result in (search.get('results') or [])[:_DISCOGS_RELEASES]:
        release_id = result.get('id')
        if not release_id:
            continue
        stats = lookup_providers._http_get_json(
            f'{_DISCOGS_API}/marketplace/stats/{release_id}?'
            + urlencode({'token': token, 'curr_abbr': 'EUR'}))
        if not isinstance(stats, dict) or not stats.get('num_for_sale'):
            continue
        lowest = stats.get('lowest_price') or {}
        price = _to_decimal(lowest.get('value'))
        if price is None:
            continue
        num = stats.get('num_for_sale')
        offers.append(Offer(
            title=str(result.get('title') or '').strip() or query.best_text,
            price=price,
            currency=str(lowest.get('currency') or 'EUR'),
            condition='',
            seller=f'{num} Angebot(e) ab',
            url=f'https://www.discogs.com/sell/release/{release_id}?ev=rb',
            cover=str(result.get('thumb') or ''),
            platform='Discogs',
            category=str(_('Musik')),
        ))
        if len(offers) >= limit:
            break
    return offers


# --- Booklooker (books): official REST API v2.0, operator-supplied key ---------
#
# Docs: https://www.booklooker.de/pages/rest_api.php (interfaces ``authenticate``
# and ``search``). The API key is exchanged for a token that expires after ten
# minutes without a call. ``search`` is free for up to 50 calls per 10 minutes;
# the view's result cache and per-user throttle keep us well below that in
# normal use, and an exceeded quota simply yields no offers.
#
# The docs name every request parameter, but of the response only
# ``DetailLinkUrl`` and the ``extraFields`` ("self-explanatory list"). The parser
# therefore matches field names case-insensitively against a few candidates and
# logs the names it received when title or price can't be found.

_BL_API = 'https://api.booklooker.de/2.0'
_BL_MAX_RESULTS = 150            # documented maximum of ``limit``
_BL_TOKEN_SECONDS = 9 * 60       # tokens expire after 10 idle minutes
_BL_TOKEN_ERRORS = {'TOKEN_EXPIRED', 'TOKEN_UNKNOWN', 'TOKEN_MISSING'}

_BL_CONDITIONS = {
    '0': _('neu'),
    '1': _('wie neu'),
    '2': _('leichte Gebrauchsspuren'),
    '3': _('deutliche Gebrauchsspuren'),
    '4': _('stark abgenutzt'),
}

_BL_FIELDS = {
    'title': ('title', 'titel'),
    'price': ('price', 'preis'),
    'author': ('author', 'autor'),
    'publisher': ('publisher', 'verlag'),
    'year': ('year', 'publishingyear', 'publicationyear', 'jahr'),
    'binding': ('binding', 'einband'),
    'condition': ('condition', 'zustand'),
    'seller': ('sellername', 'seller', 'offerername', 'offerer'),
    'cover': ('imageurl', 'coverurl', 'imagelinkurl', 'image', 'cover'),
    'shipping': ('shippingprice', 'shippingcost', 'shippingcosts', 'shipping'),
    'description': ('description', 'beschreibung'),
    'url': ('detaillinkurl',),
}

_YEAR = re.compile(r'\b(1[4-9]\d\d|20\d\d)\b')


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', fragment or '')).strip()


def _booklooker_key() -> str:
    return (_setting('booklooker_api_key') or '').strip()


def _booklooker_request(request: str | urllib.request.Request) -> tuple[bool, object]:
    """One API call -> ``(ok, returnValue)``; ``(False, error code)`` on failure."""
    try:
        with urllib.request.urlopen(request, timeout=lookup_providers._http_timeout()) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        log.warning('Booklooker API request failed: %s', exc)
        return False, ''
    if not isinstance(payload, dict):
        return False, ''
    return payload.get('status') == 'OK', payload.get('returnValue')


def _booklooker_cache_key(api_key: str) -> str:
    # Bound to the key, so a changed key never reuses the previous one's token.
    return 'booklooker:token:' + hashlib.sha256(api_key.encode()).hexdigest()[:16]


def _booklooker_token(api_key: str) -> str:
    from django.core.cache import cache
    cache_key = _booklooker_cache_key(api_key)
    token = cache.get(cache_key)
    if token:
        return token
    ok, value = _booklooker_request(urllib.request.Request(
        f'{_BL_API}/authenticate?{urlencode({"apiKey": api_key})}', data=b'', method='POST'))
    if not ok or not isinstance(value, str) or not value:
        log.warning('Booklooker authentication failed: %s', value or 'no answer')
        return ''
    cache.set(cache_key, value, _BL_TOKEN_SECONDS)
    return value


def _booklooker(query: PriceQuery, limit: int) -> list[Offer]:
    from django.core.cache import cache
    api_key = _booklooker_key()
    if not api_key:
        return []
    params = {
        'medium': 'book',
        'limit': min(_BL_MAX_RESULTS, max(1, limit)),
        'sortOrder': 'price',
        'discardUnavailable': '1',
        'extraFields': 'Condition',
    }
    if query.isbn:
        params['isbn'] = query.isbn
    elif query.q.strip():
        params['title'] = query.q.strip()
    else:
        return []

    cache_key = _booklooker_cache_key(api_key)
    for attempt in range(2):
        token = _booklooker_token(api_key)
        if not token:
            return []
        ok, value = _booklooker_request(
            f'{_BL_API}/search?{urlencode({"token": token, **params})}')
        if ok:
            cache.set(cache_key, token, _BL_TOKEN_SECONDS)  # each call extends the token
            return _parse_booklooker(value, limit)
        if value in _BL_TOKEN_ERRORS and attempt == 0:
            cache.delete(cache_key)  # expired early: authenticate once more
            continue
        log.warning('Booklooker search failed: %s', value or 'no answer')
        break
    return []


def _booklooker_articles(value) -> list[dict]:
    """The article dicts in a ``returnValue``, with or without wrapper objects."""
    if isinstance(value, list):
        return [article for entry in value for article in _booklooker_articles(entry)]
    if isinstance(value, dict):
        if any(str(key).lower() == 'detaillinkurl' for key in value):
            return [value]
        return [article for entry in value.values() for article in _booklooker_articles(entry)]
    return []


def _booklooker_price(raw) -> Decimal | None:
    """Accept 2.7, "2.70", "2,70" and "1.234,50"."""
    text = str(raw or '').strip()
    if ',' in text:
        text = text.replace('.', '').replace(',', '.')
    price = _to_decimal(text)
    return price if price is not None and price.is_finite() else None


def _parse_booklooker(value, limit: int) -> list[Offer]:
    offers: list[Offer] = []
    for article in _booklooker_articles(value)[:limit]:
        fields = {str(key).lower(): raw for key, raw in article.items()
                  if isinstance(raw, (str, int, float))}

        def get(name: str) -> str:
            for candidate in _BL_FIELDS[name]:
                text = _text(str(fields.get(candidate, '')))
                if text:
                    return text
            return ''

        title, price = get('title'), _booklooker_price(get('price'))
        if not title or price is None:
            log.warning('Booklooker article without title or price; fields received: %s',
                        ', '.join(sorted(map(str, article))))
        if not title:
            continue
        url, cover = get('url'), get('cover')
        year = _YEAR.search(get('year'))
        condition = get('condition')
        shipping_cost = _booklooker_price(get('shipping'))
        shipping = ''
        if shipping_cost == 0:
            shipping = str(_('kostenloser Versand'))
        elif shipping_cost is not None:
            shipping = f'zzgl. {shipping_cost:.2f} EUR Versand'
        offers.append(Offer(
            title=title[:150],
            price=price,
            currency='EUR',
            condition=str(_BL_CONDITIONS.get(condition, condition))[:60],
            seller=get('seller')[:120],
            url=url if url.startswith(('https://', 'http://')) else 'https://www.booklooker.de/',
            cover=cover if cover.startswith('https://') else '',
            platform='Booklooker',
            author=get('author')[:120],
            publisher=get('publisher')[:120],
            year=year.group(1) if year else '',
            binding=get('binding')[:60],
            description=get('description')[:280],
            shipping=shipping,
            category=str(_('Buch')),
        ))
    return offers


# --- AbeBooks & ZVAB (antiquarian, used & new books, manuscripts) -------------
#
# Both are the same platform (AbeBooks Inc.) and embed schema.org JSON-LD for
# every listing — a stable, structured source (name, price, currency, condition,
# real dealer name, url). We parse the JSON-LD instead of the obfuscated CSS, so
# the parser is robust against layout changes. Because the two sites share the
# same dealer network they often return the *same* offers — deduplication (see
# ``fetch_offers``) collapses those, keyed by (title, dealer, price).

_CONDITION_MAP = {
    'newcondition': _('neu'),
    'usedcondition': _('gebraucht'),
    'refurbishedcondition': _('generalüberholt'),
    'damagedcondition': _('beschädigt'),
}


_BINDING_MAP = {
    'paperback': _('Taschenbuch'),
    'hardcover': _('Gebunden'),
    'ebook': _('E-Book'),
    'audiobookformat': _('Hörbuch'),
}


def _schema_condition(value: str) -> str:
    key = (value or '').rstrip('/').rsplit('/', 1)[-1].lower()
    return str(_CONDITION_MAP.get(key, ''))


def _binding_label(book_format: str) -> str:
    key = (book_format or '').rstrip('/').rsplit('/', 1)[-1].lower()
    return str(_BINDING_MAP.get(key, ''))


def _publisher_year(publisher_name: str) -> tuple[str, str]:
    """Split AbeBooks' "Ort : Verlag [Jahr]." into (publisher, year)."""
    raw = _text(publisher_name)
    year = ''
    match = _YEAR.search(raw)
    if match:
        year = match.group(1)
    # Drop the bracketed year and any leading place(s) before the last ':'.
    without_year = re.sub(r'[\[\(]?\b(1[4-9]\d\d|20\d\d)\b[\]\).,]*', '', raw)
    publisher = without_year.split(':')[-1].strip(' ,.;-')
    return publisher[:120], year


# Per-listing HTML enrichment (image, detailed condition, shipping, description).
# AbeBooks/ZVAB wrap each listing in data-test-id="listing-item-<sku>", and the
# JSON-LD offer carries the same sku — so we join the structured JSON with the
# richer HTML fields by sku. All of this is best-effort: missing pieces are just
# left blank.
_AB_ITEM = re.compile(r'data-test-id="listing-item-(\d+)"')
_AB_COND = re.compile(r'listing-book-condition-\d+"[^>]*>(.*?)</', re.S)
_AB_SHIP = re.compile(r'item-shipping-price-\d+"[^>]*>(.*?)</', re.S)
_AB_DESC = re.compile(r'description-\d+"[^>]*>(.*?)</p>', re.S)
_AB_IMG = re.compile(r'<img[^>]+(?:data-src|src)="(https://pictures\.[^"]+?\.jpg)"')


def _abebooks_blocks(body: str) -> dict[str, str]:
    """Map each listing's sku -> its HTML block (from one listing-item to the next)."""
    marks = [(m.group(1), m.start()) for m in _AB_ITEM.finditer(body)]
    blocks: dict[str, str] = {}
    for index, (sku, start) in enumerate(marks):
        end = marks[index + 1][1] if index + 1 < len(marks) else len(body)
        blocks.setdefault(sku, body[start:end])
    return blocks


def _iter_ld_nodes(data):
    """Yield the flat product/offer nodes from a parsed JSON-LD document (in
    document order), unwrapping @graph and ItemList structures."""
    if isinstance(data, list):
        for item in data:
            yield from _iter_ld_nodes(item)
    elif isinstance(data, dict):
        if isinstance(data.get('@graph'), list):
            for item in data['@graph']:
                yield from _iter_ld_nodes(item)
        elif isinstance(data.get('itemListElement'), list):
            for element in data['itemListElement']:
                yield from _iter_ld_nodes(element.get('item', element))
        else:
            yield data


def _parse_schema_offers(body: str, platform: str, limit: int) -> list[Offer]:
    """Parse AbeBooks/ZVAB results: schema.org JSON-LD for the structured core,
    enriched per listing (by sku) with image, detailed condition, shipping and
    the dealer's free-text note from the HTML."""
    if not body:
        return []
    blocks = _abebooks_blocks(body)
    offers: list[Offer] = []
    for match in re.finditer(
            r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', body, re.S):
        try:
            data = json.loads(match.group(1).strip())
        except (json.JSONDecodeError, ValueError):
            continue
        for node in _iter_ld_nodes(data):
            offer_node = node.get('offers') if isinstance(node, dict) else None
            if not isinstance(offer_node, dict):
                continue
            price = _to_decimal(offer_node.get('price'))
            if price is None:
                continue
            seller = ''
            seller_node = offer_node.get('seller')
            if isinstance(seller_node, dict):
                seller = str(seller_node.get('name') or '').strip()
            author = ''
            author_node = node.get('author')
            if isinstance(author_node, dict):
                author = _text(str(author_node.get('name') or '')).rstrip(':').strip()
            publisher_node = node.get('publisher')
            publisher, year = ('', '')
            if isinstance(publisher_node, dict):
                publisher, year = _publisher_year(str(publisher_node.get('name') or ''))
            image = node.get('image')
            if isinstance(image, list):
                image = image[0] if image else ''

            # Enrich from the matching HTML listing block.
            sku = str(offer_node.get('sku') or '')
            block = blocks.get(sku, '')
            condition = _schema_condition(offer_node.get('itemCondition', ''))
            shipping = description = ''
            if block:
                cond_match = _AB_COND.search(block)
                if cond_match:
                    condition = _text(cond_match.group(1)).replace('Zustand:', '').strip() or condition
                ship_match = _AB_SHIP.search(block)
                if ship_match:
                    shipping = _text(ship_match.group(1))
                desc_match = _AB_DESC.search(block)
                if desc_match:
                    description = _text(desc_match.group(1))[:280]
                if not image:
                    img_match = _AB_IMG.search(block)
                    if img_match:
                        image = img_match.group(1)
            # Fallback: many dealers only state the year in the free-text note.
            if not year and description:
                desc_year = _YEAR.search(description)
                if desc_year:
                    year = desc_year.group(1)

            offers.append(Offer(
                title=_text(str(node.get('name') or ''))[:150],
                price=price,
                currency=str(offer_node.get('priceCurrency') or 'EUR'),
                condition=condition,
                seller=seller,
                url=str(offer_node.get('url') or node.get('url') or ''),
                cover=str(image or ''),
                platform=platform,
                author=author[:120],
                publisher=publisher,
                year=year,
                binding=_binding_label(str(node.get('bookFormat') or '')),
                description=description,
                shipping=shipping,
                category=str(_('Buch')),
            ))
            if len(offers) >= limit:
                return offers
    return offers


def _abebooks_like(base: str, platform: str, query: PriceQuery, limit: int) -> list[Offer]:
    if query.isbn:
        url = f'{base}/servlet/SearchResults?isbn={quote(query.isbn)}&sortby=17'
    elif query.q.strip():
        url = f'{base}/servlet/SearchResults?kn={quote(query.q.strip())}&sortby=17'
    else:
        return []
    return _parse_schema_offers(lookup_providers._http_get_text(url), platform, limit)


def _abebooks(query: PriceQuery, limit: int) -> list[Offer]:
    return _abebooks_like('https://www.abebooks.de', 'AbeBooks', query, limit)


def _zvab(query: PriceQuery, limit: int) -> list[Offer]:
    return _abebooks_like('https://www.zvab.com', 'ZVAB', query, limit)


# --- eBay (general marketplace, all categories) via the official Browse API ----
#
# eBay forbids scraping and blocks it technically — the only sanctioned route is
# the Browse API (OAuth2 client-credentials). The operator supplies their own
# free developer app keys (ebay_client_id / ebay_client_secret). This adds real
# marketplace offers with images/condition/shipping across *every* media kind.

_EBAY_OAUTH = 'https://api.ebay.com/identity/v1/oauth2/token'
_EBAY_BROWSE = 'https://api.ebay.com/buy/browse/v1/item_summary/search'


def _ebay_creds() -> tuple[str, str]:
    # _setting() tolerates version skew (mid-deploy): unknown key -> eBay off.
    return ((_setting('ebay_client_id') or '').strip(),
            (_setting('ebay_client_secret') or '').strip())


def _ebay_ready() -> bool:
    cid, secret = _ebay_creds()
    return bool(cid and secret)


def _ebay_token() -> str:
    """A cached eBay application access token (client-credentials grant)."""
    from django.core.cache import cache
    token = cache.get('ebay:token')
    if token:
        return token
    cid, secret = _ebay_creds()
    if not (cid and secret):
        return ''
    auth = base64.b64encode(f'{cid}:{secret}'.encode()).decode()
    body = urlencode({'grant_type': 'client_credentials',
                      'scope': 'https://api.ebay.com/oauth/api_scope'}).encode()
    request = urllib.request.Request(_EBAY_OAUTH, data=body, headers={
        'Authorization': f'Basic {auth}',
        'Content-Type': 'application/x-www-form-urlencoded',
    })
    try:
        with urllib.request.urlopen(request, timeout=lookup_providers._http_timeout()) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        log.warning('eBay OAuth failed: %s', exc)
        return ''
    token = payload.get('access_token', '')
    if token:
        cache.set('ebay:token', token, max(60, int(payload.get('expires_in', 7200)) - 60))
    return token


def _ebay(query: PriceQuery, limit: int) -> list[Offer]:
    token = _ebay_token()
    if not token or not query.has_query():
        return []
    params = {'q': query.best_text, 'limit': min(50, max(1, limit))}
    request = urllib.request.Request(f'{_EBAY_BROWSE}?{urlencode(params)}', headers={
        'Authorization': f'Bearer {token}',
        'X-EBAY-C-MARKETPLACE-ID': 'EBAY_DE',
    })
    try:
        with urllib.request.urlopen(request, timeout=lookup_providers._http_timeout()) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        log.warning('eBay Browse failed: %s', exc)
        return []
    return _parse_ebay(data, limit)


def _parse_ebay(data: dict, limit: int) -> list[Offer]:
    offers: list[Offer] = []
    for item in (data.get('itemSummaries') or [])[:limit]:
        price_node = item.get('price') or {}
        price = _to_decimal(price_node.get('value'))
        shipping = ''
        options = item.get('shippingOptions') or []
        if options:
            cost = options[0].get('shippingCost') or {}
            value = _to_decimal(cost.get('value'))
            if value == 0:
                shipping = str(_('kostenloser Versand'))
            elif value is not None:
                shipping = f'zzgl. {value:.2f} {cost.get("currency", "EUR")} Versand'
        categories = item.get('categories') or []
        category = str(categories[0].get('categoryName', '')) if categories else ''
        offers.append(Offer(
            title=str(item.get('title') or '')[:150],
            price=price,
            currency=str(price_node.get('currency') or 'EUR'),
            condition=str(item.get('condition') or ''),
            seller=str((item.get('seller') or {}).get('username') or ''),
            url=str(item.get('itemWebUrl') or ''),
            cover=str((item.get('image') or {}).get('imageUrl') or ''),
            platform='eBay',
            shipping=shipping,
            category=category[:60],
        ))
    return offers


OFFER_PROVIDERS: list[OfferProvider] = [
    OfferProvider(key='discogs', label='Discogs', fetch=_discogs,
                  kinds=('music',), needs_setting='discogs_token'),
    OfferProvider(key='booklooker', label='Booklooker', fetch=_booklooker,
                  kinds=('books',), needs_setting='booklooker_api_key'),
    OfferProvider(key='abebooks', label='AbeBooks', fetch=_abebooks,
                  kinds=('books',), needs_setting='book_offers_enabled'),
    OfferProvider(key='zvab', label='ZVAB', fetch=_zvab,
                  kinds=('books',), needs_setting='book_offers_enabled'),
    # eBay applies to every category (kinds=()) — gated by API credentials.
    OfferProvider(key='ebay', label='eBay', fetch=_ebay, ready=_ebay_ready),
]


def active_providers(query: PriceQuery) -> list[OfferProvider]:
    active = []
    for provider in OFFER_PROVIDERS:
        try:
            if provider.available() and provider.matches(query):
                active.append(provider)
        except Exception:  # noqa: BLE001 — a broken gate must never 500 the page
            log.warning('Offer provider %s availability check failed', provider.key,
                        exc_info=True)
    return active


def fetch_offers(query: PriceQuery, *, limit_per_provider: int = 40,
                 timeout: int | None = None) -> list[Offer]:
    """All live offers for a query, from every available provider, price-sorted.

    Providers run in parallel; each is fully isolated (its errors never break the
    page). Callers should cache the result (see the view) — this makes real
    outbound requests.
    """
    if not query.has_query():
        return []
    providers = active_providers(query)
    if not providers:
        return []

    if timeout is None:
        from .runtime_settings import get_setting
        timeout = get_setting('lookup_timeout')

    def run(provider: OfferProvider) -> list[Offer]:
        # Hand the resolved timeout to the worker thread so it never touches the
        # DB/cache itself (same pattern as lookup_providers' parallel search).
        lookup_providers._thread_timeout.value = timeout
        try:
            result = provider.fetch(query, limit_per_provider) or []
            log.info('Offer provider %s returned %s offer(s)', provider.key, len(result))
            return result
        except Exception:  # noqa: BLE001 — a bad provider must not break the page
            log.warning('Offer provider %s failed', provider.key, exc_info=True)
            return []
        finally:
            lookup_providers._thread_timeout.value = None

    offers: list[Offer] = []
    with ThreadPoolExecutor(max_workers=min(4, len(providers))) as pool:
        futures = {pool.submit(run, p): p for p in providers}
        for fut in as_completed(futures):
            offers.extend(fut.result())

    offers = _filter_by_year(offers, query.year_from, query.year_to)
    offers = _filter_by_price(offers, query.min_price, query.max_price)
    _score_relevance(offers, query)
    offers = _deduplicate(offers)
    return _sort_offers(offers, query.sort, query.q)


def _score_relevance(offers: list[Offer], query: PriceQuery) -> None:
    """0..1 per offer: how many of the query's words appear in title/author.

    Rewards offers that actually contain the searched title/author words, so a
    text search ranks matching editions above keyword-adjacent noise."""
    tokens = [t for t in re.split(r'\W+', query.q.lower()) if len(t) > 2]
    if not tokens:
        return
    for offer in offers:
        haystack = f'{offer.title} {offer.author}'.lower()
        hits = sum(1 for token in tokens if token in haystack)
        offer.relevance = hits / len(tokens)


def _filter_by_price(offers: list[Offer], min_price, max_price) -> list[Offer]:
    """Keep offers whose price is within [min_price, max_price] (offers without a
    price are kept)."""
    if min_price is None and max_price is None:
        return offers
    kept = []
    for offer in offers:
        if offer.price is None:
            kept.append(offer)
            continue
        if min_price is not None and offer.price < min_price:
            continue
        if max_price is not None and offer.price > max_price:
            continue
        kept.append(offer)
    return kept


def _offer_year(offer: Offer) -> int | None:
    return int(offer.year) if offer.year.isdigit() else None


def _filter_by_year(offers: list[Offer], year_from, year_to) -> list[Offer]:
    """Keep offers whose publication year is within [year_from, year_to].

    Offers whose year the source didn't expose are **kept** (not proven to be
    outside the range) so a filter never silently drops data with no year."""
    if not year_from and not year_to:
        return offers
    kept = []
    for offer in offers:
        year = _offer_year(offer)
        if year is None:
            kept.append(offer)
            continue
        if year_from and year < year_from:
            continue
        if year_to and year > year_to:
            continue
        kept.append(offer)
    return kept


def _sort_offers(offers: list[Offer], sort: str, q: str = '') -> list[Offer]:
    if sort == 'year_desc':
        offers.sort(key=lambda o: (_offer_year(o) is None, -(_offer_year(o) or 0)))
    elif sort == 'year_asc':
        offers.sort(key=lambda o: (_offer_year(o) is None, _offer_year(o) or 0))
    elif sort == 'price' or not q.strip():
        offers.sort(key=lambda o: (o.price is None, o.price or Decimal(0)))
    else:
        # Default with a text query: best match first, then cheapest.
        offers.sort(key=lambda o: (-o.relevance, o.price is None, o.price or Decimal(0)))
    return offers


def _norm(text: str) -> str:
    """Lowercase, keep only alphanumerics — for fuzzy title/seller matching."""
    return re.sub(r'[^a-z0-9]+', '', (text or '').lower())


def _deduplicate(offers: list[Offer]) -> list[Offer]:
    """Collapse the *same* offer found on several platforms into one row.

    ViaLibri-style: antiquarian networks (AbeBooks, ZVAB, …) syndicate the same
    dealer's listing, so an identical (dealer, price, title) tuple appearing on
    two sites is one offer. We keep the first (cheapest, already sorted) and note
    the other platforms in ``also_on``. Offers without a dealer name (e.g. a
    marketplace aggregate) are keyed by (platform, title, price) so genuinely
    distinct listings are never merged away.
    """
    kept: list[Offer] = []
    seen: dict[tuple, Offer] = {}
    for offer in offers:
        price_key = str(offer.price)
        if offer.seller:
            key = (_norm(offer.seller), price_key, _norm(offer.title)[:40])
        else:
            key = (_norm(offer.platform), _norm(offer.title)[:40], price_key)
        existing = seen.get(key)
        if existing is None:
            seen[key] = offer
            kept.append(offer)
        elif offer.platform and offer.platform != existing.platform \
                and offer.platform not in [p for p, _u in existing.also_on]:
            existing.also_on.append((offer.platform, offer.url))
    return kept
