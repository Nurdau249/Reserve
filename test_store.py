"""Интерфейссіз логика тексеруі: python test_store.py"""
import sqlite3
import tempfile
import unittest
import uuid
from datetime import timedelta
from pathlib import Path

from local_store import LocalClient, LocalError, LocalStore, kz_now


def when(days=2, hhmm='19:00'):
    return (kz_now() + timedelta(days=days)).strftime('%Y-%m-%d') + 'T' + hhmm


def booking(rid=1, guests=2, start=None, **extra):
    data = {'action': 'hold', 'id': uuid.uuid4().hex, 'restaurantId': rid, 'start': start or when(),
            'guests': guests, 'name': 'Амина', 'phone': '+7 700 000 00 00', 'note': ''}
    data.update(extra)
    return data


def pay(client, data, kaspi='+7 701 111 22 33'):
    return client.change({'action': 'pay', 'id': data['id'], 'kaspiPhone': kaspi})


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.dir.name) / 'reservo.db')
        self.client = self.make_client('amina@test.kz', 'Амина')

    def make_client(self, email, name='Қонақ'):
        client = LocalClient(self.store)
        client.register({'name': name, 'email': email, 'password': 'secret1'})
        return client

    def tearDown(self):
        self.dir.cleanup()

    def paid(self, **kw):
        data = booking(**kw)
        self.client.change(data)
        pay(self.client, data)
        return data

    # ---- аккаунт ----
    def test_guest_sees_catalog_but_cannot_change(self):
        guest = LocalClient(self.store)
        state = guest.state()
        self.assertEqual(len(state['restaurants']), 8)
        self.assertIsNone(state['account'])
        with self.assertRaises(LocalError) as error:
            guest.change(booking())
        self.assertEqual(error.exception.status, 401)

    def test_register_login_logout(self):
        again = LocalClient(self.store)
        state = again.login({'email': ' Amina@Test.KZ ', 'password': 'secret1'})  # регистр мен бос орын маңызды емес
        self.assertEqual(state['account']['email'], 'amina@test.kz')
        again.logout()
        self.assertIsNone(again.state()['account'])
        with self.assertRaises(LocalError) as error:
            again.login({'email': 'amina@test.kz', 'password': 'wrong'})
        self.assertEqual(error.exception.status, 401)
        with self.assertRaises(LocalError) as error:  # бір email-ге екі аккаунт болмайды
            LocalClient(self.store).register({'name': 'X', 'email': 'AMINA@test.kz', 'password': 'secret1'})
        self.assertEqual(error.exception.status, 409)
        with self.assertRaises(LocalError):
            LocalClient(self.store).register({'name': 'X', 'email': 'x@test.kz', 'password': '123'})

    def test_phone_is_not_accepted_as_login(self):
        with self.assertRaises(LocalError):
            LocalClient(self.store).register({'name': 'X', 'email': '+77000000009', 'password': 'secret1'})
        with self.assertRaises(LocalError):
            LocalClient(self.store).register({'name': 'X', 'email': 'no-at-sign', 'password': 'secret1'})

    def test_password_is_not_stored_in_plain_text(self):
        with sqlite3.connect(self.store.path) as db:
            row = db.execute('SELECT salt,password_hash FROM users').fetchone()
        self.assertNotIn('secret1', ' '.join(row))

    # ---- брондау және төлем ----
    def test_catalog(self):
        self.assertEqual(len(self.client.state()['restaurants']), 8)
        self.assertEqual(self.client.admin('tables')['total'], 48)

    def test_hold_then_pay_confirms(self):
        data = booking()
        state = self.client.change(data)
        self.assertEqual(state['bookings'][0]['status'], 'pending')
        self.assertEqual(state['bookings'][0]['amount'], 2000)  # 1000 ₸ × 2 қонақ
        state = pay(self.client, data)
        self.assertEqual(state['bookings'][0]['status'], 'confirmed')
        self.assertTrue(state['bookings'][0]['reference'].startswith('KSP-'))
        self.assertEqual(self.client.admin('payments')['total'], 1)
        pay(self.client, data)  # қайта басу екінші төлем жасамайды
        self.assertEqual(self.client.admin('payments')['total'], 1)

    def test_pending_hold_blocks_other_users(self):
        other = self.make_client('user02@test.kz', 'Дана')
        first = booking(guests=8)  # мейрамханада 8 орынды жалғыз үстел бар
        self.client.change(first)  # төлем әлі жоқ, бірақ үстел ұсталған
        with self.assertRaises(LocalError) as error:
            other.change(booking(guests=8))
        self.assertEqual(error.exception.status, 409)
        busy = {t['number']: t['busy'] for t in other.availability(1, when())['tables']}
        self.assertTrue(busy[6])
        pay(self.client, first)
        self.assertEqual(other.state()['bookings'], [])  # басқаның брондары көрінбейді

    def test_expired_hold_frees_table_and_cannot_be_paid(self):
        other = self.make_client('user02@test.kz', 'Дана')
        first = booking(guests=8)
        self.client.change(first)
        with sqlite3.connect(self.store.path) as db:  # ұстау мерзімі өтті деп есептейміз
            db.execute("UPDATE bookings SET hold_until=?", ((kz_now() - timedelta(seconds=5)).isoformat(timespec='seconds'),))
        self.assertEqual(self.client.state()['bookings'], [])  # төленбеген бронь тізімнен кетті
        other_booking = booking(guests=8)
        other.change(other_booking)  # үстел босап қалды
        with self.assertRaises(LocalError) as error:
            pay(self.client, first)
        self.assertEqual(error.exception.status, 409)
        pay(other, other_booking)

    def test_payment_failure_keeps_hold(self):
        data = booking()
        self.client.change(data)
        with self.assertRaises(LocalError) as error:
            pay(self.client, data, kaspi='+7 701 000 0000')  # демо: ...0000 — сәтсіз
        self.assertEqual(error.exception.status, 402)
        self.assertEqual(self.client.state()['bookings'][0]['status'], 'pending')
        self.assertEqual(self.client.admin('payments')['total'], 0)
        pay(self.client, data)  # басқа нөмірмен қайта көруге болады
        self.assertEqual(self.client.state()['bookings'][0]['status'], 'confirmed')

    def test_choose_table_and_availability_map(self):
        tables = self.client.availability(1, when())['tables']
        self.assertEqual([t['capacity'] for t in tables], [2, 2, 4, 4, 6, 8])
        self.assertEqual([t['number'] for t in tables], [1, 2, 3, 4, 5, 6])
        chosen = tables[3]['id']
        data = booking(guests=3, tableId=chosen)
        self.client.change(data)
        self.assertEqual(self.client.state()['bookings'][0]['table_id'], chosen)
        self.assertTrue(next(t for t in self.client.availability(1, when())['tables'] if t['id'] == chosen)['busy'])
        with self.assertRaises(LocalError) as error:  # дәл сол үстелді қайта алуға болмайды
            self.client.change(booking(guests=3, tableId=chosen))
        self.assertEqual(error.exception.status, 409)
        with self.assertRaises(LocalError):  # 2 орынды үстелге 3 қонақ сыймайды
            self.client.change(booking(guests=3, tableId=tables[0]['id']))

    def test_book_and_conflict(self):
        self.paid(guests=8)
        with self.assertRaises(LocalError) as error:
            self.client.change(booking(guests=8))
        self.assertEqual(error.exception.status, 409)
        self.paid(guests=8, start=when(hhmm='21:00'))  # 19:00–20:30 соң бос

    def test_cancel_frees_table_and_refunds(self):
        first = self.paid(guests=8)
        self.client.change({'action': 'cancel', 'id': first['id']})
        self.assertEqual(self.client.admin('payments')['rows'][0]['status'], 'refunded')
        self.paid(guests=8)

    def test_cancel_pending_hold(self):
        data = booking(guests=8)
        self.client.change(data)
        self.client.change({'action': 'cancel', 'id': data['id']})
        self.client.change(booking(guests=8))

    def test_cannot_touch_foreign_booking(self):
        other = self.make_client('user02@test.kz', 'Дана')
        data = self.paid()
        for action in ('cancel', 'delete', 'pay'):
            with self.assertRaises(LocalError) as error:
                other.change({'action': action, 'id': data['id'], 'kaspiPhone': '+77011112233'})
            self.assertEqual(error.exception.status, 404)

    def test_delete(self):
        data = self.paid()
        with self.assertRaises(LocalError) as error:
            self.client.change({'action': 'delete', 'id': data['id']})
        self.assertEqual(error.exception.status, 409)
        self.client.change({'action': 'cancel', 'id': data['id']})
        state = self.client.change({'action': 'delete', 'id': data['id']})
        self.assertEqual(state['bookings'], [])
        with self.assertRaises(LocalError) as error:
            self.client.change({'action': 'delete', 'id': data['id']})
        self.assertEqual(error.exception.status, 404)

    def test_reschedule_confirmed_only(self):
        first = booking()
        self.client.change(first)
        with self.assertRaises(LocalError):  # төленбеген броньды ауыстыруға болмайды
            self.client.change(dict(first, action='reschedule', start=when(hhmm='20:00')))
        pay(self.client, first)
        state = self.client.change(dict(first, action='reschedule', guests=4, start=when(hhmm='20:00')))
        self.assertEqual(state['bookings'][0]['guests'], 4)
        self.assertEqual(state['bookings'][0]['start'][11:], '20:00')
        self.assertEqual(state['bookings'][0]['status'], 'confirmed')

    def test_idempotent_hold(self):
        data = booking()
        self.client.change(data)
        self.client.change(data)
        self.assertEqual(len(self.client.state()['bookings']), 1)

    def test_favorite_and_profile(self):
        state = self.client.change({'action': 'favorite', 'restaurantId': 3, 'saved': True})
        self.assertEqual(sum(r['favorite'] for r in state['restaurants']), 1)
        other = self.make_client('user02@test.kz', 'Дана')
        self.assertEqual(sum(r['favorite'] for r in other.state()['restaurants']), 0)  # әр адамның өз тізімі
        state = self.client.change({'action': 'favorite', 'restaurantId': 3, 'saved': False})
        self.assertEqual(sum(r['favorite'] for r in state['restaurants']), 0)
        state = self.client.change({'action': 'profile', 'name': 'Амина С.', 'phone': '+77001234567'})
        self.assertEqual(state['profile']['name'], 'Амина С.')
        with self.assertRaises(LocalError):  # телефон форматы қате болса қабылданбайды
            other.change({'action': 'profile', 'name': 'Дана', 'phone': '123'})

    def test_validation(self):
        with self.assertRaises(LocalError):
            self.client.change(booking(phone='123'))
        with self.assertRaises(LocalError):
            self.client.change(booking(guests=9))
        with self.assertRaises(LocalError):
            self.client.change(booking(start=when(days=-1)))
        with self.assertRaises(LocalError):
            self.client.change(booking(start=when(hhmm='22:30')))
        with self.assertRaises(LocalError):
            self.client.change(booking(start=when(days=120)))
        self.assertEqual(self.client.state()['bookings'], [])

    # ---- мейрамханалар: қосу, өзгерту, жою ----
    def restaurant(self, **extra):
        data = {'action': 'restaurant_save', 'id': None, 'name': 'Жаңа кафе', 'city': 'Алматы', 'address': 'Абай, 1',
                'cuisine': 'Қазақ', 'description': 'Сынақ', 'rating': 4.5, 'price': 5000,
                'image': 'room-1.jpg', 'opens': '10:00', 'closes': '22:00'}
        data.update(extra)
        return data

    def test_restaurant_add_edit_search_delete(self):
        state = self.client.change(self.restaurant())
        self.assertEqual(len(state['restaurants']), 9)
        new = next(r for r in state['restaurants'] if r['name'] == 'Жаңа кафе')
        self.assertEqual(self.client.availability(new['id'], when())['tables'][5]['capacity'], 8)  # 6 үстел жасалды
        state = self.client.change(self.restaurant(id=new['id'], name='Өзгертілген', price=6000))
        self.assertEqual(next(r for r in state['restaurants'] if r['id'] == new['id'])['name'], 'Өзгертілген')
        self.assertEqual(self.client.admin('restaurants')['total'], 9)
        state = self.client.change({'action': 'restaurant_delete', 'id': new['id']})
        self.assertEqual(len(state['restaurants']), 8)
        self.assertEqual(self.client.admin('tables')['total'], 48)  # үстелдері де өшті

    def test_restaurant_with_bookings_cannot_be_deleted_or_shortened(self):
        self.paid(guests=2)  # 19:00–20:30
        with self.assertRaises(LocalError) as error:
            self.client.change({'action': 'restaurant_delete', 'id': 1})
        self.assertEqual(error.exception.status, 409)
        with self.assertRaises(LocalError) as error:  # 19:00 брон 18:00-ге дейін жабылатын кезге сыймайды
            self.client.change(self.restaurant(id=1, opens='10:00', closes='19:30'))
        self.assertEqual(error.exception.status, 409)
        self.client.change(self.restaurant(id=1, opens='10:00', closes='23:00'))  # ұзарту — болады

    def test_restaurant_validation(self):
        for bad in ({'rating': 7}, {'price': -1}, {'name': ''}, {'opens': '25:00'}, {'opens': '10:00', 'closes': '11:00'}, {'image': '../x.jpg'}, {'image': 'nope.jpg'}):
            with self.assertRaises(LocalError, msg=str(bad)):
                self.client.change(self.restaurant(**bad))
        with self.assertRaises(LocalError):
            LocalClient(self.store).change(self.restaurant())  # қонақ өзгерте алмайды
        self.assertEqual(len(self.client.state()['restaurants']), 8)

    def test_old_v1_database_is_migrated(self):
        path = Path(self.dir.name) / 'old.db'
        db = sqlite3.connect(path)
        db.executescript('''
        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        INSERT INTO meta VALUES('schema','1'),('owner','x');
        CREATE TABLE restaurants(id INTEGER PRIMARY KEY,name TEXT NOT NULL,city TEXT NOT NULL,address TEXT NOT NULL,cuisine TEXT NOT NULL,description TEXT NOT NULL,rating REAL NOT NULL,price INTEGER NOT NULL,image TEXT NOT NULL,opens TEXT NOT NULL,closes TEXT NOT NULL);
        CREATE TABLE restaurant_tables(id INTEGER PRIMARY KEY,restaurant_id INTEGER NOT NULL,capacity INTEGER NOT NULL);
        CREATE TABLE bookings(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,table_id INTEGER NOT NULL,start TEXT NOT NULL,finish TEXT NOT NULL,guests INTEGER NOT NULL,name TEXT NOT NULL,phone TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE favorites(user_id TEXT NOT NULL,restaurant_id INTEGER NOT NULL,PRIMARY KEY(user_id,restaurant_id));
        ''')
        db.commit(); db.close()
        client = LocalClient(LocalStore(path))
        client.register({'name': 'Амина', 'email': 'amina@old.kz', 'password': 'secret1'})
        self.assertEqual(client.state()['account']['name'], 'Амина')
        self.assertTrue(path.with_suffix('.v1.bak').exists())

    def test_v3_phone_accounts_are_migrated_to_v4(self):
        """Телефонмен тіркелген ескі аккаунттар, броньдар мен таңдаулылар жоғалмайды."""
        path = Path(self.dir.name) / 'v3.db'
        LocalClient(LocalStore(path)).state()  # жаңа база жасалады (v4)
        db = sqlite3.connect(path)
        db.executescript('''
        DROP TABLE users;
        CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL UNIQUE,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL,email TEXT,is_demo INTEGER NOT NULL DEFAULT 0);
        CREATE UNIQUE INDEX users_email ON users(email) WHERE email IS NOT NULL;
        UPDATE meta SET value='3' WHERE key='schema';
        ''')
        from local_store import _hash
        salt = b'0123456789abcdef'
        db.execute("INSERT INTO users VALUES('u1','Ескі','+77001112233',?,?,'2026-01-01',NULL,0)", (salt.hex(), _hash('secret1', salt)))
        db.execute("INSERT INTO users VALUES('u2','Демо','+77001112244',?,?,'2026-01-01','Demo@Reserve.Test',1)", (salt.hex(), _hash('secret1', salt)))
        db.execute("INSERT INTO favorites(user_id,restaurant_id) VALUES('u1',1)")
        db.commit(); db.close()
        client = LocalClient(LocalStore(path))
        state = client.login({'email': 'demo@reserve.test', 'password': 'secret1'})  # email кіші әріпке келтірілді
        self.assertEqual(state['account']['email'], 'demo@reserve.test')
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM users').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT count(*) FROM favorites').fetchone()[0], 1)  # DROP TABLE каскад жасамады
            self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0], '4')
        # email-сіз ескі аккаунт өз email-ін қоса алады емес, бірақ жаңа аккаунттар телефонсыз тіркеле алады
        LocalClient(LocalStore(path)).register({'name': 'Жаңа', 'email': 'new@test.kz', 'password': 'secret1'})
        LocalClient(LocalStore(path)).register({'name': 'Жаңа2', 'email': 'new2@test.kz', 'password': 'secret1'})

    def test_profile_phone_is_optional(self):
        state = self.client.change({'action': 'profile', 'name': 'Амина', 'phone': ''})
        self.assertEqual(state['profile']['phone'], '')
        state = self.client.change({'action': 'profile', 'name': 'Амина', 'phone': '8 700 111 22 33'})
        self.assertEqual(state['profile']['phone'], '+77001112233')

    def test_viewer_does_not_touch_foreign_files(self):
        foreign = Path(self.dir.name) / 'other.db'
        foreign.write_bytes(b'not a database at all')
        with self.assertRaises(LocalError):
            LocalClient(LocalStore(foreign, create=False)).state()

    def test_backup(self):
        self.paid()
        copy = Path(self.dir.name) / 'copy.db'
        self.store.backup_to(copy)
        self.assertEqual(LocalClient(LocalStore(copy, create=False)).admin('bookings')['total'], 1)


if __name__ == '__main__':
    unittest.main()
