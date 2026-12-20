"""Envio de e-mail (issue #95): SMTP em produção, terminal em desenvolvimento."""
import logging

import pytest
from doctor_excel.correio import Mensagem

from doctor_excel import correio

MENSAGEM = Mensagem(para="ana@exemplo.com", assunto="Confirme seu e-mail",
                    texto="Abra o link: http://127.0.0.1:8000/confirmar-email?token=abc")


@pytest.fixture(autouse=True)
def _sem_smtp(monkeypatch):
    for nome in ("HOST", "PORTA", "USUARIO", "SENHA", "REMETENTE"):
        monkeypatch.delenv(f"DOCTOR_EXCEL_SMTP_{nome}", raising=False)


class SmtpFalso:
    enviados: list = []
    chamadas: list = []

    def __init__(self, host, porta, timeout):
        SmtpFalso.chamadas.append(("conectar", host, porta))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context):
        SmtpFalso.chamadas.append(("starttls",))

    def login(self, usuario, senha):
        SmtpFalso.chamadas.append(("login", usuario))

    def send_message(self, mensagem):
        SmtpFalso.enviados.append(mensagem)


def test_sem_smtp_o_email_aparece_no_terminal(caplog):
    with caplog.at_level(logging.WARNING, logger="doctor_excel.correio"):
        correio.enviar(MENSAGEM)
    assert "confirmar-email?token=abc" in caplog.text


def test_com_smtp_envia_com_starttls_e_login(monkeypatch):
    SmtpFalso.enviados.clear()
    SmtpFalso.chamadas.clear()
    monkeypatch.setattr(correio.smtplib, "SMTP", SmtpFalso)
    monkeypatch.setenv("DOCTOR_EXCEL_SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setenv("DOCTOR_EXCEL_SMTP_USUARIO", "robo")
    monkeypatch.setenv("DOCTOR_EXCEL_SMTP_SENHA", "segredo")
    monkeypatch.setenv("DOCTOR_EXCEL_SMTP_REMETENTE", "Doctor Excel <nao-responda@exemplo.com>")

    correio.enviar(MENSAGEM)

    assert SmtpFalso.chamadas == [("conectar", "smtp.exemplo.com", 587), ("starttls",),
                                  ("login", "robo")]
    (enviado,) = SmtpFalso.enviados
    assert enviado["To"] == "ana@exemplo.com"
    assert enviado["Subject"] == "Confirme seu e-mail"
    assert "nao-responda@exemplo.com" in enviado["From"]


def test_assunto_com_quebra_de_linha_e_recusado():
    """Quebra de linha num cabeçalho permitiria injetar outros destinatários."""
    with pytest.raises(ValueError):
        correio.montar(Mensagem(para="ana@exemplo.com", assunto="Oi\r\nBcc: x@y.com",
                                texto="..."), remetente="robo@exemplo.com")
