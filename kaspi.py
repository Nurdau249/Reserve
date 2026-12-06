"""Kaspi төлемі (оқу демосы).

Бұл — нақты Kaspi Pay емес: ақша шықпайды, ешқандай сұрау интернетке кетпейді.
Қолданба тек `charge(amount, phone, reference)` әдісін шақырады. Нақты Kaspi Pay
(мерчант шарты және API кілттері болғанда) осы интерфейсті сақтап, бөлек класс
жазылады: шот (invoice) жасап, Kaspi хабарлаған (webhook) төлем статусын күтеді.
Қалған код (брондау, үстелді ұстау, растау) өзгермейді.
"""
import uuid


class KaspiError(Exception):
    """Төлем өтпеді (қаражат жеткіліксіз, бас тартылды, т.б.)."""


class DemoKaspiGateway:
    name = 'Kaspi Pay (демо)'

    def charge(self, amount, phone, reference):
        # Демо үшін: нөмірі 0000-мен аяқталса, төлем сәтсіз өтеді.
        if phone.endswith('0000'):
            raise KaspiError('Kaspi Gold-та қаражат жеткіліксіз (демо). Басқа нөмірмен көріңіз.')
        return {'reference': 'KSP-' + uuid.uuid4().hex[:10].upper(), 'amount': amount}
