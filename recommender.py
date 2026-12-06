"""Мейрамхана таңдау алгоритмі: SQL іздеу + сәйкестік бойынша сұрыптау.

Тек базада бар мейрамханалар қайтарылады. Ештеңе ойдан шығарылмайды.
"""
from __future__ import annotations
from dataclasses import dataclass, field

from database import Database
from kz_text import fold
from text_analyzer import Query, CHEAP_MAX


@dataclass
class Result:
    restaurants: list = field(default_factory=list)   # сұрыпталған, әрқайсысында 'reason' бар
    unmatched: list = field(default_factory=list)     # сүзгіге түспеген іздеу сөздері
    hint: str = ''                                    # нәтиже жоқ болса: базадағы нақты ақпарат


def _score(r: dict, q: Query):
    """Сәйкестік ұпайы: рейтинг + пікірлер + таңдаулы + сөздер + бюджетке сәйкестік."""
    score = (r['rating'] or 0) * 2                                   # 0..10
    if r['review_count']:
        score += (r['review_avg'] - 3) * min(r['review_count'], 5) * 0.2   # шынайы пікірлер
    score += (r['favorite_count'] or 0) * 0.3
    haystack = fold(f"{r['name']} {r['address']} {r['description']} {r['cuisine']}")
    matched = [k for k in q.keywords if k in haystack]
    score += 3 * len(matched)
    if q.max_check:                                                  # бюджет шегіне жақын = көбірек құндылық
        score += r['price'] / q.max_check
    if q.price_word == 'cheap':
        score += max(0, 1 - r['price'] / CHEAP_MAX) * 3
    elif q.price_word == 'expensive':
        score += r['price'] / 10000 * 3
    return score, matched


def _reason(r: dict, q: Query, matched: list) -> str:
    parts = []
    if q.city: parts.append('қала')
    if q.cuisine: parts.append('асхана')
    if q.max_check or q.min_check: parts.append('бюджет')
    if q.guests: parts.append(f"{q.guests} қонаққа орын бар")
    text = ('Сәйкес: ' + ', '.join(parts)) if parts else 'Рейтингі бойынша'
    if matched: text += '; іздеу сөзі табылды'
    if r['review_count']: text += f"; пікір: {r['review_avg']:.1f} ({r['review_count']})"
    return text


def recommend(db: Database, q: Query, limit: int = 5) -> Result:
    filtered = q.has_filters() or q.price_word
    rows = db.search_restaurants(
        city=q.city, cuisine=q.cuisine, max_check=q.max_check, min_check=q.min_check, guests=q.guests,
        # басқа сүзгі жоқ болса, сөздер қатаң шарт; әйтпесе тек сұрыптауға әсер етеді
        keywords=() if filtered else q.keywords)
    scored, found = [], set()
    for r in rows:
        score, matched = _score(r, q)
        found.update(matched)
        r['reason'] = _reason(r, q, matched)
        scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], x[1]['id']))
    result = Result(restaurants=[r for _, r in scored[:limit]])
    if filtered:  # басқа сүзгілермен бірге берілген, бірақ ешбір нәтижеден табылмаған сөздер
        result.unmatched = [k for k in q.keywords if k not in found]
    if not result.restaurants:
        result.hint = diagnose(db, q)
    return result


def diagnose(db: Database, q: Query) -> str:
    """Нәтиже жоқ болғанда, базадағы нақты деректерге сүйеніп себебін түсіндіреді."""
    if q.guests:
        biggest = max((r['max_capacity'] or 0 for r in db.all_restaurants()), default=0)
        if q.guests > biggest:
            return f'Базадағы ең үлкен үстел {biggest} адамға арналған, сондықтан {q.guests} қонаққа орын табылмады.'
    if q.max_check or q.min_check:   # бюджетті алып тастап көреміз
        count, low, high = db.price_range(q.city, q.cuisine)
        if count:
            scope = ' '.join(x for x in ((q.city + ' қаласында') if q.city else '', (q.cuisine.lower() + ' асханасы бойынша') if q.cuisine else '') if x) or 'Базада'
            return f'{scope} {count} мейрамхана бар, бірақ орташа чегі {low} ₸-ден {high} ₸-ге дейін. Бюджетті өзгертіп көріңіз.'
    if q.city and q.cuisine:
        others = db.counts_by('cuisine', city=q.city)
        if others:
            return f'{q.city} қаласында {q.cuisine.lower()} асханасы жоқ. Басқа асханаларды қарап көріңіз: ' + ', '.join(f'{c} ({n})' for c, n in others) + '.'
        return f'{q.city} қаласында мейрамхана табылмады. Бар қалалар: ' + ', '.join(db.cities()) + '.'
    if q.cuisine:
        where = db.counts_by('city', cuisine=q.cuisine)
        if where:
            return f'{q.cuisine} асханасы мына қалаларда бар: ' + ', '.join(f'{c} ({n})' for c, n in where) + '.'
    if q.city:
        return f'{q.city} қаласында мейрамхана табылмады. Бар қалалар: ' + ', '.join(db.cities()) + '.'
    return 'Бұл сұрау бойынша базада мейрамхана жоқ.'
