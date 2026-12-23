"""Dados impossíveis: datas fora de ordem e negativos onde não existe negativo.

O diagnóstico aponta as linhas, e os indicadores as deixam de fora: um lead time de
-2,5 dias ou um valor em estoque negativo não ajudam ninguém a decidir nada.
"""
import pytest

from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.qualidade import Dimensao, Gravidade, diagnosticar
from doctor_excel.tratamento import tratar


def problemas_de(bronze, colunas, linhas, codigo):
    return [p for p in diagnosticar(bronze(colunas, linhas)) if p.codigo == codigo]


def kpis_de(bronze, colunas, linhas):
    relatorio = gerar_relatorio(tratar(bronze(colunas, linhas)))
    return relatorio, {i.nome: i.valor for i in relatorio.indicadores}


ENTREGAS = (["Pedido", "Data do Pedido", "Data Prevista", "Data de Entrega"],
            [["P1", "10/01/2026", "15/01/2026", "01/01/2026"],   # entrega antes do pedido
             ["P2", "10/01/2026", "15/01/2026", "14/01/2026"],
             ["P3", "10/01/2026", "15/01/2026", "17/01/2026"]])


def test_entrega_antes_do_pedido_vira_problema_com_a_linha_do_excel(bronze):
    (problema,) = problemas_de(bronze, *ENTREGAS, "datas_fora_de_ordem")
    assert problema.coluna == "Data de Entrega"
    assert problema.linhas == (2,)
    assert problema.gravidade is Gravidade.ALTA
    assert problema.dimensao is Dimensao.CONSISTENCIA
    assert "entrega antes do pedido" in problema.descricao


def test_linha_impossivel_fica_fora_dos_indicadores(bronze):
    """Sem a linha P1, o lead time é (4 + 7) / 2, e não um número negativo."""
    relatorio, kpis = kpis_de(bronze, *ENTREGAS)
    assert kpis["Lead time médio"] == 5.5
    assert kpis["OTD (entregas no prazo)"] == 50.0
    assert relatorio.linhas_fora_dos_indicadores == 1


@pytest.mark.parametrize(
    ("colunas", "linhas", "coluna", "trecho"),
    [
        (["Cliente", "Emissão", "Vencimento", "Data Pagamento", "Valor"],
         [["A", "20/01/2026", "20/02/2026", "01/01/2026", 100],
          ["B", "20/01/2026", "20/02/2026", "10/02/2026", 100]],
         "Data Pagamento", "pagamento antes da emissão"),
        (["Colaborador", "Admissão", "Desligamento", "Salário"],
         [["A", "10/05/2025", "01/01/2024", 3000], ["B", "01/01/2024", None, 4000]],
         "Desligamento", "desligamento antes da admissão"),
        (["Pedido", "Data do Pedido", "Data Prevista"],
         [["P1", "10/01/2026", "05/01/2026"], ["P2", "10/01/2026", "12/01/2026"]],
         "Data Prevista", "data prevista antes do pedido"),
    ],
)
def test_outras_datas_fora_de_ordem(bronze, colunas, linhas, coluna, trecho):
    (problema,) = problemas_de(bronze, colunas, linhas, "datas_fora_de_ordem")
    assert problema.coluna == coluna
    assert problema.linhas == (2,)
    assert trecho in problema.descricao


def test_mesmo_dia_nao_e_problema(bronze):
    """Pedido e entrega no mesmo dia, mesmo com horário diferente: está tudo certo."""
    linhas = [["P1", "10/01/2026 15:00", "10/01/2026 09:00"], ["P2", "11/01/2026", "12/01/2026"]]
    assert problemas_de(bronze, ["Pedido", "Data do Pedido", "Data de Entrega"], linhas,
                        "datas_fora_de_ordem") == []


def test_negativo_impossivel(bronze):
    colunas = ["Produto", "Estoque Atual", "Estoque Mínimo", "Consumo Mensal", "Custo Unitário"]
    linhas = [["A", 10, 3, 10, -3.0], ["B", 5, 2, 5, 2.0], ["C", 8, 1, 4, 1.0]]
    (problema,) = problemas_de(bronze, colunas, linhas, "negativo_impossivel")
    assert problema.coluna == "Custo Unitário"
    assert problema.linhas == (2,)
    assert problema.dimensao is Dimensao.VALIDADE
    relatorio, kpis = kpis_de(bronze, colunas, linhas)
    assert kpis["Valor em estoque"] == 18.0     # 5 × 2 + 8 × 1, sem o custo negativo
    assert relatorio.linhas_fora_dos_indicadores == 1


def test_estoque_negativo_e_apontado_mas_continua_nos_indicadores(bronze):
    """Estoque negativo é erro de baixa, mas o item existe: conta como "sem estoque"."""
    colunas = ["Produto", "Estoque Atual", "Consumo Mensal"]
    linhas = [["A", -4, 30], ["B", 30, 30], ["C", 10, 5]]
    (problema,) = problemas_de(bronze, colunas, linhas, "negativo_impossivel")
    assert problema.coluna == "Estoque Atual"
    relatorio, kpis = kpis_de(bronze, colunas, linhas)
    assert kpis["Itens sem estoque"] == 1
    assert relatorio.linhas_fora_dos_indicadores == 0


def test_valor_negativo_continua_valendo(bronze):
    """Valor negativo pode ser estorno ou devolução: não é impossível."""
    colunas = ["Cliente", "Data da Venda", "Valor"]
    linhas = [["A", "01/01/2026", -50.0], ["B", "02/01/2026", 100.0], ["C", "03/01/2026", 70.0]]
    assert problemas_de(bronze, colunas, linhas, "negativo_impossivel") == []
    _, kpis = kpis_de(bronze, colunas, linhas)
    assert kpis["Faturamento"] == 120.0


def test_nomes_de_coluna_repetidos_nao_quebram_o_diagnostico(bronze):
    linhas = [["10/01/2026", "01/01/2026", "01/01/2026"],
              ["10/01/2026", "12/01/2026", "12/01/2026"]]
    problemas = problemas_de(bronze, ["Data do Pedido", "Data de Entrega", "Data de Entrega"],
                             linhas, "datas_fora_de_ordem")
    assert len(problemas) == 1
