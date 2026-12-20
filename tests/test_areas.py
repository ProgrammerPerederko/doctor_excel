"""Área da planilha: a partir dos papéis das colunas."""
from doctor_excel.areas import Area, Confianca, identificar_area
from doctor_excel.papeis import Papel as P

VENDAS = {"Data da Venda": P.DATA_PEDIDO, "Cliente": P.CLIENTE, "Produto": P.PRODUTO,
          "Região": P.REGIAO, "Qtd": P.QUANTIDADE, "Valor (R$)": P.VALOR}
LOGISTICA = {"Nº NF": P.NOTA_FISCAL, "Data Coleta": P.DATA_EXPEDICAO,
             "Data Prevista": P.DATA_PREVISTA, "Data Entrega": P.DATA_ENTREGA,
             "Transportadora": P.TRANSPORTADORA, "UF Destino": P.REGIAO,
             "Peso (kg)": P.PESO, "Vlr Frete": P.FRETE}


def test_reconhece_planilha_de_vendas():
    area = identificar_area(VENDAS)
    assert area.area is Area.VENDAS
    assert area.confianca is Confianca.ALTA
    assert ("Cliente", P.CLIENTE) in area.evidencias  # mostra por que escolheu


def test_reconhece_planilha_de_logistica():
    area = identificar_area(LOGISTICA)
    assert area.area is Area.LOGISTICA
    assert area.confianca is Confianca.ALTA
    assert ("Transportadora", P.TRANSPORTADORA) in area.evidencias


def test_planilha_de_logistica_com_valor_e_cliente_continua_logistica():
    """Valor e cliente aparecem nas duas áreas; data prevista e frete decidem."""
    area = identificar_area(LOGISTICA | {"Cliente": P.CLIENTE, "Valor NF": P.VALOR})
    assert area.area is Area.LOGISTICA
    assert Area.VENDAS in area.alternativas


def test_poucos_sinais_dao_confianca_baixa():
    area = identificar_area({"Cliente": P.CLIENTE, "Valor": P.VALOR})
    assert area.area is Area.VENDAS
    assert area.confianca is Confianca.BAIXA


def test_sem_sinais_nao_inventa_area():
    assert identificar_area({"Data": P.DATA}) is None
    assert identificar_area({}) is None
