from datetime import datetime

import pytest

from doctor_excel.tipos import (
    formato_da_data,
    interpretar_data,
    interpretar_numero,
    parece_data,
    parece_valor,
)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("980", 980.0),
        ("R$ 1.234,56", 1234.56),     # padrão brasileiro com moeda
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),        # padrão americano
        ("12,5", 12.5),               # vírgula decimal
        ("3.5", 3.5),
        ("1.234", 1234.0),            # ponto com grupos de 3 = milhar (padrão BR)
        ("2.500.000", 2500000.0),
        ("-42", -42.0),
        ("(150,00)", -150.0),         # negativo entre parênteses, comum em relatório contábil
        ("R$ -1.000,00", -1000.0),
        ("15%", 15.0),
        ("  7  ", 7.0),
        ("R$\xa0100,00", 100.0),      # espaço "invisível" que o Excel costuma colar
    ],
)
def test_interpreta_numeros_em_texto(texto, esperado):
    assert interpretar_numero(texto) == pytest.approx(esperado)


@pytest.mark.parametrize("texto", ["dez", "Valor (R$)", "", "1.2.3,4,5", "R$", "12a", "--5"])
def test_texto_que_nao_e_numero_devolve_none(texto):
    assert interpretar_numero(texto) is None


@pytest.mark.parametrize(
    "texto", ["05/01/2026", "5/1/26", "05-01-2026", "2026-01-05", "05/01/2026 14:30"]
)
def test_reconhece_datas(texto):
    assert parece_data(texto)


@pytest.mark.parametrize("texto", ["Data", "32/01/2026", "05/13/2026", "1/2", "2026"])
def test_nao_confunde_texto_com_data(texto):
    assert not parece_data(texto)


def test_parece_valor_cobre_numeros_e_datas():
    assert parece_valor("R$ 10,00")
    assert parece_valor("05/01/2026")
    assert not parece_valor("Cliente")


@pytest.mark.parametrize(
    ("texto", "formato"),
    [
        ("05/01/2026", "DD/MM/AAAA"),
        ("5/1/26", "DD/MM/AA"),
        ("05-01-2026", "DD-MM-AAAA"),
        ("03.03.2026", "DD.MM.AAAA"),
        ("2026-01-05", "AAAA-MM-DD"),
        ("05/01/2026 14:30", "DD/MM/AAAA HH:MM"),
        ("ontem", None),
    ],
)
def test_identifica_o_formato_da_data(texto, formato):
    assert formato_da_data(texto) == formato


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("05/01/2026", datetime(2026, 1, 5)),
        ("5/1/26", datetime(2026, 1, 5)),
        ("2026-01-05", datetime(2026, 1, 5)),
        ("03.03.2026", datetime(2026, 3, 3)),
        ("05/01/2026 14:30", datetime(2026, 1, 5, 14, 30)),
    ],
)
def test_interpreta_datas_em_texto(texto, esperado):
    assert interpretar_data(texto) == esperado


def test_texto_que_nao_e_data_devolve_none():
    assert interpretar_data("ontem") is None
