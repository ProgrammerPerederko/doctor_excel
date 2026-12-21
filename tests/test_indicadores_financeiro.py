"""KPIs de financeiro, conferidos à mão.

Data de referência: a mais recente da planilha sem contar os vencimentos
(que podem estar no futuro). Aqui, o pagamento de 20/03/2026.
"""
import pytest

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar

COLUNAS = ["Cliente", "Emissão", "Vencimento", "Data Pagamento", "Valor", "Valor Pago"]
LINHAS = [
    ["Ana", "01/01/2026", "31/01/2026", "30/01/2026", 1000.0, 1000.0],  # em dia, 29 dias
    ["Bia", "05/01/2026", "04/02/2026", "10/02/2026", 500.0, 500.0],    # 6 dias de atraso, 36
    ["Caio", "10/01/2026", "09/02/2026", None, 800.0, None],            # vencido, não pago
    ["Ana", "01/02/2026", "03/03/2026", "03/03/2026", 1200.0, 1200.0],  # em dia, 30
    ["Duda", "23/02/2026", "25/03/2026", None, 700.0, None],            # a vencer
    ["Bia", "18/02/2026", "15/03/2026", "20/03/2026", 300.0, 300.0],    # 5 de atraso, 30
]


@pytest.fixture
def relatorio(bronze):
    return gerar_relatorio(tratar(bronze(COLUNAS, LINHAS)))


@pytest.fixture
def kpis(relatorio):
    return {i.nome: i for i in relatorio.indicadores}


def test_planilha_e_financeira(relatorio):
    assert relatorio.area.area is Area.FINANCEIRO


def test_totais_e_em_aberto(kpis):
    assert kpis["Valor total dos títulos"].valor == 4500.0
    assert kpis["Valor pago"].valor == 3000.0
    assert kpis["Títulos em aberto"].valor == 2
    assert kpis["Valor em aberto"].valor == 1500.0
    assert kpis["Valor em aberto"].unidade == "R$"


def test_inadimplencia_considera_so_o_que_ja_venceu(kpis):
    """Vencido e não pago (800) sobre tudo que já venceu até 20/03 (3800).
    Os 700 da Duda vencem depois: ainda não são inadimplência."""
    assert kpis["Valor vencido"].valor == 800.0
    assert kpis["Inadimplência"].valor == round(800 / 3800 * 100, 2)
    assert kpis["Inadimplência"].unidade == "%"


def test_pontualidade_e_atraso(kpis):
    assert kpis["Pagamentos em dia"].valor == 50.0   # 2 de 4 pagos
    assert kpis["Atraso médio de pagamento"].valor == 5.5


def test_prazo_medio(kpis):
    assert kpis["Prazo médio de pagamento"].valor == 31.25   # (29 + 36 + 30 + 30) / 4
    assert kpis["Prazo médio de pagamento"].unidade == "dias"


def test_por_mes_de_vencimento_e_em_aberto_por_cliente(kpis):
    assert kpis["Valor por mês de vencimento"].detalhe == (
        ("01/2026", 1000.0), ("02/2026", 1300.0), ("03/2026", 2200.0))
    assert kpis["Em aberto por Cliente"].detalhe == (("Caio", 800.0), ("Duda", 700.0))


def test_total_geral_repetido_da_lugar_ao_do_financeiro(kpis):
    assert "Total de Valor" not in kpis


def test_sem_data_de_pagamento_sugere_a_inadimplencia(bronze):
    relatorio = gerar_relatorio(tratar(bronze(
        ["Fornecedor", "Vencimento", "Valor", "Valor Pago"],
        [["X", "10/01/2026", 100.0, 100.0], ["Y", "10/02/2026", 50.0, 0.0]])))
    assert relatorio.area.area is Area.FINANCEIRO
    sugestoes = {s.nome: s for s in relatorio.sugestoes}
    assert sugestoes["Inadimplência"].faltam == ("data de pagamento",)
