"""Conexão com o Postgres (#109): ao ligar, o site testa a conexão UMA vez. Se falhar,
para com uma mensagem clara, em vez de tentar sem parar (o Supabase bloqueia depois de
várias senhas erradas) e de dar erro 500 em toda página."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from doctor_excel import banco
from doctor_excel.banco import BancoInacessivel, verificar_postgres

URL = "postgresql://postgres.abc:SenhaSecreta123@aws-1-sa-east-1.pooler.supabase.com:5432/postgres"


def _falhar_com(monkeypatch, mensagem):
    tentativas = []

    def conectar(*args, **kwargs):
        tentativas.append(1)
        raise psycopg.OperationalError(mensagem)

    monkeypatch.setattr(banco.psycopg, "connect", conectar)
    return tentativas


@pytest.mark.parametrize(("erro", "esperado"), [
    ('connection failed: FATAL:  password authentication failed for user "postgres"',
     "senha do banco"),
    ("FATAL:  (ECIRCUITBREAKER) too many authentication failures", "bloqueou"),
    ("could not translate host name \"aws-x.pooler.supabase.com\" to address", "endereço"),
    ("connection timeout expired", "alcançar"),
])
def test_explica_o_erro_em_portugues(monkeypatch, erro, esperado):
    tentativas = _falhar_com(monkeypatch, erro)
    with pytest.raises(BancoInacessivel) as falha:
        verificar_postgres(URL)
    assert esperado in str(falha.value)
    assert tentativas == [1]  # uma tentativa só: nada de martelar o banco


def test_mensagem_nunca_mostra_a_senha(monkeypatch):
    _falhar_com(monkeypatch, f"erro estranho ao conectar em {URL}")
    with pytest.raises(BancoInacessivel) as falha:
        verificar_postgres(URL)
    assert "SenhaSecreta123" not in str(falha.value)


def test_site_nao_liga_com_o_banco_inacessivel(monkeypatch):
    monkeypatch.setenv("DOCTOR_EXCEL_DATABASE_URL", URL)
    _falhar_com(monkeypatch, 'password authentication failed for user "postgres"')
    from doctor_excel.api import app

    with pytest.raises(BancoInacessivel), TestClient(app):
        pass


def test_sem_postgres_o_site_liga_normalmente(monkeypatch):
    monkeypatch.delenv("DOCTOR_EXCEL_DATABASE_URL", raising=False)
    from doctor_excel.api import app

    with TestClient(app) as cliente:
        assert cliente.get("/saude").status_code == 200
