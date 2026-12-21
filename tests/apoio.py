"""Banco dos testes: SQLite por padrão, ou Postgres com DOCTOR_EXCEL_TESTE_POSTGRES.

    DOCTOR_EXCEL_TESTE_POSTGRES=postgresql://postgres@127.0.0.1:5432/postgres pytest

roda a suíte inteira contra Postgres (a CI faz os dois). Cada teste começa com o
banco vazio.
"""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

from doctor_excel.banco import SCHEMA, ConexaoPostgres
from doctor_excel.persistencia import criar_banco

URL_POSTGRES = os.environ.get("DOCTOR_EXCEL_TESTE_POSTGRES")


def usando_postgres() -> bool:
    return bool(URL_POSTGRES)


class ConexaoPostgresDeTeste(ConexaoPostgres):
    """Nos testes não há pool: fechar a conexão fecha de verdade."""

    def close(self) -> None:
        self._conexao.close()


def _nova_postgres() -> ConexaoPostgresDeTeste:
    import psycopg

    conexao = psycopg.connect(URL_POSTGRES, autocommit=True, prepare_threshold=None)
    conexao.execute(f"SET search_path TO {SCHEMA}")
    return ConexaoPostgresDeTeste(conexao)


def banco_vazio(pasta: Path) -> Callable[[], sqlite3.Connection]:
    """Zera o banco e devolve uma função que abre conexões novas para ele.

    Várias conexões para o mesmo banco imitam várias requisições (e várias pessoas)."""
    if usando_postgres():
        import psycopg

        with psycopg.connect(URL_POSTGRES, autocommit=True) as conexao:
            conexao.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")

        def abrir() -> sqlite3.Connection:
            conexao = _nova_postgres()
            criar_banco(conexao)
            return conexao
    else:
        caminho = pasta / "teste.sqlite"

        def abrir() -> sqlite3.Connection:
            conexao = sqlite3.connect(caminho, check_same_thread=False)
            criar_banco(conexao)
            return conexao
    return abrir


def dependencia(abrir: Callable[[], sqlite3.Connection]) -> Callable[[], Iterator]:
    """Substituto do obter_conexao da API, usando o banco do teste."""
    def conexao_de_teste():
        conexao = abrir()
        try:
            yield conexao
        finally:
            conexao.close()
    return conexao_de_teste


def colunas(conexao, tabela: str) -> set[str]:
    """As colunas de uma tabela, nos dois bancos."""
    if usando_postgres():
        linhas = conexao.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = ? AND table_name = ?", (SCHEMA, tabela)).fetchall()
        return {nome for (nome,) in linhas}
    return {linha[1] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}


def tabelas(conexao) -> set[str]:
    """As tabelas do banco, nos dois bancos."""
    if usando_postgres():
        linhas = conexao.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = ?", (SCHEMA,)).fetchall()
    else:
        linhas = conexao.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {nome for (nome,) in linhas}
