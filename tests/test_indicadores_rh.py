"""KPIs de RH, conferidos à mão. Data de referência: 15/02/2026, a mais recente."""
from datetime import date

import pytest

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar

COLUNAS = ["Matrícula", "Colaborador", "Departamento", "Cargo", "Admissão", "Desligamento",
           "Salário", "Faltas", "Dias Úteis"]
LINHAS = [
    [1, "Ana", "Vendas", "Analista", "10/01/2022", None, 5000.0, 2, 22],
    [2, "Bia", "Vendas", "Assistente", "01/03/2023", "15/02/2026", 3000.0, 4, 20],
    [3, "Caio", "TI", "Analista", "01/06/2024", None, 6000.0, 0, 22],
    [4, "Duda", "TI", "Estagiária", "01/02/2026", None, 2000.0, 1, 18],
    [5, "Edu", "Logística", "Assistente", "05/05/2025", "31/01/2026", 2800.0, 3, 21],
]
REFERENCIA = date(2026, 2, 15)


@pytest.fixture
def relatorio(bronze):
    return gerar_relatorio(tratar(bronze(COLUNAS, LINHAS)))


@pytest.fixture
def kpis(relatorio):
    return {i.nome: i for i in relatorio.indicadores}


def test_planilha_e_de_rh(relatorio):
    assert relatorio.area.area is Area.RH


def test_headcount_desligamentos_e_turnover(kpis):
    assert kpis["Headcount"].valor == 3          # quem não tem data de desligamento
    assert kpis["Headcount"].unidade == "pessoas"
    assert kpis["Desligamentos"].valor == 2
    assert kpis["Turnover"].valor == 40.0        # 2 de 5 pessoas


def test_headcount_por_departamento_so_conta_ativos(kpis):
    assert kpis["Headcount por Departamento"].detalhe == (("TI", 2), ("Vendas", 1))


def test_folha_e_salario_medio_dos_ativos(kpis):
    assert kpis["Folha salarial"].valor == 13000.0
    assert kpis["Salário médio"].valor == round(13000 / 3, 2)
    assert kpis["Salário médio por Cargo"].detalhe[0] == ("Analista", 5500.0)


def test_absenteismo(kpis):
    assert kpis["Absenteísmo"].valor == round(10 / 103 * 100, 2)


def test_tempo_medio_de_casa_dos_ativos(kpis):
    dias = [(REFERENCIA - date(2022, 1, 10)).days, (REFERENCIA - date(2024, 6, 1)).days,
            (REFERENCIA - date(2026, 2, 1)).days]
    assert kpis["Tempo médio de casa"].valor == round(sum(dias) / 3 / 365.25, 2)
    assert kpis["Tempo médio de casa"].unidade == "anos"


def test_sem_dias_uteis_mostra_faltas_por_pessoa(bronze):
    relatorio = gerar_relatorio(tratar(bronze(COLUNAS[:-1], [linha[:-1] for linha in LINHAS])))
    kpis = {i.nome: i for i in relatorio.indicadores}
    assert "Absenteísmo" not in kpis
    assert kpis["Faltas por pessoa"].valor == 2.0
    assert "Absenteísmo" in {s.nome for s in relatorio.sugestoes}


def test_salario_nao_e_somado_como_codigo(kpis):
    assert "Total de Matrícula" not in kpis


def test_kpis_gerais_que_enganariam_ficam_de_fora(kpis):
    """Somar salário de quem já saiu ou agrupar pelo mês da admissão não diz nada."""
    gerais = {nome for nome, i in kpis.items() if i.area == "geral"}
    assert gerais == {"Registros"}
