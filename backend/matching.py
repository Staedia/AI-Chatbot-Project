"""Low-level text and money utilities; no stage or storage imports."""
import re
from collections import Counter
from decimal import Decimal

STOP = set('a an the is are do does can could you your i me my it its and or of to for in on with about please how what much tell this that'.split())
ALIASES = {'delivery': 'shipping', 'deliver': 'shipping', 'postage': 'shipping', 'cost': 'price', 'costs': 'price', 'prices': 'price', 'pricing': 'price', 'refunds': 'returns', 'refund': 'returns', 'return': 'returns', 'exchange': 'returns', 'exchanges': 'returns', 'tracking': 'order', 'track': 'order'}


def tokens(text: str) -> set[str]:
    return {ALIASES.get(word, word) for word in re.findall(r'[a-z0-9]+', text.lower()) if word not in STOP}


NUMBER = r'\d+(?:,\d{3})*(?:\.\d+)?'
MONEY = re.compile(rf'(?:(?P<prefix>US\$|\$|€|£|[A-Z]{{3}})\s*(?P<before>{NUMBER})|(?P<after>{NUMBER})\s*(?P<suffix>[A-Z]{{3}})\b)')
SYMBOLS = {'€': 'EUR', '£': 'GBP', 'US$': 'USD'}
DOLLAR_CODES = {'USD', 'AUD', 'CAD', 'NZD', 'SGD', 'HKD'}


def money_values(text: str, default_currency: str | None = None) -> set[tuple[Decimal, str | None]]:
    result = set()
    for match in MONEY.finditer(text):
        code = match['prefix'] or match['suffix']
        currency = (default_currency if default_currency in DOLLAR_CODES else None) if code == '$' else SYMBOLS.get(code, code)
        trailing = re.match(r'\s*([A-Z]{3})\b', text[match.end():])
        if trailing and code in {'$', '€', '£'}:
            explicit = trailing[1]
            currency = explicit if (code == '$' and explicit in DOLLAR_CODES) or SYMBOLS.get(code) == explicit else None
        result.add((Decimal((match['before'] or match['after']).replace(',', '')), currency))
    return result


def normal(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.casefold()))


GENERIC = set('the a an new soft natural everyday standard premium classic set collection product products item items price stock available availability'.split())


def aliases_of(entry):
    metadata = getattr(entry, 'product', None)
    return metadata.aliases if metadata else getattr(entry, 'aliases', [])


def product_scores(text, products):
    """Exact names and merchant aliases beat phrases, then distinctive title words."""
    text = normal(text)
    words = set(text.split())
    named, occupied = {}, []
    candidates = [(normal(e.title), e.id, 100) for e in products]
    candidates += [(normal(a), e.id, 80) for e in products for a in aliases_of(e)]
    for name, entry_id, base in sorted(candidates, key=lambda item: -len(item[0])):
        if not name:
            continue
        for match in re.finditer(rf'(?<!\w){re.escape(name)}(?:s)?(?!\w)', text):
            # Equal spans may intentionally name multiple variants; shorter nested
            # names must not steal a longer exact match.
            if any(start <= match.start() and end >= match.end() and (start, end) != match.span() for start, end in occupied):
                continue
            named[entry_id] = max(named.get(entry_id, 0), base + len(name.split()))
            occupied.append(match.span())
    if named:
        return named
    counts = Counter(word for entry in products for word in set(normal(entry.title).split()) - GENERIC)
    scores = {}
    for entry in products:
        title = normal(entry.title)
        title_words = title.split()
        phrases = [' '.join(title_words[i:i + 2]) for i in range(len(title_words) - 1)]
        if any(re.search(rf'(?<!\w){re.escape(phrase)}(?!\w)', text) for phrase in phrases):
            scores[entry.id] = 60
            continue
        overlap = words & (set(title_words) - GENERIC)
        if overlap:
            scores[entry.id] = 20 + sum(1 / counts[word] for word in overlap)
    if not scores:
        return {}
    # An exact name should not also select another product sharing a single word.
    best = max(scores.values())
    return {key: value for key, value in scores.items() if value == best}


def service_topics(text):
    words = tokens(text)
    result = set()
    if 'shipping' in words or re.search(r"expect.*parcel|hasn.t arrived|not arrived|where.*parcel|when.*arriv|\b(delivery|deliver|arrive|arrival|parcel|package)\b.{0,50}\b(guarantee|promise|tomorrow|by|deadline)|\b(guarantee|promise)\b.{0,50}\b(delivery|parcel|package|arriv\w*)", text, re.I):
        result.add('shipping')
    if 'order' in words or re.search(r'parcel|hasn.t arrived|not arrived', text, re.I):
        result.add('faq')
    if 'returns' in words or re.search(r'send .{0,30}back|send back|money back', text, re.I):
        result.add('returns')
    return result


def broad_request(text):
    # Shopping intent is generic; use cases and product categories come only from data.
    return bool(re.search(r'\b(products?|catalogue|catalog|collection|recommend\w*|suggest\w*|buy|shopping|looking for|need (?:a|an|some|something|anything))\b', text, re.I))


