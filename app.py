"""Reservo's native PySide6 desktop interface. No browser/web-view widgets."""
from __future__ import annotations
import json
from pathlib import Path
from PySide6.QtCore import Qt, QThreadPool, QTimer, QStandardPaths, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QVBoxLayout,
    QHBoxLayout, QGridLayout, QScrollArea, QStackedWidget, QLineEdit, QComboBox,
    QLabel, QMessageBox, QFileDialog, QSizePolicy, QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView)
from local_store import LocalClient
from ai_chat import AiChatPage
from tasks import Task
from widgets import ROOT, ASSETS, text, button, icon, Photo, clear_layout
from dialogs import AuthDialog, BookingDialog, PaymentDialog, RestaurantDialog, RestaurantEditDialog, kz_now, money, date_label


def page_heading(title, subtitle='СІЗДІҢ ҚАЛАҢЫЗ. СІЗДІҢ ДӘМІҢІЗ.'):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0,0,0,0)
    layout.setSpacing(7)
    layout.addWidget(text(subtitle,'eyebrow'))
    layout.addWidget(text(title,'heading'))
    return widget


def empty_state(title, description, action=None, action_title='Мейрамхана таңдау'):
    panel = QFrame()
    panel.setObjectName('empty')
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(30,38,30,38)
    layout.setSpacing(15)
    heading = text(title,'section')
    heading.setAlignment(Qt.AlignCenter)
    description_label = text(description,'muted')
    description_label.setAlignment(Qt.AlignCenter)
    layout.addWidget(heading)
    layout.addWidget(description_label)
    if action:
        call = button(action_title,action,'primary','arrow')
        layout.addWidget(call,alignment=Qt.AlignCenter)
    return panel


class CatalogPage(QWidget):
    def __init__(self, window, favorites=False):
        super().__init__()
        self.window = window
        self.favorites = favorites
        self.columns = 3
        self.rows = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30,28,30,24)
        outer.setSpacing(20)
        heading = QHBoxLayout()
        heading.addWidget(page_heading('Сізге ұнаған орындар' if favorites else 'Жаңа дәмдерді ашыңыз'),1)
        self.city = QComboBox()
        self.city.addItems(['Барлық қала','Алматы','Астана','Шымкент'])
        self.city.setAccessibleName('Қала')
        self.city.setMinimumWidth(150)
        heading.addWidget(self.city,0,Qt.AlignVCenter)
        outer.addLayout(heading)
        if not favorites:
            hero = Photo('room-1.jpg',248,True)
            content = QVBoxLayout(hero)
            content.setContentsMargins(32,25,32,25)
            content.setSpacing(12)
            content.addWidget(text('ДАСТАРХАН БАСЫНДА КЕЗДЕСЕЙІК','heroMicro'))
            content.addWidget(text('Жақсы сәттер\nосы жерден басталады.','heroTitle'))
            content.addWidget(text('Көңіліңізге жақын орын. Бірнеше қадамда дайын бронь.','heroSub'))
            call = button('Өз орнымды табу',lambda:self.search.setFocus(),'lime','arrow')
            content.addWidget(call,alignment=Qt.AlignLeft)
            content.addStretch()
            outer.addWidget(hero)
        catalog_head = QHBoxLayout()
        self.count = text('Сақталған орындар' if favorites else 'Сізге ұнауы мүмкін','section')
        catalog_head.addWidget(self.count,1)
        self.sort = QComboBox()
        self.sort.addItems(['Рейтинг бойынша','Бағасы бойынша'])
        self.sort.setAccessibleName('Сұрыптау')
        catalog_head.addWidget(self.sort)
        outer.addLayout(catalog_head)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setAccessibleName('Мейрамхана іздеу')
        self.search.setPlaceholderText('Атауы, асханасы немесе мекенжайы')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search'),QLineEdit.LeadingPosition)
        self.budget = QComboBox()
        self.budget.addItems(['Кез келген баға','5 000 ₸ дейін','7 000 ₸ дейін'])
        self.budget.setAccessibleName('Орташа чек')
        filters.addWidget(self.search,1)
        filters.addWidget(self.budget)
        outer.addLayout(filters)
        self.cuisine = 'Барлығы'
        self.chips = {}
        chip_row = QHBoxLayout()
        chip_row.setSpacing(8)
        for title in ['Барлығы','Қазақ','Еуропалық','Итальян','Шығыс','Кофехана']:
            chip = button(title,lambda title=title:self.select_cuisine(title),'chip')
            chip.setCheckable(True)
            chip.setChecked(title=='Барлығы')
            self.chips[title] = chip
            chip_row.addWidget(chip)
        chip_row.addStretch()
        outer.addLayout(chip_row)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(17)
        self.grid.setVerticalSpacing(18)
        outer.addLayout(self.grid)
        outer.addStretch()
        outer.addWidget(text('Демо каталог · Нақты мейрамханаға тапсырыс жіберілмейді.','footer'))
        self.search.textChanged.connect(self.refresh)
        self.city.currentIndexChanged.connect(self.refresh)
        self.sort.currentIndexChanged.connect(self.refresh)
        self.budget.currentIndexChanged.connect(self.refresh)
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.refresh)

    def select_cuisine(self,title):
        self.cuisine=title
        for name,chip in self.chips.items():chip.setChecked(name==title)
        self.refresh()

    def resizeEvent(self,event):
        columns=max(1,min(3,(self.width()-60)//265))
        if columns!=self.columns:
            self.columns=columns
            self.resize_timer.start(80)
        super().resizeEvent(event)

    def refresh(self,*args):
        clear_layout(self.grid)
        for col in range(3):self.grid.setColumnStretch(col,0)
        if self.favorites and not self.window.signed_in:
            self.grid.addWidget(empty_state('Жеке тізіміңізді жасаңыз','Таңдаулылар барлық компьютерде аккаунтыңызбен бірге болады.',self.window.login,'Аккаунтқа кіру'),0,0,1,self.columns)
            return
        query=self.search.text().strip().casefold()
        maximum={0:float('inf'),1:5000,2:7000}[self.budget.currentIndex()]
        self.rows=[r for r in self.window.data.get('restaurants',[]) if
            (not self.favorites or r['favorite']) and
            (self.city.currentIndex()==0 or self.city.currentText()==r['city']) and
            (self.cuisine=='Барлығы' or self.cuisine==r['cuisine']) and r['price']<=maximum and
            query in ' '.join(str(r[k]) for k in ('name','address','city','cuisine')).casefold()]
        if self.sort.currentIndex():self.rows.sort(key=lambda r:r['price'])
        self.count.setText(('Сақталған орындар' if self.favorites else 'Сізге ұнауы мүмкін')+f'  ·  {len(self.rows)}')
        if not self.rows:
            self.grid.addWidget(empty_state('Әзірге орын жоқ' if self.favorites else 'Орын табылмады','Ұнаған орынның жүрек белгісін басыңыз.' if self.favorites else 'Іздеу шарттарын өзгертіп көріңіз.',self.reset,'Сүзгілерді тазарту'),0,0,1,self.columns)
        for i,r in enumerate(self.rows):self.grid.addWidget(self.card(r),i//self.columns,i%self.columns)
        for col in range(self.columns):self.grid.setColumnStretch(col,1)

    def reset(self):
        self.search.clear()
        self.city.setCurrentIndex(0)
        self.budget.setCurrentIndex(0)
        self.select_cuisine('Барлығы')

    def card(self,r):
        card=QFrame()
        card.setObjectName('card')
        card.setMinimumWidth(220)
        body=QVBoxLayout(card)
        body.setContentsMargins(12,12,12,14)
        body.setSpacing(10)
        photo=Photo(r['image'],155)
        photo.setCursor(Qt.PointingHandCursor)
        photo.mouseReleaseEvent=lambda event:self.window.details(r)
        overlay=QVBoxLayout(photo)
        overlay.setContentsMargins(9,9,9,9)
        favorite=button('♥' if r['favorite'] else '♡',lambda:self.window.favorite(r),'favorite')
        favorite.setAccessibleName(('Таңдаулылардан алу: ' if r['favorite'] else 'Таңдаулыларға қосу: ')+r['name'])
        favorite.setFixedSize(31,31)
        favorite.setEnabled(not self.window.busy)
        overlay.addWidget(favorite,alignment=Qt.AlignRight)
        overlay.addStretch()
        badge=text(r['cuisine'],'badge')
        overlay.addWidget(badge,alignment=Qt.AlignLeft)
        body.addWidget(photo)
        title_row=QHBoxLayout()
        title=button(r['name'],lambda:self.window.details(r),'cardTitle')
        title.setToolTip(r['name'])
        title_row.addWidget(title,1)
        title_row.addWidget(text(f"★ {r['rating']:.1f}",'rating',False))
        body.addLayout(title_row)
        body.addWidget(text(r['city']+' · '+r['address'],'address'))
        bottom=QHBoxLayout()
        prices=QVBoxLayout()
        prices.setSpacing(3)
        prices.addWidget(text(money(r['price']),'price'))
        prices.addWidget(text('орташа чек','micro'))
        bottom.addLayout(prices,1)
        reserve=button('Броньдау',lambda:self.window.book(r),'reserve','arrow')
        reserve.setEnabled(not self.window.busy)
        bottom.addWidget(reserve)
        body.addLayout(bottom)
        return card


class BookingsPage(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window=window
        outer=QVBoxLayout(self)
        outer.setContentsMargins(30,28,30,24)
        outer.setSpacing(22)
        outer.addWidget(page_heading('Менің броньдарым'))
        self.tab=QComboBox()
        self.tab.addItems(['Алдағы броньдар','Бронь тарихы'])
        self.tab.setAccessibleName('Броньдар көрінісі')
        self.search=QLineEdit()
        self.search.setAccessibleName('Броньдарды іздеу')
        self.search.setPlaceholderText('Іздеу: мейрамхана, аты, телефон, ескерту')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search'),QLineEdit.LeadingPosition)
        controls=QHBoxLayout()
        controls.setSpacing(12)
        controls.addWidget(self.tab)
        controls.addWidget(self.search,1)
        outer.addLayout(controls)
        self.list=QVBoxLayout()
        self.list.setSpacing(16)
        outer.addLayout(self.list)
        outer.addStretch()
        self.tab.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)

    def refresh(self,*args):
        clear_layout(self.list)
        if not self.window.signed_in:
            self.list.addWidget(empty_state('Броньдарыңыз бір жерде','Жеке аккаунтыңызға кіріп, келесі кездесуді жоспарлаңыз.',self.window.login,'Аккаунтқа кіру'))
            return
        now=kz_now().isoformat(timespec='minutes')
        bookings=[b for b in self.window.data.get('bookings',[]) if
            ((b['status'] in ('confirmed','pending') and b['finish']>now) if self.tab.currentIndex()==0 else (b['status']=='cancelled' or b['finish']<=now))]
        query=self.search.text().strip().casefold()
        if query:
            bookings=[b for b in bookings if query in ' '.join(str(b[k]) for k in ('title','city','address','name','phone','note')).casefold()]
        if not bookings:
            self.list.addWidget(empty_state('Келесі кездесуіңізді жоспарлаңыз' if not self.tab.currentIndex() else 'Тарих әзірге бос','Орын мен уақытты таңдаңыз, қалғанын Reservo сақтайды.',lambda:self.window.navigate('discover')))
        for b in bookings:
            card=QFrame()
            card.setObjectName('card')
            row=QHBoxLayout(card)
            row.setContentsMargins(15,15,20,15)
            row.setSpacing(20)
            photo=Photo(b['image'],160)
            photo.setFixedWidth(170)
            row.addWidget(photo)
            body=QVBoxLayout()
            title=QHBoxLayout()
            title.addWidget(text(b['title'],'section'),1)
            status='Тоқтатылды' if b['status']=='cancelled' else ('Аяқталды' if b['finish']<=now else ('Төлем күтілуде' if b['status']=='pending' else ('Қазір өтуде' if b['start']<=now else 'Төленді · расталды')))
            title.addWidget(text(status,'pendingBadge' if b['status']=='pending' else ('paidBadge' if status.startswith(('Төленді','Қазір')) else 'statusBadge')))
            body.addLayout(title)
            body.addWidget(text(b['city']+' · '+b['address'],'muted'))
            body.addWidget(text(f"{date_label(b['start'])}   ·   {b['start'][11:16]} – {b['finish'][11:16]}   ·   {b['guests']} қонақ   ·   Үстел №{b['table_no']}",'body'))
            if b['status']=='pending':
                body.addWidget(text(f"Депозит {money(b['amount'])} төленбесе, үстел {b['hold_until'][11:16]}-те босайды.",'muted'))
            elif b.get('reference'):
                body.addWidget(text(f"Депозит {money(b['amount'])} · Kaspi {b['reference']}"+(' · қайтарылды' if b['status']=='cancelled' else ''),'muted'))
            body.addWidget(text(b['name']+' · '+b['phone']+(' · '+b['note'] if b['note'] else ''),'muted'))
            actions=QHBoxLayout()
            actions.addWidget(text('Бронь №'+b['id'][:8].upper(),'micro'),1)
            if b['status']=='pending':
                pay_now=button('Төлеу',lambda b=b:self.window.pay(b['id']),'lime')
                cancel=button('Тоқтату',lambda b=b:self.window.cancel_booking(b),'dangerText')
                pay_now.setEnabled(not self.window.busy)
                cancel.setEnabled(not self.window.busy)
                actions.addWidget(pay_now)
                actions.addWidget(cancel)
            elif b['status']=='confirmed' and b['start']>now:
                edit=button('Өзгерту',lambda b=b:self.edit(b),'textButton')
                cancel=button('Тоқтату',lambda b=b:self.window.cancel_booking(b),'dangerText')
                edit.setEnabled(not self.window.busy)
                cancel.setEnabled(not self.window.busy)
                actions.addWidget(edit)
                actions.addWidget(cancel)
            elif b['status']=='cancelled' or b['finish']<=now:
                remove=button('Жою',lambda b=b:self.window.delete_booking(b),'dangerText')
                remove.setEnabled(not self.window.busy)
                actions.addWidget(remove)
            body.addLayout(actions)
            row.addLayout(body,1)
            self.list.addWidget(card)

    def edit(self,booking):
        restaurant=next((r for r in self.window.data.get('restaurants',[]) if r['id']==booking['restaurant_id']),None)
        if restaurant:self.window.book(restaurant,booking)


class ProfilePage(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window=window
        self.loaded=False
        outer=QVBoxLayout(self)
        outer.setContentsMargins(30,28,30,24)
        outer.setSpacing(22)
        outer.addWidget(page_heading('Жеке кабинет'))
        self.guest=empty_state('Жеке кеңістігіңізге қош келдіңіз','Тіркеліңіз немесе кіріңіз: брондау, төлеу және таңдаулылар осы аккаунтпен сақталады.',window.login,'Кіру / Тіркелу')
        outer.addWidget(self.guest)
        self.panel=QFrame()
        self.panel.setObjectName('card')
        form=QVBoxLayout(self.panel)
        form.setContentsMargins(28,26,28,26)
        form.setSpacing(15)
        self.account=text('','section')
        self.email=text('','muted')
        form.addWidget(self.account)
        form.addWidget(self.email)
        form.addWidget(text('Бұл мәліметтер келесі броньда автоматты толтырылады. Email — кіру логині.','muted'))
        form.addWidget(text('Атыңыз'))
        self.name=QLineEdit()
        self.name.setMaxLength(80)
        self.name.setAccessibleName('Профиль аты')
        self.name.setPlaceholderText('Сізге қалай хабарласайық?')
        form.addWidget(self.name)
        form.addWidget(text('Телефон нөмірі (міндетті емес, брондау үшін)'))
        self.phone=QLineEdit()
        self.phone.setMaxLength(32)
        self.phone.setAccessibleName('Профиль телефоны')
        self.phone.setPlaceholderText('+7 700 000 00 00')
        form.addWidget(self.phone)
        self.save=button('Өзгерістерді сақтау',self.save_profile,'primary','check')
        form.addWidget(self.save,alignment=Qt.AlignLeft)
        form.addWidget(text('Мәліметтер тек осы компьютерде сақталады.','micro'))
        outer.addWidget(self.panel)
        self.actions=QWidget()
        actions=QHBoxLayout(self.actions)
        actions.setContentsMargins(0,0,0,0)
        actions.addWidget(button('Деректерімді жүктеу',window.export_data,'secondary','download'))
        actions.addWidget(button('Аккаунттан шығу',window.logout,'secondary','logout'))
        actions.addStretch()
        outer.addWidget(self.actions)
        outer.addStretch()

    def refresh(self,force=False):
        signed=self.window.signed_in
        self.guest.setVisible(not signed)
        self.panel.setVisible(signed)
        self.actions.setVisible(signed)
        self.account.setText(self.window.display_name)
        self.email.setText((self.window.account or {}).get('email') or 'Жеке аккаунт')
        self.save.setEnabled(not self.window.busy)
        if force or not self.loaded:
            profile=self.window.data.get('profile',{})
            self.name.setText(profile.get('name',''))
            self.phone.setText(profile.get('phone',''))
            self.loaded=True

    def save_profile(self):
        self.window.change({'action':'profile','name':self.name.text().strip(),'phone':self.phone.text().strip()},'Профиль сақталды',lambda:self.refresh(True))


class DatabasePage(QWidget):
    """Дерекқормен жұмыс: мейрамханалар кестесін қарау, іздеу, қосу, өзгерту, жою және базаны сақтау."""
    COLUMNS=[('ID',50),('Атауы',210),('Қала',90),('Асхана',100),('Мекенжай',200),('Рейтинг',70),('Орташа чек',100),('Жұмыс уақыты',110)]

    def __init__(self,window):
        super().__init__()
        self.window=window
        outer=QVBoxLayout(self)
        outer.setContentsMargins(30,28,30,24)
        outer.setSpacing(16)
        outer.addWidget(page_heading('Деректер базасы','SQLITE · RESERVO.DB'))
        self.guest=empty_state('Базаны басқару үшін кіріңіз','Мейрамханаларды қосу, өзгерту және жою үшін аккаунтқа кіру керек.',window.login,'Кіру / Тіркелу')
        outer.addWidget(self.guest)
        self.panel=QWidget()
        box=QVBoxLayout(self.panel)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(14)
        self.path=text('','micro')
        box.addWidget(self.path)
        self.search=QLineEdit()
        self.search.setAccessibleName('Мейрамхана іздеу')
        self.search.setPlaceholderText('Іздеу: атауы, қала, асхана, мекенжай, сипаттама')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search'),QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.refresh)
        box.addWidget(self.search)
        controls=QHBoxLayout()
        controls.setSpacing(10)
        self.add_button=button('Қосу',self.add,'primary','check')
        self.edit_button=button('Өзгерту',self.edit,'secondary','refresh')
        self.delete_button=button('Жою',self.delete,'secondary','close')
        self.save_button=button('Базаны сақтау',self.save_copy,'secondary','download')
        for b in (self.add_button,self.edit_button,self.delete_button):controls.addWidget(b)
        controls.addStretch()
        controls.addWidget(self.save_button)
        box.addLayout(controls)
        self.count=text('','muted')
        box.addWidget(self.count)
        self.table=QTableWidget(0,len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([c[0] for c in self.COLUMNS])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(380)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        for i,(_,width) in enumerate(self.COLUMNS):self.table.setColumnWidth(i,width)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.table.doubleClicked.connect(lambda *_:self.edit())
        box.addWidget(self.table,1)
        box.addWidget(text('Мейрамхана өшірілгенде оның үстелдері де өшеді. Броньдары бар мейрамхананы жоюға болмайды. Барлық өзгеріс бірден reservo.db файлына сақталады.','micro'))
        outer.addWidget(self.panel,1)

    def refresh(self,*args):
        signed=self.window.signed_in
        self.guest.setVisible(not signed)
        self.panel.setVisible(signed)
        if not signed:return
        self.path.setText('Файл: '+str(self.window.client.store.path))
        query=self.search.text().strip().casefold()
        rows=[r for r in self.window.data.get('restaurants',[]) if not query or query in ' '.join(str(r[k]) for k in ('name','city','cuisine','address','description')).casefold()]
        rows.sort(key=lambda r:r['id'])
        selected=self.selected_id()
        self.table.setRowCount(len(rows))
        for row,r in enumerate(rows):
            values=[r['id'],r['name'],r['city'],r['cuisine'],r['address'],f"{r['rating']:.1f}",money(r['price']),f"{r['opens']}–{r['closes']}"]
            for col,value in enumerate(values):
                item=QTableWidgetItem(str(value))
                item.setData(Qt.UserRole,r['id'])
                self.table.setItem(row,col,item)
            if r['id']==selected:self.table.selectRow(row)
        self.count.setText(f"Табылды: {len(rows)} / {len(self.window.data.get('restaurants',[]))} жазба")
        self.update_buttons()

    def selected_id(self):
        items=self.table.selectedItems()
        return items[0].data(Qt.UserRole) if items else None

    def selected_restaurant(self):
        rid=self.selected_id()
        return next((r for r in self.window.data.get('restaurants',[]) if r['id']==rid),None)

    def update_buttons(self):
        has=self.selected_id() is not None and not self.window.busy
        self.edit_button.setEnabled(has)
        self.delete_button.setEnabled(has)
        self.add_button.setEnabled(not self.window.busy)

    def add(self):
        self.open_editor(None,'Мейрамхана қосылды')

    def edit(self):
        restaurant=self.selected_restaurant()
        if restaurant:self.open_editor(restaurant,'Өзгерістер сақталды')

    def open_editor(self,restaurant,message):
        if self.window.busy:return
        dialog=RestaurantEditDialog(restaurant,self.window)
        self.window.active_dialog=dialog
        def saved():
            dialog.set_pending(False)
            dialog.accept()
        dialog.submitted.connect(lambda payload:self.window.change(payload,message,saved,dialog.show_error))
        dialog.open()

    def delete(self):
        restaurant=self.selected_restaurant()
        if not restaurant or self.window.busy:return
        confirm=QMessageBox(self)
        confirm.setWindowTitle('Жазбаны жою')
        confirm.setIcon(QMessageBox.Warning)
        confirm.setText('Мейрамхананы базадан біржола жоясыз ба?')
        confirm.setInformativeText(f"{restaurant['name']} · {restaurant['city']}\n\nҮстелдері де өшеді. Қайтару мүмкін емес.")
        yes=confirm.addButton('Иә, жою',QMessageBox.AcceptRole)
        no=confirm.addButton('Қалдыру',QMessageBox.RejectRole)
        confirm.setDefaultButton(no)
        confirm.exec()
        if confirm.clickedButton()==yes:
            self.window.change({'action':'restaurant_delete','id':restaurant['id']},'Мейрамхана базадан жойылды')

    def save_copy(self):
        filename,_=QFileDialog.getSaveFileName(self,'Базаның көшірмесін сақтау','Reservo-backup.db','SQLite (*.db)')
        if not filename:return
        try:
            if Path(filename).resolve()==self.window.client.store.path.resolve():
                self.window.show_error('Көшірмеге басқа файл атын таңдаңыз.')
                return
            self.window.client.store.backup_to(filename)
            self.window.statusBar().showMessage('Базаның көшірмесі сақталды: '+filename,10000)
        except Exception:
            self.window.show_error('Көшірмені сақтау мүмкін болмады. Басқа қалтаны таңдаңыз.')


class MainWindow(QMainWindow):
    def __init__(self,client=None):
        super().__init__()
        self.client=client or LocalClient()
        self.data={'restaurants':[],'bookings':[],'profile':{'name':'','phone':'','email':''}}
        self.account=None
        self.busy=False
        self.loading=False
        self.generation=0
        self.tasks=set()
        self.pool=QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.current='discover'
        self.active_dialog=None
        self.setWindowTitle('Reservo — Қазақстанның дәм картасы')
        self.setWindowIcon(QIcon(str(ASSETS/'icon.png')))
        self.resize(1320,900)
        self.setMinimumSize(1000,680)
        self.build_window()
        self.build_menu()
        self.timer=QTimer(self)
        self.timer.setInterval(20000)
        self.timer.timeout.connect(self.load)
        self.timer.start()
        QTimer.singleShot(0,self.load)

    @property
    def signed_in(self):
        return bool(self.client.token)

    @property
    def display_name(self):
        return self.data.get('profile',{}).get('name') or (self.account or {}).get('name','').split('@')[0] or ('Пайдаланушы' if self.signed_in else 'Қонақ')

    def build_window(self):
        shell=QWidget()
        self.setCentralWidget(shell)
        layout=QHBoxLayout(shell)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        side=QFrame()
        side.setObjectName('sidebar')
        side.setFixedWidth(220)
        menu=QVBoxLayout(side)
        menu.setContentsMargins(18,28,18,22)
        menu.setSpacing(9)
        menu.addWidget(text('reservo.','brand'))
        menu.addWidget(text('ҚАЗАҚСТАННЫҢ ДӘМ КАРТАСЫ','micro'))
        menu.addSpacing(30)
        menu.addWidget(text('СІЗДІҢ КЕҢІСТІК','eyebrow'))
        self.nav={}
        for key,title,symbol in [('discover','Мейрамханалар','home'),('ai','Reserve AI','star'),('favorites','Таңдаулылар','heart'),('bookings','Броньдарым','calendar'),('profile','Жеке кабинет','user'),('database','Деректер базасы','database')]:
            nav=button(title,lambda key=key:self.navigate(key),'nav',symbol)
            nav.setCheckable(True)
            nav.setChecked(key==self.current)
            self.nav[key]=nav
            menu.addWidget(nav)
        menu.addSpacing(25)
        note=QFrame()
        note.setObjectName('sideNote')
        note_layout=QVBoxLayout(note)
        note_layout.setContentsMargins(19,22,19,22)
        note_layout.setSpacing(16)
        note_layout.addWidget(text('Әр кездесу —\nжаңа естелік.','noteTitle'))
        note_layout.addWidget(text('Жақындарыңызға уақыт бөліңіз. Орынды бізбен таңдаңыз.','micro'))
        note_layout.addWidget(text('ЖАҚСЫ ДӘМ. ЖАҚСЫ СӘТ.','eyebrow'))
        menu.addWidget(note)
        menu.addStretch()
        menu.addWidget(button('Қалай жұмыс істейді?',self.help,'textButton','help'))
        self.account_button=button('Қонақ · Кіру',self.login_or_profile,'account','user')
        menu.addWidget(self.account_button)
        layout.addWidget(side)
        content=QWidget()
        main=QVBoxLayout(content)
        main.setContentsMargins(0,0,0,0)
        main.setSpacing(0)
        bar=QFrame()
        bar.setObjectName('topbar')
        bar.setFixedHeight(65)
        controls=QHBoxLayout(bar)
        controls.setContentsMargins(30,10,26,10)
        self.breadcrumb=text('Қазақстан  /  Мейрамханалар','micro')
        controls.addWidget(self.breadcrumb,1)
        self.connection=text('Қосылуда…','connection')
        controls.addWidget(self.connection)
        self.refresh_button=button('',self.load,'icon','refresh')
        self.refresh_button.setToolTip('Деректерді жаңарту (F5)')
        self.refresh_button.setAccessibleName('Деректерді жаңарту')
        controls.addWidget(self.refresh_button)
        self.login_button=button('Кіру',self.login,'secondary','arrow')
        controls.addWidget(self.login_button)
        main.addWidget(bar)
        self.banner=text('','error')
        self.banner.setContentsMargins(22,12,22,12)
        self.banner.hide()
        main.addWidget(self.banner)
        self.stack=QStackedWidget()
        main.addWidget(self.stack,1)
        self.pages={'discover':CatalogPage(self),'ai':AiChatPage(self),'favorites':CatalogPage(self,True),'bookings':BookingsPage(self),'profile':ProfilePage(self),'database':DatabasePage(self)}
        self.scrolls={}
        for key,page in self.pages.items():
            if key=='ai':  # чаттың өз айналдыруы бар, енгізу жолы әрдайым төменде тұруы керек
                self.stack.addWidget(page)
                self.scrolls[key]=page
                continue
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)
            self.scrolls[key]=scroll
        layout.addWidget(content,1)
        self.statusBar().showMessage('Reservo · Қазақстан уақыты UTC+5')

    def build_menu(self):
        menu=self.menuBar().addMenu('Reservo')
        for title,callback,shortcut in [('Жаңарту',self.load,'F5'),('Іздеу',self.focus_search,'Ctrl+F'),('Шығу',self.close,'Ctrl+Q')]:
            action=QAction(title,self)
            action.triggered.connect(callback)
            if shortcut:action.setShortcut(QKeySequence(shortcut))
            menu.addAction(action)
        help_menu=self.menuBar().addMenu('Көмек')
        how=QAction('Қалай жұмыс істейді?',self)
        how.setShortcut(QKeySequence('F1'))
        how.triggered.connect(self.help)
        help_menu.addAction(how)
        about=QAction('Қолданба туралы',self)
        about.triggered.connect(self.about)
        help_menu.addAction(about)

    def worker(self,function,success,failure):
        task=Task(function)
        self.tasks.add(task)
        task.signals.succeeded.connect(success)
        task.signals.failed.connect(failure)
        task.signals.finished.connect(lambda:self.tasks.discard(task))
        self.pool.start(task)

    def load(self):
        if self.busy or self.loading:return
        self.loading=True
        self.generation+=1
        generation=self.generation
        self.connection.setText('Жаңартылуда…')
        def done(result):
            self.loading=False
            if generation!=self.generation:return
            self.apply_snapshot(result)
            self.banner.hide()
        def failed(error):
            self.loading=False
            if generation!=self.generation:return
            self.connection.setText('Файл ашылмады')
            self.show_error(str(error))
        self.worker(self.client.state,done,failed)

    def apply_snapshot(self,result):
        if not isinstance(result.get('restaurants'),list):
            self.show_error('Деректер пішімі дұрыс емес.')
            return
        if (result.get('account') is None)==bool(self.client.token):
            QTimer.singleShot(0,self.load)  # кіру/шығу кезінде келген ескірген жауап: қайта жүктейміз
            return
        self.data=result
        self.account=result.get('account')
        self.connection.setText('● Осы компьютерде')
        self.login_button.setVisible(not self.signed_in)
        self.account_button.setText(self.display_name if self.signed_in else 'Қонақ · Кіру')
        self.refresh_view()

    def refresh_view(self):
        for key,page in self.pages.items():
            if key=='profile':page.refresh()
            elif key==self.current:page.refresh()

    def show_error(self,message):
        self.banner.setText(message)
        self.banner.show()

    def change(self,payload,message,after=None,on_error=None):
        if self.busy:return
        if not self.signed_in:
            self.login()
            if on_error:on_error('Алдымен аккаунтыңызға кіріңіз.')
            return
        self.busy=True
        self.generation+=1
        generation=self.generation
        self.banner.hide()
        self.connection.setText('Сақталуда…')
        self.refresh_button.setEnabled(False)
        self.refresh_view()
        def finish():
            self.busy=False
            self.refresh_button.setEnabled(True)
        def done(result):
            finish()
            if generation!=self.generation:return
            self.apply_snapshot(result)
            self.statusBar().showMessage(message,10000)
            if after:after()
        def failed(error):
            finish()
            if generation!=self.generation:return
            self.connection.setText('Қате · жаңартыңыз')
            detail=str(error)
            if not getattr(error,'status',0):detail+=' Нәтижені бронь тізімінен тексеріңіз.'
            self.show_error(detail)
            self.refresh_view()
            if on_error:on_error(detail)
        self.worker(lambda:self.client.change(payload),done,failed)

    def navigate(self,key):
        if key not in self.pages:return
        self.current=key
        self.stack.setCurrentWidget(self.scrolls[key])
        for name,nav in self.nav.items():nav.setChecked(name==key)
        self.breadcrumb.setText('Қазақстан  /  '+self.nav[key].text())
        if key=='profile':self.pages[key].refresh(True)
        else:self.pages[key].refresh()

    def focus_search(self):
        self.navigate('discover')
        self.pages['discover'].search.setFocus()

    def login_or_profile(self):
        self.navigate('profile') if self.signed_in else self.login()

    def login(self,after=None):
        dialog=AuthDialog(self)
        self.active_dialog=dialog
        def submit(mode,data):
            call=self.client.register if mode=='register' else self.client.login
            def done(result):
                self.generation+=1
                self.apply_snapshot(result)
                self.pages['profile'].refresh(True)
                self.statusBar().showMessage('Қош келдіңіз, '+self.display_name+'!',8000)
                dialog.set_pending(False)
                dialog.accept()
                if after:after()
            def failed(error):
                dialog.show_error(str(error))
            self.worker(lambda:call(data),done,failed)
        dialog.submitted.connect(submit)
        dialog.open()

    def logout(self):
        if self.busy:return
        self.client.logout()
        self.generation+=1
        self.data={'restaurants':[],'bookings':[],'profile':{'name':'','phone':'','email':''}}
        self.account=None
        self.statusBar().showMessage('Аккаунттан шықтыңыз.',8000)
        self.navigate('discover')
        self.load()

    def details(self,restaurant):
        dialog=RestaurantDialog(restaurant,self)
        self.active_dialog=dialog
        dialog.reserve.connect(self.book)
        dialog.open()

    def favorite(self,restaurant):
        if not self.signed_in:
            self.login()
            return
        self.change({'action':'favorite','restaurantId':restaurant['id'],'saved':not restaurant['favorite']},'Таңдаулылар жаңартылды')

    def book(self,restaurant,booking=None):
        if not self.signed_in:
            self.login(lambda:self.book(restaurant,booking))
            return
        dialog=BookingDialog(restaurant,self.data.get('profile',{}),booking,self,self.client.availability)
        self.active_dialog=dialog
        identifier=dialog.identifier
        def saved():
            dialog.set_pending(False)
            dialog.accept()
            self.pages['bookings'].tab.setCurrentIndex(0)
            self.navigate('bookings')
            if not booking:self.pay(identifier)  # үстел ұсталды, енді төлем
        dialog.submitted.connect(lambda payload:self.change(payload,'Бронь өзгертілді' if booking else 'Үстел 5 минутқа ұсталды. Төлемді аяқтаңыз.',saved,dialog.show_error))
        dialog.open()

    def pay(self,identifier):
        booking=next((b for b in self.data.get('bookings',[]) if b['id']==identifier),None)
        if not booking or booking['status']!='pending':
            self.show_error('Төлем уақыты бітті. Үстел босатылды, қайта броньдаңыз.')
            return
        dialog=PaymentDialog(booking,self)
        self.active_dialog=dialog
        def paid():
            dialog.set_pending(False)
            dialog.accept()
            self.pages['bookings'].tab.setCurrentIndex(0)
            self.navigate('bookings')
            done=next((b for b in self.data.get('bookings',[]) if b['id']==identifier),None)
            if done:
                QMessageBox.information(self,'Төлем өтті',f"Бронь расталды!\n\n{done['title']}\nҮстел №{done['table_no']} · {date_label(done['start'])}, {done['start'][11:16]}\nДепозит: {money(done['amount'])}\nKaspi: {done.get('reference','')}\n\nҮстел енді басқа қонақтарға бос емес деп көрінеді.")
        def failed(message):
            dialog.show_error(message)
            self.load()  # ұстау мерзімі біткен болса, тізім жаңарады
        dialog.paid.connect(lambda payload:self.change(payload,'Төлем өтті. Бронь расталды!',paid,failed))
        dialog.open()

    def cancel_booking(self,booking):
        if self.busy:return
        paid=booking['status']=='confirmed'
        confirm=QMessageBox(self)
        confirm.setWindowTitle('Броньды тоқтату')
        confirm.setIcon(QMessageBox.Question)
        confirm.setText('Броньды тоқтатасыз ба?')
        confirm.setInformativeText(f"{booking['title']}\n{date_label(booking['start'])}, {booking['start'][11:16]}\n\nЖазба тарихта қалады, үстел босатылады."+(' Төленген депозит қайтарылады (демо).' if paid else ''))
        yes=confirm.addButton('Иә, тоқтату',QMessageBox.AcceptRole)
        no=confirm.addButton('Броньды қалдыру',QMessageBox.RejectRole)
        confirm.setDefaultButton(no)
        confirm.exec()
        if confirm.clickedButton()==yes:self.change({'action':'cancel','id':booking['id']},'Бронь тоқтатылды')

    def delete_booking(self,booking):
        if self.busy:return
        confirm=QMessageBox(self)
        confirm.setWindowTitle('Броньды жою')
        confirm.setIcon(QMessageBox.Warning)
        confirm.setText('Броньды біржола жоясыз ба?')
        confirm.setInformativeText(f"{booking['title']}\n{date_label(booking['start'])}, {booking['start'][11:16]}\n\nЖазба тарихтан да өшеді. Қайтару мүмкін емес.")
        yes=confirm.addButton('Иә, жою',QMessageBox.AcceptRole)
        no=confirm.addButton('Қалдыру',QMessageBox.RejectRole)
        confirm.setDefaultButton(no)
        confirm.exec()
        if confirm.clickedButton()==yes:self.change({'action':'delete','id':booking['id']},'Бронь жойылды')

    def export_data(self):
        if not self.signed_in:return
        filename,_=QFileDialog.getSaveFileName(self,'Жеке деректерді сақтау','Reservo-my-data.json','JSON (*.json)')
        if filename:
            try:
                Path(filename).write_text(json.dumps({'profile':self.data.get('profile',{}),'bookings':self.data.get('bookings',[]),'favorites':[r for r in self.data.get('restaurants',[]) if r['favorite']]},ensure_ascii=False,indent=2),encoding='utf-8')
                self.statusBar().showMessage('Жеке деректер файлға сақталды.',10000)
            except OSError:self.show_error('Файлды сақтау мүмкін болмады. Басқа қалтаны таңдаңыз.')

    def help(self):
        QMessageBox.information(self,'Қалай жұмыс істейді?',
            '1. Тіркеліңіз (аты, email, құпиясөз) немесе кіріңіз.\n\n'
            '2. Мейрамхана таңдап, күнді, уақытты және қонақ санын көрсетіңіз.\n\n'
            '3. Үстел схемасынан бос үстелді таңдаңыз: жасыл — бос, қызғылт — бос емес.\n\n'
            '4. Kaspi арқылы депозитті төлеңіз. Төлеуге 5 минут беріледі, осы уақытта үстел ұсталады.\n\n'
            '5. Төлем өткен сәтте бронь автоматты расталады, үстел басқаларға бос емес болады.\n\n'
            'Бронь 90 минутқа жасалады. Уақыт — Қазақстан бойынша UTC+5. F5 — деректерді жаңарту.\n\n'
            'Kaspi төлемі және каталог — оқу демосы. Ақша шықпайды, нақты мейрамханаға тапсырыс жіберілмейді.')

    def about(self):
        import PySide6
        QMessageBox.information(self,'Reservo туралы',f'Reservo 2.0\nҚазақстанның дәм картасы\n\nPython + PySide6 {PySide6.__version__}\nMac және Windows desktop қолданбасы\n\nИнтернетсіз жұмыс істейді. Деректер осы компьютерде сақталады.')

    def closeEvent(self,event):
        if self.busy:
            self.statusBar().showMessage('Сақтау аяқталғанша күтіңіз.',5000)
            event.ignore()
            return
        self.timer.stop()
        super().closeEvent(event)
