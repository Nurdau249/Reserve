"""Reserve дерекқорымен жұмыс қабаты (SQLite).

Жаңа база ашпаймыз: `local_store.LocalStore` ашатын сол reservo.db қолданылады.
Бұл модуль — Reserve AI үшін оқу сұраулары мен пікір қосу. Барлық SQL
параметрленген (`?`), яғни пайдаланушы мәтіні SQL-ге тікелей қосылмайды.

Ескерту: кестеде баға `price` деп аталады, бірақ осында `average_check` деген
атпен де қайтарылады (ЖИ мен жоба сипаттамасындағы атау).
"""
from __future__ import annotations
from contextlib import contextmanager

from kz_text import fold
from local_store import LocalStore, LocalError, stamp

# Қайтарылатын өрістер: мейрамхана + пікір, таңдаулы және стол статистикасы
_SELECT = """
SELECT r.id, r.name, r.city, r.address, r.cuisine, r.description, r.rating,
       r.price AS average_check, r.price, r.image, r.opens, r.closes,
       r.phone, r.is_test,
       (SELECT ROUND(AVG(v.rating), 1) FROM reviews v WHERE v.restaurant_id = r.id) AS review_avg,
       (SELECT COUNT(*) FROM reviews v WHERE v.restaurant_id = r.id) AS review_count,
       (SELECT COUNT(*) FROM favorites f WHERE f.restaurant_id = r.id) AS favorite_count,
       (SELECT MAX(t.capacity) FROM restaurant_tables t WHERE t.restaurant_id = r.id) AS max_capacity
FROM restaurants r
"""


def _like(value: str) -> str:
    """LIKE үшін арнайы таңбаларды (%, _) қорғау."""
    return '%' + value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


class Database:
    def __init__(self, store: LocalStore | None = None):
        self.store = store or LocalStore()

    @contextmanager
    def _read(self):
        with self.store.connection() as connection:
            # SQLite-тың LIKE функциясы кирилл әріптерінің регистрін ажыратады,
            # сондықтан өз `kfold` функциямызды тіркейміз.
            connection.create_function('kfold', 1, fold, deterministic=True)
            yield connection

    # ---- оқу ----
    def search_restaurants(self, *, city=None, cuisine=None, max_check=None, min_check=None,
                           guests=None, keywords=(), limit=50) -> list:
        """Мейрамханаларды сүзгілер бойынша іздейді. Барлық шарт — AND.

        `keywords` берілсе, сөздердің кемінде біреуі атауында, мекенжайында,
        сипаттамасында немесе асханасында кездесуі керек.
        """
        where, params = [], []
        if city:
            where.append('kfold(r.city) = ?'); params.append(fold(city))
        if cuisine:
            where.append('kfold(r.cuisine) = ?'); params.append(fold(cuisine))
        if max_check is not None:
            where.append('r.price <= ?'); params.append(int(max_check))
        if min_check is not None:
            where.append('r.price >= ?'); params.append(int(min_check))
        if guests:
            where.append('EXISTS (SELECT 1 FROM restaurant_tables t WHERE t.restaurant_id = r.id AND t.capacity >= ?)')
            params.append(int(guests))
        words = [fold(k) for k in keywords if k]
        if words:
            haystack = "kfold(r.name || ' ' || r.address || ' ' || r.description || ' ' || r.cuisine)"
            where.append('(' + ' OR '.join(f"{haystack} LIKE ? ESCAPE '\\'" for _ in words) + ')')
            params.extend(_like(w) for w in words)
        sql = _SELECT + (' WHERE ' + ' AND '.join(where) if where else '') + ' ORDER BY r.rating DESC, r.id LIMIT ?'
        params.append(int(limit))
        with self._read() as connection:
            return [dict(row) for row in connection.execute(sql, params)]

    def get_restaurant(self, restaurant_id: int):
        with self._read() as connection:
            row = connection.execute(_SELECT + ' WHERE r.id = ?', (int(restaurant_id),)).fetchone()
        return dict(row) if row else None

    def all_restaurants(self) -> list:
        return self.search_restaurants(limit=1000)

    def cities(self) -> list:
        with self._read() as connection:
            return [r[0] for r in connection.execute('SELECT DISTINCT city FROM restaurants ORDER BY city')]

    def cuisines(self) -> list:
        with self._read() as connection:
            return [r[0] for r in connection.execute('SELECT DISTINCT cuisine FROM restaurants ORDER BY cuisine')]

    def price_range(self, city=None, cuisine=None):
        """(саны, ең арзан, ең қымбат) — нәтиже болмағанда нақты кеңес беру үшін."""
        where, params = [], []
        if city:
            where.append('kfold(city) = ?'); params.append(fold(city))
        if cuisine:
            where.append('kfold(cuisine) = ?'); params.append(fold(cuisine))
        sql = 'SELECT COUNT(*), MIN(price), MAX(price) FROM restaurants' + (' WHERE ' + ' AND '.join(where) if where else '')
        with self._read() as connection:
            return tuple(connection.execute(sql, params).fetchone())

    def counts_by(self, column: str, *, city=None, cuisine=None) -> list:
        """Қала немесе асхана бойынша мейрамхана саны: [(мән, саны), ...]."""
        if column not in ('city', 'cuisine'):  # баған атын параметрмен беру мүмкін емес, сондықтан тізіммен тексереміз
            raise ValueError('column')
        where, params = [], []
        if city:
            where.append('kfold(city) = ?'); params.append(fold(city))
        if cuisine:
            where.append('kfold(cuisine) = ?'); params.append(fold(cuisine))
        sql = f'SELECT {column}, COUNT(*) FROM restaurants' + (' WHERE ' + ' AND '.join(where) if where else '') + f' GROUP BY {column} ORDER BY COUNT(*) DESC, {column}'
        with self._read() as connection:
            return [(r[0], r[1]) for r in connection.execute(sql, params)]

    def reviews_for(self, restaurant_id: int, limit=5) -> list:
        with self._read() as connection:
            rows = connection.execute(
                'SELECT v.rating, v.comment, v.created_at, u.name AS author FROM reviews v '
                'JOIN users u ON u.id = v.user_id WHERE v.restaurant_id = ? ORDER BY v.created_at DESC LIMIT ?',
                (int(restaurant_id), int(limit)))
            return [dict(r) for r in rows]

    def table_counts(self) -> dict:
        """Әр кестедегі жазба саны (тексеру үшін)."""
        names = ('users', 'restaurants', 'restaurant_tables', 'bookings', 'reviews', 'favorites', 'payments')
        with self._read() as connection:
            return {n: connection.execute(f'SELECT COUNT(*) FROM {n}').fetchone()[0] for n in names}

    # ---- жазу ----
    def add_review(self, user_id: str, restaurant_id: int, rating: int, comment: str = '') -> None:
        """Пікір қосады немесе жаңартады (бір пайдаланушы — бір мейрамханаға бір пікір)."""
        if type(rating) is not int or not 1 <= rating <= 5:
            raise LocalError('Бағаны 1-ден 5-ке дейін таңдаңыз.')
        comment = (comment or '').strip()[:500]
        with self.store.connection(write=True) as connection:
            if not connection.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone():
                raise LocalError('Пайдаланушы табылмады.', 404)
            if not connection.execute('SELECT 1 FROM restaurants WHERE id=?', (restaurant_id,)).fetchone():
                raise LocalError('Мейрамхана табылмады.', 404)
            connection.execute(
                'INSERT INTO reviews(user_id,restaurant_id,rating,comment,created_at) VALUES(?,?,?,?,?) '
                'ON CONFLICT(user_id,restaurant_id) DO UPDATE SET rating=excluded.rating, comment=excluded.comment, created_at=excluded.created_at',
                (user_id, restaurant_id, rating, comment, stamp()))
