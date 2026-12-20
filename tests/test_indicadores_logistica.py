"""KPIs de logística, conferidos à mão numa planilha pequena."""
import pytest

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar

COLUNAS = ["Nº NF", "Data Pedido", "Data Prevista", "Data Entrega",
           "Transportadora", "UF", "Peso (kg)", "Valor NF", "Vlr Frete"]
#            NF   pedido        prevista      entrega       transp  UF    kg   valor  frete
LINHAS = [
    ["1", "01/01/2026", "05/01/2026", "04/01/2026", "Rápida", "SP", 100, 1000, 50],  # no prazo
    ["2", "01/01/2026", "05/01/2026", "05/01/2026", "Rápida", "SP", 200, 2000, 100],  # no dia
    ["3", "02/01/2026", "06/01/2026", "09/01/2026", "Lenta", "RJ", 100, 1000, 80],  # 3 dias
    ["4", "03/01/2026", "07/01/2026", None, "Lenta", "RJ", 50, 500, 20],  # pendente
    ["5", "03/01/2026", "08/01/2026", "10/01/2026", "Rápida", "MG", 50, 500, 30],  # 2 dias
]


@pytest.fixture
def relatorio(bronze):
    return gerar_relatorio(tratar(bronze(COLUNAS, LINHAS)))


@pytest.fixture
def kpis(relatorio):
    return {i.nome: i for i in relatorio.indicadores if i.area == Area.LOGISTICA}


def test_planilha_e_de_logistica(relatorio):
    assert relatorio.area.area is Area.LOGISTICA


def test_otd_conta_so_as_entregas_realizadas(kpis):
    otd = kpis["OTD (entregas no prazo)"]
    assert otd.valor == 50.0  # 2 no prazo de 4 entregues (a pendente fica fora)
    assert otd.unidade == "%"
    assert otd.colunas == ("Data Prevista", "Data Entrega")


def test_atraso_medio_e_pendentes(kpis):
    assert kpis["Entregas atrasadas"].valor == 2
    assert kpis["Atraso médio"].valor == 2.5  # (3 + 2) / 2
    assert kpis["Atraso médio"].unidade == "dias"
    assert kpis["Entregas pendentes"].valor == 1


def test_lead_time_do_pedido_ate_a_entrega(kpis):
    assert kpis["Lead time médio"].valor == 5.25  # (3 + 4 + 7 + 7) / 4


def test_frete_sobre_faturamento_e_custo_por_kg(kpis):
    assert kpis["Frete sobre faturamento"].valor == 5.6  # 280 / 5000
    assert kpis["Custo de frete por kg"].valor == 0.56  # 280 / 500
    assert kpis["Custo de frete por kg"].unidade == "R$/kg"


def test_otd_por_transportadora_e_por_regiao(kpis):
    assert kpis["OTD por Transportadora"].detalhe == (("Rápida", 66.67), ("Lenta", 0.0))
    assert kpis["OTD por UF"].detalhe == (("SP", 100.0), ("MG", 0.0), ("RJ", 0.0))


def test_peso_por_transportadora(kpis):
    assert kpis["Peso por Transportadora"].detalhe == (("Rápida", 350.0), ("Lenta", 150.0))


def test_sem_data_prevista_nao_calcula_otd(bronze):
    sem_prevista = [c for c in COLUNAS if c != "Data Prevista"]
    linhas = [[v for c, v in zip(COLUNAS, linha, strict=True) if c != "Data Prevista"]
              for linha in LINHAS]
    nomes = {i.nome for i in gerar_relatorio(tratar(bronze(sem_prevista, linhas))).indicadores}
    assert "OTD (entregas no prazo)" not in nomes
    assert "Lead time médio" in nomes  # esse não precisa da data prevista


def test_cada_kpi_de_logistica_explica_o_que_mede(kpis):
    for kpi in kpis.values():
        assert kpi.o_que_mede and kpi.formula
