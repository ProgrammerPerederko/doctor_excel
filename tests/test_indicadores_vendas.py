"""KPIs de vendas, conferidos à mão."""
import pytest

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar

COLUNAS = ["Pedido", "Data da Venda", "Cliente", "Vendedor", "Produto", "Qtd", "Valor Total"]
LINHAS = [
    ["100", "05/01/2026", "Ana", "Rui", "Cabo", 10, 600.0],
    ["100", "05/01/2026", "Ana", "Rui", "Disjuntor", 5, 100.0],   # mesmo pedido, 2 itens
    ["101", "20/01/2026", "Bia", "Rui", "Cabo", 5, 300.0],
    ["102", "03/02/2026", "Caio", "Lia", "Tomada", 20, 80.0],
    ["103", "10/02/2026", "Ana", "Lia", "Cabo", 15, 900.0],
    ["104", "01/03/2026", "Duda", "Lia", "Fita", 4, 20.0],
]


@pytest.fixture
def relatorio(bronze):
    return gerar_relatorio(tratar(bronze(COLUNAS, LINHAS)))


@pytest.fixture
def kpis(relatorio):
    return {i.nome: i for i in relatorio.indicadores}


def test_planilha_e_de_vendas(relatorio):
    assert relatorio.area.area is Area.VENDAS


def test_faturamento_pedidos_e_ticket_medio(kpis):
    assert kpis["Faturamento"].valor == 2000.0
    assert kpis["Faturamento"].unidade == "R$"
    assert kpis["Pedidos"].valor == 5            # o pedido 100 tem 2 linhas
    assert kpis["Ticket médio"].valor == 400.0   # 2000 / 5 pedidos, e não / 6 linhas
    assert kpis["Clientes atendidos"].valor == 4


def test_preco_medio_por_unidade(kpis):
    assert kpis["Preço médio por unidade"].valor == round(2000 / 59, 2)


def test_faturamento_por_mes(kpis):
    assert kpis["Faturamento por mês"].detalhe == (
        ("01/2026", 1000.0), ("02/2026", 980.0), ("03/2026", 20.0))


def test_rankings_de_produto_cliente_e_vendedor(kpis):
    assert kpis["Faturamento por Produto"].detalhe[0] == ("Cabo", 1800.0)
    assert kpis["Faturamento por Cliente"].detalhe[0] == ("Ana", 1600.0)
    assert kpis["Faturamento por Vendedor"].detalhe == (("Lia", 1000.0), ("Rui", 1000.0))


def test_curva_abc_de_produtos(kpis):
    """Cabo sozinho é 90% do faturamento: é o único produto da classe A."""
    abc = kpis["Curva ABC de produtos"]
    assert abc.valor == 1
    assert abc.detalhe == (("A (até 80% do faturamento)", 1),
                           ("B (de 80% a 95%)", 1),
                           ("C (últimos 5%)", 2))


def test_sem_numero_do_pedido_o_ticket_e_por_venda(bronze):
    colunas = [c for c in COLUNAS if c != "Pedido"]
    linhas = [linha[1:] for linha in LINHAS]
    kpis = {i.nome: i for i in gerar_relatorio(tratar(bronze(colunas, linhas))).indicadores}
    assert "Pedidos" not in kpis
    assert kpis["Ticket médio"].valor == round(2000 / 6, 2)


def test_kpi_geral_repetido_da_lugar_ao_da_area(kpis):
    """'Total de Valor Total' é o mesmo número que 'Faturamento'."""
    assert "Total de Valor Total" not in kpis
    assert "Valor Total por mês" not in kpis


def test_planilha_de_logistica_nao_mostra_kpis_de_vendas(bronze):
    from tests.test_indicadores_logistica import COLUNAS as LOG
    from tests.test_indicadores_logistica import LINHAS as LOG_LINHAS
    nomes = {i.nome for i in gerar_relatorio(tratar(bronze(LOG, LOG_LINHAS))).indicadores}
    assert "Ticket médio" not in nomes
    assert "OTD (entregas no prazo)" in nomes
