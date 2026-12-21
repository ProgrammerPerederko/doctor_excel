"""Histórico de cada conta (issue #91): só um resumo, e cada um só vê o seu."""
import sqlite3
from datetime import timedelta

import pytest

from doctor_excel import historico
from doctor_excel.contas import criar_conta
from doctor_excel.historico import Resumo, apagar_item, apagar_tudo, listar, registrar
from doctor_excel.persistencia import criar_banco

SENHA = "cabo-flexivel-2,5mm"


@pytest.fixture
def conexao():
    con = sqlite3.connect(":memory:")
    criar_banco(con)
    yield con
    con.close()


def _resumo(arquivo="vendas.xlsx", **outros) -> Resumo:
    campos = {"tipo": "tratamento", "arquivo": arquivo, "linhas": 120,
              "problemas": {"alta": 2, "media": 1, "baixa": 0}, "area": "vendas",
              "indicadores": [{"nome": "Faturamento", "valor": 1500.5, "unidade": "R$"}],
              "linhas_depois": 110, "total_alteracoes": 14}
    campos.update(outros)
    return Resumo(**campos)


def test_registra_e_lista_do_mais_novo_para_o_mais_antigo(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _resumo("janeiro.xlsx"))
    registrar(conexao, ana.id, _resumo("fevereiro.xlsx", tipo="diagnostico", area=None,
                                       indicadores=[], linhas_depois=None, total_alteracoes=None))
    itens = listar(conexao, ana.id)
    assert [i.arquivo for i in itens] == ["fevereiro.xlsx", "janeiro.xlsx"]
    assert itens[1].problemas == {"alta": 2, "media": 1, "baixa": 0}
    assert itens[1].indicadores[0]["valor"] == 1500.5
    assert itens[0].tipo == "diagnostico"


def test_cada_um_so_ve_e_so_apaga_o_seu(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    bia = criar_conta(conexao, "bia@exemplo.com", SENHA)
    item_da_ana = registrar(conexao, ana.id, _resumo("da-ana.xlsx"))
    registrar(conexao, bia.id, _resumo("da-bia.xlsx"))

    assert [i.arquivo for i in listar(conexao, bia.id)] == ["da-bia.xlsx"]
    assert apagar_item(conexao, bia.id, item_da_ana) is False  # o id é da Ana
    assert len(listar(conexao, ana.id)) == 1
    assert apagar_item(conexao, ana.id, item_da_ana) is True
    assert listar(conexao, ana.id) == []


def test_apagar_tudo_so_apaga_o_da_pessoa(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    bia = criar_conta(conexao, "bia@exemplo.com", SENHA)
    registrar(conexao, ana.id, _resumo())
    registrar(conexao, ana.id, _resumo())
    registrar(conexao, bia.id, _resumo())
    assert apagar_tudo(conexao, ana.id) == 2
    assert len(listar(conexao, bia.id)) == 1


def test_historico_vai_embora_com_a_conta(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _resumo())
    with conexao:
        conexao.execute("DELETE FROM usuarios WHERE id = ?", (ana.id,))
    assert conexao.execute("SELECT COUNT(*) FROM historico").fetchone() == (0,)


def test_guarda_no_maximo_os_ultimos_itens(conexao, monkeypatch):
    monkeypatch.setattr(historico, "MAXIMO_POR_CONTA", 3)
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    for n in range(5):
        registrar(conexao, ana.id, _resumo(f"{n}.xlsx"))
    assert [i.arquivo for i in listar(conexao, ana.id)] == ["4.xlsx", "3.xlsx", "2.xlsx"]


def test_nao_guarda_o_conteudo_da_planilha(conexao):
    """Só o resumo: nenhuma coluna da tabela guarda linhas, valores ou nomes de colunas."""
    colunas = {linha[1] for linha in conexao.execute("PRAGMA table_info(historico)")}
    assert colunas == {"id", "usuario_id", "criado_em", "tipo", "arquivo", "linhas", "problemas",
                       "area", "indicadores", "linhas_depois", "total_alteracoes"}


# ---------- tratamento substitui o diagnóstico da mesma planilha (#105) ----------

def _diagnostico(arquivo="vendas.xlsx", linhas=120) -> Resumo:
    return _resumo(arquivo, tipo="diagnostico", linhas=linhas, area=None, indicadores=[],
                   linhas_depois=None, total_alteracoes=None)


def test_tratamento_substitui_o_diagnostico_da_mesma_planilha(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    id_diagnostico = registrar(conexao, ana.id, _diagnostico())
    id_tratamento = registrar(conexao, ana.id, _resumo())
    (item,) = listar(conexao, ana.id)
    assert item.tipo == "tratamento"
    assert id_tratamento == id_diagnostico  # o mesmo item, agora completo


def test_diagnostico_de_outra_planilha_continua(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _diagnostico("janeiro.xlsx"))
    registrar(conexao, ana.id, _resumo("fevereiro.xlsx"))
    assert [i.tipo for i in listar(conexao, ana.id)] == ["tratamento", "diagnostico"]


def test_mesmo_nome_com_outro_conteudo_continua(conexao):
    """Mesmo nome, mas outro número de linhas: é outra versão da planilha."""
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _diagnostico(linhas=90))
    registrar(conexao, ana.id, _resumo())
    assert len(listar(conexao, ana.id)) == 2


def test_diagnostico_antigo_nao_e_substituido(conexao, monkeypatch):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _diagnostico())
    daqui_a_duas_horas = historico._agora() + timedelta(hours=2)
    monkeypatch.setattr(historico, "_agora", lambda: daqui_a_duas_horas)
    registrar(conexao, ana.id, _resumo())
    assert len(listar(conexao, ana.id)) == 2


def test_so_substitui_o_diagnostico_da_propria_conta(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    bia = criar_conta(conexao, "bia@exemplo.com", SENHA)
    registrar(conexao, ana.id, _diagnostico())
    registrar(conexao, bia.id, _resumo())
    assert [i.tipo for i in listar(conexao, ana.id)] == ["diagnostico"]
    assert [i.tipo for i in listar(conexao, bia.id)] == ["tratamento"]


def test_dois_diagnosticos_seguidos_continuam_dois(conexao):
    ana = criar_conta(conexao, "ana@exemplo.com", SENHA)
    registrar(conexao, ana.id, _diagnostico())
    registrar(conexao, ana.id, _diagnostico())
    assert len(listar(conexao, ana.id)) == 2
