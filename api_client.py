"""HTTP-клиент: қолданба Reservo API серверімен сөйлеседі (api_server.py).

Интерфейсі `LocalClient`-пен бірдей (state, change, availability, register, login,
logout, token), сондықтан интерфейс коды өзгермейді. Тек стандартты Python.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from local_store import LocalError, LocalStore

DEFAULT_URL = 'http://127.0.0.1:8000'


class ApiClient:
    def __init__(self, base_url=DEFAULT_URL):
        self.base_url = base_url.rstrip('/')
        self.token = ''
        # «Деректер базасы» бетінде файл жолы көрсетіледі: сервер осы компьютерде болса, сол файл
        self.store = LocalStore()

    # ---- төмен деңгей ----
    def _request(self, method, path, payload=None, timeout=10):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(self.base_url + path, data=body, method=method)
        request.add_header('Content-Type', 'application/json')
        if self.token:
            request.add_header('Authorization', 'Bearer ' + self.token)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read().decode('utf-8')).get('error', 'Сервер қатесі.')
            except (ValueError, AttributeError):
                message = 'Сервер қатесі.'
            raise LocalError(message, error.code) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise LocalError('API серверіне қосылу мүмкін емес. Бөлек терминалда іске қосыңыз: python api_server.py', 503) from None

    def ping(self):
        try:
            return self._request('GET', '/health', timeout=2).get('ok') is True
        except LocalError:
            return False

    # ---- аккаунт ----
    def _auth(self, path, data):
        result = self._request('POST', path, data)
        self.token = result['token']
        return result['state']

    def register(self, data):
        return self._auth('/register', data)

    def login(self, data):
        return self._auth('/login', data)

    def logout(self):
        try:
            if self.token:
                self._request('POST', '/logout', {})
        except LocalError:
            pass
        finally:
            self.token = ''

    # ---- оқу / өзгерту ----
    def state(self):
        state = self._request('GET', '/state')
        if self.token and state.get('account') is None:  # сессия бітті немесе аккаунт жойылды
            self.token = ''
        return state

    def availability(self, restaurant_id, start, exclude=''):
        query = urllib.parse.urlencode({'restaurant_id': restaurant_id, 'start': start, 'exclude': exclude or ''})
        return self._request('GET', '/availability?' + query)

    def change(self, data):
        return self._request('POST', '/change', data)
