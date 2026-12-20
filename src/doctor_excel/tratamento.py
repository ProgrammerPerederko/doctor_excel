"""Tratamento: da camada bronze para a silver.

A bronze guarda o dado exatamente como veio. A silver é a versão tratada:
cada coluna no tipo certo (número, data ou texto) e nada escondido. Toda
mudança vira uma Alteracao, com a linha do Excel, o valor antigo, o novo e
o motivo, para a pessoa conferir (e desconfiar) do que foi feito.

A bronze nunca é alterada: o tratamento sempre trabalha numa cópia.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import pandas as pd

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM
from doctor_excel.tipos import interpretar_data, interpretar_numero

# Mesma régua da qualidade: a coluna é de um tipo quando 80% dos valores preenchidos são dele.
PROPORCAO_DO_TIPO = 0.8


class TipoColuna(StrEnum):
    NUMERO = "numero"
    DATA = "data"
    TEXTO = "texto"


@dataclass(frozen=True)
class Alteracao:
    linha: int | None    # linha do Excel original; None quando é o cabeçalho
    coluna: str | None   # None quando a alteração é na linha inteira
    antes: object
    depois: object       # None quando o valor virou vazio
    motivo: str


# ---------- leitura de um valor ----------

def _como_numero(valor: object) -> float | None:
    # bool herda de int (True == 1), então é excluído de propósito
    if isinstance(valor, int | float) and not isinstance(valor, bool):
        return float(valor)
    if isinstance(valor, str):
        return interpretar_numero(valor)
    return None


def _como_data(valor: object) -> pd.Timestamp | None:
    if isinstance(valor, date):  # datetime e pd.Timestamp herdam de date
        return pd.Timestamp(valor)
    if isinstance(valor, str):
        convertida = interpretar_data(valor)
        return pd.Timestamp(convertida) if convertida else None
    return None


# ---------- tipo da coluna ----------

def inferir_tipo(serie: pd.Series) -> TipoColuna:
    preenchidos = serie.dropna()
    if preenchidos.empty:
        return TipoColuna.TEXTO
    if preenchidos.map(lambda v: _como_numero(v) is not None).mean() >= PROPORCAO_DO_TIPO:
        return TipoColuna.NUMERO
    if preenchidos.map(lambda v: _como_data(v) is not None).mean() >= PROPORCAO_DO_TIPO:
        return TipoColuna.DATA
    return TipoColuna.TEXTO


# tipo -> (função que converte, motivo quando converte, motivo quando falha, dtype)
_CONVERSORES = {
    TipoColuna.NUMERO: (_como_numero, "número em texto convertido",
                        "não é número: virou vazio", "float64"),
    TipoColuna.DATA: (_como_data, "data em texto convertida",
                      "não é data: virou vazio", "datetime64[ns]"),
}


def converter_tipos(
    dados: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, TipoColuna], list[Alteracao]]:
    """Converte cada coluna para o tipo inferido e registra cada célula que mudou.

    - Número ou data que já veio no tipo certo do Excel: fica como está, sem registro.
    - Número ou data em texto ("R$ 10,00", "15/01/2026"): é convertido e registrado.
    - Valor que não converte ("dez" numa coluna de números): vira vazio e é registrado.
    """
    nomes = [n for n in dados.columns if n != COLUNA_LINHA_ORIGEM]
    if len(nomes) != len(set(nomes)):
        raise ValueError("A conversão de tipos precisa de nomes de coluna únicos")

    convertidos = dados.copy()
    tipos: dict[str, TipoColuna] = {}
    alteracoes: list[Alteracao] = []
    for nome in nomes:
        tipo = inferir_tipo(dados[nome])
        tipos[nome] = tipo
        if tipo is TipoColuna.TEXTO:
            continue
        converter, motivo_convertido, motivo_falha, dtype = _CONVERSORES[tipo]
        novos = []
        for linha, valor in zip(dados[COLUNA_LINHA_ORIGEM], dados[nome], strict=True):
            if pd.isna(valor):
                novos.append(None)
                continue
            novo = converter(valor)
            if novo is None:
                alteracoes.append(Alteracao(int(linha), nome, valor, None, motivo_falha))
            elif isinstance(valor, str):
                alteracoes.append(Alteracao(int(linha), nome, valor, novo, motivo_convertido))
            novos.append(novo)
        convertidos[nome] = pd.Series(novos, index=dados.index, dtype=dtype)
    return convertidos, tipos, alteracoes
