"""Reserve AI: диалог логикасы. Толық жергілікті жұмыс істейді (интернет те, ақылы API де керек емес).

Алгоритм:  мәтін -> text_analyzer (параметрлер) -> recommender (SQL) -> казақша жауап.
Диалог жады (`state`) қала сұралған кезде сұрауды сақтайды және соңғы нәтижелерді
есте ұстайды, сондықтан «екіншісін броньда» деп айтуға болады.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

from database import Database
from kz_text import fold, tokens
from recommender import recommend
from text_analyzer import Query, analyze, STOP_STEMS

GREETING = 'Сәлем! Мен Reserve AI — ақылды мейрамхана көмекшісімін. Қала, асхана, бюджет немесе қонақ санын айтыңыз, мен базадан мейрамхана тауып беремін. Мысалы: «Астанадан 5000 теңгеге дейін қазақ асханасын ұсын».'
ASK_CITY = 'Қай қаладан мейрамхана іздеп жүрсіз?'
CITY_CHIPS = ['Астана', 'Алматы', 'Шымкент']
HELP = ('Мен мыналарды істей аламын:\n• қала, асхана және бюджет бойынша мейрамхана іздеу;\n• қонақ санына қарай үстелі бар орын табу;\n'
        '• тізімнен біреуін таңдап, толық ақпарат көрсету және броньдауға көшу.\nМысалы: «Алматыдан 7000 теңгеге дейінгі ресторан ұсын».')
UNKNOWN = 'Сұрауыңызды түсінбедім. Қала, асхана немесе бюджетті көрсетіп көріңіз. Мысалы: «Шымкенттен итальян асханасын тап».'


@dataclass
class Reply:
    text: str
    restaurants: list = field(default_factory=list)  # базадан алынған нақты жазбалар
    suggestions: list = field(default_factory=list)  # жылдам жауап батырмалары
    book: dict | None = None                         # броньдауға ұсынылған мейрамхана


class Assistant:
    def __init__(self, database: Database | None = None):
        self.db = database or Database()
        self.awaiting_city = False
        self.pending: Query | None = None       # қала сұралған сұрау
        self.last_query: Query | None = None
        self.last_results: list = []

    # ---- негізгі кіру нүктесі ----
    def respond(self, message: str) -> Reply:
        q = analyze(message)
        # 1) қала сұралған болса және пайдаланушы қала атаса -> сұрауды аяқтаймыз
        if self.awaiting_city and self.pending is not None and q.city:
            merged = q.merged_with(self.pending)
            self.awaiting_city, self.pending = False, None
            return self._search(merged)
        # 2) тізімнен таңдау немесе мейрамхана атауы
        picked = self._pick(q)
        if picked is not None:
            return self._select(q, picked)
        if q.intent == 'select':
            return Reply('Алдымен мейрамхана іздеп көрейік. Қала мен асхананы айтыңыз.', suggestions=CITY_CHIPS)
        if q.intent == 'book':
            return Reply('Қай мейрамхананы броньдағыңыз келеді? Атын айтыңыз немесе алдымен іздеп көріңіз.', suggestions=CITY_CHIPS)
        if q.intent == 'greeting':
            return Reply(GREETING, suggestions=CITY_CHIPS)
        if q.intent == 'thanks':
            return Reply('Оқасы жоқ! Басқа мейрамхана керек болса, жазыңыз.')
        if q.intent == 'help':
            return Reply(HELP)
        if q.intent == 'search':
            return self._search(q)
        return Reply(UNKNOWN, suggestions=CITY_CHIPS)

    # ---- іздеу ----
    def _search(self, q: Query) -> Reply:
        note = ''
        if q.city is None:  # ТЗ бойынша: қала көрсетілмесе, міндетті түрде сұраймыз
            self.awaiting_city, self.pending = True, q
            return Reply(ASK_CITY, suggestions=CITY_CHIPS)
        self.last_query = q
        result = recommend(self.db, q)
        self.last_results = result.restaurants
        if not result.restaurants:
            text = note + 'Кешіріңіз, сәйкес мейрамхана табылмады. ' + result.hint
            return Reply(text, suggestions=CITY_CHIPS)
        n = len(result.restaurants)
        if result.unmatched:  # пайдаланушы сұраған, бірақ базада табылмаған сөз: ашық айтамыз
            original = {fold(w): w for w in re.findall(r'\w+', q.raw)}
            words = ', '.join('«' + original.get(k, k) + '»' for k in result.unmatched)
            note += f'{words} бойынша дәл сәйкестік табылмады, сондықтан қалған сүзгілер бойынша көрсетіп отырмын. '
        text = f'{note}{self._describe(q)} бойынша {n} мейрамхана таптым (сәйкестік ретімен):'
        if any(r['is_test'] for r in result.restaurants):
            text += '\n(«Тест» белгісі бар орындар — оқу үшін қосылған тестілік деректер.)'
        chips = [f'{i}-ші туралы' for i in range(1, min(n, 3) + 1)]
        return Reply(text, result.restaurants, chips + ['Броньдау: 1-ші'])

    @staticmethod
    def _describe(q: Query) -> str:
        parts = [q.city] if q.city else []
        if q.cuisine: parts.append(f'{q.cuisine.lower()} асханасы')
        if q.min_check and q.max_check: parts.append(f'{q.min_check}–{q.max_check} ₸')
        elif q.max_check: parts.append(f'{q.max_check} ₸-ге дейін')
        elif q.min_check: parts.append(f'{q.min_check} ₸-ден жоғары')
        if q.guests: parts.append(f'{q.guests} адамға')
        if q.price_word == 'cheap': parts.append('арзан')
        return ', '.join(parts) if parts else 'Сұрауыңыз'

    # ---- таңдау / броньдау ----
    def _pick(self, q: Query):
        """Пайдаланушы нені таңдады: тізімдегі реттік нөмір немесе мейрамхана атауы."""
        if q.ordinal is not None and 1 <= q.ordinal <= len(self.last_results):
            return self.last_results[q.ordinal - 1]
        words = [t for t in q.tokens if len(t) >= 3 and not any(t.startswith(s) for s in STOP_STEMS)]
        if not words or q.has_filters():
            return None
        best, best_hits = None, 0
        for r in self.db.all_restaurants():
            name_tokens = [t for t in tokens(r['name']) if len(t) >= 3 and not any(t.startswith(s) for s in STOP_STEMS)]
            hits = sum(1 for t in name_tokens if any(w.startswith(t) or t.startswith(w) for w in words))
            if hits > best_hits:
                best, best_hits = r, hits
        return best

    def _select(self, q: Query, r: dict) -> Reply:
        info = (f"{r['name']} — {r['city']}, {r['address']}. {r['cuisine']} асханасы, орташа чек {r['price']} ₸, "
                f"рейтингі {r['rating']:.1f}, жұмыс уақыты {r['opens']}–{r['closes']}.")
        if r['review_count']:
            info += f" Қонақ пікірлері: {r['review_avg']:.1f}/5 ({r['review_count']})."
        r.setdefault('reason', '')
        if q.intent == 'book':
            return Reply(info + '\nБроньдау үшін төмендегі «Броньдау» батырмасын басыңыз: күн, уақыт және үстелді сонда таңдайсыз.', [r], book=r)
        return Reply(info + '\nБроньдағыңыз келсе, «Броньдау» батырмасын басыңыз.', [r], ['Броньдау: ' + r['name']], book=None)
