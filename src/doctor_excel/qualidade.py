"""Qualidade de dados — diagnóstico estrutural.

Olha a camada bronze e aponta os problemas, SEM alterar nada. Corrigir é
trabalho do tratamento (Fase 3); aqui a gente só mede e explica.

Cada problema é classificado numa dimensão de qualidade de dados, que é
a linguagem usada na área para dizer "qual é o tipo de defeito":
completude (falta dado), unicidade (dado repetido), validade (formato
errado), consistência (o mesmo dado escrito de jeitos diferentes) e
acurácia (valor suspeito de estar errado).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

import pandas as pd

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, PREFIXO_COLUNA_SEM_NOME


class Dimensao(StrEnum):
    COMPLETUDE = "completude"
    UNICIDADE = "unicidade"
    VALIDADE = "validade"
    CONSISTENCIA = "consistencia"
    ACURACIA = "acuracia"


class Gravidade(StrEnum):
    ALTA = "alta"    # distorce o resultado de qualquer análise
    MEDIA = "media"  # atrapalha, mas o dado continua aproveitável
    BAIXA = "baixa"  # cosmético ou fácil de ignorar


@dataclass(frozen=True)
class Problema:
    codigo: str
    descricao: str
    dimensao: Dimensao
    gravidade: Gravidade
    coluna: str | None = None
    linhas: tuple[int, ...] = ()  # números de linha do Excel original


class Verificacao(ABC):
    """Contrato que toda verificação segue. Para criar uma nova, basta
    herdar desta classe e colocar a instância em VERIFICACOES."""

    @abstractmethod
    def verificar(self, dados: pd.DataFrame) -> list[Problema]: ...


# ---------- funções de apoio ----------

def _colunas_de_dados(dados: pd.DataFrame) -> list[tuple[str, pd.Series]]:
    """Pares (nome, coluna) sem a coluna de controle.

    Usamos a posição (iloc) e não o nome porque a planilha pode ter duas
    colunas com o mesmo nome; aí dados["Valor"] devolveria as duas juntas.
    """
    return [
        (nome, dados.iloc[:, posicao])
        for posicao, nome in enumerate(dados.columns)
        if nome != COLUNA_LINHA_ORIGEM
    ]


def _linhas_origem(dados: pd.DataFrame, mascara: pd.Series) -> tuple[int, ...]:
    return tuple(int(n) for n in dados.loc[mascara, COLUNA_LINHA_ORIGEM])


def _normalizar(nome: str) -> str:
    return nome.strip().lower()


def _so_dados(dados: pd.DataFrame) -> pd.DataFrame:
    return dados.drop(columns=COLUNA_LINHA_ORIGEM)


# ---------- verificações ----------

class LinhasVazias(Verificacao):
    def verificar(self, dados):
        mascara = _so_dados(dados).isna().all(axis=1)
        if not mascara.any():
            return []
        return [Problema("linha_vazia", f"{mascara.sum()} linha(s) totalmente vazia(s)",
                         Dimensao.COMPLETUDE, Gravidade.BAIXA,
                         linhas=_linhas_origem(dados, mascara))]


class ColunasVazias(Verificacao):
    def verificar(self, dados):
        return [Problema("coluna_vazia", "Coluna sem nenhum valor",
                         Dimensao.COMPLETUDE, Gravidade.BAIXA, coluna=nome)
                for nome, serie in _colunas_de_dados(dados) if serie.isna().all()]


class ColunasSemNome(Verificacao):
    def verificar(self, dados):
        return [Problema("coluna_sem_nome", "Coluna tem dados, mas o cabeçalho está vazio",
                         Dimensao.VALIDADE, Gravidade.MEDIA, coluna=nome)
                for nome, serie in _colunas_de_dados(dados)
                if nome.startswith(PREFIXO_COLUNA_SEM_NOME) and serie.notna().any()]


class NomesRepetidos(Verificacao):
    """'Valor' e 'valor ' são o mesmo nome para uma pessoa, mas não para o computador."""

    def verificar(self, dados):
        colunas = _colunas_de_dados(dados)
        contagem = Counter(_normalizar(nome) for nome, _ in colunas)
        return [Problema("nome_repetido", "Outra coluna tem o mesmo nome",
                         Dimensao.CONSISTENCIA, Gravidade.ALTA, coluna=nome)
                for nome, _ in colunas if contagem[_normalizar(nome)] > 1]


class ColunasDuplicadas(Verificacao):
    """Mesmo conteúdo em duas colunas, comum quando juntam planilhas no copia e cola."""

    def verificar(self, dados):
        problemas = []
        ja_vistas: dict[tuple, str] = {}
        for nome, serie in _colunas_de_dados(dados):
            if serie.isna().all():
                continue  # coluna vazia já tem a sua própria verificação
            conteudo = tuple(serie.astype(str))
            if conteudo in ja_vistas:
                problemas.append(Problema(
                    "coluna_duplicada", f"Mesmo conteúdo da coluna '{ja_vistas[conteudo]}'",
                    Dimensao.UNICIDADE, Gravidade.MEDIA, coluna=nome))
            else:
                ja_vistas[conteudo] = nome
        return problemas


class LinhasDuplicadas(Verificacao):
    """Linha repetida soma duas vezes no total: por isso é gravidade alta."""

    def verificar(self, dados):
        so_dados = _so_dados(dados)
        preenchidas = so_dados.notna().any(axis=1)  # linha vazia não conta como duplicada
        mascara = so_dados.duplicated(keep="first") & preenchidas
        if not mascara.any():
            return []
        return [Problema("linha_duplicada", f"{mascara.sum()} linha(s) repetida(s)",
                         Dimensao.UNICIDADE, Gravidade.ALTA,
                         linhas=_linhas_origem(dados, mascara))]


VERIFICACOES: list[Verificacao] = [
    LinhasVazias(), ColunasVazias(), ColunasSemNome(),
    NomesRepetidos(), ColunasDuplicadas(), LinhasDuplicadas(),
]

_ORDEM = {Gravidade.ALTA: 0, Gravidade.MEDIA: 1, Gravidade.BAIXA: 2}


def diagnosticar(dados: pd.DataFrame,
                 verificacoes: list[Verificacao] | None = None) -> list[Problema]:
    """Roda as verificações e devolve os problemas, do mais grave para o mais leve."""
    verificacoes = VERIFICACOES if verificacoes is None else verificacoes
    problemas = [p for v in verificacoes for p in v.verificar(dados)]
    return sorted(problemas, key=lambda p: _ORDEM[p.gravidade])
