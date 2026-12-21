"""Envio de e-mail.

Em produção, por SMTP, configurado só por variáveis de ambiente (nenhuma senha no código):

    DOCTOR_EXCEL_SMTP_HOST       servidor, ex.: smtp-relay.brevo.com
    DOCTOR_EXCEL_SMTP_PORTA      587 (padrão, com STARTTLS) ou 465 (TLS direto)
    DOCTOR_EXCEL_SMTP_USUARIO    usuário do SMTP
    DOCTOR_EXCEL_SMTP_SENHA      senha ou chave do SMTP
    DOCTOR_EXCEL_SMTP_REMETENTE  quem aparece como remetente

Sem DOCTOR_EXCEL_SMTP_HOST (desenvolvimento), o e-mail não sai: aparece no terminal.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Mensagem:
    para: str
    assunto: str
    texto: str


def montar(mensagem: Mensagem, remetente: str) -> EmailMessage:
    """O EmailMessage recusa quebra de linha nos cabeçalhos (ValueError): sem isso, um
    assunto com "\\r\\nBcc: ..." mandaria o e-mail para quem o atacante quisesse."""
    for valor in (mensagem.para, mensagem.assunto, remetente):
        if "\r" in valor or "\n" in valor:
            raise ValueError("Cabeçalho de e-mail com quebra de linha.")
    email = EmailMessage()
    email["From"] = remetente
    email["To"] = mensagem.para
    email["Subject"] = mensagem.assunto
    email.set_content(mensagem.texto)
    return email


def enviar(mensagem: Mensagem) -> None:
    host = os.environ.get("DOCTOR_EXCEL_SMTP_HOST")
    if not host:
        logger.warning("SMTP não configurado; o e-mail para %s não foi enviado:\n%s\n%s",
                       mensagem.para, mensagem.assunto, mensagem.texto)
        return

    porta = int(os.environ.get("DOCTOR_EXCEL_SMTP_PORTA", "587"))
    usuario = os.environ.get("DOCTOR_EXCEL_SMTP_USUARIO")
    senha = os.environ.get("DOCTOR_EXCEL_SMTP_SENHA")
    remetente = os.environ.get("DOCTOR_EXCEL_SMTP_REMETENTE") or usuario or ""
    email = montar(mensagem, remetente)
    contexto = ssl.create_default_context()  # confere o certificado do servidor

    if porta == 465:
        conexao = smtplib.SMTP_SSL(host, porta, timeout=15, context=contexto)
    else:
        conexao = smtplib.SMTP(host, porta, timeout=15)
    with conexao as smtp:
        if porta != 465:
            smtp.starttls(context=contexto)  # nunca manda a senha do SMTP sem criptografia
        if usuario and senha:
            smtp.login(usuario, senha)
        smtp.send_message(email)
