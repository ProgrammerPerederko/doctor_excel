"""Camada silver: converter cada coluna para o tipo certo, sem esconder nada."""
from datetime import datetime

import pandas as pd

from doctor_excel.tratamento import TipoColuna, converter_tipos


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
