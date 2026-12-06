"""Reservo local database: a plain SQLite file. Works on Mac, Windows and Linux.

Several windows/programs (the app and the private viewer) may use the file at
the same time: SQLite's own file locking serializes writers. No network code.

Брондау ағыны: тіркелу -> үстел таңдау -> `hold` (үстел HOLD_MINUTES минутқа
ұсталады, басқаларға бос емес) -> `pay` (Kaspi) -> бронь автоматты `confirmed`.
Төлем болмаса, ұстау мерзімі біткен соң үстел өздігінен босайды.
"""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
import hashlib
import hmac
import json
import os
import re
import shutil
import sqlite3
import sys
import uuid

from kaspi import DemoKaspiGateway, KaspiError

ROOT = Path(__file__).resolve().parent

SCHEMA_VERSION = 4
HOLD_MINUTES = 5          # төлемді күту уақыты, осы уақытта үстел ұсталады
DEPOSIT_PER_GUEST = 1000  # депозит, ₸ (чектен шегеріледі)


class LocalError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def kz_now():
    return datetime.now(timezone(timedelta(hours=5))).replace(tzinfo=None)


def stamp():
    return kz_now().isoformat(timespec='seconds')


def default_path():
    """Windows: %LOCALAPPDATA%, Mac: ~/Library/Application Support, Linux: ~/.local/share."""
    if os.environ.get('RESERVO_DB'):
        return Path(os.environ['RESERVO_DB'])
    if sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return base / 'ReservoPrivate' / 'reservo.db'


SCHEMA = '''
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE restaurants(id INTEGER PRIMARY KEY,name TEXT NOT NULL,city TEXT NOT NULL,address TEXT NOT NULL,cuisine TEXT NOT NULL,description TEXT NOT NULL,rating REAL NOT NULL,price INTEGER NOT NULL,image TEXT NOT NULL,opens TEXT NOT NULL,closes TEXT NOT NULL);
CREATE TABLE restaurant_tables(id INTEGER PRIMARY KEY,restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),capacity INTEGER NOT NULL);
CREATE TABLE favorites(user_id TEXT NOT NULL,restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),PRIMARY KEY(user_id,restaurant_id));
CREATE TABLE bookings(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,table_id INTEGER NOT NULL REFERENCES restaurant_tables(id),start TEXT NOT NULL,finish TEXT NOT NULL,guests INTEGER NOT NULL,name TEXT NOT NULL,phone TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,hold_until TEXT NOT NULL DEFAULT '',amount INTEGER NOT NULL DEFAULT 0);
CREATE INDEX booking_occupancy ON bookings(table_id,status,start,finish);
CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL UNIQUE,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE payments(id TEXT PRIMARY KEY,booking_id TEXT NOT NULL,user_id TEXT NOT NULL,amount INTEGER NOT NULL,method TEXT NOT NULL,status TEXT NOT NULL,reference TEXT NOT NULL,created_at TEXT NOT NULL);
'''

MIGRATE_V2 = '''
ALTER TABLE bookings ADD COLUMN hold_until TEXT NOT NULL DEFAULT '';
ALTER TABLE bookings ADD COLUMN amount INTEGER NOT NULL DEFAULT 0;
CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL UNIQUE,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE payments(id TEXT PRIMARY KEY,booking_id TEXT NOT NULL,user_id TEXT NOT NULL,amount INTEGER NOT NULL,method TEXT NOT NULL,status TEXT NOT NULL,reference TEXT NOT NULL,created_at TEXT NOT NULL);
UPDATE meta SET value='2' WHERE key='schema';
'''

# v2 -> v3: Reserve AI үшін дерекқорды толықтыру. Тек қосу: бар деректер өшірілмейді.
# favorites және bookings қайта құрылады (сыртқы кілт қосу үшін), барлық жолдар көшіріледі.
MIGRATE_V3 = '''
ALTER TABLE users ADD COLUMN email TEXT;
ALTER TABLE users ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX users_email ON users(email) WHERE email IS NOT NULL;
ALTER TABLE restaurants ADD COLUMN phone TEXT NOT NULL DEFAULT '';
ALTER TABLE restaurants ADD COLUMN created_at TEXT NOT NULL DEFAULT '';
ALTER TABLE restaurants ADD COLUMN is_test INTEGER NOT NULL DEFAULT 0;
CREATE TABLE favorites_new(user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,created_at TEXT NOT NULL DEFAULT '',PRIMARY KEY(user_id,restaurant_id));
INSERT INTO favorites_new(user_id,restaurant_id) SELECT user_id,restaurant_id FROM favorites;
DROP TABLE favorites;
ALTER TABLE favorites_new RENAME TO favorites;
CREATE TABLE bookings_new(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),table_id INTEGER NOT NULL REFERENCES restaurant_tables(id),start TEXT NOT NULL,finish TEXT NOT NULL,guests INTEGER NOT NULL CHECK(guests BETWEEN 1 AND 8),name TEXT NOT NULL,phone TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,hold_until TEXT NOT NULL DEFAULT '',amount INTEGER NOT NULL DEFAULT 0);
INSERT INTO bookings_new SELECT id,user_id,table_id,start,finish,guests,name,phone,note,status,created_at,hold_until,amount FROM bookings;
DROP TABLE bookings;
ALTER TABLE bookings_new RENAME TO bookings;
CREATE INDEX booking_occupancy ON bookings(table_id,status,start,finish);
CREATE TABLE reviews(id INTEGER PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),comment TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,UNIQUE(user_id,restaurant_id));
CREATE INDEX reviews_restaurant ON reviews(restaurant_id);
CREATE INDEX restaurants_search ON restaurants(city,cuisine,price);
UPDATE meta SET value='3' WHERE key='schema';
'''


# v3 -> v4: аккаунтқа кіру телефон емес, email арқылы. users кестесі қайта құрылады:
# телефон міндетті де, бірегей де емес (брондағы байланыс нөмірі ретінде қалады),
# email бірегей. Барлық бар жолдар көшіріледі.
MIGRATE_V4 = '''
CREATE TABLE users_new(id TEXT PRIMARY KEY,name TEXT NOT NULL,phone TEXT NOT NULL DEFAULT '',email TEXT,salt TEXT NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL,is_demo INTEGER NOT NULL DEFAULT 0);
INSERT INTO users_new(id,name,phone,email,salt,password_hash,created_at,is_demo) SELECT id,name,phone,lower(email),salt,password_hash,created_at,is_demo FROM users;
DROP TABLE users;
ALTER TABLE users_new RENAME TO users;
CREATE UNIQUE INDEX users_email ON users(email) WHERE email IS NOT NULL;
UPDATE meta SET value='4' WHERE key='schema';
'''


class LocalStore:
    def __init__(self, path=None, create=True):
        self.path = Path(path) if path else default_path()
        self.create = create  # False: never create/modify a file that is not a Reservo database

    @staticmethod
    def _initialized(connection):
        return connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() is not None

    @staticmethod
    def _version(connection):
        row = connection.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
        return int(row[0]) if row else 0

    def migrate(self, connection):
        """v1 -> v2 -> v3 -> v4. Ескі файл көшірмесі .v<нұсқа>.bak болып сақталады."""
        old_version = self._version(connection)
        shutil.copy2(self.path, self.path.with_suffix(f'.v{old_version}.bak'))
        connection.execute('BEGIN IMMEDIATE')
        try:
            version = self._version(connection)
            if version < 2:
                self._run(connection, MIGRATE_V2)
            if version < 3:
                self._run(connection, MIGRATE_V3)
                # бар мейрамханаларға құру уақытын қоямыз (бос қалмасын)
                connection.execute("UPDATE restaurants SET created_at=? WHERE created_at=''", (stamp(),))
            if version < 4:
                self._run(connection, MIGRATE_V4)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise

    @staticmethod
    def _run(connection, script):
        for statement in script.split(';'):
            if statement.strip():
                connection.execute(statement)

    @contextmanager
    def connection(self, write=False):
        if not self.path.exists() and not self.create:
            raise LocalError('База файлы табылмады.', 404)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            try:
                ready = self._initialized(connection)
            except sqlite3.DatabaseError:
                raise LocalError('База файлының пішімі дұрыс емес.') from None
            if not ready:
                if not self.create:
                    raise LocalError('Бұл файл Reservo базасы емес.')
                self.initialize(connection)
            elif self._version(connection) < SCHEMA_VERSION:
                if not self.create:
                    raise LocalError('База ескі нұсқада. Алдымен Reservo қолданбасын ашыңыз.')
                self.migrate(connection)
            connection.execute('PRAGMA foreign_keys=ON')
            if write:
                try:
                    connection.execute('BEGIN IMMEDIATE')
                except sqlite3.OperationalError:
                    raise LocalError('База қазір бос емес. Қайта көріңіз.', 409) from None
                shutil.copy2(self.path, self.path.with_suffix('.bak'))  # previous version, as in the original
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
        finally:
            connection.close()

    def initialize(self, connection):
        connection.execute('BEGIN IMMEDIATE')
        try:
            if self._initialized(connection):  # another window created it meanwhile
                connection.rollback()
                return
            for statement in SCHEMA.split(';'):
                if statement.strip():
                    connection.execute(statement)
            connection.execute('INSERT INTO meta VALUES(?,?)', ('schema', '2'))
            keys = ('id','name','city','address','cuisine','description','rating','price','image','opens','closes')
            catalog = json.loads((ROOT/'assets'/'catalog.json').read_text(encoding='utf-8'))
            for row in catalog:
                connection.execute('INSERT INTO restaurants(id,name,city,address,cuisine,description,rating,price,image,opens,closes) VALUES(?,?,?,?,?,?,?,?,?,?,?)', [row[k] for k in keys])
                for i, capacity in enumerate([2,2,4,4,6,8]):
                    connection.execute('INSERT INTO restaurant_tables VALUES(?,?,?)', (row['id']*10+i+1,row['id'],capacity))
            self._run(connection, MIGRATE_V3)
            self._run(connection, MIGRATE_V4)  # жаңа база да бірден v4 болады
            connection.execute("UPDATE restaurants SET created_at=? WHERE created_at=''", (stamp(),))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        try:
            os.chmod(self.path, 0o600)  # owner-only file (Mac/Linux)
        except OSError:
            pass

    def backup_to(self, destination):
        source = sqlite3.connect(self.path, timeout=15)
        try:
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

    @staticmethod
    def meta(connection):
        return dict(connection.execute('SELECT key,value FROM meta').fetchall())

    def snapshot(self, connection, user_id=None):
        now = stamp()
        restaurants = [dict(r) for r in connection.execute('SELECT r.*,CASE WHEN f.restaurant_id IS NULL THEN 0 ELSE 1 END AS favorite FROM restaurants r LEFT JOIN favorites f ON f.restaurant_id=r.id AND f.user_id=? ORDER BY r.rating DESC,r.id',(user_id,))]
        bookings, account, profile = [], None, {'name':'','phone':'','email':''}
        if user_id:
            bookings = [dict(r) for r in connection.execute(
                "SELECT b.id,b.start,b.finish,b.guests,b.name,b.phone,b.note,b.status,b.table_id,b.hold_until,b.amount,"
                "t.id-t.restaurant_id*10 AS table_no,t.capacity,r.id AS restaurant_id,r.name AS title,r.city,r.image,r.address,"
                "(SELECT p.reference FROM payments p WHERE p.booking_id=b.id AND p.status IN ('paid','refunded') ORDER BY p.created_at DESC LIMIT 1) AS reference "
                "FROM bookings b JOIN restaurant_tables t ON t.id=b.table_id JOIN restaurants r ON r.id=t.restaurant_id "
                "WHERE b.user_id=? AND b.status<>'expired' AND (b.status<>'pending' OR b.hold_until>?) ORDER BY b.start DESC,b.id",(user_id,now))]
            user = connection.execute('SELECT name,phone,email FROM users WHERE id=?',(user_id,)).fetchone()
            if user:
                account = {'name':user['name'],'email':user['email'] or ''}
                profile = dict(user)
        return {'restaurants':restaurants,'bookings':bookings,'profile':profile,'serverTime':kz_now().isoformat(timespec='minutes'),'account':account}


def _text(value, maximum, optional=False):
    if not isinstance(value,str) or len(value)>maximum or (not optional and not value.strip()):
        raise LocalError('Енгізілген деректерді тексеріңіз.')
    return value.strip()


def _contact(data):
    name, phone = _text(data.get('name'),80), _text(data.get('phone'),32)
    if not re.fullmatch(r'\+?\d{10,15}',re.sub(r'[ ()-]','',phone)):
        raise LocalError('Телефон нөмірін ел кодымен енгізіңіз (10–15 сан).')
    return name, phone


def _phone(value):
    """Телефонды бірыңғай түрге келтіреді (+77001234567): логин осы нөмір."""
    digits = re.sub(r'\D','',value)
    if not 10 <= len(digits) <= 15:
        raise LocalError('Телефон нөмірін ел кодымен енгізіңіз (10–15 сан).')
    if len(digits) == 11 and digits[0] == '8':
        digits = '7' + digits[1:]
    elif len(digits) == 10:
        digits = '7' + digits
    return '+' + digits


def _email(value):
    """Email-ді бірыңғай түрге келтіреді (кіші әріптер): логин осы адрес."""
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]{2,}', value):
        raise LocalError('Email мекенжайын дұрыс енгізіңіз (мысалы, name@mail.com).')
    return value


def _hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 200_000).hex()


def _slot(start):
    """'2026-11-20T19:00' -> (start, finish): тек алдағы 90 күн, 90 минут."""
    start = _text(start,16)
    try:
        date = datetime.strptime(start,'%Y-%m-%dT%H:%M')
    except ValueError:
        raise LocalError('Күн мен уақытты тексеріңіз.') from None
    now = kz_now()
    if date<=now or date>now+timedelta(days=90) or date.isoformat(timespec='minutes')!=start:
        raise LocalError('Алдағы 90 күн ішіндегі уақытты таңдаңыз.')
    return start, (date+timedelta(minutes=90)).isoformat(timespec='minutes')


def _restaurant_slot(connection, rid, start):
    if type(rid) is not int:
        raise LocalError('Мейрамхана табылмады.',404)
    start, finish = _slot(start)
    restaurant = connection.execute('SELECT opens,closes FROM restaurants WHERE id=?',(rid,)).fetchone()
    if not restaurant:
        raise LocalError('Мейрамхана табылмады.',404)
    if start[:10]!=finish[:10] or start[11:]<restaurant['opens'] or finish[11:]>restaurant['closes']:
        raise LocalError('90 минуттық бронь жұмыс уақытына сәйкес келуі керек.')
    return start, finish


def _tables(connection, rid, start, finish, exclude=''):
    """Мейрамхананың барлық үстелі және осы уақытта бос емес пе (бекітілген немесе төлем күтіп тұрған бронь)."""
    rows = connection.execute(
        "SELECT t.id,t.id-t.restaurant_id*10 AS number,t.capacity,"
        "EXISTS(SELECT 1 FROM bookings b WHERE b.table_id=t.id AND b.id<>? AND b.start<? AND b.finish>? "
        "AND (b.status='confirmed' OR (b.status='pending' AND b.hold_until>?))) AS busy "
        "FROM restaurant_tables t WHERE t.restaurant_id=? ORDER BY t.id",(exclude,finish,start,stamp(),rid))
    return [dict(r) for r in rows]


def _restaurant_fields(data):
    """Мейрамхана өрістерін тексереді (қосу және өзгерту үшін ортақ)."""
    def time(value):
        value = _text(value,5)
        if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',value):
            raise LocalError('Жұмыс уақытын SS:MM түрінде енгізіңіз.')
        return value
    rating, price = data.get('rating'), data.get('price')
    if isinstance(rating,bool) or not isinstance(rating,(int,float)) or not 0 <= rating <= 5:
        raise LocalError('Рейтинг 0-ден 5-ке дейін болуы керек.')
    if type(price) is not int or not 0 <= price <= 1_000_000:
        raise LocalError('Орташа чекті тексеріңіз.')
    opens, closes = time(data.get('opens')), time(data.get('closes'))
    minutes = lambda v: int(v[:2])*60+int(v[3:])
    if minutes(closes) - minutes(opens) < 90:
        raise LocalError('Жұмыс уақыты кемінде 90 минут болуы керек.')
    image = _text(data.get('image'),64)
    if not re.fullmatch(r'[\w-]+\.(jpg|png)',image) or not (ROOT/'assets'/image).exists():
        raise LocalError('Сурет файлы табылмады.')
    return (_text(data.get('name'),80),_text(data.get('city'),60),_text(data.get('address'),120),_text(data.get('cuisine'),40),
            _text(data.get('description'),500),round(float(rating),1),price,image,opens,closes)


class LocalClient:
    """The booking UI's local service. This module has no network code."""
    base_url = ''

    def __init__(self, store=None, gateway=None):
        self.store = store or LocalStore()
        self.gateway = gateway or DemoKaspiGateway()
        self.token = ''  # кірген пайдаланушының id-і; бос болса — қонақ

    # ---- аккаунт ----
    def register(self, data):
        name = _text(data.get('name'),80)
        email = _email(_text(data.get('email'),254))
        password = data.get('password')
        if not isinstance(password,str) or not 6 <= len(password) <= 128:
            raise LocalError('Құпиясөз кемінде 6 таңбадан тұруы керек.')
        user_id = uuid.uuid4().hex
        with self.store.connection(write=True) as connection:
            if connection.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone():
                raise LocalError('Бұл email-мен аккаунт бар. «Кіру» арқылы кіріңіз.',409)
            salt = os.urandom(16)
            connection.execute('INSERT INTO users(id,name,phone,email,salt,password_hash,created_at) VALUES(?,?,?,?,?,?,?)',(user_id,name,'',email,salt.hex(),_hash(password,salt),datetime.now(timezone.utc).isoformat()))
        self.token = user_id
        return self.state()

    def login(self, data):
        email = _email(_text(data.get('email'),254))
        password = data.get('password')
        with self.store.connection() as connection:
            user = connection.execute('SELECT id,salt,password_hash FROM users WHERE email=?',(email,)).fetchone()
        if not user or not isinstance(password,str) or not hmac.compare_digest(_hash(password,bytes.fromhex(user['salt'])),user['password_hash']):
            raise LocalError('Email немесе құпиясөз қате.',401)
        self.token = user['id']
        return self.state()

    def logout(self):
        self.token = ''

    def _user(self, connection):
        if not self.token:
            raise LocalError('Алдымен аккаунтқа кіріңіз.',401)
        if not connection.execute('SELECT 1 FROM users WHERE id=?',(self.token,)).fetchone():
            self.token = ''
            raise LocalError('Аккаунт табылмады. Қайта кіріңіз.',401)
        return self.token

    # ---- оқу ----
    def state(self):
        with self.store.connection() as connection:
            snapshot = self.store.snapshot(connection, self.token or None)
        if self.token and snapshot['account'] is None:  # аккаунт базадан жойылған
            self.token = ''
        return snapshot

    def availability(self, restaurant_id, start, exclude=''):
        """Үстел схемасы үшін: әр үстелдің осы 90 минутта бос/бос еместігі."""
        with self.store.connection() as connection:
            start, finish = _restaurant_slot(connection, restaurant_id, start)
            return {'start':start,'finish':finish,'tables':_tables(connection, restaurant_id, start, finish, exclude or '')}

    # ---- өзгерту ----
    def change(self, data):
        with self.store.connection(write=True) as connection:
            owner = self._user(connection)
            connection.execute("UPDATE bookings SET status='expired' WHERE status='pending' AND hold_until<=?",(stamp(),))
            action = data.get('action')
            if action=='profile':
                name = _text(data.get('name'),80)
                raw_phone = _text(data.get('phone',''),32,optional=True)
                phone = _phone(raw_phone) if raw_phone else ''  # телефон міндетті емес
                connection.execute('UPDATE users SET name=?,phone=? WHERE id=?',(name,phone,owner))
            elif action=='favorite':
                rid = data.get('restaurantId')
                if type(rid) is not int or not connection.execute('SELECT id FROM restaurants WHERE id=?',(rid,)).fetchone():
                    raise LocalError('Мейрамхана табылмады.',404)
                if type(data.get('saved')) is not bool:
                    raise LocalError('Таңдау мәні дұрыс емес.')
                if data['saved']:
                    connection.execute('INSERT OR IGNORE INTO favorites(user_id,restaurant_id,created_at) VALUES(?,?,?)',(owner,rid,stamp()))
                else:
                    connection.execute('DELETE FROM favorites WHERE user_id=? AND restaurant_id=?',(owner,rid))
            elif action=='cancel':
                identifier = _text(data.get('id'),64)
                booking = connection.execute('SELECT status,start FROM bookings WHERE id=? AND user_id=?',(identifier,owner)).fetchone()
                if not booking or booking['status']=='expired':
                    raise LocalError('Бронь табылмады.',404)
                if booking['status']!='cancelled':
                    if booking['start']<=kz_now().isoformat(timespec='minutes'):
                        raise LocalError('Басталып кеткен броньды тоқтату мүмкін емес.',409)
                    connection.execute("UPDATE bookings SET status='cancelled' WHERE id=? AND user_id=?",(identifier,owner))
                    # төленген депозит қайтарылады (демо: жай ғана статус өзгереді)
                    connection.execute("UPDATE payments SET status='refunded' WHERE booking_id=? AND status='paid'",(identifier,))
            elif action=='delete':
                identifier = _text(data.get('id'),64)
                booking = connection.execute('SELECT status,finish FROM bookings WHERE id=? AND user_id=?',(identifier,owner)).fetchone()
                if not booking:
                    raise LocalError('Бронь табылмады.',404)
                if booking['status'] in ('confirmed','pending') and booking['finish']>kz_now().isoformat(timespec='minutes'):
                    raise LocalError('Алдымен броньды тоқтатыңыз.',409)
                connection.execute('DELETE FROM bookings WHERE id=? AND user_id=?',(identifier,owner))
            elif action in ('hold','reschedule'):
                identifier = _text(data.get('id'),64)
                if not re.fullmatch(r'[a-zA-Z0-9-]{16,64}',identifier):
                    raise LocalError('Бронь идентификаторы дұрыс емес.')
                prior = connection.execute('SELECT user_id,status,start FROM bookings WHERE id=?',(identifier,)).fetchone()
                if action=='hold' and prior:
                    if prior['user_id']!=owner:
                        raise LocalError('Бронь идентификаторы қолданылған.',409)
                    return self.store.snapshot(connection, owner)
                if action=='reschedule' and (not prior or prior['user_id']!=owner or prior['status']!='confirmed' or prior['start']<=kz_now().isoformat(timespec='minutes')):
                    raise LocalError('Броньды өзгерту мүмкін емес.',409)
                name, phone = _contact(data)
                note = _text(data.get('note',''),500,True)
                rid, guests = data.get('restaurantId'), data.get('guests')
                if type(rid) is not int or type(guests) is not int or not 1<=guests<=8:
                    raise LocalError('Қонақ санын тексеріңіз.')
                start, finish = _restaurant_slot(connection, rid, data.get('start'))
                tables = _tables(connection, rid, start, finish, identifier if action=='reschedule' else '')
                wanted = data.get('tableId')
                if wanted is None:  # үстел таңдалмаса: ең кішкентай бос үстел
                    table = next((t for t in sorted(tables,key=lambda t:(t['capacity'],t['id'])) if not t['busy'] and t['capacity']>=guests),None)
                else:
                    table = next((t for t in tables if t['id']==wanted),None)
                    if not table:
                        raise LocalError('Үстел табылмады.',404)
                    if table['capacity']<guests:
                        raise LocalError('Бұл үстел осынша қонаққа сыймайды.')
                    if table['busy']:
                        table = None
                if not table:
                    raise LocalError('Бұл үстел немесе уақыт енді бос емес. Басқа үстелді таңдаңыз.',409)
                if action=='hold':
                    hold_until = (kz_now()+timedelta(minutes=HOLD_MINUTES)).isoformat(timespec='seconds')
                    connection.execute("INSERT INTO bookings(id,user_id,table_id,start,finish,guests,name,phone,note,status,created_at,hold_until,amount) VALUES(?,?,?,?,?,?,?,?,?,'pending',?,?,?)",
                        (identifier,owner,table['id'],start,finish,guests,name,phone,note,datetime.now(timezone.utc).isoformat(),hold_until,DEPOSIT_PER_GUEST*guests))
                else:
                    connection.execute('UPDATE bookings SET table_id=?,start=?,finish=?,guests=?,name=?,phone=?,note=? WHERE id=? AND user_id=?',(table['id'],start,finish,guests,name,phone,note,identifier,owner))
            elif action=='restaurant_save':
                fields = _restaurant_fields(data)
                rid = data.get('id')
                if rid is None:
                    rid = connection.execute('SELECT COALESCE(MAX(id),0)+1 FROM restaurants').fetchone()[0]
                    connection.execute('INSERT INTO restaurants(id,name,city,address,cuisine,description,rating,price,image,opens,closes) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(rid,)+fields)
                    for i, capacity in enumerate([2,2,4,4,6,8]):  # әр мейрамханаға бірдей 6 үстел
                        connection.execute('INSERT INTO restaurant_tables VALUES(?,?,?)',(rid*10+i+1,rid,capacity))
                else:
                    if type(rid) is not int or not connection.execute('SELECT 1 FROM restaurants WHERE id=?',(rid,)).fetchone():
                        raise LocalError('Мейрамхана табылмады.',404)
                    opens, closes = fields[-2], fields[-1]
                    outside = connection.execute("SELECT count(*) FROM bookings b JOIN restaurant_tables t ON t.id=b.table_id WHERE t.restaurant_id=? AND b.start>? AND (b.status='confirmed' OR (b.status='pending' AND b.hold_until>?)) AND (substr(b.start,12)<? OR substr(b.finish,12)>?)",(rid,kz_now().isoformat(timespec='minutes'),stamp(),opens,closes)).fetchone()[0]
                    if outside:
                        raise LocalError('Жаңа жұмыс уақытына сыймайтын алдағы броньдар бар. Алдымен оларды тоқтатыңыз.',409)
                    connection.execute('UPDATE restaurants SET name=?,city=?,address=?,cuisine=?,description=?,rating=?,price=?,image=?,opens=?,closes=? WHERE id=?',fields+(rid,))
            elif action=='restaurant_delete':
                rid = data.get('id')
                if type(rid) is not int or not connection.execute('SELECT 1 FROM restaurants WHERE id=?',(rid,)).fetchone():
                    raise LocalError('Мейрамхана табылмады.',404)
                if connection.execute('SELECT 1 FROM bookings b JOIN restaurant_tables t ON t.id=b.table_id WHERE t.restaurant_id=? LIMIT 1',(rid,)).fetchone():
                    raise LocalError('Бұл мейрамханада броньдар бар, жоюға болмайды.',409)
                connection.execute('DELETE FROM favorites WHERE restaurant_id=?',(rid,))
                connection.execute('DELETE FROM restaurant_tables WHERE restaurant_id=?',(rid,))
                connection.execute('DELETE FROM restaurants WHERE id=?',(rid,))
            elif action=='pay':
                identifier = _text(data.get('id'),64)
                booking = connection.execute('SELECT status,amount FROM bookings WHERE id=? AND user_id=?',(identifier,owner)).fetchone()
                if not booking:
                    raise LocalError('Бронь табылмады.',404)
                if booking['status']=='confirmed':
                    return self.store.snapshot(connection, owner)  # қайта басылса, екі рет төленбейді
                if booking['status']!='pending':
                    raise LocalError('Төлем уақыты бітті, үстел босатылды. Қайта броньдаңыз.',409)
                kaspi_phone = _phone(_text(data.get('kaspiPhone'),32))
                try:
                    receipt = self.gateway.charge(booking['amount'], kaspi_phone, identifier)
                except KaspiError as error:
                    raise LocalError(str(error),402) from None
                connection.execute("INSERT INTO payments VALUES(?,?,?,?,'kaspi','paid',?,?)",(uuid.uuid4().hex,identifier,owner,booking['amount'],receipt['reference'],datetime.now(timezone.utc).isoformat()))
                connection.execute("UPDATE bookings SET status='confirmed',hold_until='' WHERE id=?",(identifier,))
            else:
                raise LocalError('Белгісіз әрекет.')
            return self.store.snapshot(connection, owner)

    def admin(self, table='bookings', offset=0):
        queries = {
            'bookings': ('SELECT b.id,r.name AS restaurant,b.start,b.finish,b.guests,b.name,b.phone,b.note,b.status,b.amount FROM bookings b JOIN restaurant_tables t ON t.id=b.table_id JOIN restaurants r ON r.id=t.restaurant_id ORDER BY b.start DESC,b.id','bookings'),
            'users': ('SELECT name,email,phone,created_at FROM users ORDER BY created_at','users'),
            'payments': ('SELECT booking_id,amount,method,status,reference,created_at FROM payments ORDER BY created_at DESC','payments'),
            'restaurants': ('SELECT id,name,city,address,cuisine,rating,price,opens,closes FROM restaurants ORDER BY id','restaurants'),
            'tables': ('SELECT t.id,r.name AS restaurant,t.capacity FROM restaurant_tables t JOIN restaurants r ON r.id=t.restaurant_id ORDER BY t.id','restaurant_tables'),
            'favorites': ('SELECT r.name AS restaurant FROM favorites f JOIN restaurants r ON r.id=f.restaurant_id ORDER BY f.user_id,r.id','favorites'),
        }
        if table not in queries or type(offset) is not int or offset<0:
            raise LocalError('Кесте немесе бет табылмады.')
        with self.store.connection() as connection:
            sql, count_table = queries[table]
            rows = [dict(r) for r in connection.execute(sql+' LIMIT ? OFFSET ?',(100,offset))]
            total = connection.execute('SELECT count(*) FROM '+count_table).fetchone()[0]
            return {'table':table,'rows':rows,'total':total,'offset':offset,'limit':100}
