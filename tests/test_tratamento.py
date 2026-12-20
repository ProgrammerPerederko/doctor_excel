"""Camada silver: converter cada coluna para o tipo certo, sem esconder nada."""
from datetime import datetime

import pandas as pd
import pytest

from doctor_excel.tratamento import Opcoes, TipoColuna, converter_tipos, tratar


def test_converte_numeros_no_padrao_brasileiro(bronze):
    dados = bronze(["Valor"], [["R$ 1.234,56"], [100], ["980,10"]])
    convertidos, tipos, alteracoes = converter_tipos(dados)
    assert tipos == {"Valor": TipoColuna.NUMERO}
    assert list(convertidos["Valor"]) == [1234.56, 100.0, 980.10]
    # só os textos mudaram; o 100 já era número
    assert [(a.linha, a.antes, a.depois) for a in alteracoes] == [
        (2, "R$ 1.234,56", 1234.56),
        (4, "980,10", 980.10),
    ]


def test_converte_datas_nos_formatos_conhecidos(bronze):
    dados = bronze(["Data"], [[datetime(2026, 1, 2)], ["15/01/2026"],
                              ["2026-02-03"], ["03.03.2026"]])
    convertidos, tipos, _ = converter_tipos(dados)
    assert tipos == {"Data": TipoColuna.DATA}
    assert list(convertidos["Data"]) == [
        pd.Timestamp(2026, 1, 2), pd.Timestamp(2026, 1, 15),
        pd.Timestamp(2026, 2, 3), pd.Timestamp(2026, 3, 3),
    ]


def test_valor_que_nao_converte_vira_vazio_e_fica_registrado(bronze):
    dados = bronze(["Qtd"], [[1], [2], ["dez"], [4], [5]])
    convertidos, _, alteracoes = converter_tipos(dados)
    assert pd.isna(convertidos["Qtd"].iloc[2])
    [alteracao] = alteracoes
    assert (alteracao.linha, alteracao.coluna, alteracao.antes) == (4, "Qtd", "dez")
    assert alteracao.depois is None
    assert "não é número" in alteracao.motivo


def test_coluna_de_texto_continua_texto(bronze):
    dados = bronze(["Cliente"], [["Ana"], ["Bia"], ["123"]])
    convertidos, tipos, alteracoes = converter_tipos(dados)
    assert tipos == {"Cliente": TipoColuna.TEXTO}
    assert list(convertidos["Cliente"]) == ["Ana", "Bia", "123"]
    assert alteracoes == []


def test_vazio_continua_vazio_sem_registro(bronze):
    dados = bronze(["Valor"], [[10.0], [None], [20.0], [30.0]])
    convertidos, _, alteracoes = converter_tipos(dados)
    assert pd.isna(convertidos["Valor"].iloc[1])
    assert alteracoes == []


def test_bronze_nunca_e_alterada(bronze):
    dados = bronze(["Valor"], [["R$ 10,00"], ["R$ 20,00"], ["R$ 30,00"]])
    copia = dados.copy()
    converter_tipos(dados)
    pd.testing.assert_frame_equal(dados, copia)


def test_coluna_de_controle_fica_de_fora(bronze):
    dados = bronze(["Valor"], [["1"], ["2"], ["3"]])
    convertidos, tipos, _ = converter_tipos(dados)
    assert "_linha_origem" not in tipos
    assert list(convertidos["_linha_origem"]) == [2, 3, 4]


# ---------- tratamento configurável (issue #11) ----------

def _baguncada(bronze):
    """Uma planilha com um pouco de cada defeito, em linhas conhecidas."""
    return bronze([" Cliente ", "Valor", "Valor "], [
        ["Ana ", "R$ 100,00", 1.0],    # linha 2: espaço sobrando e número em texto
        ["Bia", "N/A", 2.0],           # linha 3: vazio disfarçado
        [None, None, None],            # linha 4: linha vazia
        ["Caio", "#REF!", 3.0],        # linha 5: erro do Excel
        ["Ana", "100", 1.0],           # linha 6: vira cópia da 2 depois de tirar o espaço
        ["TOTAL", "200", 6.0],         # linha 7: linha de total
    ])


def test_tratamento_padrao_corrige_tudo_e_registra(bronze):
    resultado = tratar(_baguncada(bronze))
    dados = resultado.dados
    assert list(dados.columns) == ["Cliente", "Valor", "Valor (2)", "_linha_origem"]
    assert list(dados["_linha_origem"]) == [2, 3, 5]  # vazia, cópia e total saíram
    assert list(dados["Cliente"]) == ["Ana", "Bia", "Caio"]
    assert dados["Valor"].iloc[0] == 100.0
    assert pd.isna(dados["Valor"].iloc[1]) and pd.isna(dados["Valor"].iloc[2])
    assert resultado.tipos["Valor"] is TipoColuna.NUMERO

    motivos = {(a.linha, a.coluna): a.motivo for a in resultado.alteracoes}
    assert motivos[(4, None)] == "linha vazia removida"
    assert "total" in motivos[(7, None)]
    assert motivos[(6, None)] == "cópia da linha 2 removida"
    assert "vazio disfarçado" in motivos[(3, "Valor")]
    assert "erro do Excel" in motivos[(5, "Valor")]


def test_alteracao_de_celula_guarda_antes_e_depois(bronze):
    resultado = tratar(_baguncada(bronze))
    espaco = next(a for a in resultado.alteracoes if a.linha == 2 and a.coluna == "Cliente")
    assert (espaco.antes, espaco.depois) == ("Ana ", "Ana")


def test_nomes_de_coluna_sem_espaco_e_sem_repeticao_ficam_registrados(bronze):
    resultado = tratar(_baguncada(bronze))
    nomes = [(a.antes, a.depois) for a in resultado.alteracoes if a.linha is None]
    assert (" Cliente ", "Cliente") in nomes
    assert ("Valor ", "Valor (2)") in nomes


@pytest.mark.parametrize(
    ("opcao", "conferir"),
    [
        ("remover_linhas_vazias", lambda r: 4 in list(r.dados["_linha_origem"])),
        ("remover_linhas_de_total", lambda r: 7 in list(r.dados["_linha_origem"])),
        ("tirar_espacos", lambda r: " Cliente " in r.dados.columns),
        ("limpar_vazios_disfarcados", lambda r: "N/A" in list(r.dados["Valor"])),
        ("limpar_erros_do_excel", lambda r: "#REF!" in list(r.dados["Valor"])),
        ("converter_tipos", lambda r: r.dados["Valor"].iloc[0] == "R$ 100,00"),
        ("remover_linhas_duplicadas", lambda r: 6 in list(r.dados["_linha_origem"])),
    ],
)
def test_cada_correcao_pode_ser_desligada(bronze, opcao, conferir):
    resultado = tratar(_baguncada(bronze), Opcoes(**{opcao: False}))
    assert conferir(resultado)


def test_outliers_so_sao_limpos_se_a_pessoa_pedir(bronze):
    valores = [[v] for v in (100.0, 120.0, 95.0, 110.0, 130.0, 105.0,
                             90.0, 115.0, 125.0, 140.0, 98.0, 999999.0)]
    padrao = tratar(bronze(["Valor"], valores))
    assert padrao.dados["Valor"].iloc[-1] == 999999.0  # padrão: só avisa, não mexe

    limpo = tratar(bronze(["Valor"], valores), Opcoes(limpar_outliers=True))
    assert pd.isna(limpo.dados["Valor"].iloc[-1])
    [alteracao] = [a for a in limpo.alteracoes if "outlier" in a.motivo]
    assert (alteracao.linha, alteracao.antes) == (13, 999999.0)


def test_tratamento_nunca_altera_a_bronze(bronze):
    dados = _baguncada(bronze)
    copia = dados.copy()
    tratar(dados, Opcoes(limpar_outliers=True))
    pd.testing.assert_frame_equal(dados, copia)


def test_linha_removida_fica_registrada_de_um_jeito_legivel(bronze):
    """O resumo da linha vai para a tela e para a aba "Alterações" do Excel."""
    from datetime import datetime

    dados = bronze(["NF", "Data", "Valor"], [[45039.0, datetime(2026, 1, 24), 10.5],
                                             [45039.0, datetime(2026, 1, 24), 10.5]])
    [copia] = [a for a in tratar(dados).alteracoes if a.coluna is None]
    assert copia.antes == "45039 | 24/01/2026 | 10,50"

