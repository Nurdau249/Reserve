"""Separate native viewer for the local Reservo database."""
import csv
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView, QFileDialog
from widgets import text, button


class AdminPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.rows = []
        self.offset = 0
        self.total = 0
        self.loaded = False
        self.loading = False
        self.request_id = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 28, 30, 24)
        layout.setSpacing(18)
        layout.addWidget(text('ЖЕКЕ ДЕРЕКТЕР', 'eyebrow'))
        layout.addWidget(text('Менің жеке базам', 'heading'))
        layout.addWidget(text('Осы компьютердегі жергілікті база файлы. Деректер интернетке жіберілмейді.', 'muted'))
        controls = QHBoxLayout()
        self.selector = QComboBox()
        for title, key in [('Барлық броньдар','bookings'),('Пайдаланушылар','users'),('Төлемдер','payments'),('Мейрамханалар','restaurants'),('Үстелдер','tables'),('Таңдаулылар','favorites')]:
            self.selector.addItem(title, key)
        self.selector.currentIndexChanged.connect(self.reset_page)
        controls.addWidget(self.selector)
        controls.addStretch()
        self.reload_button = button('Жаңарту', self.load, 'secondary', 'refresh')
        controls.addWidget(self.reload_button)
        self.export_button = button('Осы бетті CSV-ге сақтау', self.export, 'secondary', 'download')
        controls.addWidget(self.export_button)
        layout.addLayout(controls)
        self.message = text('', 'muted')
        layout.addWidget(self.message)
        self.table = QTableWidget()
        self.table.setMinimumHeight(400)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table, 1)
        pager = QHBoxLayout()
        self.previous = button('← Алдыңғы бет', lambda: self.move(-100), 'secondary')
        self.next = button('Келесі бет →', lambda: self.move(100), 'secondary')
        pager.addWidget(self.previous)
        pager.addStretch()
        pager.addWidget(self.next)
        layout.addLayout(pager)
        self.update_controls()

    def update_controls(self):
        self.previous.setEnabled(not self.loading and self.offset > 0)
        self.next.setEnabled(not self.loading and self.offset + 100 < self.total)
        self.reload_button.setEnabled(not self.loading)
        self.export_button.setEnabled(not self.loading and bool(self.rows))

    def clear(self):
        self.request_id += 1
        self.rows = []
        self.offset = self.total = 0
        self.loaded = self.loading = False
        self.table.clear()
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self.message.setText('')
        self.update_controls()

    def refresh(self):
        if not self.window.is_owner:
            self.clear()
        elif not self.loaded and not self.loading:
            self.load()

    def reset_page(self):
        self.offset = 0
        self.load()

    def move(self, delta):
        self.offset = max(0, self.offset + delta)
        self.load()

    def load(self):
        if not self.window.is_owner:
            self.clear()
            return
        self.request_id += 1
        current = self.request_id
        generation = self.window.generation
        table, offset = self.selector.currentData(), self.offset
        self.loading = True
        self.rows = []
        self.table.setRowCount(0)
        self.message.setText('Дерекқор жүктелуде…')
        self.update_controls()
        def success(data):
            if current != self.request_id or not self.window.is_owner:
                return
            self.loading = False
            self.loaded = True
            self.rows = data['rows']
            self.total = data['total']
            columns = list(self.rows[0]) if self.rows else []
            self.table.setColumnCount(len(columns))
            titles = {'id':'ID','user_id':'Аккаунт ID','restaurant':'Мейрамхана','start':'Басталуы','finish':'Аяқталуы','guests':'Қонақ','name':'Аты','phone':'Телефон','email':'Email','note':'Ескерту','status':'Күйі','created_at':'Құрылған','city':'Қала','address':'Мекенжай','cuisine':'Асхана','rating':'Рейтинг','price':'Орташа чек','opens':'Ашылуы','closes':'Жабылуы','capacity':'Орын саны'}
            self.table.setHorizontalHeaderLabels([titles.get(c,c) for c in columns])
            self.table.setRowCount(len(self.rows))
            for i, row in enumerate(self.rows):
                for j, column in enumerate(columns):
                    self.table.setItem(i, j, QTableWidgetItem(str(row.get(column, ''))))
            self.message.setText(f'Барлығы: {self.total} · Көрсетілгені: {len(self.rows)} · Бет: {offset // 100 + 1}')
            self.update_controls()
        def failure(error):
            if current != self.request_id:
                return
            self.loading = False
            self.message.setText(str(error))
            self.update_controls()
        self.window.worker(lambda: self.window.client.admin(table, offset), success, failure)

    def export(self):
        if not self.window.is_owner or not self.rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Кестенің осы бетін сақтау', 'Reservo-' + self.selector.currentData() + '.csv', 'CSV (*.csv)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8-sig', newline='') as file:
                writer = csv.DictWriter(file, fieldnames=list(self.rows[0]))
                writer.writeheader()
                # Neutralize spreadsheet formulas in user-entered cells.
                writer.writerows({k: "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')) else v for k,v in row.items()} for row in self.rows)
            self.message.setText('CSV файлы сақталды.')
        except OSError:
            self.message.setText('Файлды сақтау мүмкін болмады.')
