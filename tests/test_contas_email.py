"""Cadastro e e-mails sem revelar quem tem conta, sem quebrar quando o e-mail falha e
sem virar disparador de spam. Achados da revisão de código de 23/12/2026."""
import re
import smtplib

import pytest
from fastapi.testclient import TestClient

from doctor_excel import correio
from doctor_excel.api import app, obter_conexao
from doctor_excel.contas import criar_link_de_redefinicao, redefinir_senha
from tests.apoio import banco_vazio, dependencia

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def caixa(monkeypatch):
    enviados = []
    monkeypatch.setattr(correio, "enviar", enviados.append)
    return enviados


@pytest.fixture
def banco(tmp_path):
    return banco_vazio(tmp_path)


@pytest.fixture
def cliente(banco, caixa):
    app.dependency_overrides[obter_conexao] = dependencia(banco)
    yield TestClient(app)
    app.dependency_overrides.clear()


def cadastrar(cliente, email="ana@exemplo.com", senha=SENHA):
    return cliente.post("/contas", json={"email": email, "senha": senha, "aceite_termos": True})


def link_de_confirmacao(mensagem) -> str:
    return re.search(r"/confirmar-email\?token=[\w-]+", mensagem.texto).group(0)


def test_cadastro_responde_sempre_igual_e_nao_entra_na_conta(cliente, caixa):
    nova = cadastrar(cliente)
    assert nova.status_code == 202
    assert "set-cookie" not in nova.headers
    cliente.cookies.clear()
    repetida = cadastrar(cliente, email="ANA@exemplo.com", senha="outra-senha-qualquer")
    assert (repetida.status_code, repetida.json()) == (nova.status_code, nova.json())
    assert "set-cookie" not in repetida.headers


def test_link_do_e_mail_ativa_a_conta_e_ja_entra(cliente, caixa):
    cadastrar(cliente)
    (mensagem,) = caixa
    resposta = cliente.get(link_de_confirmacao(mensagem), follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/?confirmacao=ok"
    assert "httponly" in resposta.headers["set-cookie"].lower()
    assert cliente.get("/sessao").json() == {"email": "ana@exemplo.com", "confirmado": True}


def test_link_nao_troca_a_sessao_de_quem_ja_entrou(cliente, caixa):
    """Senão, um atacante manda o link da conta DELE e a vítima passa a usar a conta do
    atacante sem perceber (login CSRF)."""
    cadastrar(cliente, email="bia@exemplo.com")
    cliente.get(link_de_confirmacao(caixa[0]))
    assert cliente.get("/sessao").json()["email"] == "bia@exemplo.com"
    cadastrar(cliente, email="atacante@exemplo.com")
    resposta = cliente.get(link_de_confirmacao(caixa[1]), follow_redirects=False)
    assert "set-cookie" not in resposta.headers
    assert cliente.get("/sessao").json()["email"] == "bia@exemplo.com"


def test_e_mail_que_ja_tem_conta_recebe_um_aviso_e_a_senha_nao_muda(cliente, caixa):
    cadastrar(cliente)
    cliente.get(link_de_confirmacao(caixa[0]))
    cliente.cookies.clear()
    cadastrar(cliente, senha="outra-senha-qualquer")
    aviso = caixa[1]
    assert aviso.para == "ana@exemplo.com"
    assert "tentou criar uma conta" in aviso.texto
    assert "/confirmar-email" not in aviso.texto
    assert cliente.post("/sessao", json={"email": "ana@exemplo.com",
                                         "senha": "outra-senha-qualquer"}).status_code == 401
    assert cliente.post("/sessao", json={"email": "ana@exemplo.com",
                                         "senha": SENHA}).status_code == 200


def test_conta_ainda_nao_confirmada_recebe_o_link_de_novo(cliente, caixa):
    cadastrar(cliente)
    cadastrar(cliente)
    assert len(caixa) == 2
    assert "/confirmar-email?token=" in caixa[1].texto
    cliente.get(link_de_confirmacao(caixa[1]))
    assert cliente.get("/sessao").json()["confirmado"] is True


def test_falha_no_e_mail_nao_quebra_o_cadastro(cliente, monkeypatch):
    """O Gmail fora do ar: antes, a conta era criada, a tela mostrava erro 500 e a nova
    tentativa dizia "Já existe uma conta". Agora o cadastro termina e a pessoa entra."""
    def falha(mensagem):
        raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    monkeypatch.setattr(correio, "enviar", falha)
    assert cadastrar(cliente).status_code == 202
    assert cliente.post("/sessao", json={"email": "ana@exemplo.com",
                                         "senha": SENHA}).status_code == 200
    reenvio = cliente.post("/contas/confirmacao")
    assert reenvio.status_code == 503
    assert "Tente de novo" in reenvio.json()["detail"]


def test_senha_fraca_e_e_mail_invalido_continuam_respondendo_na_hora(cliente, caixa):
    """Isso não depende de existir conta: pode responder na hora, sem revelar nada."""
    assert cadastrar(cliente, senha="12345678").status_code == 422
    assert cadastrar(cliente, email="sem-arroba").status_code == 422
    assert caixa == []


def test_rotas_que_mandam_e_mail_tem_limite_por_ip(cliente, caixa):
    """O cadastro manda e-mail para qualquer endereço: sem limite, um computador só
    dispararia até 1.200 e-mails por hora e esgotaria a cota do Gmail do projeto."""
    respostas = [cadastrar(cliente, email=f"pessoa{i}@exemplo.com").status_code
                 for i in range(10)]
    assert respostas == [202] * 10
    assert cadastrar(cliente, email="mais-uma@exemplo.com").status_code == 429
    assert cliente.post("/senha/esqueci", json={"email": "x@exemplo.com"}).status_code == 429
    assert len(caixa) == 10


def test_esqueci_nao_toca_no_banco_antes_de_responder(cliente, caixa, banco):
    """O link é criado depois da resposta: o tempo de resposta não depende de a conta existir."""
    cadastrar(cliente)
    respostas = [cliente.post("/senha/esqueci", json={"email": e})
                 for e in ("ana@exemplo.com", "ninguem@exemplo.com")]
    assert respostas[0].json() == respostas[1].json()
    assert respostas[0].status_code == respostas[1].status_code == 202
    assert "#redefinir=" in caixa[-1].texto


def test_link_de_redefinicao_vale_uma_vez_mesmo_se_conferido_antes(banco):
    """Conferir e gastar o link é um comando só: dois pedidos ao mesmo tempo não passam os dois."""
    conexao = banco()
    from doctor_excel.contas import criar_conta
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo.com")
    assert redefinir_senha(conexao, token, "primeira-senha-nova") is not None
    assert redefinir_senha(conexao, token, "segunda-senha-nova") is None


def test_redefinir_nao_depende_do_formato_do_e_mail_guardado(banco):
    """Contas antigas podem ter um e-mail que a validação de hoje recusaria: trocar a
    senha delas não pode dar erro de "e-mail inválido"."""
    conexao = banco()
    from doctor_excel.contas import criar_conta
    criar_conta(conexao, "ana@exemplo.com", SENHA)
    with conexao:
        conexao.execute("UPDATE usuarios SET email = 'ana@exemplo..com'")
    _, token = criar_link_de_redefinicao(conexao, "ana@exemplo..com")
    assert redefinir_senha(conexao, token, "senha-nova-boa-2027") is not None
