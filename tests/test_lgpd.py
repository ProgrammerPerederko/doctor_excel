"""LGPD (issue #96): documentos, aceite, excluir a conta e baixar os dados."""
import re

import pytest
from fastapi.testclient import TestClient

from doctor_excel import correio
from doctor_excel.api import TERMOS_VERSAO, app, obter_conexao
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


def _cadastrar(cliente, aceite=True, email="ana@exemplo.com"):
    """Cria a conta e entra nela (o cadastro em si não entra mais na conta)."""
    resposta = cliente.post("/contas", json={"email": email, "senha": SENHA,
                                             "aceite_termos": aceite})
    if resposta.status_code == 202:
        cliente.post("/sessao", json={"email": email, "senha": SENHA})
    return resposta


def _confirmar(cliente, caixa):
    token = re.search(r"token=([\w-]+)", caixa[-1].texto).group(1)
    cliente.get(f"/confirmar-email?token={token}")


# ---------- documentos ----------

@pytest.mark.parametrize("rota", ["/politica-de-privacidade", "/termos-de-uso"])
def test_documentos_sao_paginas_html(cliente, rota):
    resposta = cliente.get(rota)
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    assert TERMOS_VERSAO in resposta.text


def test_politica_tem_o_que_a_lgpd_exige(cliente):
    """Art. 9º: finalidade, forma e duração, controlador e contato, compartilhamento,
    direitos do titular. Mais a base legal de cada tratamento (art. 7º)."""
    texto = cliente.get("/politica-de-privacidade").text
    for trecho in ("Quem é o responsável", "Para que usamos", "Base legal", "Por quanto tempo",
                   "Com quem compartilhamos", "Cookies", "Seus direitos", "art. 18",
                   "ANPD", "Excluir minha conta", "Baixar meus dados"):
        assert trecho in texto, trecho


def test_politica_mostra_o_contato_e_o_prazo_configurados(cliente, monkeypatch):
    monkeypatch.setenv("DOCTOR_EXCEL_CONTATO_PRIVACIDADE", "privacidade@doctorexcel.com.br")
    monkeypatch.setattr("doctor_excel.api.RETENCAO_DIAS", 5)
    texto = cliente.get("/politica-de-privacidade").text
    assert "privacidade@doctorexcel.com.br" in texto
    assert "5 dias" in texto


def test_contato_e_escapado_no_html(cliente, monkeypatch):
    monkeypatch.setenv("DOCTOR_EXCEL_CONTATO_PRIVACIDADE", "<script>alert(1)</script>")
    texto = cliente.get("/politica-de-privacidade").text
    assert "<script>alert(1)</script>" not in texto
    assert "&lt;script&gt;" in texto


def test_termos_dizem_que_nao_ha_garantia(cliente):
    texto = cliente.get("/termos-de-uso").text
    for trecho in ("sem garantia", "Limitação de responsabilidade", "dados pessoais sensíveis",
                   "legislação brasileira"):
        assert trecho in texto, trecho


# ---------- aceite ----------

@pytest.mark.parametrize("aceite", [False, None])
def test_cadastro_exige_aceitar_os_termos(cliente, caixa, aceite):
    corpo = {"email": "ana@exemplo.com", "senha": SENHA}
    if aceite is not None:
        corpo["aceite_termos"] = aceite
    resposta = cliente.post("/contas", json=corpo)
    assert resposta.status_code == 422
    assert caixa == []  # nada foi criado, nenhum e-mail saiu


def test_aceite_fica_registrado_com_versao_e_data(cliente, banco):
    _cadastrar(cliente)
    con = banco()
    versao, data = con.execute("SELECT termos_versao, termos_aceitos_em FROM usuarios").fetchone()
    assert versao == TERMOS_VERSAO
    assert data
    con.close()


# ---------- baixar os dados (art. 18, II e V) ----------

def test_baixar_meus_dados(cliente, caixa):
    _cadastrar(cliente)
    _confirmar(cliente, caixa)
    cliente.post("/diagnostico", files={"arquivo": ("vendas.csv", b"a;b\n1;2\n")})

    resposta = cliente.get("/contas/eu/dados")
    assert resposta.status_code == 200
    assert "attachment" in resposta.headers["content-disposition"]
    assert resposta.headers["cache-control"] == "no-store"
    dados = resposta.json()
    assert dados["conta"]["email"] == "ana@exemplo.com"
    assert dados["conta"]["termos_versao"] == TERMOS_VERSAO
    assert dados["conta"]["email_confirmado_em"]
    assert [i["arquivo"] for i in dados["historico"]] == ["vendas.csv"]
    texto = resposta.text
    assert "senha_hash" not in texto and "$argon2" not in texto  # nem o hash sai
    assert "token" not in texto


def test_baixar_dados_exige_estar_logado(cliente):
    assert cliente.get("/contas/eu/dados").status_code == 401


# ---------- excluir a conta (art. 18, VI) ----------

def test_excluir_conta_apaga_tudo(cliente, caixa, banco):
    _cadastrar(cliente)
    _confirmar(cliente, caixa)
    cliente.post("/diagnostico", files={"arquivo": ("vendas.csv", b"a;b\n1;2\n")})

    resposta = cliente.request("DELETE", "/contas/eu", json={"senha": SENHA})
    assert resposta.status_code == 204
    assert 'sessao=""' in resposta.headers["set-cookie"] or "max-age=0" in \
        resposta.headers["set-cookie"].lower()
    assert cliente.get("/sessao").status_code == 401

    con = banco()
    for tabela in ("usuarios", "sessoes", "confirmacoes_email", "historico"):
        assert con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone() == (0,), tabela
    con.close()
    # o e-mail fica livre para uma conta nova: ela é criada e recebe o link de ativação
    assert _cadastrar(cliente).status_code == 202
    con = banco()
    assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone() == (1,)
    con.close()
    assert "/confirmar-email?token=" in caixa[-1].texto


def test_excluir_conta_pede_a_senha(cliente):
    """Quem pegou o computador aberto (ou uma sessão roubada) não apaga a conta sozinho."""
    _cadastrar(cliente)
    resposta = cliente.request("DELETE", "/contas/eu", json={"senha": "errada-123"})
    assert resposta.status_code == 401
    assert cliente.get("/sessao").status_code == 200


def test_excluir_conta_de_outro_site_e_bloqueado(cliente):
    _cadastrar(cliente)
    resposta = cliente.request("DELETE", "/contas/eu", json={"senha": SENHA},
                               headers={"origin": "https://site-malicioso.com"})
    assert resposta.status_code == 403
    assert cliente.get("/sessao").status_code == 200


def test_excluir_conta_nao_apaga_a_de_outra_pessoa(cliente, banco):
    _cadastrar(cliente, email="bia@exemplo.com")
    outro = TestClient(app)
    _cadastrar(outro, email="ana@exemplo.com")
    outro.request("DELETE", "/contas/eu", json={"senha": SENHA})
    con = banco()
    assert [e for (e,) in con.execute("SELECT email FROM usuarios")] == ["bia@exemplo.com"]
    con.close()


def test_contato_padrao_e_o_email_oficial_do_projeto(cliente, monkeypatch):
    monkeypatch.delenv("DOCTOR_EXCEL_CONTATO_PRIVACIDADE", raising=False)
    for rota in ("/politica-de-privacidade", "/termos-de-uso"):
        texto = cliente.get(rota).text
        assert "doctorexceloficial@gmail.com" in texto
        assert "não configurado" not in texto
