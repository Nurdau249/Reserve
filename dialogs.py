"""Native restaurant and booking dialogs."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import re
import uuid
from PySide6.QtCore import QDate, QTime, QTimer, Qt, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit,
    QDateEdit, QTimeEdit, QSpinBox, QTextEdit, QFrame, QCheckBox, QGridLayout, QPushButton,
    QButtonGroup, QWidget, QDoubleSpinBox, QComboBox)
from widgets import text, button, Photo, clear_layout, ASSETS

KZ = timezone(timedelta(hours=5))


def kz_now():
    return datetime.now(KZ).replace(tzinfo=None)


def money(value):
    return f'{value:,} ₸'.replace(',', ' ')


def date_label(value):
    months = ['қаңтар','ақпан','наурыз','сәуір','мамыр','маусым','шілде','тамыз','қыркүйек','қазан','қараша','желтоқсан']
    date = datetime.fromisoformat(value)
    return f'{date.day} {months[date.month-1]}'


class RestaurantDialog(QDialog):
    reserve = Signal(dict)

    def __init__(self, restaurant, parent=None):
        super().__init__(parent)
        self.setWindowTitle(restaurant['name'])
        self.setMinimumWidth(550)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24,24,24,24)
        layout.setSpacing(15)
        layout.addWidget(Photo(restaurant['image'], 200))
        layout.addWidget(text(restaurant['cuisine'] + f"   ·   ★ {restaurant['rating']:.1f}", 'eyebrow'))
        layout.addWidget(text(restaurant['name'], 'heading'))
        layout.addWidget(text(restaurant['description'], 'body'))
        layout.addWidget(text(restaurant['city'] + ', ' + restaurant['address'], 'muted'))
        layout.addWidget(text(f"Күн сайын {restaurant['opens']}–{restaurant['closes']}  ·  {money(restaurant['price'])} орташа чек", 'muted'))
        layout.addWidget(text('1–8 қонақ · 90 минут · Қазақстан уақыты · депозит 1 000 ₸ / қонақ', 'muted'))
        layout.addWidget(button('Үстелді броньдау', lambda: (self.accept(), self.reserve.emit(restaurant)), 'primary', 'arrow'))
        layout.addWidget(text('Демо орын. Нақты мейрамханаға тапсырыс жіберілмейді.', 'micro'))


DEPOSIT_PER_GUEST = 1000  # local_store.DEPOSIT_PER_GUEST-пен бірдей (тек көрсету үшін)


class BookingDialog(QDialog):
    submitted = Signal(dict)

    def __init__(self, restaurant, profile, booking=None, parent=None, availability=None):
        super().__init__(parent)
        self.restaurant = restaurant
        self.booking = booking
        self.availability = availability
        self.identifier = booking['id'] if booking else str(uuid.uuid4())
        self.pending = False
        self.selected_table = None
        self.setWindowTitle('Броньды өзгерту' if booking else 'Үстелді броньдау')
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28,28,28,24)
        layout.setSpacing(15)
        layout.addWidget(text('СІЗДІ КҮТЕМІЗ', 'eyebrow'))
        layout.addWidget(text(self.windowTitle(), 'heading'))
        layout.addWidget(text(restaurant['name'], 'section'))
        layout.addWidget(text(restaurant['city'] + ' · ' + restaurant['cuisine'], 'muted'))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        today = kz_now().date()
        self.date = QDateEdit(QDate(today.year,today.month,today.day).addDays(1))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat('dd.MM.yyyy')
        self.date.setMinimumDate(QDate(today.year,today.month,today.day))
        self.date.setMaximumDate(self.date.minimumDate().addDays(90))
        self.time = QTimeEdit(QTime(19,0))
        self.time.setDisplayFormat('HH:mm')
        self.time.setMinimumTime(QTime.fromString(restaurant['opens'],'HH:mm'))
        self.time.setMaximumTime(QTime.fromString(restaurant['closes'],'HH:mm').addSecs(-90*60))
        self.guests = QSpinBox()
        self.guests.setRange(1,8)
        self.guests.setValue(2)
        self.guests.setSuffix(' қонақ')
        self.name = QLineEdit(profile.get('name',''))
        self.name.setMaxLength(80)
        self.name.setPlaceholderText('Атыңыз')
        self.phone = QLineEdit(profile.get('phone',''))
        self.phone.setMaxLength(32)
        self.phone.setPlaceholderText('+7 700 000 00 00')
        self.note = QTextEdit()
        self.note.setFixedHeight(60)
        self.note.setPlaceholderText('Мысалы, терезе жанындағы үстел')
        if booking:
            self.date.setDate(QDate.fromString(booking['start'][:10],'yyyy-MM-dd'))
            self.time.setTime(QTime.fromString(booking['start'][11:16],'HH:mm'))
            self.guests.setValue(booking['guests'])
            self.name.setText(booking['name'])
            self.phone.setText(booking['phone'])
            self.note.setPlainText(booking['note'])
            self.selected_table = booking.get('table_id')
        for label, widget in [('Күні',self.date),('Уақыты',self.time),('Қонақ саны',self.guests),('Атыңыз',self.name),('Телефон',self.phone),('Қосымша тілек',self.note)]:
            widget.setAccessibleName(label)
            form.addRow(label,widget)
        layout.addLayout(form)
        layout.addWidget(text('Үстелді таңдаңыз', 'section'))
        self.seats = QGridLayout()
        self.seats.setSpacing(10)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        layout.addLayout(self.seats)
        self.map_note = text('', 'micro')
        layout.addWidget(self.map_note)
        self.error = text('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        self.info = text('', 'micro')
        layout.addWidget(self.info)
        actions = QHBoxLayout()
        self.cancel_button = button('Бас тарту', self.reject, 'secondary')
        self.save_button = button(self.action_title(), self.submit, 'primary', 'check')
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.save_button,1)
        layout.addLayout(actions)
        layout.addWidget(text('Демо бронь нақты мейрамханаға жіберілмейді.', 'micro'))
        for signal in (self.date.dateChanged, self.time.timeChanged, self.guests.valueChanged):
            signal.connect(self.refresh_tables)
        self.refresh_tables()

    def action_title(self):
        if self.booking:
            return 'Өзгерісті сақтау'
        return f'Төлеуге көшу · {money(DEPOSIT_PER_GUEST*self.guests.value())}'

    def start_text(self):
        return self.date.date().toString('yyyy-MM-dd')+'T'+self.time.time().toString('HH:mm')

    def refresh_tables(self, *args):
        """Үстел схемасы: жасыл — бос, қызғылт — бос емес, сұр — қонаққа сыймайды."""
        for b in self.group.buttons():
            self.group.removeButton(b)
        clear_layout(self.seats)
        self.save_button.setText(self.action_title())
        keep, self.selected_table = self.selected_table, None
        if not self.availability:
            return
        try:
            info = self.availability(self.restaurant['id'], self.start_text(), self.booking['id'] if self.booking else '')
        except Exception as error:
            self.map_note.setText(str(error))
            return
        guests = self.guests.value()
        fitting = [t for t in info['tables'] if not t['busy'] and t['capacity'] >= guests]
        choice = keep if any(t['id'] == keep for t in fitting) else (min(fitting, key=lambda t:(t['capacity'],t['id']))['id'] if fitting else None)
        for i, t in enumerate(info['tables']):
            fits, free = t['capacity'] >= guests, not t['busy']
            state = 'Бос' if free and fits else ('Бос емес' if not free else 'Сыймайды')
            seat = QPushButton(f"Үстел {t['number']}\n{t['capacity']} орын · {state}")
            seat.setObjectName('seat' if free and fits else ('seatBusy' if not free else 'seatSmall'))
            seat.setCheckable(True)
            seat.setEnabled(free and fits and not self.pending)
            seat.setMinimumHeight(64)
            seat.setAccessibleName(f"Үстел {t['number']}, {t['capacity']} орын, {state}")
            seat.clicked.connect(lambda checked=False, tid=t['id']: setattr(self, 'selected_table', tid))
            self.group.addButton(seat)
            self.seats.addWidget(seat, i//3, i%3)
            if t['id'] == choice:
                seat.setChecked(True)
        self.selected_table = choice
        free_count = len(fitting)
        self.map_note.setText(f"Осы уақытқа {free_count} үстел бос. Төлем өткен сәтте үстел сіз үшін бекітіледі." if free_count else 'Бұл уақытқа бос үстел қалмады. Басқа уақыт таңдаңыз.')
        self.info.setText('90 минут · Қазақстан уақыты (UTC+5). ' + ('' if self.booking else 'Төлеуге 5 минут беріледі, сол уақытта үстел ұсталады.'))

    def payload(self):
        return {'action':'reschedule' if self.booking else 'hold','id':self.identifier,
            'restaurantId':self.restaurant['id'],'start':self.start_text(),'tableId':self.selected_table,
            'guests':self.guests.value(),'name':self.name.text().strip(),'phone':self.phone.text().strip(),'note':self.note.toPlainText().strip()}

    def submit(self):
        data = self.payload()
        if not data['name'] or not re.fullmatch(r'\+?\d{10,15}',re.sub(r'[ ()-]','',data['phone'])):
            self.show_error('Атыңызды және ел кодымен телефон нөмірін енгізіңіз.')
            return
        if len(data['note']) > 500:
            self.show_error('Қосымша тілек 500 таңбадан аспауы керек.')
            return
        if data['start'] <= kz_now().isoformat(timespec='minutes'):
            self.show_error('Алдағы уақытты таңдаңыз.')
            return
        if data['tableId'] is None:
            self.show_error('Бос үстелді таңдаңыз.')
            return
        self.set_pending(True)
        self.submitted.emit(data)

    def set_pending(self, pending):
        self.pending = pending
        for widget in (self.date,self.time,self.guests,self.name,self.phone,self.note,self.cancel_button,self.save_button):
            widget.setEnabled(not pending)
        for seat in self.group.buttons():
            seat.setEnabled(not pending and seat.objectName() == 'seat')
        if pending:
            self.error.hide()
            self.save_button.setText('Үстел ұсталуда…')
        else:
            self.save_button.setText(self.action_title())

    def show_error(self, message):
        self.set_pending(False)
        self.error.setText(message)
        self.error.show()
        self.refresh_tables()  # басқа біреу үстелді алып қойған болуы мүмкін: схеманы жаңартамыз

    def reject(self):
        if not self.pending:
            super().reject()

    def closeEvent(self,event):
        if self.pending:event.ignore()
        else:super().closeEvent(event)


class AuthDialog(QDialog):
    """Кіру және тіркелу: логин — email."""
    submitted = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pending = False
        self.mode = 'login'
        self.setWindowTitle('Reservo аккаунты')
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28,28,28,24)
        layout.setSpacing(14)
        layout.addWidget(text('АККАУНТ', 'eyebrow'))
        self.heading = text('Аккаунтқа кіру', 'heading')
        layout.addWidget(self.heading)
        tabs = QHBoxLayout()
        self.login_tab = button('Кіру', lambda: self.set_mode('login'), 'chip')
        self.register_tab = button('Тіркелу', lambda: self.set_mode('register'), 'chip')
        group = QButtonGroup(self)
        for tab in (self.login_tab, self.register_tab):
            tab.setCheckable(True)
            group.addButton(tab)
            tabs.addWidget(tab)
        tabs.addStretch()
        layout.addLayout(tabs)
        self.name_box = QWidget()
        name_layout = QVBoxLayout(self.name_box)
        name_layout.setContentsMargins(0,0,0,0)
        name_layout.setSpacing(6)
        name_layout.addWidget(text('Атыңыз'))
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.name.setAccessibleName('Атыңыз')
        self.name.setPlaceholderText('Мысалы, Амина')
        name_layout.addWidget(self.name)
        layout.addWidget(self.name_box)
        layout.addWidget(text('Email'))
        self.email = QLineEdit()
        self.email.setMaxLength(254)
        self.email.setAccessibleName('Email')
        self.email.setPlaceholderText('name@mail.com')
        layout.addWidget(self.email)
        layout.addWidget(text('Құпиясөз'))
        self.password = QLineEdit()
        self.password.setMaxLength(128)
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setAccessibleName('Құпиясөз')
        self.password.setPlaceholderText('Кемінде 6 таңба')
        layout.addWidget(self.password)
        self.error = text('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        self.submit_button = button('Кіру', self.submit, 'primary', 'arrow')
        layout.addWidget(self.submit_button)
        for field in (self.name, self.email, self.password):
            field.returnPressed.connect(self.submit)
        layout.addWidget(text('Деректер тек осы компьютерде сақталады. Құпиясөз ашық түрде сақталмайды.', 'micro'))
        self.set_mode('login')

    def set_mode(self, mode):
        self.mode = mode
        register = mode == 'register'
        self.login_tab.setChecked(not register)
        self.register_tab.setChecked(register)
        self.name_box.setVisible(register)
        self.heading.setText('Тіркелу' if register else 'Аккаунтқа кіру')
        self.submit_button.setText('Тіркелу' if register else 'Кіру')
        self.error.hide()
        self.adjustSize()

    def submit(self):
        if self.pending:
            return
        data = {'name':self.name.text().strip(),'email':self.email.text().strip().lower(),'password':self.password.text()}
        if self.mode == 'register' and not data['name']:
            self.show_error('Атыңызды енгізіңіз.')
            return
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]{2,}',data['email']):
            self.show_error('Email мекенжайын дұрыс енгізіңіз (мысалы, name@mail.com).')
            return
        if len(data['password']) < (6 if self.mode == 'register' else 1):
            self.show_error('Құпиясөз кемінде 6 таңбадан тұруы керек.' if self.mode == 'register' else 'Құпиясөзді енгізіңіз.')
            return
        self.set_pending(True)
        self.submitted.emit(self.mode, data)

    def set_pending(self, pending):
        self.pending = pending
        for widget in (self.name,self.email,self.password,self.submit_button,self.login_tab,self.register_tab):
            widget.setEnabled(not pending)
        if pending:
            self.error.hide()

    def show_error(self, message):
        self.set_pending(False)
        self.error.setText(message)
        self.error.show()

    def reject(self):
        if not self.pending:
            super().reject()

    def closeEvent(self,event):
        if self.pending:event.ignore()
        else:super().closeEvent(event)


class PaymentDialog(QDialog):
    """Kaspi арқылы депозит төлеу. Үстел төлем күтіп тұрғанда ұсталады."""
    paid = Signal(dict)

    def __init__(self, booking, parent=None):
        super().__init__(parent)
        self.booking = booking
        self.pending = False
        self.expired = False
        self.setWindowTitle('Kaspi арқылы төлеу')
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28,28,28,24)
        layout.setSpacing(14)
        layout.addWidget(text('ТӨЛЕМ', 'eyebrow'))
        layout.addWidget(text('Брондауды төлеммен растаңыз', 'heading'))
        card = QFrame()
        card.setObjectName('card')
        rows = QVBoxLayout(card)
        rows.setContentsMargins(20,18,20,18)
        rows.setSpacing(6)
        rows.addWidget(text(booking['title'], 'section'))
        rows.addWidget(text(f"{booking['city']} · {booking['address']}", 'muted'))
        rows.addWidget(text(f"{date_label(booking['start'])}, {booking['start'][11:16]} – {booking['finish'][11:16]}   ·   {booking['guests']} қонақ", 'body'))
        rows.addWidget(text(f"Үстел №{booking['table_no']} · {booking['capacity']} орын", 'body'))
        rows.addWidget(text(f"Депозит: {money(booking['amount'])}", 'section'))
        layout.addWidget(card)
        layout.addWidget(text('Депозит мейрамханадағы чектен шегеріледі. Броньды тоқтатсаңыз, қайтарылады.', 'micro'))
        self.timer_label = text('', 'timer')
        layout.addWidget(self.timer_label)
        layout.addWidget(text('Kaspi телефон нөмірі'))
        self.phone = QLineEdit(booking.get('phone',''))
        self.phone.setMaxLength(32)
        self.phone.setAccessibleName('Kaspi телефон нөмірі')
        self.phone.setPlaceholderText('+7 700 000 00 00')
        self.phone.returnPressed.connect(self.submit)
        layout.addWidget(self.phone)
        self.error = text('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        self.pay_button = button(f"Kaspi арқылы төлеу · {money(booking['amount'])}", self.submit, 'kaspi')
        layout.addWidget(self.pay_button)
        self.later_button = button('Кейін төлеймін', self.reject, 'secondary')
        layout.addWidget(self.later_button)
        layout.addWidget(text('Бұл — оқу демосы: ақша шықпайды, Kaspi-ге ештеңе жіберілмейді. Төлем қатесін көру үшін нөмірді 0000-мен аяқтаңыз.', 'micro'))
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.tick()

    def remaining(self):
        try:
            return int((datetime.fromisoformat(self.booking['hold_until']) - kz_now()).total_seconds())
        except ValueError:
            return 0

    def tick(self):
        left = self.remaining()
        if left <= 0:
            self.expired = True
            self.clock.stop()
            self.timer_label.setText('Төлем уақыты бітті. Үстел босатылды, қайта броньдаңыз.')
            self.pay_button.setEnabled(False)
            self.later_button.setText('Жабу')
            self.later_button.setEnabled(True)
            return
        self.timer_label.setText(f'Үстел сіз үшін ұсталған: {left//60:02d}:{left%60:02d}')

    def submit(self):
        if self.pending or self.expired:
            return
        phone = self.phone.text().strip()
        if not re.fullmatch(r'\+?\d{10,15}',re.sub(r'[ ()-]','',phone)):
            self.show_error('Kaspi-ге тіркелген телефон нөмірін енгізіңіз.')
            return
        self.set_pending(True)
        self.paid.emit({'action':'pay','id':self.booking['id'],'kaspiPhone':phone})

    def set_pending(self, pending):
        self.pending = pending
        self.phone.setEnabled(not pending)
        self.later_button.setEnabled(not pending)
        self.pay_button.setEnabled(not pending and not self.expired)
        self.pay_button.setText('Kaspi-де төлем өтуде…' if pending else f"Kaspi арқылы төлеу · {money(self.booking['amount'])}")
        if pending:
            self.error.hide()

    def show_error(self, message):
        self.set_pending(False)
        self.error.setText(message)
        self.error.show()

    def done(self, result):
        if not self.pending:
            self.clock.stop()
            super().done(result)

    def closeEvent(self,event):
        if self.pending:event.ignore()
        else:super().closeEvent(event)


class RestaurantEditDialog(QDialog):
    """Мейрамхананы дерекқорға қосу немесе өзгерту."""
    submitted = Signal(dict)

    def __init__(self, restaurant=None, parent=None):
        super().__init__(parent)
        self.restaurant = restaurant
        self.pending = False
        self.setWindowTitle('Мейрамхананы өзгерту' if restaurant else 'Мейрамхана қосу')
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28,28,28,24)
        layout.setSpacing(14)
        layout.addWidget(text('ДЕРЕКТЕР БАЗАСЫ', 'eyebrow'))
        layout.addWidget(text(self.windowTitle(), 'heading'))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        r = restaurant or {}
        self.name = QLineEdit(r.get('name',''))
        self.city = QLineEdit(r.get('city',''))
        self.address = QLineEdit(r.get('address',''))
        self.cuisine = QLineEdit(r.get('cuisine',''))
        for field, limit in ((self.name,80),(self.city,60),(self.address,120),(self.cuisine,40)):
            field.setMaxLength(limit)
        self.description = QTextEdit()
        self.description.setPlainText(r.get('description',''))
        self.description.setFixedHeight(80)
        self.rating = QDoubleSpinBox()
        self.rating.setRange(0,5)
        self.rating.setDecimals(1)
        self.rating.setSingleStep(0.1)
        self.rating.setValue(r.get('rating',4.5))
        self.price = QSpinBox()
        self.price.setRange(0,1_000_000)
        self.price.setSingleStep(500)
        self.price.setSuffix(' ₸')
        self.price.setValue(r.get('price',5000))
        self.opens = QTimeEdit(QTime.fromString(r.get('opens','10:00'),'HH:mm'))
        self.closes = QTimeEdit(QTime.fromString(r.get('closes','23:00'),'HH:mm'))
        for t in (self.opens, self.closes):
            t.setDisplayFormat('HH:mm')
        self.image = QComboBox()
        self.image.addItems(sorted(p.name for p in ASSETS.glob('room-*.jpg')))
        if r.get('image'):
            self.image.setCurrentText(r['image'])
        for label, widget in [('Атауы',self.name),('Қала',self.city),('Мекенжай',self.address),('Асхана түрі',self.cuisine),
                ('Сипаттама',self.description),('Рейтинг (0–5)',self.rating),('Орташа чек',self.price),
                ('Ашылу уақыты',self.opens),('Жабылу уақыты',self.closes),('Сурет',self.image)]:
            widget.setAccessibleName(label)
            form.addRow(label,widget)
        layout.addLayout(form)
        self.error = text('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        self.cancel_button = button('Бас тарту', self.reject, 'secondary')
        self.save_button = button('Сақтау', self.submit, 'primary', 'check')
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.save_button,1)
        layout.addLayout(actions)
        if not restaurant:
            layout.addWidget(text('Жаңа мейрамханаға 6 үстел автоматты қосылады (2, 2, 4, 4, 6, 8 орын).', 'micro'))

    def payload(self):
        return {'action':'restaurant_save','id':self.restaurant['id'] if self.restaurant else None,
            'name':self.name.text().strip(),'city':self.city.text().strip(),'address':self.address.text().strip(),
            'cuisine':self.cuisine.text().strip(),'description':self.description.toPlainText().strip(),
            'rating':float(self.rating.value()),'price':int(self.price.value()),'image':self.image.currentText(),
            'opens':self.opens.time().toString('HH:mm'),'closes':self.closes.time().toString('HH:mm')}

    def submit(self):
        data = self.payload()
        if not all(data[k] for k in ('name','city','address','cuisine','description')):
            self.show_error('Барлық өрістерді толтырыңыз.')
            return
        if data['closes'] <= data['opens']:
            self.show_error('Жабылу уақыты ашылудан кейін болуы керек.')
            return
        self.set_pending(True)
        self.submitted.emit(data)

    def set_pending(self, pending):
        self.pending = pending
        for widget in (self.name,self.city,self.address,self.cuisine,self.description,self.rating,self.price,
                self.opens,self.closes,self.image,self.cancel_button,self.save_button):
            widget.setEnabled(not pending)
        if pending:
            self.error.hide()

    def show_error(self, message):
        self.set_pending(False)
        self.error.setText(message)
        self.error.show()

    def reject(self):
        if not self.pending:
            super().reject()

    def closeEvent(self,event):
        if self.pending:event.ignore()
        else:super().closeEvent(event)
