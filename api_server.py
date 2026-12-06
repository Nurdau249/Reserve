"""Reservo API: өз серверіміз (тек стандартты Python, ештеңе орнатпай жұмыс істейді).

Қолданба (PySide6) осы серверге HTTP сұраулар жібереді, ал сервер дерекқормен
(reservo.db, SQLite) жұмыс істейді. Логика `local_store.LocalClient`-те қалды,
сервер оны тек HTTP-ге орайды.

Іске қосу (бөлек терминалда, терезені жаппаңыз):
    python api_server.py
Адрес: http://127.0.0.1:8000   (тексеру: браузерде http://127.0.0.1:8000/health)

Эндпоинттер (JSON):
    GET  /health                       сервер жұмыс істей ме
    POST /register  {name,email,password}   -> {token, state}
    POST /login     {email,password}        -> {token, state}
    POST /logout                            (Authorization: Bearer <token>)
    GET  /state                             каталог, броньдар, профиль
    GET  /availability?restaurant_id=&start=&exclude=
    POST /change    {action: ...}           брондау, төлем, таңдаулы, профиль, т.б.
"""
import json
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from kaspi import DemoKaspiGateway
from local_store import LocalClient, LocalError, LocalStore

HOST, PORT = '127.0.0.1', 8000
MAX_BODY = 1_000_000

store = LocalStore()
gateway = DemoKaspiGateway()
sessions = {}  # кіру токені -> пайдаланушы id-і (сервер жабылса, қайта кіру керек)


def make_client(token=''):
    client = LocalClient(store, gateway)
    client.token = sessions.get(token, '') if token else ''
    return client


class Handler(BaseHTTPRequestHandler):
    server_version = 'ReservoAPI/1.0'

    def log_message(self, fmt, *args):  # терминалға қысқа жол
        sys.stderr.write('%s %s\n' % (self.command, self.path))

    # ---- көмекші ----
    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def bearer(self):
        header = self.headers.get('Authorization', '')
        return header[7:].strip() if header.startswith('Bearer ') else ''

    def read_json(self):
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            raise LocalError('Сұрау дұрыс емес.')
        if length > MAX_BODY:
            raise LocalError('Сұрау тым үлкен.', 413)
        try:
            data = json.loads(self.rfile.read(length) or b'{}')
        except ValueError:
            raise LocalError('JSON дұрыс емес.')
        if not isinstance(data, dict):
            raise LocalError('JSON объект болуы керек.')
        return data

    def handle_request(self, method):
        try:
            url = urlparse(self.path)
            route = (method, url.path)
            token = self.bearer()
            if route == ('GET', '/health'):
                return self.send_json(200, {'ok': True, 'name': 'Reservo API'})
            if route == ('GET', '/state'):
                client = make_client(token)
                state = client.state()
                if token and not client.token:
                    sessions.pop(token, None)
                return self.send_json(200, state)
            if route == ('GET', '/availability'):
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                try:
                    rid = int(query.get('restaurant_id', ''))
                except ValueError:
                    raise LocalError('Мейрамхана табылмады.', 404)
                return self.send_json(200, make_client(token).availability(rid, query.get('start', ''), query.get('exclude', '')))
            if route in (('POST', '/register'), ('POST', '/login')):
                client = make_client()
                state = (client.register if url.path == '/register' else client.login)(self.read_json())
                new_token = secrets.token_urlsafe(32)
                sessions[new_token] = client.token
                return self.send_json(200, {'token': new_token, 'state': state})
            if route == ('POST', '/logout'):
                sessions.pop(token, None)
                return self.send_json(200, {'ok': True})
            if route == ('POST', '/change'):
                client = make_client(token)
                state = client.change(self.read_json())
                return self.send_json(200, state)
            self.send_json(404, {'error': 'Мұндай адрес жоқ.'})
        except LocalError as error:
            self.send_json(error.status, {'error': str(error)})
        except Exception as error:  # күтпеген қате: сервер құламасын
            sys.stderr.write('ҚАТЕ: %r\n' % (error,))
            self.send_json(500, {'error': 'Сервер қатесі.'})

    def do_GET(self):
        self.handle_request('GET')

    def do_POST(self):
        self.handle_request('POST')


def create_server(host=HOST, port=PORT):
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == '__main__':
    try:
        from seed_data import ensure_demo_data
        ensure_demo_data()
    except Exception as error:
        print('Тестілік деректер қосылмады:', error)
    server = create_server()
    print(f'Reservo API жұмыс істеп тұр: http://{HOST}:{PORT}  (тоқтату: Ctrl+C)')
    print(f'Дерекқор файлы: {store.path}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nСервер тоқтатылды.')
