"""Conexão com o banco: SQLite no desenvolvimento e nos testes, Postgres em produção.

Sem DOCTOR_EXCEL_DATABASE_URL, tudo roda num arquivo SQLite, como sempre. Com ela
(ex.: a URL do Supabase), o site usa Postgres, com um pool de conexões.

O resto do código não precisa saber qual é qual: a ConexaoPostgres imita a parte do
sqlite3.Connection que o projeto usa (execute, executemany, executescript, rowcount,
"with conexao:" como transação). O SQL do projeto é escrito com "?" e funciona nos dois.
"""
from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

SCHEMA = "doctor_excel"
# Erro de chave repetida (e-mail que já tem conta, por exemplo), nos dois bancos.
ERROS_DE_INTEGRIDADE: tuple[type[Exception], ...] = (sqlite3.IntegrityError,)

try:  # o psycopg só é necessário com Postgres
    import psycopg
    from psycopg_pool import ConnectionPool

    ERROS_DE_INTEGRIDADE = (sqlite3.IntegrityError, psycopg.IntegrityError)
except ImportError:  # pragma: no cover - instalação sem o extra de Postgres
    psycopg = None
    ConnectionPool = None


def url_do_postgres() -> str | None:
    return os.environ.get("DOCTOR_EXCEL_DATABASE_URL") or None


def e_postgres(conexao: Any) -> bool:
    return isinstance(conexao, ConexaoPostgres)


# "?" vira "%s", que é o marcador do psycopg. Um "%" de verdade no SQL vira "%%".
_MARCADOR = re.compile(r"\?|%")


def _para_postgres(sql: str) -> str:
    return _MARCADOR.sub(lambda m: "%s" if m.group(0) == "?" else "%%", sql)


def _limpar(valor: Any) -> Any:
    """O Postgres recusa o caractere nulo (\\x00) em texto; o SQLite aceita. Um nome de
    arquivo com \\x00 derrubaria a requisição com erro 500. Ele nunca tem significado
    em texto, então sai."""
    return valor.replace("\x00", "") if isinstance(valor, str) else valor


class ConexaoPostgres:
    """Uma conexão do pool, com a cara de sqlite3.Connection.

    A conexão fica em autocommit: cada comando solto vale na hora. "with conexao:" abre
    uma transação de verdade (e, aninhado, um savepoint): se der erro no meio, nada
    do que foi feito dentro dele fica gravado, igual ao SQLite.
    """

    def __init__(self, conexao: psycopg.Connection):
        self._conexao = conexao
        self._transacoes: list = []

    def execute(self, sql: str, parametros: Sequence[Any] = ()) -> psycopg.Cursor:
        cursor = self._conexao.cursor()
        if sql.lstrip().upper().startswith("PRAGMA"):
            return cursor  # comandos do SQLite (foreign_keys): o Postgres já faz isso
        cursor.execute(_para_postgres(sql), tuple(_limpar(v) for v in parametros))
        return cursor

    def executemany(self, sql: str, linhas: Iterable[Sequence[Any]]) -> psycopg.Cursor:
        cursor = self._conexao.cursor()
        cursor.executemany(_para_postgres(sql), [tuple(_limpar(v) for v in linha)
                                                 for linha in linhas])
        return cursor

    def executescript(self, script: str) -> None:
        # Sem parâmetros, o psycopg manda vários comandos de uma vez.
        self._conexao.execute(script)

    def __enter__(self) -> ConexaoPostgres:
        transacao = self._conexao.transaction()
        transacao.__enter__()
        self._transacoes.append(transacao)
        return self

    def __exit__(self, tipo, erro, rastro) -> bool:
        self._transacoes.pop().__exit__(tipo, erro, rastro)
        return False  # o erro continua subindo, como no sqlite3

    def close(self) -> None:
        """Quem devolve a conexão ao pool é o pool; aqui não há nada a fechar."""


class BancoInacessivel(RuntimeError):
    """O site não conseguiu conectar ao Postgres ao ligar."""


# Cada erro comum do Postgres/Supabase, com o que fazer. A ordem importa: o bloqueio do
# Supabase vem junto com "authentication failures".
_EXPLICACOES = (
    ("ECIRCUITBREAKER",
     "O Supabase bloqueou as conexões por um tempo, depois de várias senhas erradas. "
     "Corrija a senha na DOCTOR_EXCEL_DATABASE_URL e espere uns 15 minutos."),
    ("password authentication failed",
     "A senha do banco na DOCTOR_EXCEL_DATABASE_URL está errada. Confira se ela está entre "
     "o ':' e o '@', sem colchetes nem espaços. Se tiver @ # / : ? %, gere outra só com "
     "letras e números (Supabase: Project Settings > Database > Reset database password)."),
    ("could not translate host name",
     "O endereço do banco na DOCTOR_EXCEL_DATABASE_URL não existe. Copie de novo a URI do "
     "Session pooler (Supabase: Connect)."),
    ("connection refused",
     "O servidor do banco recusou a conexão. Confira o endereço e a porta na "
     "DOCTOR_EXCEL_DATABASE_URL (no Supabase, Session pooler usa a porta 5432)."),
    ("timeout",
     "Não foi possível alcançar o banco. Confira a internet e se a rede não bloqueia a "
     "porta 5432."),
)


def _explicar(mensagem: str) -> str:
    for trecho, explicacao in _EXPLICACOES:
        if trecho.lower() in mensagem.lower():
            return explicacao
    # Erro desconhecido: mostra a primeira linha, sem nenhuma URL (que teria a senha).
    primeira = re.sub(r"postgres(?:ql)?://\S+", "<url do banco>", mensagem.strip().splitlines()[0])
    return f"Não foi possível conectar ao banco: {primeira}"


def verificar_postgres(url: str) -> None:
    """Tenta conectar UMA vez. Se falhar, levanta BancoInacessivel com a explicação.

    Sem isso, o pool tentaria reconectar sem parar com a senha errada: o Supabase bloqueia
    as conexões (ECIRCUITBREAKER) e cada página dá erro 500 depois de 30 segundos."""
    try:
        psycopg.connect(url, connect_timeout=10, autocommit=True).close()
    except psycopg.OperationalError as erro:
        raise BancoInacessivel(_explicar(str(erro))) from None


_pool: ConnectionPool | None = None


def _configurar(conexao: psycopg.Connection) -> None:
    # As tabelas ficam num schema próprio, e não no "public" que o Supabase expõe
    # pela API REST automática.
    conexao.execute(f"SET search_path TO {SCHEMA}")


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if psycopg is None:
            raise RuntimeError("Para usar Postgres, instale o psycopg: pip install -e .[postgres]")
        _pool = ConnectionPool(
            url_do_postgres(), min_size=1, max_size=int(os.environ.get(
                "DOCTOR_EXCEL_CONEXOES", "5")),
            # prepare_threshold=None: o pooler do Supabase (Supavisor) não guarda comandos
            # preparados entre conexões; sem isso, aparecem erros intermitentes.
            kwargs={"autocommit": True, "prepare_threshold": None},
            configure=_configurar, open=True, name="doctor_excel")
    return _pool


@contextmanager
def conexao_postgres() -> Iterator[ConexaoPostgres]:
    with pool().connection() as conexao:
        yield ConexaoPostgres(conexao)


def fechar_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
