"""Reserve AI чат беті (PySide6). Логика assistant.py-да, мұнда тек интерфейс.

Ассистент жауабы фондық ағында (`window.worker` -> QThreadPool) есептеледі,
сондықтан SQL сұрау кезінде терезе қатып қалмайды.
"""
from __future__ import annotations
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QFrame, QScrollArea, QLineEdit
from assistant import Assistant, Reply, GREETING, CITY_CHIPS
from database import Database
from dialogs import money
from widgets import text, button, Photo, clear_layout


class AiChatPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.assistant = Assistant(Database(window.client.store))  # бар reservo.db қолданылады
        self.waiting = False
        self.typing = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 28, 30, 20)
        outer.setSpacing(14)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(7)
        titles.addWidget(text('АҚЫЛДЫ МЕЙРАМХАНА КӨМЕКШІСІ', 'eyebrow'))
        titles.addWidget(text('Reserve AI', 'heading'))
        head.addLayout(titles, 1)
        head.addWidget(button('Басты бетке оралу', lambda: window.navigate('discover'), 'secondary', 'arrow'), 0, Qt.AlignVCenter)
        outer.addLayout(head)
        outer.addWidget(text('Reserve AI — Ақылды мейрамхана көмекшісі. Жауаптар тек осы компьютердегі база деректеріне сүйенеді, интернет керек емес.', 'muted'))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.messages = QWidget()
        self.log = QVBoxLayout(self.messages)
        self.log.setContentsMargins(0, 0, 8, 0)
        self.log.setSpacing(12)
        self.log.addStretch()
        self.scroll.setWidget(self.messages)
        outer.addWidget(self.scroll, 1)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        outer.addLayout(self.chips)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.input = QLineEdit()
        self.input.setMaxLength(300)
        self.input.setAccessibleName('Хабарлама')
        self.input.setPlaceholderText('Мысалы: Астанадан 5000 теңгеге дейін қазақ асханасын ұсын')
        self.input.returnPressed.connect(self.send)
        self.send_button = button('Жіберу', self.send, 'primary', 'arrow')
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        outer.addLayout(row)
        self.show_reply(Reply(GREETING, suggestions=CITY_CHIPS))

    def refresh(self, *args):
        if not self.input.hasFocus():
            self.input.setFocus()

    # ---- хабарламалар ----
    def add_row(self, widget, user=False):
        """Хабарлама жолын тізімнің соңына (созылғыштың алдына) қосады."""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        if user:
            layout.addStretch()
        layout.addWidget(widget)
        if not user:
            layout.addStretch()
        self.log.insertWidget(self.log.count() - 1, row)
        QTimer.singleShot(40, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))
        return row

    def bubble(self, user):
        frame = QFrame()
        frame.setObjectName('aiUser' if user else 'aiBot')
        frame.setMaximumWidth(700)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(16, 12, 16, 12)
        inner.setSpacing(10)
        return frame, inner

    def show_user(self, message):
        frame, inner = self.bubble(True)
        inner.addWidget(text(message, 'aiUserText'))
        self.add_row(frame, True)

    def show_reply(self, reply):
        frame, inner = self.bubble(False)
        inner.addWidget(text(reply.text, 'aiBotText'))
        for restaurant in reply.restaurants:
            inner.addWidget(self.result_card(restaurant))
        self.add_row(frame)
        clear_layout(self.chips)
        for suggestion in reply.suggestions:
            self.chips.addWidget(button(suggestion, lambda s=suggestion: self.send(s), 'chip'))
        self.chips.addStretch()

    def result_card(self, r):
        """Базадан алынған мейрамхана карточкасы. Сурет, баға, рейтинг — барлығы DB-дан."""
        card = QFrame()
        card.setObjectName('card')
        row = QHBoxLayout(card)
        row.setContentsMargins(10, 10, 14, 10)
        row.setSpacing(14)
        photo = Photo(r['image'], 112)
        photo.setFixedWidth(130)
        row.addWidget(photo)
        body = QVBoxLayout()
        body.setSpacing(4)
        title = QHBoxLayout()
        title.addWidget(text(r['name'], 'section'), 1)
        if r.get('is_test'):
            title.addWidget(text('Тест деректері', 'pendingBadge', False))
        body.addLayout(title)
        body.addWidget(text(f"{r['cuisine']}   ·   ★ {r['rating']:.1f}   ·   {money(r['price'])} орташа чек", 'body'))
        body.addWidget(text(f"{r['city']} · {r['address']}", 'muted'))
        if r.get('reason'):
            body.addWidget(text(r['reason'], 'micro'))
        actions = QHBoxLayout()
        actions.addWidget(button('Толығырақ', lambda r=r: self.window.details(self.full(r)), 'secondary'))
        actions.addWidget(button('Броньдау', lambda r=r: self.window.book(self.full(r)), 'primary', 'arrow'))
        actions.addStretch()
        body.addLayout(actions)
        row.addLayout(body, 1)
        return card

    def full(self, r):
        """Броньдау терезесіне басты терезедегі дәл сол жазбаны береміз (бар функцияны қайта қолдану)."""
        found = next((x for x in self.window.data.get('restaurants', []) if x['id'] == r['id']), None)
        return found or {**r, 'favorite': 0}

    # ---- жіберу ----
    def send(self, message=None):
        message = (message if isinstance(message, str) else self.input.text()).strip()
        if not message or self.waiting:
            return
        self.input.clear()
        self.show_user(message)
        self.set_waiting(True)
        self.typing = self.add_row(text('Reserve AI жазып жатыр…', 'muted', False))
        self.window.worker(lambda: self.assistant.respond(message), self.on_reply, self.on_error)

    def set_waiting(self, waiting):
        self.waiting = waiting
        self.send_button.setEnabled(not waiting)
        self.input.setEnabled(not waiting)
        if not waiting:
            self.input.setFocus()

    def clear_typing(self):
        if self.typing is not None:
            self.typing.deleteLater()
            self.typing = None

    def on_reply(self, reply):
        self.clear_typing()
        self.show_reply(reply)
        self.set_waiting(False)

    def on_error(self, error):
        self.clear_typing()
        self.show_reply(Reply('Кешіріңіз, жауап беру кезінде қате шықты. Дерекқор қолжетімді екенін тексеріп, қайта көріңіз.', suggestions=CITY_CHIPS))
        self.set_waiting(False)
