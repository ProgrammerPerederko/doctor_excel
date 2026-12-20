"""Persistência em SQLite: bronze, diagnóstico e silver guardados no banco.

Os testes usam banco em memória (":memory:"): é rápido, não deixa arquivo
para trás e cada teste começa com um banco vazio.
"""
import sqlite3
from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from doctor_excel.ingestao import ler_planilha
from doctor_excel.persistencia import (
    carregar_bronze,
    carregar_problemas,
    carregar_tratamento,
    criar_banco,
    salvar_arquivo,
    salvar_problemas,
    salvar_tratamento,
)
from doctor_excel.qualidade import diagnosticar
from doctor_excel.tratamento import Opcoes, tratar

CSV = (
    b"Data;Cliente;Valor\n"
    b"05/01/2026;Ana ;R$ 100,00\n"
    b"06/01/2026;Bia;N/A\n"
    b"05/01/2026;Ana ;R$ 100,00\n"
)


@pytest.fixture
def conexao():
    con = sqlite3.connect(":memory:")
    criar_banco(con)
    yield con
    con.close()


@pytest.fixture
def planilha():
    return ler_planilha(CSV, "vendas.csv")


def test_cria_as_tabelas_documentadas(conexao):
    tabelas = {n for (n,) in conexao.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"arquivos", "linhas_bronze", "problemas", "tratamentos",
            "linhas_silver", "alteracoes"} <= tabelas


def test_criar_o_banco_duas_vezes_nao_da_erro(conexao):
    criar_banco(conexao)  # CREATE TABLE IF NOT EXISTS


def test_bronze_volta_igual_ao_que_foi_salvo(conexao, planilha):
    arquivo_id = salvar_arquivo(conexao, planilha)
    pd.testing.assert_frame_equal(carregar_bronze(conexao, arquivo_id), planilha.dados)


def test_colunas_com_o_mesmo_nome_sobrevivem(conexao, bronze):
    """Por isso cada linha é guardada como lista, e não como {"coluna": valor}."""
    dados = bronze(["Valor", "Valor"], [[1.0, 2.0], [3.0, 4.0]])
    planilha = replace(ler_planilha(CSV, "x.csv"), dados=dados)
    arquivo_id = salvar_arquivo(conexao, planilha)
    pd.testing.assert_frame_equal(carregar_bronze(conexao, arquivo_id), dados)


def test_datas_e_vazios_mantem_o_tipo(conexao, bronze):
    dados = bronze(["Data", "Valor"], [[datetime(2026, 1, 5), None], ["ontem", 10.5]])
    planilha = replace(ler_planilha(CSV, "x.csv"), dados=dados)
    carregado = carregar_bronze(conexao, salvar_arquivo(conexao, planilha))
    assert carregado["Data"].iloc[0] == datetime(2026, 1, 5)
    assert carregado["Valor"].iloc[0] is None
    assert carregado["Valor"].iloc[1] == 10.5


def test_problemas_voltam_iguais(conexao, planilha):
    arquivo_id = salvar_arquivo(conexao, planilha)
    problemas = diagnosticar(planilha.dados)
    salvar_problemas(conexao, arquivo_id, problemas)
    assert carregar_problemas(conexao, arquivo_id) == problemas


def test_tratamento_volta_com_dados_tipos_e_alteracoes(conexao, planilha):
    arquivo_id = salvar_arquivo(conexao, planilha)
    opcoes = Opcoes()
    resultado = tratar(planilha.dados, opcoes)
    tratamento_id = salvar_tratamento(conexao, arquivo_id, opcoes, resultado)

    carregado = carregar_tratamento(conexao, tratamento_id)
    pd.testing.assert_frame_equal(carregado.dados, resultado.dados)
    assert carregado.tipos == resultado.tipos
    assert carregado.alteracoes == resultado.alteracoes
