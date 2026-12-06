"""Launch the native Reservo desktop application."""
import sys
from PySide6.QtCore import QLocale, QTranslator, QLibraryInfo
from PySide6.QtWidgets import QApplication, QMessageBox
from api_client import ApiClient
from app import MainWindow
from local_store import LocalClient
from widgets import ROOT


def create_application():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('Reservo')
    app.setApplicationVersion('2.0.0')
    app.setOrganizationName('Reservo')
    app.setStyle('Fusion')
    QLocale.setDefault(QLocale(QLocale.Kazakh, QLocale.Kazakhstan))
    font = {'win32': 'Segoe UI', 'darwin': 'Helvetica Neue'}.get(sys.platform, 'Arial')
    app.setStyleSheet((ROOT / 'style.qss').read_text(encoding='utf-8').replace('Segoe UI', font))
    translator = QTranslator(app)
    translator.load('qtbase_kk', QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    app.installTranslator(translator)
    return app


def prepare_demo_data():
    """Тестілік мейрамханалар мен пайдаланушыларды бір рет қосады (бар деректер өшірілмейді)."""
    try:
        from seed_data import ensure_demo_data
        ensure_demo_data()
    except Exception as error:  # қолданба тестілік деректерсіз де ашылуы керек
        print('Тестілік деректер қосылмады:', error)


def create_client(local):
    """Әдепкі: өз API серверімізге қосылады. `python main.py --local` — серверсіз, бұрынғыдай."""
    if local:
        return LocalClient()
    client = ApiClient()
    if client.ping():
        return client
    QMessageBox.critical(None, 'Reservo', 'API сервері іске қосылмаған.\n\n'
        'Бөлек терминалда іске қосыңыз:\n    python api_server.py\n\n'
        'Содан кейін қолданбаны қайта ашыңыз.\n(Серверсіз ашу үшін: python main.py --local)')
    return None


if __name__ == '__main__':
    app = create_application()
    client = create_client('--local' in sys.argv)
    if client is None:
        sys.exit(1)
    if isinstance(client, LocalClient):
        prepare_demo_data()  # API режимінде демо-деректерді сервер қосады
    window = MainWindow(client)
    window.show()
    sys.exit(app.exec())
