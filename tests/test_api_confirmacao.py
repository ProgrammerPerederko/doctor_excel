"""Rotas da confirmação de e-mail (issue #95)."""
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from doctor_excel import correio
from doctor_excel.api import app, obter_conexao
from doctor_excel.persistencia import criar_banco

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def caixa(monkeypatch):
    enviados = []
    monkeypatch.setattr(correio, "enviar", enviados.append)
    return enviados


@pytest.fixture
def cliente(tmp_path, caixa):
    banco = tmp_path / "confirmacao.sqlite"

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


def cadastrar(cliente, email="ana@exemplo.com"):
    return cliente.post("/contas", json={"email": email, "senha": SENHA, "aceite_termos": True})


def _token(mensagem) -> str:
    return re.search(r"token=([\w-]+)", mensagem.texto).group(1)


def test_cadastro_manda_o_link_e_comeca_sem_confirmar(cliente, caixa):
    resposta = cadastrar(cliente)
    assert resposta.json() == {"email": "ana@exemplo.com", "confirmado": False}
    (mensagem,) = caixa
    assert mensagem.para == "ana@exemplo.com"
    assert "/confirmar-email?token=" in mensagem.texto
    assert cliente.get("/sessao").json()["confirmado"] is False


def test_link_usa_a_url_publica_e_nao_o_host_do_pedido(cliente, caixa, monkeypatch):
    """Senão, um atacante manda o cadastro com Host: site-malicioso.com e o nosso
    e-mail chega com um link para o site dele (host header poisoning)."""
    monkeypatch.setattr("doctor_excel.api.URL_PUBLICA", "https://doctorexcel.com.br")
    corpo = {"email": "ana@exemplo.com", "senha": SENHA, "aceite_termos": True}
    cliente.post("/contas", json=corpo, headers={"host": "site-malicioso.com"})
    assert "https://doctorexcel.com.br/confirmar-email?token=" in caixa[0].texto
    assert "site-malicioso" not in caixa[0].texto


def test_abrir_o_link_confirma_e_volta_para_o_site(cliente, caixa):
    cadastrar(cliente)
    resposta = cliente.get(f"/confirmar-email?token={_token(caixa[0])}", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/?confirmacao=ok"
    assert cliente.get("/sessao").json() == {"email": "ana@exemplo.com", "confirmado": True}


def test_link_invalido_volta_com_aviso(cliente):
    resposta = cliente.get("/confirmar-email?token=inventado", follow_redirects=False)
    assert resposta.headers["location"] == "/?confirmacao=invalida"


def test_reenviar_manda_um_link_novo(cliente, caixa):
    cadastrar(cliente)
    assert cliente.post("/contas/confirmacao").status_code == 204
    assert len(caixa) == 2
    assert _token(caixa[0]) != _token(caixa[1])


def test_reenviar_tem_limite(cliente, caixa):
    cadastrar(cliente)
    codigos = [cliente.post("/contas/confirmacao").status_code for _ in range(4)]
    assert codigos == [204, 204, 204, 429]


def test_reenviar_exige_estar_logado(cliente):
    assert cliente.post("/contas/confirmacao").status_code == 401


def test_quem_ja_confirmou_nao_recebe_outro(cliente, caixa):
    cadastrar(cliente)
    cliente.get(f"/confirmar-email?token={_token(caixa[0])}")
    assert cliente.post("/contas/confirmacao").status_code == 409
    assert len(caixa) == 1
