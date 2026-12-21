"""Papéis das colunas de financeiro, estoque e compras, e RH (#60)."""
import pytest

from doctor_excel.papeis import Papel, papel_da_coluna, reconhecer_papeis
from doctor_excel.tratamento import TipoColuna

D, N, T = TipoColuna.DATA, TipoColuna.NUMERO, TipoColuna.TEXTO


@pytest.mark.parametrize(
    ("nome", "tipo", "papel"),
    [
        # financeiro
        ("Vencimento", D, Papel.DATA_VENCIMENTO),
        ("Dt. Vencto", D, Papel.DATA_VENCIMENTO),
        ("Data Pagamento", D, Papel.DATA_PAGAMENTO),
        ("Dt Pgto", D, Papel.DATA_PAGAMENTO),
        ("Data da Baixa", D, Papel.DATA_PAGAMENTO),
        ("Valor Pago", N, Papel.VALOR_PAGO),
        ("Vlr Recebido", N, Papel.VALOR_PAGO),
        ("Fornecedor", T, Papel.FORNECEDOR),
        ("Credor", T, Papel.FORNECEDOR),
        # estoque e compras
        ("Estoque Atual", N, Papel.ESTOQUE),
        ("Qtd em Estoque", N, Papel.ESTOQUE),
        ("Saldo Físico", N, Papel.ESTOQUE),
        ("Estoque Mínimo", N, Papel.ESTOQUE_MINIMO),
        ("Ponto de Pedido", N, Papel.ESTOQUE_MINIMO),
        ("Estoque de Segurança", N, Papel.ESTOQUE_MINIMO),
        ("Consumo Mensal", N, Papel.CONSUMO),
        ("Demanda", N, Papel.CONSUMO),
        ("Custo Unitário", N, Papel.CUSTO_UNITARIO),
        ("Custo Médio", N, Papel.CUSTO_UNITARIO),
        ("Código", N, Papel.CODIGO),
        ("Cód. Produto", N, Papel.CODIGO),
        # RH
        ("Colaborador", T, Papel.COLABORADOR),
        ("Nome do Funcionário", T, Papel.COLABORADOR),
        ("Matrícula", N, Papel.CODIGO),
        ("Departamento", T, Papel.DEPARTAMENTO),
        ("Setor", T, Papel.DEPARTAMENTO),
        ("Cargo", T, Papel.CARGO),
        ("Função", T, Papel.CARGO),
        ("Data de Admissão", D, Papel.DATA_ADMISSAO),
        ("Desligamento", D, Papel.DATA_DESLIGAMENTO),
        ("Dt Demissão", D, Papel.DATA_DESLIGAMENTO),
        ("Salário", N, Papel.SALARIO),
        ("Remuneração (R$)", N, Papel.SALARIO),
        ("Faltas", N, Papel.FALTAS),
        ("Dias Úteis", N, Papel.DIAS_PREVISTOS),
        ("Dias Trabalháveis", N, Papel.DIAS_PREVISTOS),
    ],
)
def test_reconhece_colunas_das_novas_areas(nome, tipo, papel):
    assert papel_da_coluna(nome, tipo) is papel


@pytest.mark.parametrize(
    ("nome", "tipo", "papel"),
    [
        # o que já funcionava continua igual
        ("Custo do Frete (R$)", N, Papel.FRETE),     # custo de frete é frete, não custo unitário
        ("Preço Unitário", N, Papel.PRECO_UNITARIO),
        ("Qtde", N, Papel.QUANTIDADE),
        ("Vlr Total", N, Papel.VALOR),
        ("Custo Total", N, Papel.VALOR),
        ("Valor Mínimo", N, Papel.VALOR),            # "mínimo" sozinho não é estoque mínimo
        ("Data Coleta", D, Papel.DATA_EXPEDICAO),
        ("Data de Saída", D, Papel.DATA_EXPEDICAO),  # saída na logística é expedição, não demissão
        ("Dt. Recebimento", D, Papel.DATA_ENTREGA),
        ("Produto", T, Papel.PRODUTO),
    ],
)
def test_nao_muda_o_que_ja_funcionava(nome, tipo, papel):
    assert papel_da_coluna(nome, tipo) is papel


def test_data_de_recebimento_e_pagamento_quando_ha_vencimento():
    """Em contas a receber, "Data de Recebimento" é quando o dinheiro entrou, não a
    chegada de uma mercadoria. O vencimento na mesma planilha mostra que é financeiro."""
    tipos = {"Cliente": T, "Vencimento": D, "Data de Recebimento": D, "Valor": N}
    assert reconhecer_papeis(tipos)["Data de Recebimento"] is Papel.DATA_PAGAMENTO
    logistica = {"Data Prevista": D, "Data de Recebimento": D}
    assert reconhecer_papeis(logistica)["Data de Recebimento"] is Papel.DATA_ENTREGA


def test_codigo_nao_e_somado_nos_kpis_gerais(bronze):
    from doctor_excel.indicadores import gerar_relatorio
    from doctor_excel.tratamento import tratar

    relatorio = gerar_relatorio(tratar(bronze(["Código", "Saldo Atual"], [[101, 5], [102, 7]])))
    nomes = {i.nome for i in relatorio.indicadores}
    assert "Total de Código" not in nomes
