"""Indicadores: a camada gold, com os KPIs calculados a partir da silver.

Cada indicador explica a si mesmo: além do valor, traz o que mede, a
fórmula e as colunas usadas. Assim o número nunca aparece sozinho, sem
dizer de onde veio.

O relatório junta:
- os KPIs gerais, que valem para qualquer planilha (registros, total,
  média, evolução por mês, ranking por categoria);
- os KPIs da área identificada (logística, vendas), nos próximos PRs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from doctor_excel.areas import AreaIdentificada, identificar_area
from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM
from doctor_excel.papeis import Papel, reconhecer_papeis
from doctor_excel.tratamento import ResultadoTratamento, TipoColuna

GERAL = "geral"
TAMANHO_DO_RANKING = 10
# Categoria com "poucas opções": até 20 valores diferentes, e com repetição
# (se quase toda linha tem um valor diferente, como o nome do cliente numa
# planilha pequena, um ranking não diz nada).
MAXIMO_DE_OPCOES = 20
MAXIMO_PROPORCAO_DE_UNICOS = 0.8

_UNIDADE_POR_PAPEL = {Papel.VALOR: "R$", Papel.FRETE: "R$", Papel.PRECO_UNITARIO: "R$",
                      Papel.PESO: "kg"}
_IDENTIFICADORES = {Papel.PEDIDO, Papel.NOTA_FISCAL}  # número que não faz sentido somar
_PREFERENCIA_DE_DATA = (Papel.DATA_PEDIDO, Papel.DATA_EXPEDICAO, Papel.DATA_ENTREGA, Papel.DATA)


@dataclass(frozen=True)
class Indicador:
    nome: str
    area: str
    valor: float | int | None   # None quando o indicador é só o detalhamento
    unidade: str
    o_que_mede: str
    formula: str
    colunas: tuple[str, ...]
    detalhe: tuple[tuple[str, float | int], ...] = ()  # (rótulo, valor): por mês, ranking


@dataclass
class Relatorio:
    area: AreaIdentificada | None
    papeis: dict[str, Papel]
    indicadores: list[Indicador] = field(default_factory=list)


class Contexto:
    """Os dados tratados mais o que já se sabe sobre cada coluna."""

    def __init__(self, resultado: ResultadoTratamento):
        self.dados = resultado.dados.drop(columns=COLUNA_LINHA_ORIGEM)
        self.tipos = resultado.tipos
        self.papeis = reconhecer_papeis(resultado.tipos)

    def coluna(self, papel: Papel) -> str | None:
        """A primeira coluna com esse papel."""
        return next((nome for nome, p in self.papeis.items() if p is papel), None)

    def colunas_do_tipo(self, tipo: TipoColuna) -> list[str]:
        return [nome for nome, t in self.tipos.items() if t is tipo]

    def unidade(self, coluna: str) -> str:
        return _UNIDADE_POR_PAPEL.get(self.papeis.get(coluna), "")

    def numero_principal(self) -> str | None:
        """A coluna de valor; sem ela, o primeiro número que não seja um código."""
        if valor := self.coluna(Papel.VALOR):
            return valor
        return next((n for n in self.colunas_do_tipo(TipoColuna.NUMERO)
                     if self.papeis.get(n) not in _IDENTIFICADORES), None)

    def data_principal(self) -> str | None:
        for papel in _PREFERENCIA_DE_DATA:
            if coluna := self.coluna(papel):
                return coluna
        datas = self.colunas_do_tipo(TipoColuna.DATA)
        return datas[0] if datas else None

    def categorias(self) -> list[str]:
        escolhidas = []
        for nome in self.colunas_do_tipo(TipoColuna.TEXTO):
            preenchidos = self.dados[nome].dropna()
            unicos = preenchidos.nunique()
            if (2 <= unicos <= MAXIMO_DE_OPCOES
                    and unicos <= MAXIMO_PROPORCAO_DE_UNICOS * len(preenchidos)):
                escolhidas.append(nome)
        return escolhidas


def _arredondar(valor) -> float | int:
    """Contagem continua inteira; o resto fica com 2 casas decimais."""
    if isinstance(valor, int | np.integer):
        return int(valor)
    return round(float(valor), 2)


def _agrupar(contexto: Contexto, chave: pd.Series, numero: str | None) -> pd.Series:
    """Soma do número por grupo; sem número, conta os registros."""
    if numero:
        return contexto.dados[numero].groupby(chave).sum()
    return contexto.dados.groupby(chave).size()


# ---------- KPIs gerais ----------

def kpis_gerais(contexto: Contexto) -> list[Indicador]:
    indicadores = [Indicador(
        "Registros", GERAL, len(contexto.dados), "registros",
        "Quantas linhas de dados a planilha tem depois do tratamento.",
        "contagem de linhas", ())]

    numero = contexto.numero_principal()
    if numero:
        unidade = contexto.unidade(numero)
        indicadores += [
            Indicador(f"Total de {numero}", GERAL, _arredondar(contexto.dados[numero].sum()),
                      unidade, f"A soma de todos os valores de {numero}.",
                      f"soma({numero})", (numero,)),
            Indicador(f"Média de {numero}", GERAL, _arredondar(contexto.dados[numero].mean()),
                      unidade, f"O valor médio de {numero} por registro.",
                      f"soma({numero}) ÷ registros com {numero} preenchido", (numero,)),
        ]

    nome_da_medida = numero or "Registros"
    data = contexto.data_principal()
    if data:
        mes = contexto.dados[data].dt.to_period("M")
        por_mes = _agrupar(contexto, mes, numero).sort_index()
        indicadores.append(Indicador(
            f"{nome_da_medida} por mês", GERAL, None, contexto.unidade(numero) if numero else "",
            f"Como {numero or 'a quantidade de registros'} evolui mês a mês, "
            f"pela coluna {data}.",
            f"{'soma de ' + numero if numero else 'contagem'} agrupada pelo mês de {data}",
            tuple(c for c in (data, numero) if c),
            tuple((m.strftime("%m/%Y"), _arredondar(v)) for m, v in por_mes.items())))

    for categoria in contexto.categorias():
        ranking = _agrupar(contexto, contexto.dados[categoria], numero)
        ranking = ranking.sort_values(ascending=False).head(TAMANHO_DO_RANKING)
        indicadores.append(Indicador(
            f"{nome_da_medida} por {categoria}", GERAL, None,
            contexto.unidade(numero) if numero else "",
            f"Quais valores de {categoria} concentram mais "
            f"{numero if numero else 'registros'}.",
            f"{'soma de ' + numero if numero else 'contagem'} por {categoria}, do maior "
            f"para o menor (até {TAMANHO_DO_RANKING})",
            tuple(c for c in (categoria, numero) if c),
            tuple((str(k), _arredondar(v)) for k, v in ranking.items())))
    return indicadores


def gerar_relatorio(resultado: ResultadoTratamento) -> Relatorio:
    contexto = Contexto(resultado)
    return Relatorio(
        area=identificar_area(contexto.papeis),
        papeis=contexto.papeis,
        indicadores=kpis_gerais(contexto),
    )
