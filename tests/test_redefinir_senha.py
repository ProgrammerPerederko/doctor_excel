"""Esqueci minha senha (#115)."""
import hashlib
import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from doctor_excel import contas, correio
from doctor_excel.api import app, obter_conexao
from doctor_excel.contas import (
    SenhaFraca,
    autenticar,
    criar_conta,
    criar_link_de_redefinicao,
    criar_sessao,
    redefinir_senha,
    usuario_da_sessao,
)
from tests.apoio import banco_vazio, dependencia

SENHA = "cabo-flexivel-2,5mm"
NOVA = "planilha-limpa-2027"


@pytest.fixture
def conexao(tmp_path):
    con = banco_vazio(tmp_path)()
    yield con
    con.close()


# ---------- regras da conta ----------

def test_link_troca_a_senha(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "Ana@Exemplo.com")
    assert redefinir_senha(conexao, token, NOVA).email == "ana@exemplo.com"
    assert autenticar(conexao, "ana@exemplo.com", NOVA)
    assert autenticar(conexao, "ana@exemplo.com", SENHA) is None


def test_email_sem_conta_nao_gera_link(conexao):
    assert criar_link_de_redefinicao(conexao, "ninguem@exemplo.com") is None


def test_link_so_vale_uma_vez(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    assert redefinir_senha(conexao, token, NOVA)
    assert redefinir_senha(conexao, token, "outra-senha-boa-1") is None


def test_link_vence_em_30_minutos(conexao, monkeypatch):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    futuro = datetime.now(UTC) + timedelta(minutes=31)
    monkeypatch.setattr(contas, "_agora", lambda: futuro)
    assert redefinir_senha(conexao, token, NOVA) is None


def test_pedir_outro_link_invalida_o_anterior(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, antigo = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    _, novo = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    assert redefinir_senha(conexao, antigo, NOVA) is None
    assert redefinir_senha(conexao, novo, NOVA)


def test_trocar_a_senha_encerra_todas_as_sessoes(conexao):
    """Se alguém roubou a sessão, trocar a senha expulsa essa pessoa."""
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    sessao_roubada = criar_sessao(conexao, ana)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    redefinir_senha(conexao, token, NOVA)
    assert usuario_da_sessao(conexao, sessao_roubada) is None


def test_senha_nova_fraca_e_recusada_e_o_link_continua_valendo(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    with pytest.raises(SenhaFraca):
        redefinir_senha(conexao, token, "12345678")
    assert redefinir_senha(conexao, token, NOVA)


def test_abrir_o_link_tambem_confirma_o_email(conexao):
    """O link chegou na caixa de entrada: está provado que o e-mail é da pessoa."""
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    assert redefinir_senha(conexao, token, NOVA).confirmado is True


def test_banco_guarda_so_o_hash_do_link(conexao):
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    guardados = [h for (h,) in conexao.execute("SELECT token_hash FROM redefinicoes_senha")]
    assert guardados == [hashlib.sha256(token.encode()).hexdigest()]


# ---------- rotas ----------

@pytest.fixture
def caixa(monkeypatch):
    enviados = []
    monkeypatch.setattr(correio, "enviar", enviados.append)
    return enviados


@pytest.fixture
def cliente(tmp_path, caixa):
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    cliente = TestClient(app)
    cliente.post("/contas", json={"email": "ana@exemplo.com", "senha": SENHA,
                                  "aceite_termos": True})
    cliente.cookies.clear()
    caixa.clear()
    yield cliente
    app.dependency_overrides.clear()


def _token(mensagem) -> str:
    return re.search(r"#redefinir=([\w-]+)", mensagem.texto).group(1)


def test_pedido_manda_o_link_com_o_token_no_fragmento(cliente, caixa, monkeypatch):
    """Depois do '#', o navegador não manda nada ao servidor: o token não cai em log."""
    monkeypatch.setattr("doctor_excel.api.URL_PUBLICA", "https://doctorexcel.com.br")
    resposta = cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"})
    assert resposta.status_code == 202
    (mensagem,) = caixa
    assert mensagem.para == "ana@exemplo.com"
    assert "https://doctorexcel.com.br/#redefinir=" in mensagem.texto
    assert "30 minutos" in mensagem.texto


def test_resposta_e_igual_com_ou_sem_conta(cliente, caixa):
    com_conta = cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"})
    sem_conta = cliente.post("/senha/esqueci", json={"email": "ninguem@exemplo.com"})
    assert (com_conta.status_code, com_conta.json()) == (sem_conta.status_code, sem_conta.json())
    assert len(caixa) == 1  # só quem tem conta recebe


def test_pedidos_tem_limite_por_email(cliente, caixa):
    codigos = [cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"}).status_code
               for _ in range(4)]
    assert codigos == [202, 202, 202, 202]  # a resposta não muda (não revela nada)...
    assert len(caixa) == 3                    # ...mas só 3 e-mails saem por hora


def test_redefinir_entra_na_conta_e_avisa_por_email(cliente, caixa):
    cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"})
    resposta = cliente.post("/senha/redefinir", json={"token": _token(caixa[0]), "senha": NOVA})
    assert resposta.status_code == 200
    assert resposta.json() == {"email": "ana@exemplo.com", "confirmado": True}
    assert cliente.get("/sessao").status_code == 200
    aviso = caixa[-1]
    assert "senha" in aviso.assunto.lower() and "alterada" in aviso.assunto.lower()


def test_link_invalido_da_erro_claro(cliente):
    resposta = cliente.post("/senha/redefinir", json={"token": "inventado", "senha": NOVA})
    assert resposta.status_code == 400
    assert "Peça outro" in resposta.json()["detail"]


def test_senha_fraca_no_redefinir_da_422(cliente, caixa):
    cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"})
    resposta = cliente.post("/senha/redefinir", json={"token": _token(caixa[0]),
                                                      "senha": "12345678"})
    assert resposta.status_code == 422


def test_pedido_de_outro_site_e_recusado(cliente):
    resposta = cliente.post("/senha/esqueci", json={"email": "ana@exemplo.com"},
                            headers={"origin": "https://site-malicioso.com"})
    assert resposta.status_code == 403
