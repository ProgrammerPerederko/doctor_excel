"""Persistência: guarda bronze, diagnóstico e silver num banco SQLite.

O formato das tabelas está documentado em sql/schema.sql. Este módulo só
traduz entre os objetos do projeto (DataFrame, Problema, Alteracao) e as
linhas do banco.

Cada função recebe a conexão em vez de abrir a sua própria: quem chama
decide onde fica o banco (um arquivo em produção, ":memory:" nos testes) e
quando confirmar (commit) ou desfazer (rollback).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files

import pandas as pd

from doctor_excel.banco import e_postgres
from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, PlanilhaBruta, ler_planilha
from doctor_excel.qualidade import Dimensao, Gravidade, Problema, diagnosticar
from doctor_excel.tratamento import (
    Alteracao,
    Opcoes,
    ResultadoTratamento,
    TipoColuna,
    tratar,
)

_MARCA_DE_DATA = "$data"
_DTYPE_POR_TIPO = {TipoColuna.NUMERO: "float64", TipoColuna.DATA: "datetime64[ns]"}


# ---------- valores <-> JSON ----------

def _para_json(valor: object) -> object:
    """JSON não tem data nem NaN: data vira {"$data": "..."} e vazio vira null."""
    if valor is None or valor is pd.NaT:
        return None
    if isinstance(valor, float) and math.isnan(valor):
        return None
    if isinstance(valor, date):  # datetime e pd.Timestamp herdam de date
        return {_MARCA_DE_DATA: pd.Timestamp(valor).isoformat()}
    if hasattr(valor, "item"):  # números do numpy (np.int64, np.float64)
        return _para_json(valor.item())
    return valor


def _de_json(valor: object) -> object:
    if isinstance(valor, dict) and _MARCA_DE_DATA in valor:
        return pd.Timestamp(valor[_MARCA_DE_DATA]).to_pydatetime()
    return valor


def _codificar(valor: object) -> str:
    return json.dumps(_para_json(valor), ensure_ascii=False)


def _codificar_lista(valores) -> str:
    return json.dumps([_para_json(v) for v in valores], ensure_ascii=False)


def _decodificar_lista(texto: str) -> list:
    return [_de_json(v) for v in json.loads(texto)]


# ---------- banco ----------

# Colunas acrescentadas depois que a tabela já existia. O CREATE TABLE IF NOT EXISTS
# não mexe numa tabela que já existe, então um banco antigo ganha a coluna aqui.
_COLUNAS_NOVAS = (
    ("usuarios", "email_confirmado_em", "TEXT"),
    ("usuarios", "termos_versao", "TEXT"),
    ("usuarios", "termos_aceitos_em", "TEXT"),
    ("arquivos", "tamanho_bytes", "INTEGER NOT NULL DEFAULT 0"),
)

# Teto para as planilhas guardadas (camadas bronze e silver). Passou, as mais antigas
# saem primeiro. 150 MB de dados deixam folga nos 500 MB do Supabase grátis, que ainda
# guardam índices, contas e histórico.
ESPACO_MAXIMO_BYTES = int(os.environ.get("DOCTOR_EXCEL_ESPACO_MB", "150")) * 1024 * 1024


def criar_banco(conexao: sqlite3.Connection) -> None:
    """Cria as tabelas, se ainda não existirem. Pode ser chamado mais de uma vez."""
    if e_postgres(conexao):
        script = files("doctor_excel").joinpath("sql/schema_postgres.sql").read_text("utf-8")
        conexao.executescript(script)
        for tabela, coluna, tipo in _COLUNAS_NOVAS:
            conexao.execute(f"ALTER TABLE {tabela} ADD COLUMN IF NOT EXISTS {coluna} {tipo}")
        return
    conexao.executescript(files("doctor_excel").joinpath("sql/schema.sql").read_text("utf-8"))
    for tabela, coluna, tipo in _COLUNAS_NOVAS:
        existentes = {linha[1] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}
        if coluna not in existentes:
            conexao.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
    conexao.execute("PRAGMA foreign_keys = ON")


def apagar_antigos(conexao: sqlite3.Connection, dias: int) -> int:
    """Apaga os arquivos enviados há mais de `dias` dias. Devolve quantos apagou.

    O ON DELETE CASCADE do schema leva junto tudo o que veio de cada arquivo: bronze,
    diagnóstico, tratamentos, silver e alterações. A data é gravada sempre em UTC e no
    mesmo formato ISO, então comparar como texto dá a mesma ordem que comparar datas
    (e ainda usa o índice).
    """
    limite = (datetime.now(UTC) - timedelta(days=dias)).isoformat()
    with conexao:
        cursor = conexao.execute("DELETE FROM arquivos WHERE ingerido_em < ?", (limite,))
    return cursor.rowcount


def salvar_arquivo(conexao: sqlite3.Connection, planilha: PlanilhaBruta) -> int:
    """Guarda o arquivo e a camada bronze. Devolve o id do arquivo."""
    dados = planilha.dados
    colunas = [n for n in dados.columns if n != COLUNA_LINHA_ORIGEM]
    cursor = conexao.execute(
        "INSERT INTO arquivos (hash_sha256, nome, linha_cabecalho, ingerido_em, colunas) "
        "VALUES (?, ?, ?, ?, ?) RETURNING id",
        (planilha.hash_sha256, planilha.arquivo, planilha.linha_cabecalho,
         planilha.ingerido_em.isoformat(), json.dumps(colunas, ensure_ascii=False)))
    (arquivo_id,) = cursor.fetchone()
    posicoes = [i for i, n in enumerate(dados.columns) if n != COLUNA_LINHA_ORIGEM]
    linhas = [(arquivo_id, int(linha[COLUNA_LINHA_ORIGEM]), _codificar_lista(linha.iloc[posicoes]))
              for _, linha in dados.iterrows()]
    conexao.executemany(
        "INSERT INTO linhas_bronze (arquivo_id, linha_origem, valores) VALUES (?, ?, ?)", linhas)
    _somar_tamanho(conexao, arquivo_id, sum(len(valores) for _, _, valores in linhas))
    return arquivo_id


def _somar_tamanho(conexao: sqlite3.Connection, arquivo_id: int, bytes_: int) -> None:
    conexao.execute("UPDATE arquivos SET tamanho_bytes = tamanho_bytes + ? WHERE id = ?",
                    (bytes_, arquivo_id))


def espaco_usado(conexao: sqlite3.Connection) -> int:
    """Quanto as planilhas guardadas ocupam, em bytes de dados."""
    (total,) = conexao.execute("SELECT COALESCE(SUM(tamanho_bytes), 0) FROM arquivos").fetchone()
    return int(total)


def respeitar_teto(conexao: sqlite3.Connection, manter: int) -> int:
    """Apaga as planilhas mais antigas até caber no teto. A planilha `manter` (a que
    acabou de chegar) nunca sai. Devolve quantas foram apagadas."""
    apagadas = 0
    while espaco_usado(conexao) > ESPACO_MAXIMO_BYTES:
        linha = conexao.execute(
            "SELECT id FROM arquivos WHERE id <> ? ORDER BY ingerido_em, id LIMIT 1",
            (manter,)).fetchone()
        if linha is None:
            break
        conexao.execute("DELETE FROM arquivos WHERE id = ?", linha)
        apagadas += 1
    return apagadas


def carregar_bronze(conexao: sqlite3.Connection, arquivo_id: int) -> pd.DataFrame:
    (colunas,) = conexao.execute(
        "SELECT colunas FROM arquivos WHERE id = ?", (arquivo_id,)).fetchone()
    linhas = conexao.execute(
        "SELECT linha_origem, valores FROM linhas_bronze WHERE arquivo_id = ? "
        "ORDER BY linha_origem", (arquivo_id,)).fetchall()
    dados = pd.DataFrame([_decodificar_lista(v) for _, v in linhas],
                         columns=json.loads(colunas), dtype=object)
    dados[COLUNA_LINHA_ORIGEM] = [linha for linha, _ in linhas]
    return dados


def salvar_problemas(conexao: sqlite3.Connection, arquivo_id: int,
                     problemas: list[Problema]) -> None:
    conexao.executemany(
        "INSERT INTO problemas (arquivo_id, codigo, descricao, dimensao, gravidade, coluna, "
        "linhas) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ((arquivo_id, p.codigo, p.descricao, p.dimensao.value, p.gravidade.value, p.coluna,
          json.dumps(list(p.linhas))) for p in problemas))


def carregar_problemas(conexao: sqlite3.Connection, arquivo_id: int) -> list[Problema]:
    linhas = conexao.execute(
        "SELECT codigo, descricao, dimensao, gravidade, coluna, linhas FROM problemas "
        "WHERE arquivo_id = ? ORDER BY id", (arquivo_id,)).fetchall()
    return [Problema(codigo, descricao, Dimensao(dimensao), Gravidade(gravidade), coluna,
                     tuple(json.loads(numeros)))
            for codigo, descricao, dimensao, gravidade, coluna, numeros in linhas]


def opcoes_em_json(opcoes: Opcoes) -> str:
    """Sempre na mesma ordem de chaves, para o mesmo conjunto de opções dar o mesmo texto."""
    return json.dumps(asdict(opcoes), sort_keys=True)


def salvar_tratamento(conexao: sqlite3.Connection, arquivo_id: int, opcoes: Opcoes,
                      resultado: ResultadoTratamento) -> int:
    """Guarda a silver e o registro de alterações. Devolve o id do tratamento."""
    dados = resultado.dados
    colunas = [{"nome": n, "tipo": resultado.tipos[n].value}
               for n in dados.columns if n != COLUNA_LINHA_ORIGEM]
    cursor = conexao.execute(
        "INSERT INTO tratamentos (arquivo_id, opcoes, colunas) VALUES (?, ?, ?) RETURNING id",
        (arquivo_id, opcoes_em_json(opcoes), json.dumps(colunas, ensure_ascii=False)))
    (tratamento_id,) = cursor.fetchone()
    nomes = [c["nome"] for c in colunas]
    silver = [(tratamento_id, posicao, int(linha[COLUNA_LINHA_ORIGEM]),
               _codificar_lista(linha[nomes]))
              for posicao, (_, linha) in enumerate(dados.iterrows())]
    conexao.executemany(
        "INSERT INTO linhas_silver (tratamento_id, posicao, linha_origem, valores) "
        "VALUES (?, ?, ?, ?)", silver)
    alteracoes = [(tratamento_id, a.linha, a.coluna, _codificar(a.antes), _codificar(a.depois),
                   a.motivo) for a in resultado.alteracoes]
    conexao.executemany(
        "INSERT INTO alteracoes (tratamento_id, linha, coluna, antes, depois, motivo) "
        "VALUES (?, ?, ?, ?, ?, ?)", alteracoes)
    _somar_tamanho(conexao, arquivo_id,
                   sum(len(linha[3]) for linha in silver)
                   + sum(len(str(a[3])) + len(str(a[4])) + len(a[5]) for a in alteracoes))
    return tratamento_id


def carregar_tratamento(conexao: sqlite3.Connection, tratamento_id: int) -> ResultadoTratamento:
    (colunas_json,) = conexao.execute(
        "SELECT colunas FROM tratamentos WHERE id = ?", (tratamento_id,)).fetchone()
    colunas = json.loads(colunas_json)
    linhas = conexao.execute(
        "SELECT linha_origem, valores FROM linhas_silver WHERE tratamento_id = ? "
        "ORDER BY posicao", (tratamento_id,)).fetchall()
    tipos = {c["nome"]: TipoColuna(c["tipo"]) for c in colunas}
    valores = [_decodificar_lista(v) for _, v in linhas]
    dados = pd.DataFrame(valores, columns=list(tipos), dtype=object)
    for nome, tipo in tipos.items():
        if tipo in _DTYPE_POR_TIPO:
            dados[nome] = dados[nome].astype(_DTYPE_POR_TIPO[tipo])
    dados[COLUNA_LINHA_ORIGEM] = [linha for linha, _ in linhas]

    alteracoes = [
        Alteracao(linha, coluna, _de_json(json.loads(antes)), _de_json(json.loads(depois)),
                  motivo)
        for linha, coluna, antes, depois, motivo in conexao.execute(
            "SELECT linha, coluna, antes, depois, motivo FROM alteracoes "
            "WHERE tratamento_id = ? ORDER BY id", (tratamento_id,))]
    return ResultadoTratamento(dados, tipos, alteracoes)


# ---------- processamento idempotente ----------

@dataclass
class Processamento:
    arquivo_id: int
    tratamento_id: int
    problemas: list[Problema]
    tratamento: ResultadoTratamento
    reaproveitado: bool  # True quando nada precisou ser calculado de novo


def _buscar_id(conexao: sqlite3.Connection, sql: str, parametros: tuple) -> int | None:
    linha = conexao.execute(sql, parametros).fetchone()
    return linha[0] if linha else None


def processar(conexao: sqlite3.Connection, conteudo: bytes, nome_arquivo: str,
              opcoes: Opcoes | None = None) -> Processamento:
    """Lê, diagnostica, trata e guarda, sem nunca processar a mesma coisa duas vezes.

    - O arquivo é identificado pelo hash SHA-256 do conteúdo, calculado ANTES de
      ler a planilha: se o hash já está no banco, nem lê o arquivo de novo.
    - O tratamento é identificado por arquivo + opções: tratar o mesmo arquivo
      com outras opções é um processamento novo.
    - Tudo roda numa transação (`with conexao`): se algo der erro no meio,
      nada fica salvo pela metade.
    """
    opcoes = opcoes or Opcoes()
    hash_sha256 = hashlib.sha256(conteudo).hexdigest()
    with conexao:
        arquivo_id = _buscar_id(conexao, "SELECT id FROM arquivos WHERE hash_sha256 = ?",
                                (hash_sha256,))
        arquivo_novo = arquivo_id is None
        if arquivo_novo:
            planilha = ler_planilha(conteudo, nome_arquivo)
            arquivo_id = salvar_arquivo(conexao, planilha)
            salvar_problemas(conexao, arquivo_id, diagnosticar(planilha.dados))

        tratamento_id = _buscar_id(
            conexao, "SELECT id FROM tratamentos WHERE arquivo_id = ? AND opcoes = ?",
            (arquivo_id, opcoes_em_json(opcoes)))
        tratamento_novo = tratamento_id is None
        if tratamento_novo:
            resultado = tratar(carregar_bronze(conexao, arquivo_id), opcoes)
            tratamento_id = salvar_tratamento(conexao, arquivo_id, opcoes, resultado)

        if arquivo_novo or tratamento_novo:
            respeitar_teto(conexao, manter=arquivo_id)

    return Processamento(
        arquivo_id=arquivo_id,
        tratamento_id=tratamento_id,
        problemas=carregar_problemas(conexao, arquivo_id),
        tratamento=carregar_tratamento(conexao, tratamento_id),
        reaproveitado=not (arquivo_novo or tratamento_novo),
    )
