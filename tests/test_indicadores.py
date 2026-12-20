"""Indicadores (camada gold): KPIs calculados a partir da silver."""
from datetime import datetime

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar


def _vendas(bronze):
    return tratar(bronze(["Data da Venda", "Região", "Cliente", "Valor (R$)"], [
        [datetime(2026, 1, 5), "Sul", "Ana", 100.0],
        [datetime(2026, 1, 20), "Norte", "Bia", 50.0],
        [datetime(2026, 2, 3), "Sul", "Caio", 300.0],
        [datetime(2026, 2, 10), "Sudeste", "Duda", 25.0],
        [datetime(2026, 3, 1), "Sul", "Edu", 25.0],
    ]))


def _por_nome(relatorio):
    return {i.nome: i for i in relatorio.indicadores}


def test_conta_os_registros(bronze):
    assert _por_nome(gerar_relatorio(_vendas(bronze)))["Registros"].valor == 5


def test_total_e_media_da_coluna_de_valor(bronze):
    indicadores = _por_nome(gerar_relatorio(_vendas(bronze)))
    total = indicadores["Total de Valor (R$)"]
    assert total.valor == 500.0
    assert total.unidade == "R$"
    assert total.colunas == ("Valor (R$)",)
    assert indicadores["Média de Valor (R$)"].valor == 100.0


def test_evolucao_por_mes(bronze):
    mensal = _por_nome(gerar_relatorio(_vendas(bronze)))["Valor (R$) por mês"]
    assert mensal.detalhe == (("01/2026", 150.0), ("02/2026", 325.0), ("03/2026", 25.0))


def test_ranking_por_categoria_com_poucas_opcoes(bronze):
    ranking = _por_nome(gerar_relatorio(_vendas(bronze)))["Valor (R$) por Região"]
    assert ranking.detalhe == (("Sul", 425.0), ("Norte", 50.0), ("Sudeste", 25.0))


def test_coluna_com_um_valor_diferente_por_linha_nao_vira_ranking(bronze):
    """Cliente tem 5 nomes em 5 linhas: um ranking assim não diz nada."""
    assert "Valor (R$) por Cliente" not in _por_nome(gerar_relatorio(_vendas(bronze)))


def test_sem_coluna_numerica_o_ranking_conta_registros(bronze):
    """O número do pedido é um código: não faz sentido somar."""
    resultado = tratar(bronze(["Pedido", "Região"],
                              [["1", "Sul"], ["2", "Sul"], ["3", "Norte"], ["4", "Sul"]]))
    indicadores = _por_nome(gerar_relatorio(resultado))
    assert indicadores["Registros por Região"].detalhe == (("Sul", 3), ("Norte", 1))
    assert not any(nome.startswith("Total") for nome in indicadores)


def test_todo_indicador_explica_o_que_mede_e_como_e_calculado(bronze):
    for indicador in gerar_relatorio(_vendas(bronze)).indicadores:
        assert indicador.o_que_mede and indicador.formula


def test_relatorio_traz_a_area(bronze):
    assert gerar_relatorio(_vendas(bronze)).area.area is Area.VENDAS
