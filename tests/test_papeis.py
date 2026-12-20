"""Papel de cada coluna: o que ela representa no negócio."""
import pytest

from doctor_excel.papeis import Papel, normalizar_nome, papel_da_coluna, reconhecer_papeis
from doctor_excel.tratamento import TipoColuna

D, N, T = TipoColuna.DATA, TipoColuna.NUMERO, TipoColuna.TEXTO


def test_normaliza_acento_maiuscula_e_simbolos():
    assert normalizar_nome("  Dt. Emissão (NF) ") == "dt emissao nf"
    assert normalizar_nome("Nº Pedido") == "numero pedido"


@pytest.mark.parametrize(
    ("nome", "tipo", "papel"),
    [
        # datas: o tipo precisa ser data
        ("Data do Pedido", D, Papel.DATA_PEDIDO),
        ("Data da Venda", D, Papel.DATA_PEDIDO),
        ("Dt Emissão NF", D, Papel.DATA_EXPEDICAO),
        ("Data Coleta", D, Papel.DATA_EXPEDICAO),
        ("Data Prevista Entrega", D, Papel.DATA_PREVISTA),
        ("Dt Prometida", D, Papel.DATA_PREVISTA),
        ("Data Entrega Real", D, Papel.DATA_ENTREGA),
        ("Dt. Recebimento", D, Papel.DATA_ENTREGA),
        ("Data", D, Papel.DATA),
        # números
        ("Vlr Frete", N, Papel.FRETE),
        ("Custo do Frete (R$)", N, Papel.FRETE),
        ("Peso (kg)", N, Papel.PESO),
        ("Peso Bruto", N, Papel.PESO),
        ("Qtde", N, Papel.QUANTIDADE),
        ("Qtd Volumes", N, Papel.QUANTIDADE),
        ("Preço Unitário", N, Papel.PRECO_UNITARIO),
        ("Vlr Total", N, Papel.VALOR),
        ("Valor NF", N, Papel.VALOR),
        ("Faturamento", N, Papel.VALOR),
        # identificadores
        ("Nº Pedido", N, Papel.PEDIDO),
        ("Pedido", T, Papel.PEDIDO),
        ("Nº NF", N, Papel.NOTA_FISCAL),
        ("NF-e", T, Papel.NOTA_FISCAL),
        # categorias
        ("Cliente", T, Papel.CLIENTE),
        ("Razão Social", T, Papel.CLIENTE),
        ("Produto", T, Papel.PRODUTO),
        ("Descrição do Material", T, Papel.PRODUTO),
        ("Região", T, Papel.REGIAO),
        ("UF Destino", T, Papel.REGIAO),
        ("Transportadora", T, Papel.TRANSPORTADORA),
        ("Vendedor", T, Papel.VENDEDOR),
        ("Status", T, Papel.STATUS),
    ],
)
def test_reconhece_nomes_reais_de_erp(nome, tipo, papel):
    assert papel_da_coluna(nome, tipo) is papel


@pytest.mark.parametrize(
    ("nome", "tipo"),
    [
        ("Data do Pedido", N),   # nome de data, mas a coluna não é de datas
        ("Cliente", N),          # código numérico do cliente não é categoria de texto
        ("Observações", T),
        ("coluna_9", T),
    ],
)
def test_nao_inventa_papel(nome, tipo):
    assert papel_da_coluna(nome, tipo) is None


def test_reconhece_todas_as_colunas_de_uma_planilha():
    tipos = {"Data da Venda": D, "Cliente": T, "Nome": T, "Qtd": N, "Valor (R$)": N}
    assert reconhecer_papeis(tipos) == {
        "Data da Venda": Papel.DATA_PEDIDO,
        "Cliente": Papel.CLIENTE,
        "Qtd": Papel.QUANTIDADE,
        "Valor (R$)": Papel.VALOR,
    }
