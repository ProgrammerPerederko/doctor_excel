"""Indicadores: a camada gold, com os KPIs calculados a partir da silver.

Cada indicador explica a si mesmo: além do valor, traz o que mede, a
fórmula e as colunas usadas. Assim o número nunca aparece sozinho, sem
dizer de onde veio.

O relatório junta:
- os KPIs gerais, que valem para qualquer planilha (registros, total,
  média, evolução por mês, ranking por categoria);
- os KPIs de cada área (logística, vendas), vindos de um catálogo. Cada
  KPI do catálogo declara as colunas de que precisa (por papel) e só é
  calculado se a planilha tiver todas. Os da área identificada vêm primeiro.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from doctor_excel.areas import Area, AreaIdentificada, identificar_area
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


# ---------- catálogo de KPIs por área ----------

@dataclass(frozen=True)
class Calculo:
    valor: float | int | None
    unidade: str
    detalhe: tuple[tuple[str, float | int], ...] = ()


@dataclass(frozen=True)
class DefinicaoKpi:
    """Um KPI do catálogo. `precisa` lista grupos de papéis: de cada grupo, basta
    uma coluna (ex.: o lead time começa no pedido OU na expedição). No nome,
    "{grupo}" vira o nome da última coluna usada (ex.: "OTD por Transportadora")."""
    nome: str
    area: Area
    o_que_mede: str
    formula: str
    precisa: tuple[tuple[Papel, ...], ...]
    calcular: Callable[..., Calculo | None]


def _colunas_para(contexto: Contexto, definicao: DefinicaoKpi) -> list[str] | None:
    colunas = []
    for grupo in definicao.precisa:
        coluna = next((c for papel in grupo if (c := contexto.coluna(papel))), None)
        if coluna is None:
            return None
        colunas.append(coluna)
    return colunas


def _dias(fim: pd.Series, inicio: pd.Series) -> pd.Series:
    """Diferença em dias inteiros, ignorando a hora."""
    return (fim.dt.normalize() - inicio.dt.normalize()).dt.days


def _ranking(serie: pd.Series) -> tuple[tuple[str, float | int], ...]:
    ordenada = serie.sort_values(ascending=False, kind="stable").head(TAMANHO_DO_RANKING)
    return tuple((str(k), _arredondar(v)) for k, v in ordenada.items())


# --- logística ---

def _entregues(d: pd.DataFrame, prevista: str, entrega: str) -> pd.DataFrame:
    return d[d[prevista].notna() & d[entrega].notna()]


def _otd(d, prevista, entrega):
    feitas = _entregues(d, prevista, entrega)
    if feitas.empty:
        return None
    no_prazo = _dias(feitas[entrega], feitas[prevista]) <= 0
    return Calculo(_arredondar(no_prazo.mean() * 100), "%")


def _atrasadas(d, prevista, entrega):
    feitas = _entregues(d, prevista, entrega)
    return Calculo(int((_dias(feitas[entrega], feitas[prevista]) > 0).sum()), "entregas")


def _atraso_medio(d, prevista, entrega):
    feitas = _entregues(d, prevista, entrega)
    atraso = _dias(feitas[entrega], feitas[prevista])
    atrasadas = atraso[atraso > 0]
    return Calculo(_arredondar(atrasadas.mean()) if len(atrasadas) else 0.0, "dias")


def _pendentes(d, prevista, entrega):
    return Calculo(int((d[prevista].notna() & d[entrega].isna()).sum()), "entregas")


def _lead_time(d, inicio, entrega):
    dias = _dias(d[entrega], d[inicio]).dropna()
    return Calculo(_arredondar(dias.mean()), "dias") if len(dias) else None


def _frete_sobre_valor(d, frete, valor):
    total = d[valor].sum()
    return Calculo(_arredondar(d[frete].sum() / total * 100), "%") if total else None


def _frete_por_kg(d, frete, peso):
    total = d[peso].sum()
    return Calculo(_arredondar(d[frete].sum() / total), "R$/kg") if total else None


def _frete_total(d, frete):
    return Calculo(_arredondar(d[frete].sum()), "R$")


def _otd_por(d, prevista, entrega, grupo):
    feitas = _entregues(d, prevista, entrega)
    if feitas.empty:
        return None
    no_prazo = (_dias(feitas[entrega], feitas[prevista]) <= 0) * 100
    return Calculo(None, "%", _ranking(no_prazo.groupby(feitas[grupo]).mean()))


def _soma_por(d, numero, grupo):
    return Calculo(None, "kg", _ranking(d[numero].groupby(d[grupo]).sum()))


def _contagem_por(d, grupo):
    return Calculo(None, "entregas", _ranking(d.groupby(grupo).size()))


P = Papel
_PREVISTA_E_ENTREGA = ((P.DATA_PREVISTA,), (P.DATA_ENTREGA,))
L = Area.LOGISTICA

CATALOGO: list[DefinicaoKpi] = [
    DefinicaoKpi(
        "OTD (entregas no prazo)", L,
        "On Time Delivery: a porcentagem de entregas feitas até a data prevista. É o "
        "principal indicador de nível de serviço da logística.",
        "entregas com data de entrega ≤ data prevista ÷ entregas realizadas × 100",
        _PREVISTA_E_ENTREGA, _otd),
    DefinicaoKpi(
        "Entregas atrasadas", L, "Quantas entregas chegaram depois da data prevista.",
        "contagem de entregas com data de entrega > data prevista",
        _PREVISTA_E_ENTREGA, _atrasadas),
    DefinicaoKpi(
        "Atraso médio", L,
        "Quando atrasa, quantos dias atrasa em média. Mostra o tamanho do problema, "
        "e não só a frequência.",
        "média de (data de entrega − data prevista) nas entregas atrasadas",
        _PREVISTA_E_ENTREGA, _atraso_medio),
    DefinicaoKpi(
        "Entregas pendentes", L,
        "Entregas com data prevista, mas ainda sem data de entrega.",
        "contagem de linhas com data prevista preenchida e data de entrega vazia",
        _PREVISTA_E_ENTREGA, _pendentes),
    DefinicaoKpi(
        "Lead time médio", L,
        "Quanto tempo leva, em média, do pedido (ou da expedição) até a entrega.",
        "média de (data de entrega − data do pedido ou da expedição), em dias",
        ((P.DATA_PEDIDO, P.DATA_EXPEDICAO), (P.DATA_ENTREGA,)), _lead_time),
    DefinicaoKpi(
        "Frete total", L, "Quanto foi gasto com frete no período.",
        "soma do frete", ((P.FRETE,),), _frete_total),
    DefinicaoKpi(
        "Frete sobre faturamento", L,
        "Quanto do valor vendido vai embora em frete. Ajuda a ver se o custo logístico "
        "está proporcional ao que é entregue.",
        "soma do frete ÷ soma do valor × 100", ((P.FRETE,), (P.VALOR,)), _frete_sobre_valor),
    DefinicaoKpi(
        "Custo de frete por kg", L,
        "Quanto custa, em média, transportar cada quilo. Permite comparar transportadoras "
        "e rotas com cargas de tamanhos diferentes.",
        "soma do frete ÷ soma do peso", ((P.FRETE,), (P.PESO,)), _frete_por_kg),
    DefinicaoKpi(
        "OTD por {grupo}", L,
        "O OTD de cada transportadora: mostra quem entrega no prazo e quem atrasa.",
        "OTD calculado separadamente para cada transportadora",
        (*_PREVISTA_E_ENTREGA, (P.TRANSPORTADORA,)), _otd_por),
    DefinicaoKpi(
        "OTD por {grupo}", L,
        "O OTD de cada região de destino: mostra onde as entregas mais atrasam.",
        "OTD calculado separadamente para cada região",
        (*_PREVISTA_E_ENTREGA, (P.REGIAO,)), _otd_por),
    DefinicaoKpi(
        "Peso por {grupo}", L, "Quanto peso cada transportadora levou.",
        "soma do peso por transportadora", ((P.PESO,), (P.TRANSPORTADORA,)), _soma_por),
    DefinicaoKpi(
        "Entregas por {grupo}", L, "Quantas entregas ficaram com cada transportadora.",
        "contagem de linhas por transportadora", ((P.TRANSPORTADORA,),), _contagem_por),
]


def kpis_das_areas(contexto: Contexto, area: AreaIdentificada | None) -> list[Indicador]:
    """Calcula todo KPI do catálogo cujas colunas existem; os da área identificada primeiro."""
    primeiro = area.area if area else None
    definicoes = sorted(CATALOGO, key=lambda d: d.area is not primeiro)  # sort estável
    indicadores = []
    for definicao in definicoes:
        colunas = _colunas_para(contexto, definicao)
        if colunas is None:
            continue
        calculo = definicao.calcular(contexto.dados, *colunas)
        if calculo is None:
            continue
        indicadores.append(Indicador(
            definicao.nome.replace("{grupo}", colunas[-1]), definicao.area, calculo.valor,
            calculo.unidade, definicao.o_que_mede, definicao.formula, tuple(colunas),
            calculo.detalhe))
    return indicadores


def gerar_relatorio(resultado: ResultadoTratamento) -> Relatorio:
    contexto = Contexto(resultado)
    area = identificar_area(contexto.papeis)
    return Relatorio(
        area=area,
        papeis=contexto.papeis,
        indicadores=kpis_gerais(contexto) + kpis_das_areas(contexto, area),
    )
