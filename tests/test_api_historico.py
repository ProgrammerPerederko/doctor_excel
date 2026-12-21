"""Rotas do histórico (issue #91)."""
import re
import sqlite3
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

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
def banco(tmp_path):
    return tmp_path / "historico.sqlite"


def _cliente(banco) -> TestClient:
    def conexao_de_teste():
        con = sqlite3.connect(banco, check_same_thread=False)
        criar_banco(con)
        try:
            yield con
        finally:
            con.close()

    app.dependency_overrides[obter_conexao] = conexao_de_teste
    return TestClient(app)


@pytest.fixture
def cliente(banco, caixa):
    yield _cliente(banco)
    app.dependency_overrides.clear()


def _planilha() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Data", "Cliente", "Valor"])
    ws.append(["05/01/2026", "Ana", "100"])
    ws.append(["05/01/2026", "Ana", "100"])  # linha duplicada: um problema
    ws.append(["06/01/2026", "Bruno", "250"])
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def _enviar(cliente, rota="/diagnostico", nome="vendas.xlsx"):
    return cliente.post(rota, files={"arquivo": (nome, _planilha())})


def _entrar_confirmado(cliente, caixa, email="ana@exemplo.com"):
    cliente.post("/contas", json={"email": email, "senha": SENHA, "aceite_termos": True})
    token = re.search(r"token=([\w-]+)", caixa[-1].texto).group(1)
    cliente.get(f"/confirmar-email?token={token}")


def test_sem_conta_nao_tem_historico(cliente):
    assert _enviar(cliente).status_code == 200
    assert cliente.get("/historico").status_code == 401


def test_sem_confirmar_nao_guarda(cliente):
    cliente.post("/contas", json={"email": "ana@exemplo.com", "senha": SENHA,
                                  "aceite_termos": True})
    _enviar(cliente)
    resposta = cliente.get("/historico")
    assert resposta.status_code == 403
    assert "Confirme" in resposta.json()["detail"]


def test_diagnosticar_e_tratar_a_mesma_planilha_vira_um_item(cliente, caixa):
    _entrar_confirmado(cliente, caixa)
    _enviar(cliente, nome="vendas.xlsx")
    _enviar(cliente, rota="/tratamento", nome="vendas.xlsx")
    (item,) = cliente.get("/historico").json()
    assert item["tipo"] == "tratamento"


def test_diagnostico_e_tratamento_entram_no_historico(cliente, caixa):
    _entrar_confirmado(cliente, caixa)
    _enviar(cliente, nome="janeiro.xlsx")
    _enviar(cliente, rota="/tratamento", nome="fevereiro.xlsx")

    itens = cliente.get("/historico").json()
    assert [(i["tipo"], i["arquivo"]) for i in itens] == [
        ("tratamento", "fevereiro.xlsx"), ("diagnostico", "janeiro.xlsx")]
    tratamento, diagnostico = itens
    assert diagnostico["linhas"] == 3
    assert sum(diagnostico["problemas"].values()) >= 1
    assert tratamento["linhas_depois"] is not None
    assert isinstance(tratamento["indicadores"], list)


def test_download_nao_duplica_o_historico(cliente, caixa):
    _entrar_confirmado(cliente, caixa)
    _enviar(cliente, rota="/tratamento")
    _enviar(cliente, rota="/tratamento/download?formato=csv")
    assert len(cliente.get("/historico").json()) == 1


def test_apagar_um_item_e_tudo(cliente, caixa):
    _entrar_confirmado(cliente, caixa)
    _enviar(cliente)
    _enviar(cliente)
    primeiro, segundo = cliente.get("/historico").json()
    assert cliente.delete(f"/historico/{primeiro['id']}").status_code == 204
    assert [i["id"] for i in cliente.get("/historico").json()] == [segundo["id"]]
    assert cliente.delete("/historico").status_code == 204
    assert cliente.get("/historico").json() == []


def test_nao_apaga_o_historico_de_outra_pessoa(banco, caixa):
    """IDOR: trocar o número na URL não pode apagar o item de outra conta."""
    ana = _cliente(banco)
    _entrar_confirmado(ana, caixa, "ana@exemplo.com")
    _enviar(ana)
    (item_da_ana,) = ana.get("/historico").json()

    bia = TestClient(app)  # outro navegador, outro cookie
    _entrar_confirmado(bia, caixa, "bia@exemplo.com")
    assert bia.delete(f"/historico/{item_da_ana['id']}").status_code == 404
    assert len(ana.get("/historico").json()) == 1
    app.dependency_overrides.clear()
