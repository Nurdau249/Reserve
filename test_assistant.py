"""Reserve AI мен дерекқорды (интерфейссіз) тексеру: python test_assistant.py"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from assistant import Assistant
from database import Database
from local_store import LocalClient, LocalError, LocalStore
from seed_data import ensure_demo_data, DEMO_PASSWORD
from text_analyzer import analyze


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.dir.name) / 'reservo.db')
        self.db = Database(self.store)

    def tearDown(self):
        self.dir.cleanup()


class SchemaTest(Base):
    def test_new_database_has_all_tables_and_foreign_keys_are_valid(self):
        ensure_demo_data(self.store)
        counts = self.db.table_counts()
        for table in ('users', 'restaurants', 'bookings', 'reviews', 'favorites'):
            self.assertGreater(counts[table], 0, table)
        con = sqlite3.connect(self.store.path)
        con.execute('PRAGMA foreign_keys=ON')
        self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0], '3')

    def test_seed_is_idempotent_and_keeps_original_restaurants(self):
        first = ensure_demo_data(self.store)
        before = self.db.table_counts()
        self.assertTrue(first['seeded'])
        self.assertFalse(ensure_demo_data(self.store)['seeded'])
        self.assertEqual(self.db.table_counts(), before)
        originals = [r for r in self.db.all_restaurants() if not r['is_test']]
        self.assertEqual(len(originals), 8)
        for r in self.db.all_restaurants():
            if r['is_test']:
                self.assertTrue(r['description'].startswith('[Тест деректері]'))

    def test_every_city_has_several_cuisines_and_prices(self):
        ensure_demo_data(self.store)
        for city in ('Астана', 'Алматы', 'Шымкент'):
            rows = self.db.search_restaurants(city=city)
            self.assertGreaterEqual(len(rows), 4, city)
            self.assertGreaterEqual(len({r['cuisine'] for r in rows}), 3, city)
            self.assertGreaterEqual(len({r['price'] for r in rows}), 4, city)

    def test_demo_passwords_are_hashed_and_login_works(self):
        ensure_demo_data(self.store)
        con = sqlite3.connect(self.store.path)
        for (hash_,) in con.execute('SELECT password_hash FROM users'):
            self.assertNotIn(DEMO_PASSWORD, hash_)
        client = LocalClient(self.store)
        state = client.login({'phone': '+77010000001', 'password': DEMO_PASSWORD})
        self.assertEqual(state['account']['name'], 'Айгерім Нұрланқызы')
        self.assertGreaterEqual(len(state['bookings']), 1)  # бар броньдау функциясы демо деректермен жұмыс істейді

    def test_foreign_keys_reject_orphans(self):
        self.db.all_restaurants()  # базаны құрады
        con = sqlite3.connect(self.store.path)
        con.execute('PRAGMA foreign_keys=ON')
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO reviews(user_id,restaurant_id,rating,comment,created_at) VALUES('nobody',1,5,'x','now')")
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO favorites(user_id,restaurant_id,created_at) VALUES('nobody',1,'now')")

    def test_review_validation_and_upsert(self):
        ensure_demo_data(self.store)
        client = LocalClient(self.store)
        client.login({'phone': '+77010000001', 'password': DEMO_PASSWORD})
        uid = client.token
        self.db.add_review(uid, 2, 4, 'жақсы')
        self.db.add_review(uid, 2, 5, 'өте жақсы')  # қайта жазса, жаңартылады
        self.assertEqual([r['rating'] for r in self.db.reviews_for(2) if r['author'].startswith('Айгерім')], [5])
        for bad in (0, 6, '5'):
            with self.assertRaises(LocalError):
                self.db.add_review(uid, 2, bad)
        with self.assertRaises(LocalError):
            self.db.add_review(uid, 9999, 5)

    def test_v1_database_migrates_to_v3_keeping_data(self):
        path = Path(self.dir.name) / 'old.db'
        db = sqlite3.connect(path)
        db.executescript('''
        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        INSERT INTO meta VALUES('schema','1');
        CREATE TABLE restaurants(id INTEGER PRIMARY KEY,name TEXT NOT NULL,city TEXT NOT NULL,address TEXT NOT NULL,cuisine TEXT NOT NULL,description TEXT NOT NULL,rating REAL NOT NULL,price INTEGER NOT NULL,image TEXT NOT NULL,opens TEXT NOT NULL,closes TEXT NOT NULL);
        INSERT INTO restaurants VALUES(1,'Ескі','Астана','Көше 1','Қазақ','сипаттама',4.5,4000,'room-1.jpg','10:00','22:00');
        CREATE TABLE restaurant_tables(id INTEGER PRIMARY KEY,restaurant_id INTEGER NOT NULL,capacity INTEGER NOT NULL);
        INSERT INTO restaurant_tables VALUES(11,1,4);
        CREATE TABLE bookings(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,table_id INTEGER NOT NULL,start TEXT NOT NULL,finish TEXT NOT NULL,guests INTEGER NOT NULL,name TEXT NOT NULL,phone TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL);
        INSERT INTO bookings VALUES('b1','ghost',11,'2030-01-01T19:00','2030-01-01T20:30',2,'А','+7','','confirmed','2030');
        CREATE TABLE favorites(user_id TEXT NOT NULL,restaurant_id INTEGER NOT NULL,PRIMARY KEY(user_id,restaurant_id));
        INSERT INTO favorites VALUES('ghost',1);
        ''')
        db.commit(); db.close()
        store = LocalStore(path)
        old = Database(store)
        self.assertEqual(old.get_restaurant(1)['name'], 'Ескі')
        con = sqlite3.connect(path)
        self.assertEqual(con.execute('SELECT COUNT(*) FROM bookings').fetchone()[0], 1)
        self.assertEqual(con.execute('SELECT COUNT(*) FROM favorites').fetchone()[0], 1)
        self.assertEqual(con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0], '3')
        self.assertNotEqual(con.execute('SELECT created_at FROM restaurants').fetchone()[0], '')
        self.assertTrue(path.with_suffix('.v1.bak').exists())


class AnalyzerTest(unittest.TestCase):
    def check(self, message, **expected):
        q = analyze(message)
        for key, value in expected.items():
            self.assertEqual(getattr(q, key), value, f'{message!r}: {key}')
        return q

    def test_examples_from_the_spec(self):
        self.check('Астанадан қазақ асханасы бар мейрамхана тап', city='Астана', cuisine='Қазақ', max_check=None)
        self.check('Алматыдан 7000 теңгеге дейінгі ресторан ұсын', city='Алматы', max_check=7000)
        self.check('Шымкенттен итальян асханасын тап', city='Шымкент', cuisine='Итальян')
        self.check('Астанада арзан кафе бар ма?', city='Астана', cuisine='Кофехана', max_check=5000, price_word='cheap')
        self.check('Маған екі адамға арналған мейрамхана керек', city=None, guests=2)
        self.check('Қандай мейрамхананы ұсынасың?', city=None, intent='search')
        self.check('Астанадан 5000 теңгеге дейін қазақ асханасын ұсын', city='Астана', cuisine='Қазақ', max_check=5000)

    def test_spelling_variants_and_numbers(self):
        for city, variants in {'Астана': ['астанада', 'АСТАНАДАН', 'Astana', 'астананың'],
                               'Алматы': ['алматыда', 'Алматыдағы', 'almaty'],
                               'Шымкент': ['шымкентте', 'Шымкенттен', 'шимкент', 'Shymkent']}.items():
            for v in variants:
                self.assertEqual(analyze(f'{v} мейрамхана').city, city, v)
        self.assertEqual(analyze('казак асханасы').cuisine, 'Қазақ')   # Қ орнына К
        self.assertEqual(analyze('кафехана бар ма').cuisine, 'Кофехана')
        self.assertEqual(analyze('5 000 теңгеге дейін').max_check, 5000)
        self.assertEqual(analyze('7к дейін').max_check, 7000)
        self.assertEqual(analyze('жеті мың теңгеден артық').min_check, 7000)
        q = analyze('3000-6000 ₸')
        self.assertEqual((q.min_check, q.max_check), (3000, 6000))
        self.assertEqual(analyze('4 адамға').guests, 4)
        self.assertEqual(analyze('төрт кісіге').guests, 4)
        self.assertEqual(analyze('2-ші туралы').ordinal, 2)

    def test_conversation_intents(self):
        self.assertEqual(analyze('Сәлем').intent, 'greeting')
        self.assertEqual(analyze('Рахмет').intent, 'thanks')
        self.assertEqual(analyze('екіншісін броньдағым келеді').intent, 'book')
        self.assertEqual(analyze('asdf qwerty').intent, 'search')  # мүмкін атау, базадан тексеріледі


class AssistantTest(Base):
    def setUp(self):
        super().setUp()
        ensure_demo_data(self.store)
        self.ai = Assistant(self.db)

    def names(self, reply):
        return [r['name'] for r in reply.restaurants]

    def test_results_match_filters_and_exist_in_database(self):
        reply = self.ai.respond('Астанадан 5000 теңгеге дейін қазақ асханасын ұсын')
        self.assertTrue(reply.restaurants)
        real = {r['id']: r for r in self.db.all_restaurants()}
        for r in reply.restaurants:
            self.assertEqual((r['city'], r['cuisine']), ('Астана', 'Қазақ'))
            self.assertLessEqual(r['average_check'], 5000)
            self.assertEqual(real[r['id']]['name'], r['name'])  # ойдан шығарылмаған
        self.assertEqual(self.names(reply), ['Көк бұлақ'])

    def test_missing_city_asks_then_continues(self):
        reply = self.ai.respond('Маған екі адамға арналған мейрамхана керек')
        self.assertEqual(reply.text, 'Қай қаладан мейрамхана іздеп жүрсіз?')
        self.assertFalse(reply.restaurants)
        reply = self.ai.respond('Алматы')
        self.assertTrue(reply.restaurants)
        self.assertTrue(all(r['city'] == 'Алматы' for r in reply.restaurants))

    def test_ranking_prefers_better_rated(self):
        reply = self.ai.respond('Алматыда мейрамхана')
        ratings = [r['rating'] for r in reply.restaurants]
        self.assertEqual(ratings, sorted(ratings, reverse=True))

    def test_cheap_sorts_towards_low_price_and_respects_limit(self):
        reply = self.ai.respond('Шымкентте арзан кафе')
        self.assertTrue(all(r['average_check'] <= 5000 for r in reply.restaurants))

    def test_empty_results_are_honest_and_use_real_numbers(self):
        reply = self.ai.respond('Астанадан 2000 теңгеге дейін қазақ асханасын ұсын')
        self.assertFalse(reply.restaurants)
        self.assertIn('табылмады', reply.text)
        self.assertIn('3500', reply.text)  # базадағы ең арзан қазақ орны
        reply = self.ai.respond('Алматыда 12 адамға мейрамхана тап')
        self.assertFalse(reply.restaurants)
        self.assertIn('8', reply.text)

    def test_unknown_word_is_reported_not_silently_ignored(self):
        reply = self.ai.respond('Алматыдан қытай асханасы')
        self.assertIn('қытай', reply.text)
        self.assertIn('табылмады', reply.text)

    def test_select_and_book_hand_off_to_existing_booking(self):
        self.ai.respond('Шымкенттен итальян асханасын тап')
        reply = self.ai.respond('Броньдау: 1-ші')
        self.assertEqual(reply.book['name'], 'Roma piccola')   # UI осыны window.book()-ке береді
        reply = self.ai.respond('Dala kitchen туралы айтшы')
        self.assertEqual(self.names(reply), ['Dala kitchen'])
        self.assertIsNone(reply.book)

    def test_sql_injection_text_is_harmless(self):
        before = self.db.table_counts()
        for text in ["Астана'; DROP TABLE restaurants;--", "% _ \\ ' \" --", "Алматы' OR '1'='1"]:
            self.ai.respond(text)
        self.assertEqual(self.db.table_counts(), before)

    def test_guest_count_filters_by_table_capacity(self):
        rows = self.db.search_restaurants(city='Астана', guests=8)
        self.assertTrue(rows)
        self.assertEqual(self.db.search_restaurants(city='Астана', guests=9), [])


if __name__ == '__main__':
    unittest.main()
