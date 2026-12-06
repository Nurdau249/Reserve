"""Reserve AI-ды сынау үшін тестілік деректер.

* Мейрамханалар `is_test=1` деп белгіленеді, сипаттамасы «[Тест деректері]» деп басталады.
  Бұл ойдан шығарылған орындар, нақты мейрамхана емес.
* Пайдаланушылар `is_demo=1` (құпиясөз барлығына: demo123).
* Бар жазбалар өшірілмейді. Бір рет қана қосылады (meta кестесінде `demo_seeded` белгісі).

Қолмен іске қосу:  python seed_data.py
"""
from __future__ import annotations
import os
import uuid
from datetime import datetime, timedelta, timezone

from local_store import (LocalStore, DEPOSIT_PER_GUEST, _hash, _tables, kz_now, stamp)

TEST_NOTE = '[Тест деректері] '
DEMO_PASSWORD = 'demo123'

# (атауы, қала, асхана, орташа чек, рейтинг, мекенжай, сурет, ашылу, жабылу)
TEST_RESTAURANTS = [
    ('Көк бұлақ',        'Астана',  'Қазақ',     3500, 4.5, 'Тест көшесі, 12',  'room-4.jpg', '10:00', '22:00'),
    ('Bella Astana',     'Астана',  'Итальян',   6500, 4.4, 'Тест көшесі, 25',  'room-3.jpg', '11:00', '23:00'),
    ('Nomad grill',      'Астана',  'Шығыс',     4200, 4.3, 'Тест даңғылы, 7',  'room-2.jpg', '11:00', '23:00'),
    ('Жұлдыз кафесі',    'Астана',  'Кофехана',  2500, 4.2, 'Тест көшесі, 3',   'room-1.jpg', '08:00', '21:00'),
    ('Euro plaza',       'Астана',  'Еуропалық', 9500, 4.6, 'Тест даңғылы, 40', 'room-4.jpg', '12:00', '23:00'),
    ('Алатау дастарқан', 'Алматы',  'Қазақ',     4500, 4.6, 'Тест көшесі, 18',  'room-1.jpg', '10:00', '23:00'),
    ('Napoli express',   'Алматы',  'Итальян',   3800, 4.1, 'Тест көшесі, 56',  'room-3.jpg', '10:00', '22:00'),
    ('Silk road lounge', 'Алматы',  'Шығыс',     7200, 4.5, 'Тест даңғылы, 91', 'room-2.jpg', '12:00', '23:00'),
    ('Coffee tau',       'Алматы',  'Кофехана',  2200, 4.4, 'Тест көшесі, 9',   'room-1.jpg', '08:00', '21:00'),
    ('Тұран үйі',        'Шымкент', 'Қазақ',     3000, 4.3, 'Тест көшесі, 21',  'room-2.jpg', '10:00', '22:00'),
    ('Roma piccola',     'Шымкент', 'Итальян',   5000, 4.4, 'Тест көшесі, 33',  'room-3.jpg', '11:00', '22:00'),
    ('Шарқ сарайы',      'Шымкент', 'Шығыс',     3600, 4.5, 'Тест даңғылы, 5',  'room-4.jpg', '10:00', '23:00'),
    ('Evropa bistro',    'Шымкент', 'Еуропалық', 6800, 4.2, 'Тест көшесі, 48',  'room-2.jpg', '11:00', '23:00'),
    ('Шай хана Шым',     'Шымкент', 'Кофехана',  1800, 4.0, 'Тест көшесі, 2',   'room-1.jpg', '08:00', '20:00'),
]

# (аты, телефон, email)
DEMO_USERS = [
    ('Айгерім Нұрланқызы',   '+77010000001', 'aigerim@reserve.test'),
    ('Әлихан Серікұлы',      '+77010000002', 'alikhan@reserve.test'),
    ('Дана Бекова',          '+77010000003', 'dana@reserve.test'),
    ('Ерлан Мұратов',        '+77010000004', 'erlan@reserve.test'),
    ('Салтанат Қайратқызы',  '+77010000005', 'saltanat@reserve.test'),
    ('Мадияр Әбдірахманов',  '+77010000006', 'madiyar@reserve.test'),
]

# (пайдаланушы №, мейрамхана атауы, күн ығысуы, уақыт, қонақ, статус)
DEMO_BOOKINGS = [
    (0, 'Sary — заманауи асхана', 3, '19:00', 2, 'confirmed'),
    (1, 'Aspan terrace', 5, '18:00', 4, 'confirmed'),
    (2, 'Pasta, amore', 2, '13:00', 3, 'confirmed'),
    (5, 'Saffron courtyard', 7, '19:00', 6, 'cancelled'),
    (3, 'Dala kitchen', -10, '19:00', 2, 'confirmed'),
    (4, 'Qonaq garden', -4, '18:00', 5, 'confirmed'),
    (0, 'Алатау дастарқан', -20, '13:00', 2, 'confirmed'),
    (2, 'Тұран үйі', -6, '18:00', 3, 'confirmed'),
    (5, 'Napoli express', -15, '13:00', 2, 'confirmed'),
    (1, 'Coffee tau', -8, '13:00', 2, 'confirmed'),
    (3, 'Sary — заманауи асхана', -30, '19:00', 4, 'confirmed'),
    (0, 'Brew & brunch', -12, '13:00', 2, 'confirmed'),
]

# Өткен броньдарға пікірлер: (пайдаланушы №, мейрамхана, баға, пікір)
DEMO_REVIEWS = [
    (3, 'Dala kitchen', 5, 'Ет тағамдары өте дәмді, қызмет көрсету жылдам.'),
    (4, 'Qonaq garden', 4, 'Бақ жайлы, баға қолайлы. Кешкісін адам көп.'),
    (0, 'Алатау дастарқан', 5, 'Бесбармақ пен қазы тамаша болды.'),
    (2, 'Тұран үйі', 4, 'Отбасымен бардық, үстел тез табылды.'),
    (5, 'Napoli express', 4, 'Паста жақсы, күту уақыты қысқа.'),
    (1, 'Coffee tau', 5, 'Кофесі күшті, таңғы ас дәмді.'),
    (3, 'Sary — заманауи асхана', 5, 'Интерьер әдемі, мәзір қызықты.'),
    (0, 'Brew & brunch', 4, 'Брантчқа ыңғайлы орын.'),
]

DEMO_FAVORITES = {0: ['Sary — заманауи асхана', 'Coffee tau'], 1: ['Aspan terrace', 'Silk road lounge', 'Euro plaza'],
                  2: ['Pasta, amore', 'Roma piccola'], 3: ['Dala kitchen', 'Көк бұлақ'],
                  4: ['Qonaq garden', 'Тұран үйі', 'Шарқ сарайы'], 5: ['Saffron courtyard', 'Napoli express']}


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


def ensure_demo_data(store: LocalStore | None = None) -> dict:
    """Тестілік деректерді бір рет қосады. Қайта шақырса, ештеңе өзгертпейді."""
    store = store or LocalStore()
    with store.connection() as connection:  # оқу: бұрын қосылған ба?
        if connection.execute("SELECT 1 FROM meta WHERE key='demo_seeded'").fetchone():
            return {'seeded': False}
    summary = {'seeded': True, 'restaurants': 0, 'users': 0, 'bookings': 0, 'reviews': 0, 'favorites': 0}
    with store.connection(write=True) as connection:
        if connection.execute("SELECT 1 FROM meta WHERE key='demo_seeded'").fetchone():
            return {'seeded': False}  # басқа терезе үлгерген
        # --- мейрамханалар (бар атаулар қайталанбайды) ---
        for name, city, cuisine, price, rating, address, image, opens, closes in TEST_RESTAURANTS:
            if connection.execute('SELECT 1 FROM restaurants WHERE name=?', (name,)).fetchone():
                continue
            rid = connection.execute('SELECT COALESCE(MAX(id),0)+1 FROM restaurants').fetchone()[0]
            description = TEST_NOTE + f'{cuisine} асханасы, {city}. Орташа чек шамамен {price} ₸.'
            connection.execute(
                'INSERT INTO restaurants(id,name,city,address,cuisine,description,rating,price,image,opens,closes,phone,created_at,is_test) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)',
                (rid, name, city, address, cuisine, description, rating, price, image, opens, closes,
                 f'+7700000{rid:04d}', stamp()))
            for i, capacity in enumerate([2, 2, 4, 4, 6, 8]):
                connection.execute('INSERT INTO restaurant_tables VALUES(?,?,?)', (rid * 10 + i + 1, rid, capacity))
            summary['restaurants'] += 1
        ids = {r['name']: r['id'] for r in connection.execute('SELECT id,name FROM restaurants')}
        # --- пайдаланушылар ---
        user_ids = []
        for name, phone, email in DEMO_USERS:
            row = connection.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
            if row:
                user_ids.append(row['id'])
                continue
            user_id, salt = uuid.uuid4().hex, os.urandom(16)
            connection.execute(
                'INSERT INTO users(id,name,phone,salt,password_hash,created_at,email,is_demo) VALUES(?,?,?,?,?,?,?,1)',
                (user_id, name, phone, salt.hex(), _hash(DEMO_PASSWORD, salt), _now_utc(), email))
            user_ids.append(user_id)
            summary['users'] += 1
        # --- броньдар (стол бос екені _tables арқылы тексеріледі) ---
        now = kz_now()
        for u, title, shift, hhmm, guests, status in DEMO_BOOKINGS:
            rid = ids.get(title)
            if rid is None:
                continue
            day = (now + timedelta(days=shift)).strftime('%Y-%m-%d')
            start = f'{day}T{hhmm}'
            finish = (datetime.strptime(start, '%Y-%m-%dT%H:%M') + timedelta(minutes=90)).isoformat(timespec='minutes')
            hours = connection.execute('SELECT opens,closes FROM restaurants WHERE id=?', (rid,)).fetchone()
            if start[11:] < hours['opens'] or finish[11:] > hours['closes']:
                continue
            table = next((t for t in sorted(_tables(connection, rid, start, finish), key=lambda t: (t['capacity'], t['id']))
                          if not t['busy'] and t['capacity'] >= guests), None)
            if not table:
                continue
            booking_id, amount = uuid.uuid4().hex, DEPOSIT_PER_GUEST * guests
            name, phone = DEMO_USERS[u][0], DEMO_USERS[u][1]
            connection.execute(
                'INSERT INTO bookings(id,user_id,table_id,start,finish,guests,name,phone,note,status,created_at,hold_until,amount) '
                "VALUES(?,?,?,?,?,?,?,?,'',?,?,'',?)",
                (booking_id, user_ids[u], table['id'], start, finish, guests, name, phone, status, _now_utc(), amount))
            connection.execute(
                "INSERT INTO payments VALUES(?,?,?,?,'kaspi',?,?,?)",
                (uuid.uuid4().hex, booking_id, user_ids[u], amount, 'refunded' if status == 'cancelled' else 'paid',
                 'DEMO-' + uuid.uuid4().hex[:8].upper(), _now_utc()))
            summary['bookings'] += 1
        # --- пікірлер мен таңдаулылар ---
        for u, title, rating, comment in DEMO_REVIEWS:
            if title in ids:
                connection.execute(
                    'INSERT OR IGNORE INTO reviews(user_id,restaurant_id,rating,comment,created_at) VALUES(?,?,?,?,?)',
                    (user_ids[u], ids[title], rating, comment, stamp()))
                summary['reviews'] += 1
        for u, titles in DEMO_FAVORITES.items():
            for title in titles:
                if title in ids:
                    connection.execute('INSERT OR IGNORE INTO favorites(user_id,restaurant_id,created_at) VALUES(?,?,?)',
                                       (user_ids[u], ids[title], stamp()))
                    summary['favorites'] += 1
        connection.execute("INSERT OR REPLACE INTO meta VALUES('demo_seeded',?)", (stamp(),))
    return summary


if __name__ == '__main__':
    from database import Database
    store = LocalStore()
    print('Қосылды:', ensure_demo_data(store))
    print('Файл:', store.path)
    print('Кестелер:', Database(store).table_counts())
