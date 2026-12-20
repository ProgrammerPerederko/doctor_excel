"""Contas: senha, sessão e o que nunca pode vazar (issue #89)."""
import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from doctor_excel import contas
from doctor_excel.contas import (
    ContaJaExiste,
    EmailInvalido,
    SenhaFraca,
    apagar_sessoes_expiradas,
    autenticar,
    criar_conta,
    criar_sessao,
    encerrar_sessao,
    usuario_da_sessao,
)
from doctor_excel.persistencia import criar_banco

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def conexao():
    con = sqlite3.connect(":memory:")
    criar_banco(con)
    yield con
    con.close()


# ---------- senha ----------

def test_senha_e_guardada_so_como_hash_argon2(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    (guardado,) = conexao.execute("SELECT senha_hash FROM usuarios").fetchone()
    assert guardado.startswith("$argon2id$")
    assert SENHA not in guardado


def test_mesma_senha_gera_hashes_diferentes(conexao):
    """O Argon2 usa um "sal" aleatório: duas contas com a mesma senha não têm o mesmo
    hash, então quem roubar o banco não descobre quem usa senhas iguais."""
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    criar_conta(conexao, "bia@exemplo.com", SENHA)
    hashes = {h for (h,) in conexao.execute("SELECT senha_hash FROM usuarios")}
    assert len(hashes) == 2


@pytest.mark.parametrize("senha", ["curta1", "12345678", "senha123", "password", "a" * 129])
def test_recusa_senha_fraca_ou_grande_demais(conexao, senha):
    with pytest.raises(SenhaFraca):
        criar_conta(conexao, "ana@exemplo.com", senha)


@pytest.mark.parametrize("email", ["sem-arroba", "a@b", "a b@c.com", "", "x" * 250 + "@a.com"])
def test_recusa_email_invalido(conexao, email):
    with pytest.raises(EmailInvalido):
        criar_conta(conexao, email, SENHA)


def test_email_e_unico_sem_importar_maiusculas_e_espacos(conexao):
    criar_conta(conexao, "Ana@Exemplo.com", SENHA)
    with pytest.raises(ContaJaExiste):
        criar_conta(conexao, "  ana@exemplo.COM ", SENHA)


# ---------- login ----------

def test_autentica_com_a_senha_certa(conexao):
    usuario = criar_conta(conexao, "ana@exemplo.com", SENHA)
    assert autenticar(conexao, "ANA@exemplo.com", SENHA) == usuario
    assert autenticar(conexao, "ana@exemplo.com", "senha-errada-123") is None
    assert autenticar(conexao, "ninguem@exemplo.com", SENHA) is None


def test_email_inexistente_tambem_calcula_um_hash(conexao, monkeypatch):
    """Sem isso, a resposta para um e-mail que não existe viria mais rápido, e pelo
    tempo daria para descobrir quais e-mails têm conta."""
    chamadas = []
    original = contas._conferir
    monkeypatch.setattr(contas, "_conferir",
                        lambda h, s: chamadas.append(h) or original(h, s))
    assert autenticar(conexao, "ninguem@exemplo.com", SENHA) is None
    assert chamadas == [contas._HASH_FALSO]


# ---------- sessão ----------

def test_token_da_sessao_nao_fica_no_banco(conexao):
    """Se o banco vazar, as sessões guardadas não podem ser usadas para entrar."""
    usuario = criar_conta(conexao, "ana@exemplo.com", SENHA)
    token = criar_sessao(conexao, usuario)
    (guardado,) = conexao.execute("SELECT token_hash FROM sessoes").fetchone()
    assert token not in guardado
    assert guardado == hashlib.sha256(token.encode()).hexdigest()


def test_sessao_identifica_o_usuario(conexao):
    usuario = criar_conta(conexao, "ana@exemplo.com", SENHA)
    token = criar_sessao(conexao, usuario)
    assert usuario_da_sessao(conexao, token).email == "ana@exemplo.com"
    assert usuario_da_sessao(conexao, "token-inventado") is None
    assert usuario_da_sessao(conexao, None) is None


def test_sessao_expirada_nao_vale_e_e_apagada(conexao):
    usuario = criar_conta(conexao, "ana@exemplo.com", SENHA)
    token = criar_sessao(conexao, usuario)
    ontem = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    conexao.execute("UPDATE sessoes SET expira_em = ?", (ontem,))
    assert usuario_da_sessao(conexao, token) is None
    assert apagar_sessoes_expiradas(conexao) == 1


def test_sair_encerra_a_sessao(conexao):
    usuario = criar_conta(conexao, "ana@exemplo.com", SENHA)
    token = criar_sessao(conexao, usuario)
    encerrar_sessao(conexao, token)
    assert usuario_da_sessao(conexao, token) is None


@pytest.mark.parametrize("email", ["ana@exemplo.com", "ana.souza+nf@empresa.com.br", "a@b.co"])
def test_emails_validos(conexao, email):
    assert criar_conta(conexao, email, SENHA).email == email


@pytest.mark.parametrize("email", ["ana", "ana@", "@exemplo.com", "ana@exemplo", "ana@@exemplo.com",
                                   "ana@exemplo..com", "ana@.exemplo.com", "ana@exemplo.com.",
                                   "ana @exemplo.com"])
def test_emails_invalidos(conexao, email):
    with pytest.raises(EmailInvalido):
        criar_conta(conexao, email, SENHA)


def test_validar_email_nao_trava_com_entrada_maliciosa():
    """ReDoS (alerta do CodeQL): uma regex ambígua leva tempo polinomial em entradas
    como '!@!.' seguido de muitos '!.'. A regex nova não tem ambiguidade."""
    import time

    ataque = "!@!." + "!." * 50_000 + "@"
    inicio = time.perf_counter()
    assert contas._EMAIL.match(ataque) is None
    assert time.perf_counter() - inicio < 0.1
