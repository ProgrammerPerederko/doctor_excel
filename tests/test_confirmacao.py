"""Confirmação do e-mail (issue #95): o link, o prazo e a limpeza."""
import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from doctor_excel import contas
from doctor_excel.contas import (
    apagar_contas_nao_confirmadas,
    autenticar,
    confirmar_email,
    criar_conta,
    criar_link_de_confirmacao,
    criar_sessao,
    usuario_da_sessao,
)
from doctor_excel.persistencia import criar_banco
from tests.apoio import banco_vazio, usando_postgres

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def conexao(tmp_path):
    con = banco_vazio(tmp_path)()
    yield con
    con.close()


@pytest.fixture
def ana(conexao):
    return criar_conta(conexao, "ana@exemplo.com", SENHA)


def _daqui_a(monkeypatch, tempo: timedelta) -> None:
    futuro = datetime.now(UTC) + tempo
    monkeypatch.setattr(contas, "_agora", lambda: futuro)


def test_conta_nova_comeca_sem_confirmar(conexao, ana):
    assert ana.confirmado is False
    assert autenticar(conexao, "ana@exemplo.com", SENHA).confirmado is False


def test_link_confirma_o_email(conexao, ana):
    token = criar_link_de_confirmacao(conexao, ana)
    confirmado = confirmar_email(conexao, token)
    assert confirmado.email == "ana@exemplo.com"
    assert confirmado.confirmado is True
    assert usuario_da_sessao(conexao, criar_sessao(conexao, ana)).confirmado is True


def test_link_so_vale_uma_vez(conexao, ana):
    token = criar_link_de_confirmacao(conexao, ana)
    assert confirmar_email(conexao, token)
    assert confirmar_email(conexao, token) is None


def test_link_vence_em_24_horas(conexao, ana, monkeypatch):
    token = criar_link_de_confirmacao(conexao, ana)
    _daqui_a(monkeypatch, timedelta(hours=24, minutes=1))
    assert confirmar_email(conexao, token) is None


def test_pedir_outro_link_invalida_o_anterior(conexao, ana):
    antigo = criar_link_de_confirmacao(conexao, ana)
    novo = criar_link_de_confirmacao(conexao, ana)
    assert confirmar_email(conexao, antigo) is None
    assert confirmar_email(conexao, novo)


@pytest.mark.parametrize("token", ["", "inventado", "a" * 500])
def test_link_inventado_nao_confirma(conexao, ana, token):
    assert confirmar_email(conexao, token) is None


def test_banco_guarda_so_o_hash_do_link(conexao, ana):
    token = criar_link_de_confirmacao(conexao, ana)
    guardados = [h for (h,) in conexao.execute("SELECT token_hash FROM confirmacoes_email")]
    assert guardados == [hashlib.sha256(token.encode()).hexdigest()]


def test_conta_sem_confirmar_some_depois_de_7_dias(conexao, ana, monkeypatch):
    bia = criar_conta(conexao, "bia@exemplo.com", SENHA)
    confirmar_email(conexao, criar_link_de_confirmacao(conexao, bia))
    criar_sessao(conexao, ana)

    _daqui_a(monkeypatch, timedelta(days=6))
    assert apagar_contas_nao_confirmadas(conexao) == 0

    _daqui_a(monkeypatch, timedelta(days=7, minutes=1))
    assert apagar_contas_nao_confirmadas(conexao) == 1
    emails = [e for (e,) in conexao.execute("SELECT email FROM usuarios")]
    assert emails == ["bia@exemplo.com"]  # quem confirmou fica
    # as sessões da conta apagada vão junto (ON DELETE CASCADE)
    assert conexao.execute("SELECT COUNT(*) FROM sessoes").fetchone() == (0,)


@pytest.mark.skipif(usando_postgres(), reason="o banco antigo era SQLite")
def test_banco_antigo_ganha_a_coluna_nova(tmp_path):
    """Quem já tinha o banco de antes desta versão não pode ficar com o site quebrado."""
    caminho = tmp_path / "antigo.sqlite"
    con = sqlite3.connect(caminho)
    con.executescript("""
        CREATE TABLE usuarios (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                               senha_hash TEXT NOT NULL, criado_em TEXT NOT NULL);
    """)
    criar_banco(con)
    colunas = {linha[1] for linha in con.execute("PRAGMA table_info(usuarios)")}
    assert "email_confirmado_em" in colunas
    criar_banco(con)  # rodar de novo não quebra
    con.close()
