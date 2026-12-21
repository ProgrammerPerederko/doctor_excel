"""Persistência em SQLite: bronze, diagnóstico e silver guardados no banco.

Os testes usam banco em memória (":memory:"): é rápido, não deixa arquivo
para trás e cada teste começa com um banco vazio.
"""
import sqlite3
from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from doctor_excel.ingestao import ErroDeIngestao, ler_planilha
from doctor_excel.persistencia import (
    apagar_antigos,
    carregar_bronze,
    carregar_problemas,
    carregar_tratamento,
    criar_banco,
    processar,
    salvar_arquivo,
    salvar_problemas,
    salvar_tratamento,
)
from doctor_excel.qualidade import diagnosticar
from doctor_excel.tratamento import Opcoes, tratar
from tests.apoio import banco_vazio, colunas, tabelas, usando_postgres

CSV = (
    b"Data;Cliente;Valor\n"
    b"05/01/2026;Ana ;R$ 100,00\n"
    b"06/01/2026;Bia;N/A\n"
    b"05/01/2026;Ana ;R$ 100,00\n"
)


@pytest.fixture
def conexao(tmp_path):
    con = banco_vazio(tmp_path)()
    yield con
    con.close()


@pytest.fixture
def planilha():
    return ler_planilha(CSV, "vendas.csv")


def test_cria_as_tabelas_documentadas(conexao):
    assert {"arquivos", "linhas_bronze", "problemas", "tratamentos",
            "linhas_silver", "alteracoes"} <= tabelas(conexao)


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


# ---------- idempotência (issue #13) ----------

def _contagens(conexao):
    tabelas = ["arquivos", "linhas_bronze", "problemas", "tratamentos",
               "linhas_silver", "alteracoes"]
    return {t: conexao.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tabelas}


def test_enviar_o_mesmo_arquivo_duas_vezes_nao_duplica_nada(conexao):
    primeiro = processar(conexao, CSV, "vendas.csv")
    contagem = _contagens(conexao)
    segundo = processar(conexao, CSV, "vendas.csv")

    assert (segundo.arquivo_id, segundo.tratamento_id) == (
        primeiro.arquivo_id, primeiro.tratamento_id)
    assert not primeiro.reaproveitado and segundo.reaproveitado
    assert _contagens(conexao) == contagem


def test_mesmo_conteudo_com_outro_nome_e_o_mesmo_arquivo(conexao):
    """Quem identifica o arquivo é o hash do conteúdo, não o nome."""
    primeiro = processar(conexao, CSV, "vendas.csv")
    copia = processar(conexao, CSV, "vendas (1).csv")
    assert copia.arquivo_id == primeiro.arquivo_id


def test_mesmo_arquivo_com_outras_opcoes_gera_outro_tratamento(conexao):
    padrao = processar(conexao, CSV, "vendas.csv")
    sem_duplicadas = processar(conexao, CSV, "vendas.csv",
                               Opcoes(remover_linhas_duplicadas=False))
    assert sem_duplicadas.arquivo_id == padrao.arquivo_id
    assert sem_duplicadas.tratamento_id != padrao.tratamento_id
    assert _contagens(conexao)["arquivos"] == 1


def test_arquivo_diferente_e_processado_de_novo(conexao):
    primeiro = processar(conexao, CSV, "vendas.csv")
    outro = processar(conexao, CSV + b"07/01/2026;Caio;R$ 50,00\n", "vendas.csv")
    assert outro.arquivo_id != primeiro.arquivo_id


def test_processamento_devolve_diagnostico_e_tratamento(conexao):
    resultado = processar(conexao, CSV, "vendas.csv")
    assert "linha_duplicada" in [p.codigo for p in resultado.problemas]
    assert len(resultado.tratamento.dados) == 2  # a cópia saiu
    # na segunda vez, o que vem do banco é igual ao que foi calculado
    de_novo = processar(conexao, CSV, "vendas.csv")
    assert de_novo.problemas == resultado.problemas
    pd.testing.assert_frame_equal(de_novo.tratamento.dados, resultado.tratamento.dados)


def test_arquivo_invalido_nao_deixa_nada_salvo(conexao):
    with pytest.raises(ErroDeIngestao):
        processar(conexao, b"isso nao e um excel", "vendas.xlsx")
    assert all(n == 0 for n in _contagens(conexao).values())


# ---------- retenção dos dados (issue #68) ----------

def _envelhecer(conexao, arquivo_id, dias):
    """Faz de conta que o arquivo foi enviado `dias` atrás."""
    from datetime import UTC, timedelta

    quando = datetime.now(UTC) - timedelta(days=dias)
    conexao.execute("UPDATE arquivos SET ingerido_em = ? WHERE id = ?",
                    (quando.isoformat(), arquivo_id))


def test_apaga_o_que_passou_do_prazo_com_tudo_que_veio_dele(conexao):
    antigo = processar(conexao, CSV, "antigo.csv")
    recente = processar(conexao, CSV + b"08/01/2026;Duda;R$ 10,00\n", "recente.csv")
    _envelhecer(conexao, antigo.arquivo_id, dias=8)

    assert apagar_antigos(conexao, dias=7) == 1
    restantes = [i for (i,) in conexao.execute("SELECT id FROM arquivos")]
    assert restantes == [recente.arquivo_id]
    # o ON DELETE CASCADE leva junto bronze, diagnóstico, silver e alterações
    for tabela in ("linhas_bronze", "problemas", "tratamentos"):
        (sobrou,) = conexao.execute(
            f"SELECT COUNT(*) FROM {tabela} WHERE arquivo_id = ?", (antigo.arquivo_id,)).fetchone()
        assert sobrou == 0
    (silver,) = conexao.execute(
        "SELECT COUNT(*) FROM linhas_silver WHERE tratamento_id = ?",
        (antigo.tratamento_id,)).fetchone()
    assert silver == 0


def test_o_que_esta_dentro_do_prazo_fica(conexao):
    feito = processar(conexao, CSV, "vendas.csv")
    _envelhecer(conexao, feito.arquivo_id, dias=6)
    assert apagar_antigos(conexao, dias=7) == 0


@pytest.mark.skipif(usando_postgres(), reason="EXPLAIN QUERY PLAN é do SQLite; com poucas "
                    "linhas, o Postgres prefere varrer a tabela mesmo com o índice")
def test_busca_por_data_usa_indice(conexao):
    plano = " ".join(str(linha) for linha in conexao.execute(
        "EXPLAIN QUERY PLAN DELETE FROM arquivos WHERE ingerido_em < ?", ("x",)))
    assert "idx_arquivos_ingerido_em" in plano


@pytest.mark.skipif(not usando_postgres(), reason="compara com o Postgres da CI")
def test_schemas_do_sqlite_e_do_postgres_tem_as_mesmas_colunas(conexao, tmp_path):
    """Quem acrescentar uma coluna no schema.sql e esquecer o schema_postgres.sql (ou o
    contrário) quebra aqui, e não em produção."""
    sqlite = sqlite3.connect(tmp_path / "comparar.sqlite")
    criar_banco(sqlite)
    nomes = tabelas(conexao)
    assert nomes == {n for (n,) in sqlite.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for tabela in nomes:
        no_sqlite = {linha[1] for linha in sqlite.execute(f"PRAGMA table_info({tabela})")}
        assert colunas(conexao, tabela) == no_sqlite, tabela
    sqlite.close()


def test_nome_com_caractere_nulo_nao_derruba_o_banco(conexao):
    """O Postgres recusa \\x00 em texto; um nome de arquivo malicioso não pode virar erro 500."""
    from doctor_excel.ingestao import ler_planilha

    planilha = ler_planilha(CSV, "vendas\x00.csv")
    arquivo_id = salvar_arquivo(conexao, planilha)
    (nome,) = conexao.execute("SELECT nome FROM arquivos WHERE id = ?", (arquivo_id,)).fetchone()
    if usando_postgres():
        assert nome == "vendas.csv"
