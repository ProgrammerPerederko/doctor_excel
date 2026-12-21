"""KPIs de estoque e de compras, conferidos à mão."""

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.tratamento import tratar

ESTOQUE = (["Código", "Produto", "Estoque Atual", "Estoque Mínimo", "Consumo Mensal",
            "Custo Unitário"],
           [[1, "Cabo", 100, 50, 60, 10.0],
            [2, "Disjuntor", 20, 30, 45, 5.0],     # abaixo do mínimo
            [3, "Tomada", 0, 10, 15, 2.0],         # zerado (e abaixo do mínimo)
            [4, "Fita", 200, 20, 10, 1.0]])

COMPRAS = (["Pedido", "Fornecedor", "Data do Pedido", "Data Prevista", "Data de Entrega",
            "Produto", "Valor"],
           [["PC1", "Alfa", "01/03/2026", "10/03/2026", "09/03/2026", "Cabo", 1000.0],
            ["PC2", "Alfa", "02/03/2026", "12/03/2026", "15/03/2026", "Fita", 500.0],
            ["PC3", "Beta", "05/03/2026", "15/03/2026", "15/03/2026", "Cabo", 2000.0],
            ["PC4", "Beta", "06/03/2026", "16/03/2026", None, "Tomada", 300.0]])


def kpis_de(bronze, planilha):
    relatorio = gerar_relatorio(tratar(bronze(*planilha)))
    return relatorio, {i.nome: i for i in relatorio.indicadores}


def test_estoque(bronze):
    relatorio, kpis = kpis_de(bronze, ESTOQUE)
    assert relatorio.area.area is Area.ESTOQUE_E_COMPRAS
    assert kpis["Valor em estoque"].valor == 1300.0           # 1000 + 100 + 0 + 200
    assert kpis["Itens abaixo do mínimo"].valor == 2
    assert kpis["Itens sem estoque"].valor == 1
    # 320 unidades em estoque para um consumo de 130 por mês
    assert kpis["Cobertura de estoque"].valor == round(320 / 130 * 30, 2)
    assert kpis["Cobertura de estoque"].unidade == "dias"
    # giro pelo custo: consumo de 865 R$/mês × 12 ÷ 1300 R$ parados
    assert kpis["Giro de estoque"].valor == round(865 * 12 / 1300, 2)


def test_itens_com_menor_cobertura_vem_primeiro(bronze):
    _, kpis = kpis_de(bronze, ESTOQUE)
    assert kpis["Itens com menor cobertura"].detalhe == (
        ("Tomada", 0.0), ("Disjuntor", 13.33), ("Cabo", 50.0), ("Fita", 600.0))
    assert kpis["Valor em estoque por Produto"].detalhe[0] == ("Cabo", 1000.0)


def test_giro_sem_custo_usa_as_quantidades(bronze):
    colunas, linhas = ESTOQUE
    _, kpis = kpis_de(bronze, (colunas[:-1], [linha[:-1] for linha in linhas]))
    assert kpis["Giro de estoque"].valor == round(130 * 12 / 320, 2)
    assert "Valor em estoque" not in kpis


def test_codigo_nao_vira_total(bronze):
    _, kpis = kpis_de(bronze, ESTOQUE)
    assert "Total de Código" not in kpis


def test_compras(bronze):
    relatorio, kpis = kpis_de(bronze, COMPRAS)
    assert relatorio.area.area is Area.ESTOQUE_E_COMPRAS
    assert kpis["OTD de fornecedores"].valor == round(2 / 3 * 100, 2)
    assert kpis["OTD por Fornecedor"].detalhe == (("Beta", 100.0), ("Alfa", 50.0))
    assert kpis["Lead time de fornecedor"].valor == round((8 + 13 + 10) / 3, 2)
    assert kpis["Pedidos de compra em aberto"].valor == 1
    assert kpis["Valor comprado"].valor == 3800.0
    assert kpis["Compras por Fornecedor"].detalhe == (("Beta", 2300.0), ("Alfa", 1500.0))


def test_planilha_de_compras_nao_mostra_kpis_de_logistica(bronze):
    _, kpis = kpis_de(bronze, COMPRAS)
    assert "OTD (entregas no prazo)" not in kpis


def test_estoque_negativo_vale_zero_nas_contas_de_valor_e_cobertura(bronze):
    """-4 em estoque é baixa errada: não dá "cobertura negativa" nem desconta valor."""
    _, kpis = kpis_de(bronze, (["Produto", "Estoque Atual", "Consumo Mensal", "Custo Unitário"],
                               [["Cabo", -4, 30, 10.0], ["Fita", 30, 30, 1.0]]))
    assert kpis["Itens sem estoque"].valor == 1
    assert kpis["Valor em estoque"].valor == 30.0
    assert kpis["Itens com menor cobertura"].detalhe[0] == ("Cabo", 0.0)
    assert kpis["Cobertura de estoque"].valor == 15.0     # 30 ÷ 60 × 30


def test_planilha_de_estoque_nao_sugere_kpis_de_compras_sem_nenhuma_coluna(bronze):
    """Sem nenhuma das colunas de um KPI que precisa de várias (datas prevista e de
    entrega), ele é de outro tipo de planilha: não vira sugestão."""
    relatorio, _ = kpis_de(bronze, ESTOQUE)
    nomes = {s.nome for s in relatorio.sugestoes}
    assert "OTD de fornecedores" not in nomes
    assert "Pedidos de compra em aberto" not in nomes
