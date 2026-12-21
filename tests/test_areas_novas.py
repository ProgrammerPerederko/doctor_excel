"""Áreas novas (#60): financeiro, estoque e compras, RH."""
from doctor_excel.areas import Area, Confianca, identificar_area
from doctor_excel.papeis import Papel as P

CONTAS_A_RECEBER = {"Cliente": P.CLIENTE, "Emissão": P.DATA_EXPEDICAO,
                    "Vencimento": P.DATA_VENCIMENTO, "Data Pagamento": P.DATA_PAGAMENTO,
                    "Valor": P.VALOR, "Valor Pago": P.VALOR_PAGO}
CONTAS_A_PAGAR = {"Fornecedor": P.FORNECEDOR, "Vencimento": P.DATA_VENCIMENTO,
                  "Pagamento": P.DATA_PAGAMENTO, "Valor": P.VALOR}
ESTOQUE = {"Código": P.CODIGO, "Produto": P.PRODUTO, "Estoque Atual": P.ESTOQUE,
           "Estoque Mínimo": P.ESTOQUE_MINIMO, "Consumo Mensal": P.CONSUMO,
           "Custo Unitário": P.CUSTO_UNITARIO}
PEDIDOS_DE_COMPRA = {"Pedido": P.PEDIDO, "Fornecedor": P.FORNECEDOR, "Produto": P.PRODUTO,
                     "Data do Pedido": P.DATA_PEDIDO, "Data Prevista": P.DATA_PREVISTA,
                     "Data de Entrega": P.DATA_ENTREGA, "Qtd": P.QUANTIDADE,
                     "Valor": P.VALOR}
RH = {"Matrícula": P.CODIGO, "Colaborador": P.COLABORADOR, "Departamento": P.DEPARTAMENTO,
      "Cargo": P.CARGO, "Admissão": P.DATA_ADMISSAO, "Desligamento": P.DATA_DESLIGAMENTO,
      "Salário": P.SALARIO, "Faltas": P.FALTAS, "Dias Úteis": P.DIAS_PREVISTOS}


def test_reconhece_contas_a_receber():
    area = identificar_area(CONTAS_A_RECEBER)
    assert area.area is Area.FINANCEIRO
    assert area.confianca is Confianca.ALTA


def test_contas_a_pagar_com_fornecedor_e_financeiro_e_nao_compras():
    assert identificar_area(CONTAS_A_PAGAR).area is Area.FINANCEIRO


def test_reconhece_planilha_de_estoque():
    area = identificar_area(ESTOQUE)
    assert area.area is Area.ESTOQUE_E_COMPRAS
    assert area.confianca is Confianca.ALTA


def test_pedidos_de_compra_sao_compras_e_nao_logistica_nem_vendas():
    """Data prevista e entrega também são de logística; o fornecedor decide."""
    area = identificar_area(PEDIDOS_DE_COMPRA)
    assert area.area is Area.ESTOQUE_E_COMPRAS
    assert Area.LOGISTICA in area.alternativas


def test_reconhece_planilha_de_rh():
    area = identificar_area(RH)
    assert area.area is Area.RH
    assert area.confianca is Confianca.ALTA
    assert ("Admissão", P.DATA_ADMISSAO) in area.evidencias
