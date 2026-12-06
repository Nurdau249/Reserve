"""API тексеруі: сервер ағында іске қосылып, ApiClient арқылы шынайы HTTP сұраулар жіберіледі.
Іске қосу:  python test_api.py
"""
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path

import api_server
from api_client import ApiClient
from local_store import LocalError, LocalStore, kz_now


def when(days=2, hhmm='19:00'):
    return (kz_now() + timedelta(days=days)).strftime('%Y-%m-%d') + 'T' + hhmm


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        api_server.store = LocalStore(Path(cls.dir.name) / 'reservo.db')
        api_server.sessions.clear()
        cls.server = api_server.create_server('127.0.0.1', 0)  # бос порт
        cls.url = 'http://127.0.0.1:%d' % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.dir.cleanup()

    def client(self):
        c = ApiClient(self.url)
        c.store = api_server.store
        return c

    def test_health_and_guest_catalog(self):
        c = self.client()
        self.assertTrue(c.ping())
        state = c.state()
        self.assertEqual(len(state['restaurants']), 8)
        self.assertIsNone(state['account'])

    def test_register_login_by_email(self):
        c = self.client()
        state = c.register({'name': 'Амина', 'email': 'Api.User@Test.kz', 'password': 'secret1'})
        self.assertEqual(state['account']['email'], 'api.user@test.kz')
        self.assertTrue(c.token)
        c.logout()
        self.assertEqual(c.token, '')
        self.assertIsNone(c.state()['account'])
        again = self.client()
        self.assertEqual(again.login({'email': 'api.user@test.kz', 'password': 'secret1'})['account']['name'], 'Амина')
        with self.assertRaises(LocalError) as error:
            self.client().login({'email': 'api.user@test.kz', 'password': 'bad'})
        self.assertEqual(error.exception.status, 401)
        with self.assertRaises(LocalError) as error:
            self.client().register({'name': 'X', 'email': 'API.user@test.kz', 'password': 'secret1'})
        self.assertEqual(error.exception.status, 409)

    def test_phone_instead_of_email_is_rejected(self):
        with self.assertRaises(LocalError) as error:
            self.client().register({'name': 'X', 'email': '+77001234567', 'password': 'secret1'})
        self.assertEqual(error.exception.status, 400)

    def test_sessions_are_separate_and_booking_works(self):
        a, b = self.client(), self.client()
        a.register({'name': 'А', 'email': 'a@test.kz', 'password': 'secret1'})
        b.register({'name': 'Б', 'email': 'b@test.kz', 'password': 'secret1'})
        slot = when()
        self.assertTrue(any(t['free'] if 'free' in t else True for t in a.availability(1, slot)['tables']))
        booking = {'action': 'hold', 'id': 'a' * 32, 'restaurantId': 1, 'start': slot, 'guests': 2,
                   'name': 'А', 'phone': '+7 700 000 00 00', 'note': ''}
        state = a.change(booking)
        self.assertEqual(len(state['bookings']), 1)
        self.assertEqual(len(b.state()['bookings']), 0)  # Б басқа адамның бронын көрмейді
        state = a.change({'action': 'pay', 'id': 'a' * 32, 'kaspiPhone': '+7 701 111 22 33'})
        self.assertEqual(state['bookings'][0]['status'], 'confirmed')

    def test_guest_cannot_change_and_bad_token(self):
        with self.assertRaises(LocalError) as error:
            self.client().change({'action': 'favorite', 'restaurantId': 1, 'saved': True})
        self.assertEqual(error.exception.status, 401)
        c = self.client()
        c.token = 'fake-token'
        self.assertIsNone(c.state()['account'])
        self.assertEqual(c.token, '')

    def test_server_down_gives_clear_error(self):
        c = ApiClient('http://127.0.0.1:1')
        self.assertFalse(c.ping())
        with self.assertRaises(LocalError) as error:
            c.state()
        self.assertIn('api_server.py', str(error.exception))


if __name__ == '__main__':
    unittest.main()
