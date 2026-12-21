"""Histórico de cada conta (issue #91).

Guarda só um RESUMO de cada planilha: nome do arquivo, data, quantas linhas, quantos
problemas por gravidade, a área e os indicadores. Nunca o conteúdo: linhas, valores e
nomes de colunas ficam de fora (LGPD: guardar o mínimo necessário para a finalidade).
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

# Os últimos itens de cada conta. Um histórico infinito guardaria dados sem motivo
# e deixaria o banco crescer sem controle.
MAXIMO_POR_CONTA = 200
# Todo tratamento passa antes pelo diagnóstico. Se o item mais recente da conta é o
# diagnóstico da mesma planilha (mesmo nome, mesmo número de linhas) feito há menos
# disto, o tratamento ocupa o lugar dele: a mesma planilha não vira dois itens.
JANELA_PARA_JUNTAR = timedelta(hours=1)


def _agora() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Resumo:
    tipo: Literal["diagnostico", "tratamento"]
    arquivo: str
    linhas: int
    problemas: dict[str, int]
    area: str | None = None
    indicadores: list[dict] = field(default_factory=list)
    linhas_depois: int | None = None
    total_alteracoes: int | None = None


@dataclass(frozen=True)
class ItemDoHistorico(Resumo):
    id: int = 0
    criado_em: str = ""


def registrar(conexao: sqlite3.Connection, usuario_id: int, resumo: Resumo) -> int:
    agora = _agora()
    arquivo = resumo.arquivo[:255]
    with conexao:
        if resumo.tipo == "tratamento":
            item_id = _diagnostico_para_juntar(conexao, usuario_id, arquivo, resumo.linhas, agora)
            if item_id is not None:
                conexao.execute(
                    "UPDATE historico SET criado_em = ?, tipo = ?, problemas = ?, area = ?, "
                    "indicadores = ?, linhas_depois = ?, total_alteracoes = ? "
                    "WHERE id = ? AND usuario_id = ?",
                    (agora.isoformat(), resumo.tipo, json.dumps(resumo.problemas), resumo.area,
                     json.dumps(resumo.indicadores, ensure_ascii=False), resumo.linhas_depois,
                     resumo.total_alteracoes, item_id, usuario_id))
                return item_id
        cursor = conexao.execute(
            "INSERT INTO historico (usuario_id, criado_em, tipo, arquivo, linhas, problemas, "
            "area, indicadores, linhas_depois, total_alteracoes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (usuario_id, agora.isoformat(), resumo.tipo, arquivo,
             resumo.linhas, json.dumps(resumo.problemas), resumo.area,
             json.dumps(resumo.indicadores, ensure_ascii=False), resumo.linhas_depois,
             resumo.total_alteracoes))
        (item_id,) = cursor.fetchone()
        # Passou do máximo: some o mais antigo.
        conexao.execute(
            "DELETE FROM historico WHERE usuario_id = ? AND id NOT IN ("
            "  SELECT id FROM historico WHERE usuario_id = ? ORDER BY id DESC LIMIT ?)",
            (usuario_id, usuario_id, MAXIMO_POR_CONTA))
    return item_id


def _diagnostico_para_juntar(conexao: sqlite3.Connection, usuario_id: int, arquivo: str,
                             linhas: int, agora: datetime) -> int | None:
    """O id do item mais recente da conta, se ele for o diagnóstico desta planilha."""
    linha = conexao.execute(
        "SELECT id, tipo, arquivo, linhas, criado_em FROM historico WHERE usuario_id = ? "
        "ORDER BY id DESC LIMIT 1", (usuario_id,)).fetchone()
    if linha is None:
        return None
    item_id, tipo, arquivo_do_item, linhas_do_item, criado_em = linha
    recente = datetime.fromisoformat(criado_em) >= agora - JANELA_PARA_JUNTAR
    mesma = arquivo_do_item == arquivo and linhas_do_item == linhas
    return item_id if tipo == "diagnostico" and mesma and recente else None


def listar(conexao: sqlite3.Connection, usuario_id: int) -> list[ItemDoHistorico]:
    """Do mais novo para o mais antigo. Sempre filtrado pelo dono: ninguém vê o de outro."""
    linhas = conexao.execute(
        "SELECT id, criado_em, tipo, arquivo, linhas, problemas, area, indicadores, "
        "linhas_depois, total_alteracoes FROM historico WHERE usuario_id = ? ORDER BY id DESC",
        (usuario_id,)).fetchall()
    return [ItemDoHistorico(
        id=id_, criado_em=criado_em, tipo=tipo, arquivo=arquivo, linhas=linhas,
        problemas=json.loads(problemas), area=area, indicadores=json.loads(indicadores),
        linhas_depois=linhas_depois, total_alteracoes=total_alteracoes,
    ) for (id_, criado_em, tipo, arquivo, linhas, problemas, area, indicadores,
           linhas_depois, total_alteracoes) in linhas]


def apagar_item(conexao: sqlite3.Connection, usuario_id: int, item_id: int) -> bool:
    """O "AND usuario_id = ?" é o que impede apagar o item de outra pessoa trocando o id."""
    with conexao:
        cursor = conexao.execute("DELETE FROM historico WHERE id = ? AND usuario_id = ?",
                                 (item_id, usuario_id))
    return cursor.rowcount == 1


def apagar_tudo(conexao: sqlite3.Connection, usuario_id: int) -> int:
    with conexao:
        cursor = conexao.execute("DELETE FROM historico WHERE usuario_id = ?", (usuario_id,))
    return cursor.rowcount
