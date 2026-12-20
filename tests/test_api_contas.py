"""Rotas de conta: cadastro, login, sessão, logout e CSRF (issue #89)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import app, obter_conexao
from doctor_excel.persistencia import criar_banco

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def banco(tmp_path):
    return tmp_path / "contas.sqlite"


@pytest.fixture
def cliente(banco):
    def conexao_de_teste():
        con = sqlite3.connect(banco, check_same_thread=False)
        criar_banco(con)
        try:
            yield con
        finally:
            con.close()

    app.dependency_overrides[obter_conexao] = conexao_de_teste
    yield TestClient(app)
    app.dependency_overrides.clear()


def cadastrar(cliente, email="ana@exemplo.com", senha=SENHA, **extra):
    return cliente.post("/contas", json={"email": email, "senha": senha, "aceite_termos": True},
                        **extra)


def entrar(cliente, email="ana@exemplo.com", senha=SENHA, **extra):
    return cliente.post("/sessao", json={"email": email, "senha": senha}, **extra)


def test_cadastro_ja_entra_e_o_cookie_e_protegido(cliente):
    resposta = cadastrar(cliente)
    assert resposta.status_code == 201
    assert resposta.json() == {"email": "ana@exemplo.com", "confirmado": False}
    cookie = resposta.headers["set-cookie"].lower()
    assert "httponly" in cookie       # o JavaScript não lê: um XSS não rouba a sessão
    assert "samesite=lax" in cookie   # outro site não manda o cookie num POST
    assert "max-age=" in cookie
    assert cliente.get("/sessao").json() == {"email": "ana@exemplo.com", "confirmado": False}


def test_cookie_e_secure_em_https(banco):
    def conexao_de_teste():
        con = sqlite3.connect(banco, check_same_thread=False)
        criar_banco(con)
        yield con

    app.dependency_overrides[obter_conexao] = conexao_de_teste
    try:
        seguro = TestClient(app, base_url="https://testserver")
        assert "secure" in cadastrar(seguro).headers["set-cookie"].lower()
    finally:
        app.dependency_overrides.clear()


def test_resposta_nunca_traz_a_senha_nem_o_hash(cliente):
    texto = cadastrar(cliente).text + entrar(cliente).text + cliente.get("/sessao").text
    assert SENHA not in texto and "argon2" not in texto


def test_cadastro_repetido_e_dados_invalidos(cliente):
    cadastrar(cliente)
    assert cadastrar(cliente, email="ANA@exemplo.com").status_code == 409
    resposta = cadastrar(cliente, email="bia@exemplo.com", senha="12345678")
    assert resposta.status_code == 422
    assert "comum" in resposta.json()["detail"]
    assert cadastrar(cliente, email="sem-arroba").status_code == 422


def test_login_e_logout(cliente):
    cadastrar(cliente)
    cliente.cookies.clear()
    assert cliente.get("/sessao").status_code == 401
    assert entrar(cliente).status_code == 200
    assert cliente.get("/sessao").json() == {"email": "ana@exemplo.com", "confirmado": False}
    assert cliente.delete("/sessao").status_code == 204
    assert cliente.get("/sessao").status_code == 401


def test_erro_de_login_nao_diz_se_o_email_existe(cliente):
    cadastrar(cliente)
    cliente.cookies.clear()
    senha_errada = entrar(cliente, senha="outra-senha-qualquer")
    email_inexistente = entrar(cliente, email="ninguem@exemplo.com")
    assert senha_errada.status_code == email_inexistente.status_code == 401
    assert senha_errada.json() == email_inexistente.json()


def test_muitas_senhas_erradas_bloqueiam_o_email(cliente):
    cadastrar(cliente)
    cliente.cookies.clear()
    for _ in range(5):
        assert entrar(cliente, senha="chute-errado-123").status_code == 401
    bloqueado = entrar(cliente)  # nem a senha certa entra durante o bloqueio
    assert bloqueado.status_code == 429
    assert "retry-after" in bloqueado.headers


def test_acertar_a_senha_zera_as_tentativas(cliente):
    cadastrar(cliente)
    cliente.cookies.clear()
    for _ in range(4):
        entrar(cliente, senha="chute-errado-123")
    assert entrar(cliente).status_code == 200
    for _ in range(4):
        assert entrar(cliente, senha="chute-errado-123").status_code == 401


@pytest.mark.parametrize("cabecalhos", [
    {"origin": "https://site-malicioso.com"},
    {"sec-fetch-site": "cross-site"},
])
def test_envio_vindo_de_outro_site_e_recusado(cliente, cabecalhos):
    """CSRF: um site malicioso não pode fazer o navegador de alguém agir no Doctor Excel."""
    resposta = cadastrar(cliente, headers=cabecalhos)
    assert resposta.status_code == 403
    entrar_e_sair = cliente.delete("/sessao", headers=cabecalhos)
    assert entrar_e_sair.status_code == 403


def test_envio_do_proprio_site_passa(cliente):
    resposta = cadastrar(cliente, headers={"origin": "http://testserver",
                                           "sec-fetch-site": "same-origin"})
    assert resposta.status_code == 201


def test_site_continua_funcionando_sem_conta(cliente):
    resposta = cliente.post("/diagnostico", files={"arquivo": ("a.csv", b"x;y\n1;2\n")})
    assert resposta.status_code == 200
