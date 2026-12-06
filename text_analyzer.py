"""Пайдаланушы сұрауын талдау: қала, асхана, бюджет, адам саны, іздеу сөздері.

Ешқандай сыртқы сервис жоқ: ережеге негізделген талдау (сөз тұлғасы бойынша).
Барлық сөз `kz_text.fold` арқылы бірыңғай түрге келтіріледі, сондықтан
«Астанадан», «астанада», «Астананың», «astana» — бәрі бір қала.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

from kz_text import fold, tokens

CHEAP_MAX = 5000      # «арзан» дегенде қолданылатын шек, ₸
EXPENSIVE_MIN = 7000  # «қымбат/премиум» дегенде қолданылатын шек, ₸


def _stems(*words):
    return tuple(fold(w) for w in words)


# Мәндері базадағы жазылуымен бірдей (қала мен асхана атаулары)
CITIES = {
    'Астана':  _stems('астан', 'astana', 'нұрсұлтан', 'нур-султан'),
    'Алматы':  _stems('алмат', 'almaty'),
    'Шымкент': _stems('шымкент', 'shymkent', 'чимкент'),
}
CUISINES = {
    'Қазақ':     _stems('қазақ', 'казах', 'kazakh', 'ұлттық', 'национальн'),
    'Еуропалық': _stems('еуроп', 'европ', 'europ'),
    'Итальян':   _stems('итал', 'пицц', 'паста', 'pizza', 'pasta'),
    'Шығыс':     _stems('шығыс', 'восточн', 'азиат', 'shygys'),
    'Кофехана':  _stems('кафе', 'кофе', 'кахве', 'cafe', 'coffee'),
}
NUMBER_WORDS = {fold(k): v for k, v in {
    'бір': 1, 'екі': 2, 'үш': 3, 'төрт': 4, 'бес': 5, 'алты': 6, 'жеті': 7, 'сегіз': 8, 'тоғыз': 9, 'он': 10}.items()}
ORDINALS = {fold(k): v for k, v in {
    'бірінші': 1, 'екінші': 2, 'үшінші': 3, 'төртінші': 4, 'бесінші': 5}.items()}

GUEST_WORDS = _stems('адам', 'кісі', 'қонақ', 'жан', 'орын', 'kisi')
MONEY_WORDS = _stems('теңге', 'тг', 'тнг', 'тенге', 'tg', 'руб')
THOUSAND = fold('мың')
MAX_WORDS = _stems('дейін', 'шейін', 'аспайтын', 'артпайтын', 'төмен', 'ішінде', 'максимум', 'кем')
MIN_WORDS = _stems('артық', 'жоғары', 'бастап', 'кейін', 'минимум')
CHEAP_WORDS = _stems('арзан', 'тиімді', 'үнемді', 'бюджетті')
EXPENSIVE_WORDS = _stems('қымбат', 'люкс', 'премиум', 'сәнді')

GREETING = _stems('сәлем', 'сәлеметсіз', 'амансыз', 'ассалаумағалейкум', 'привет', 'здравствуйте', 'hello', 'hi')
THANKS = _stems('рахмет', 'спасибо', 'thanks', 'алғыс')
HELP = _stems('көмек', 'помощь', 'help', 'мүмкіндік', 'не істей')
BOOK = _stems('бронь', 'брон', 'резерв', 'үстел ал')
SEARCH_VERBS = _stems('тап', 'ұсын', 'көрсет', 'іздеп', 'іздеу', 'керек', 'қажет', 'бар ма', 'барма', 'қандай', 'қай')

# Іздеу сөзі болмайтын жалпы сөздер (түбірі бойынша)
STOP_STEMS = _stems(
    'мейрамхан', 'ресторан', 'асхан', 'тағам', 'тап', 'ұсын', 'көрсет', 'бар', 'ма', 'ме', 'ба', 'бе', 'па', 'пе',
    'керек', 'қажет', 'қандай', 'қай', 'қала', 'маған', 'мен', 'сіз', 'біз', 'осы', 'бұл', 'үшін', 'арналған', 'арнал',
    'және', 'немесе', 'шығар', 'шы', 'ші', 'ай', 'жақсы', 'жайлы', 'орын', 'адам', 'қонақ', 'кісі', 'теңге', 'мың',
    'дейін', 'шейін', 'бастап', 'арзан', 'қымбат', 'бір', 'екі', 'сәлем', 'рахмет', 'көмек', 'брон', 'үстел',
    'келе', 'туралы', 'айт', 'толық', 'таныс', 'қал', 'ғым', 'гим')


@dataclass
class Query:
    raw: str = ''
    intent: str = 'unknown'     # search | greeting | thanks | help | select | book | unknown
    city: str | None = None
    cuisine: str | None = None
    max_check: int | None = None
    min_check: int | None = None
    guests: int | None = None
    price_word: str | None = None  # cheap | expensive
    ordinal: int | None = None
    keywords: list = field(default_factory=list)
    tokens: list = field(default_factory=list)

    def has_filters(self) -> bool:
        return any(v is not None for v in (self.city, self.cuisine, self.max_check, self.min_check, self.guests))

    def merged_with(self, earlier: 'Query') -> 'Query':
        """Нақтылау сұрағынан кейін: бұрынғы параметрлерді жаңасымен толықтырады."""
        out = Query(**{**earlier.__dict__})
        for name in ('city', 'cuisine', 'max_check', 'min_check', 'guests', 'price_word'):
            value = getattr(self, name)
            if value is not None:
                setattr(out, name, value)
        out.keywords = earlier.keywords + [k for k in self.keywords if k not in earlier.keywords]
        out.intent = 'search'
        return out


def _starts(token, stems):
    return any(token.startswith(s) for s in stems)


def analyze(message: str) -> Query:
    text = fold(message)
    q = Query(raw=message)

    # 5 000 -> 5000 (мыңдық бос орынды жою)
    text = re.sub(r'(\d)[ \u00a0.,](?=\d{3}(?!\d))', r'\1', text)
    # 3000-5000 аралығы
    m = re.search(r'(\d{3,6})\s*[-–—]\s*(\d{3,6})', text)
    if m:
        a, b = sorted((int(m.group(1)), int(m.group(2))))
        q.min_check, q.max_check = a, b
        text = text[:m.start()] + ' ' + text[m.end():]
    # №2 / 2-ші -> реттік нөмір
    m = re.search(r'№\s*(\d{1,2})', text) or re.search(r'(\d{1,2})\s*-\s*(?:ши|нши)', text)
    if m:
        q.ordinal = int(m.group(1))
        text = text[:m.start()] + ' ' + text[m.end():]

    toks = tokens(text)
    q.tokens = toks
    used = set()  # талдауда пайдаланылған сөздер (іздеу сөзі болмайды)

    for i, tok in enumerate(toks):
        for city, stems in CITIES.items():
            if q.city is None and _starts(tok, stems):
                q.city = city; used.add(i)
        for cuisine, stems in CUISINES.items():
            if q.cuisine is None and _starts(tok, stems):
                q.cuisine = cuisine; used.add(i)
        for word, value in ORDINALS.items():
            if tok.startswith(word) and q.ordinal is None:
                q.ordinal = value; used.add(i)
        if _starts(tok, CHEAP_WORDS):
            q.price_word = 'cheap'; used.add(i)
        elif _starts(tok, EXPENSIVE_WORDS):
            q.price_word = 'expensive'; used.add(i)

    # --- сандар: адам саны немесе бюджет ---
    undirected = []
    for i, tok in enumerate(toks):
        if i in used:
            continue
        m = re.fullmatch(r'(\d+)([a-zа-я]*)', tok)
        value, suffix = None, ''
        if m:
            value, suffix = int(m.group(1)), m.group(2)
            if suffix in ('к', 'k'):
                value *= 1000; suffix = 'тг'
        elif tok in NUMBER_WORDS:
            value = NUMBER_WORDS[tok]
        if value is None:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ''
        last = i
        if nxt.startswith(THOUSAND):  # «7 мың», «жеті мың»
            value *= 1000; last = i + 1
            nxt = toks[last + 1] if last + 1 < len(toks) else ''
        prev = toks[i - 1] if i else ''
        is_money = bool(suffix in ('тг', 'tg', 'тнг')) or _starts(nxt, MONEY_WORDS) or value >= 500
        if not is_money and (_starts(nxt, GUEST_WORDS) or _starts(prev, GUEST_WORDS)) and value <= 50:
            if q.guests is None:
                q.guests = value
            used.update(range(i, last + 2))
        elif is_money:
            window = toks[max(0, i - 2): last + 4]
            direction = None
            if 'кем' in window and any(w.startswith('емес') for w in window):
                direction = 'min'
            elif any(_starts(w, MIN_WORDS) for w in window):
                direction = 'min'
            elif any(_starts(w, MAX_WORDS) for w in window):
                direction = 'max'
            if direction == 'min':
                q.min_check = value
            elif direction == 'max':
                q.max_check = value
            else:
                undirected.append(value)
            used.update(range(i, last + 2))
    if undirected:
        if len(undirected) >= 2 and q.min_check is None and q.max_check is None:
            q.min_check, q.max_check = sorted(undirected)[:2]
        elif q.max_check is None:
            q.max_check = undirected[0]  # бағыт жоқ болса, бюджет = жоғарғы шек

    # «арзан»/«қымбат» — нақты сан болмаса, шекті біз қоямыз
    if q.price_word == 'cheap' and q.max_check is None:
        q.max_check = CHEAP_MAX
    if q.price_word == 'expensive' and q.min_check is None:
        q.min_check = EXPENSIVE_MIN

    # --- іздеу сөздері ---
    for i, tok in enumerate(toks):
        if (i in used or len(tok) < 3 or tok.isdigit() or _starts(tok, STOP_STEMS)
                or _starts(tok, GREETING + THANKS + HELP + MAX_WORDS + MIN_WORDS)):
            continue
        q.keywords.append(tok)

    # --- ниет ---
    has = lambda stems: any(_starts(t, stems) for t in toks)
    if has(BOOK):
        q.intent = 'book'
    elif q.ordinal is not None:
        q.intent = 'select'
    elif q.has_filters() or q.price_word or has(SEARCH_VERBS) or any(_starts(t, _stems('мейрамхан', 'ресторан', 'асхан', 'тағам')) for t in toks):
        q.intent = 'search'
    elif has(GREETING):
        q.intent = 'greeting'
    elif has(THANKS):
        q.intent = 'thanks'
    elif has(HELP):
        q.intent = 'help'
    elif q.keywords:
        q.intent = 'search'  # мүмкін мейрамхана атауы
    return q
