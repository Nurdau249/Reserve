"""Separate, offline database viewer. No network connections."""
from pathlib import Path
import sqlite3
import sys
from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMainWindow, QMessageBox, QFileDialog
from admin import AdminPage
from local_store import LocalClient, LocalStore
from main import create_application
from tasks import Task
from widgets import ASSETS


class PrivateWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.client=LocalClient(LocalStore(path))
        self.is_owner=True  # Local single-user viewer.
        self.generation=0
        self.tasks=set()
        self.pool=QThreadPool(self)
        self.setWindowTitle('Reservo Private — менің жеке базам')
        self.setWindowIcon(QIcon(str(ASSETS/'icon.png')))
        self.resize(1200,740)
        self.page=AdminPage(self)
        self.setCentralWidget(self.page)
        menu=self.menuBar().addMenu('Жеке база')
        menu.addAction('Сақтық көшірме',self.backup)
        menu.addAction('База файлын ашу',self.open_file)
        menu.addAction('Шығу',self.close)
        self.statusBar().showMessage(str(self.client.store.path))
        QTimer.singleShot(0,self.page.load)

    def worker(self,function,success,failure):
        task=Task(function)
        self.tasks.add(task)
        task.signals.succeeded.connect(success)
        task.signals.failed.connect(failure)
        task.signals.finished.connect(lambda:self.tasks.discard(task))
        self.pool.start(task)

    def open_file(self):
        path,_=QFileDialog.getOpenFileName(self,'Жеке базаны ашу',str(self.client.store.path.parent),'Reservo (*.db *.bak)')
        if path:
            self.page.clear()
            self.client=LocalClient(LocalStore(path,create=False))
            self.statusBar().showMessage(str(self.client.store.path))
            self.page.load()

    def backup(self):
        path,_=QFileDialog.getSaveFileName(self,'Қорғалған көшірме','Reservo-backup.db','Reservo (*.db)')
        if not path:return
        source=self.client.store.path
        if Path(path).resolve()==source.resolve():
            QMessageBox.information(self,'Reservo Private','Көшірмеге басқа файл атын таңдаңыз.')
            return
        try:
            self.client.store.backup_to(path)
            self.statusBar().showMessage('Көшірме сақталды.')
        except (OSError,sqlite3.Error):
            QMessageBox.warning(self,'Reservo Private','Көшірмені сақтау мүмкін болмады.')


if __name__=='__main__':
    app=create_application()
    window=PrivateWindow()
    window.show()
    sys.exit(app.exec())
