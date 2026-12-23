"""Indicadores: a camada gold, com os KPIs calculados a partir da silver.

Cada indicador explica a si mesmo: além do valor, traz o que mede, a
fórmula e as colunas usadas. Assim o número nunca aparece sozinho, sem
dizer de onde veio.

O relatório junta:
- os KPIs gerais, que valem para qualquer planilha (registros, total,
  média, evolução por mês, ranking por categoria);
- os KPIs da área identificada (logística, vendas, financeiro, estoque e
  compras, RH), vindos de um catálogo.
  Cada KPI do catálogo declara as colunas de que precisa (por papel) e só
  é calculado se a planilha tiver todas.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from doctor_excel.areas import Area, AreaIdentificada, identificar_area
from doctor_excel.coerencia import linhas_fora_dos_indicadores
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
                      Papel.PESO: "kg", Papel.VALOR_PAGO: "R$", Papel.CUSTO_UNITARIO: "R$",
                      Papel.SALARIO: "R$"}
# número que não faz sentido somar
_IDENTIFICADORES = {Papel.PEDIDO, Papel.NOTA_FISCAL, Papel.CODIGO}
_PREFERENCIA_DE_DATA = (Papel.DATA_PEDIDO, Papel.DATA_EXPEDICAO, Papel.DATA_ENTREGA,
                        Papel.DATA_VENCIMENTO, Papel.DATA_ADMISSAO, Papel.DATA)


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


@dataclass(frozen=True)
class Sugestao:
    """Um KPI da área que a planilha quase permite calcular."""
    nome: str
    o_que_mede: str
    faltam: tuple[str, ...]  # um item por coluna que falta; alternativas unidas por "ou"


@dataclass
class Relatorio:
    area: AreaIdentificada | None
    papeis: dict[str, Papel]
    indicadores: list[Indicador] = field(default_factory=list)
    sugestoes: list[Sugestao] = field(default_factory=list)
    linhas_fora_dos_indicadores: int = 0  # datas fora de ordem, negativos impossíveis


class Contexto:
    """Os dados tratados mais o que já se sabe sobre cada coluna."""

    def __init__(self, resultado: ResultadoTratamento):
        dados = resultado.dados.drop(columns=COLUNA_LINHA_ORIGEM)
        # Linhas com dados impossíveis (ver coerencia.py) ficam fora de todas as contas.
        fora = linhas_fora_dos_indicadores(dados, resultado.tipos)
        self.ignoradas = int(fora.sum())
        self.dados = dados[~fora]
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
        "Quantas linhas de dados entram nos indicadores, depois do tratamento.",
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
    exceto_se: tuple[Papel, ...] = ()  # não calcula se a planilha tiver uma destas colunas


def _colunas_para(contexto: Contexto, definicao: DefinicaoKpi) -> list[str] | None:
    if any(contexto.coluna(papel) for papel in definicao.exceto_se):
        return None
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


def _otif(d, prevista, entrega, quantidade, entregue):
    feitas = _entregues(d, prevista, entrega)
    feitas = feitas[feitas[quantidade].notna() & feitas[entregue].notna()]
    if feitas.empty:
        return None
    no_prazo = _dias(feitas[entrega], feitas[prevista]) <= 0
    completa = feitas[entregue] >= feitas[quantidade]
    return Calculo(_arredondar((no_prazo & completa).mean() * 100), "%")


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


def _peso_por(d, peso, grupo):
    return Calculo(None, "kg", _ranking(d[peso].groupby(d[grupo]).sum()))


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
        "OTIF (no prazo e completo)", L,
        "On Time In Full: a porcentagem de entregas feitas até a data prevista E "
        "completas, com toda a quantidade pedida. É mais exigente que o OTD: uma entrega "
        "no prazo, mas faltando itens, não conta.",
        "entregas no prazo e com quantidade entregue ≥ pedida ÷ entregas realizadas × 100",
        (*_PREVISTA_E_ENTREGA, (P.QUANTIDADE,), (P.QUANTIDADE_ENTREGUE,)), _otif),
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
        "soma do peso por transportadora", ((P.PESO,), (P.TRANSPORTADORA,)), _peso_por),
    DefinicaoKpi(
        "Entregas por {grupo}", L, "Quantas entregas ficaram com cada transportadora.",
        "contagem de linhas por transportadora", ((P.TRANSPORTADORA,),), _contagem_por),
]


# --- vendas ---

_LIMITE_A, _LIMITE_B = 80, 95  # curva ABC: % acumulado do faturamento


def _faturamento(d, valor):
    return Calculo(_arredondar(d[valor].sum()), "R$")


def _pedidos(d, pedido):
    return Calculo(int(d[pedido].nunique()), "pedidos")


def _ticket_por_pedido(d, valor, pedido):
    pedidos = d[pedido].nunique()
    return Calculo(_arredondar(d[valor].sum() / pedidos), "R$") if pedidos else None


def _ticket_por_venda(d, valor):
    return Calculo(_arredondar(d[valor].mean()), "R$")


def _clientes(d, cliente):
    return Calculo(int(d[cliente].nunique()), "clientes")


def _preco_medio(d, valor, quantidade):
    total = d[quantidade].sum()
    return Calculo(_arredondar(d[valor].sum() / total), "R$") if total else None


def _faturamento_por_mes(d, valor, data):
    por_mes = d[valor].groupby(d[data].dt.to_period("M")).sum().sort_index()
    return Calculo(None, "R$", tuple((m.strftime("%m/%Y"), _arredondar(v))
                                     for m, v in por_mes.items()))


def _faturamento_por(d, valor, grupo):
    return Calculo(None, "R$", _ranking(d[valor].groupby(d[grupo]).sum()))


def _curva_abc(d, valor, produto):
    por_produto = d[valor].groupby(d[produto]).sum().sort_values(ascending=False, kind="stable")
    total = por_produto.sum()
    if not total:
        return None
    # a classe vem do % acumulado ANTES do produto: o produto que cruza os 80% ainda é A
    antes = (por_produto.cumsum() - por_produto) / total * 100
    classes = antes.map(lambda p: "A" if p < _LIMITE_A else "B" if p < _LIMITE_B else "C")
    contagem = classes.value_counts()
    return Calculo(int(contagem.get("A", 0)), "produtos", (
        (f"A (até {_LIMITE_A}% do faturamento)", int(contagem.get("A", 0))),
        (f"B (de {_LIMITE_A}% a {_LIMITE_B}%)", int(contagem.get("B", 0))),
        (f"C (últimos {100 - _LIMITE_B}%)", int(contagem.get("C", 0)))))


V = Area.VENDAS
_DATA_DA_VENDA = (P.DATA_PEDIDO, P.DATA_EXPEDICAO, P.DATA)

CATALOGO += [
    DefinicaoKpi("Faturamento", V, "Quanto foi vendido no período.",
                 "soma do valor", ((P.VALOR,),), _faturamento),
    DefinicaoKpi("Pedidos", V,
                 "Quantos pedidos diferentes houve (um pedido com vários itens conta uma vez).",
                 "contagem de números de pedido diferentes", ((P.PEDIDO,),), _pedidos),
    DefinicaoKpi("Ticket médio", V,
                 "Quanto vale, em média, cada pedido. Subir o ticket é vender mais para "
                 "quem já compra.",
                 "faturamento ÷ número de pedidos", ((P.VALOR,), (P.PEDIDO,)),
                 _ticket_por_pedido),
    DefinicaoKpi("Ticket médio", V,
                 "Quanto vale, em média, cada venda. Sem o número do pedido, cada linha "
                 "conta como uma venda.",
                 "faturamento ÷ número de linhas", ((P.VALOR,),), _ticket_por_venda,
                 exceto_se=(P.PEDIDO,)),
    DefinicaoKpi("Clientes atendidos", V, "Quantos clientes diferentes compraram.",
                 "contagem de clientes diferentes", ((P.CLIENTE,),), _clientes),
    DefinicaoKpi("Preço médio por unidade", V,
                 "Quanto, em média, cada unidade vendida rendeu.",
                 "faturamento ÷ quantidade vendida", ((P.VALOR,), (P.QUANTIDADE,)),
                 _preco_medio),
    DefinicaoKpi("Faturamento por mês", V,
                 "Como as vendas evoluem mês a mês: mostra crescimento, queda e sazonalidade.",
                 "soma do valor agrupada pelo mês da venda", ((P.VALOR,), _DATA_DA_VENDA),
                 _faturamento_por_mes),
    DefinicaoKpi("Faturamento por {grupo}", V,
                 "Os produtos que mais vendem, do maior para o menor.",
                 "soma do valor por produto", ((P.VALOR,), (P.PRODUTO,)), _faturamento_por),
    DefinicaoKpi("Faturamento por {grupo}", V,
                 "Os clientes que mais compram. Ajuda a ver a dependência de poucos clientes.",
                 "soma do valor por cliente", ((P.VALOR,), (P.CLIENTE,)), _faturamento_por),
    DefinicaoKpi("Faturamento por {grupo}", V, "As regiões que mais vendem.",
                 "soma do valor por região", ((P.VALOR,), (P.REGIAO,)), _faturamento_por),
    DefinicaoKpi("Faturamento por {grupo}", V, "Quanto cada vendedor vendeu.",
                 "soma do valor por vendedor", ((P.VALOR,), (P.VENDEDOR,)), _faturamento_por),
    DefinicaoKpi("Curva ABC de produtos", V,
                 "Quantos produtos fazem 80% do faturamento (classe A). Normalmente são "
                 "poucos: são os que não podem faltar no estoque.",
                 "produtos em ordem de faturamento; classe pelo % acumulado: A até 80%, "
                 "B até 95%, C o resto", ((P.VALOR,), (P.PRODUTO,)), _curva_abc),
]


# --- referência no tempo ---

def _referencia(d: pd.DataFrame, *ignorar: str) -> pd.Timestamp | None:
    """O "hoje" da planilha: a data mais recente que ela tem, fora as colunas ignoradas
    (vencimentos e datas previstas, que podem estar no futuro). Usar a data do
    computador faria o mesmo arquivo dar números diferentes a cada dia."""
    datas = [d[c] for c in d.columns
             if c not in ignorar and pd.api.types.is_datetime64_any_dtype(d[c])]
    maior = max((serie.max() for serie in datas), default=pd.NaT)
    return None if pd.isna(maior) else maior.normalize()


def _soma(d, coluna, unidade="R$"):
    return Calculo(_arredondar(d[coluna].sum()), unidade)


def _por_mes(serie: pd.Series, datas: pd.Series) -> tuple[tuple[str, float | int], ...]:
    por_mes = serie.groupby(datas.dt.to_period("M")).sum().sort_index()
    return tuple((m.strftime("%m/%Y"), _arredondar(v)) for m, v in por_mes.items())


# --- financeiro ---

def _abertos(d, pagamento):
    return d[d[pagamento].isna()]


def _titulos_em_aberto(d, pagamento):
    return Calculo(len(_abertos(d, pagamento)), "títulos")


def _valor_em_aberto(d, valor, pagamento):
    return Calculo(_arredondar(_abertos(d, pagamento)[valor].sum()), "R$")


def _ja_vencidos(d, vencimento):
    referencia = _referencia(d, vencimento)
    if referencia is None:
        return None
    return d[d[vencimento].notna() & (d[vencimento].dt.normalize() < referencia)]


def _valor_vencido(d, valor, vencimento, pagamento):
    vencidos = _ja_vencidos(d, vencimento)
    if vencidos is None:
        return None
    return Calculo(_arredondar(vencidos.loc[vencidos[pagamento].isna(), valor].sum()), "R$")


def _inadimplencia(d, valor, vencimento, pagamento):
    vencidos = _ja_vencidos(d, vencimento)
    if vencidos is None or not vencidos[valor].sum():
        return None
    nao_pagos = vencidos.loc[vencidos[pagamento].isna(), valor].sum()
    return Calculo(_arredondar(nao_pagos / vencidos[valor].sum() * 100), "%")


def _pagos(d, vencimento, pagamento):
    return d[d[vencimento].notna() & d[pagamento].notna()]


def _em_dia(d, vencimento, pagamento):
    pagos = _pagos(d, vencimento, pagamento)
    if pagos.empty:
        return None
    return Calculo(_arredondar((_dias(pagos[pagamento], pagos[vencimento]) <= 0).mean() * 100),
                   "%")


def _atraso_de_pagamento(d, vencimento, pagamento):
    pagos = _pagos(d, vencimento, pagamento)
    atraso = _dias(pagos[pagamento], pagos[vencimento])
    atrasados = atraso[atraso > 0]
    return Calculo(_arredondar(atrasados.mean()) if len(atrasados) else 0.0, "dias")


def _prazo_medio(d, inicio, pagamento):
    dias = _dias(d[pagamento], d[inicio]).dropna()
    return Calculo(_arredondar(dias.mean()), "dias") if len(dias) else None


def _valor_por_mes(d, valor, data):
    return Calculo(None, "R$", _por_mes(d[valor], d[data]))


def _em_aberto_por(d, valor, pagamento, grupo):
    abertos = _abertos(d, pagamento)
    if abertos.empty:
        return None
    return Calculo(None, "R$", _ranking(abertos[valor].groupby(abertos[grupo]).sum()))


F = Area.FINANCEIRO
_VENCIMENTO_E_PAGAMENTO = ((P.DATA_VENCIMENTO,), (P.DATA_PAGAMENTO,))

CATALOGO += [
    DefinicaoKpi("Valor total dos títulos", F, "A soma de todas as contas da planilha.",
                 "soma do valor", ((P.VALOR,),), _soma),
    DefinicaoKpi("Valor pago", F, "Quanto já foi pago (ou recebido).",
                 "soma do valor pago", ((P.VALOR_PAGO,),), _soma),
    DefinicaoKpi("Títulos em aberto", F, "Quantas contas ainda não foram pagas.",
                 "contagem de linhas sem data de pagamento", ((P.DATA_PAGAMENTO,),),
                 _titulos_em_aberto),
    DefinicaoKpi("Valor em aberto", F, "Quanto ainda falta pagar (ou receber).",
                 "soma do valor das linhas sem data de pagamento",
                 ((P.VALOR,), (P.DATA_PAGAMENTO,)), _valor_em_aberto),
    DefinicaoKpi("Valor vencido", F,
                 "Quanto já passou do vencimento sem ser pago. A referência é a data mais "
                 "recente da planilha, sem contar os vencimentos.",
                 "soma do valor com vencimento anterior à data de referência e sem pagamento",
                 ((P.VALOR,), *_VENCIMENTO_E_PAGAMENTO), _valor_vencido),
    DefinicaoKpi("Inadimplência", F,
                 "De tudo que já venceu, quanto não foi pago. Conta só o que já venceu: "
                 "conta a vencer ainda não é inadimplência.",
                 "valor vencido e não pago ÷ valor de tudo que já venceu × 100",
                 ((P.VALOR,), *_VENCIMENTO_E_PAGAMENTO), _inadimplencia),
    DefinicaoKpi("Pagamentos em dia", F,
                 "Das contas já pagas, quantas foram pagas até o vencimento.",
                 "contas pagas até o vencimento ÷ contas pagas × 100",
                 _VENCIMENTO_E_PAGAMENTO, _em_dia),
    DefinicaoKpi("Atraso médio de pagamento", F,
                 "Quando atrasa, quantos dias atrasa em média.",
                 "média de (data de pagamento − vencimento) nas contas pagas com atraso",
                 _VENCIMENTO_E_PAGAMENTO, _atraso_de_pagamento),
    DefinicaoKpi("Prazo médio de pagamento", F,
                 "Quantos dias, em média, vão da emissão ao pagamento. Em contas a receber, é "
                 "quanto tempo o dinheiro demora a entrar; em contas a pagar, quanto tempo a "
                 "empresa leva para pagar.",
                 "média de (data de pagamento − data de emissão), em dias",
                 ((P.DATA_EXPEDICAO, P.DATA_PEDIDO, P.DATA), (P.DATA_PAGAMENTO,)),
                 _prazo_medio),
    DefinicaoKpi("Valor por mês de vencimento", F,
                 "Quanto vence em cada mês: mostra os meses de caixa mais apertado.",
                 "soma do valor agrupada pelo mês do vencimento",
                 ((P.VALOR,), (P.DATA_VENCIMENTO,)), _valor_por_mes),
    DefinicaoKpi("Em aberto por {grupo}", F, "Quem deve mais (ou a quem se deve mais).",
                 "soma do valor sem pagamento, por cliente",
                 ((P.VALOR,), (P.DATA_PAGAMENTO,), (P.CLIENTE,)), _em_aberto_por),
    DefinicaoKpi("Em aberto por {grupo}", F, "A quais fornecedores se deve mais.",
                 "soma do valor sem pagamento, por fornecedor",
                 ((P.VALOR,), (P.DATA_PAGAMENTO,), (P.FORNECEDOR,)), _em_aberto_por),
]


# --- estoque e compras ---

DIAS_POR_MES = 30


def _saldo(d, estoque) -> pd.Series:
    """Estoque negativo é erro de baixa: para contas de valor e cobertura, vale zero.
    (Ele continua contando em "Itens sem estoque".)"""
    return d[estoque].clip(lower=0)


def _valor_em_estoque(d, estoque, custo):
    return Calculo(_arredondar((_saldo(d, estoque) * d[custo]).sum()), "R$")


def _abaixo_do_minimo(d, estoque, minimo):
    return Calculo(int((d[estoque] < d[minimo]).sum()), "itens")


def _sem_estoque(d, estoque):
    return Calculo(int((d[estoque] <= 0).sum()), "itens")


def _cobertura(d, estoque, consumo):
    total = d[consumo].sum()
    if not total:
        return None
    return Calculo(_arredondar(_saldo(d, estoque).sum() / total * DIAS_POR_MES), "dias")


def _giro(d, estoque, consumo, custo=None):
    peso = d[custo] if custo else 1
    parado = (_saldo(d, estoque) * peso).sum()
    if not parado:
        return None
    return Calculo(_arredondar((d[consumo] * peso).sum() * 12 / parado), "vezes por ano")


def _menor_cobertura(d, estoque, consumo, produto):
    com_consumo = d[d[consumo] > 0]
    if com_consumo.empty:
        return None
    dias = _saldo(com_consumo, estoque) / com_consumo[consumo] * DIAS_POR_MES
    dias = dias.groupby(com_consumo[produto]).min().sort_values(kind="stable")
    return Calculo(None, "dias", tuple((str(k), _arredondar(v))
                                       for k, v in dias.head(TAMANHO_DO_RANKING).items()))


def _valor_em_estoque_por(d, estoque, custo, grupo):
    return Calculo(None, "R$", _ranking((_saldo(d, estoque) * d[custo]).groupby(d[grupo]).sum()))


def _pedidos_em_aberto(d, prevista, entrega):
    return Calculo(int((d[prevista].notna() & d[entrega].isna()).sum()), "pedidos")


def _soma_por(d, valor, grupo):
    return Calculo(None, "R$", _ranking(d[valor].groupby(d[grupo]).sum()))


E = Area.ESTOQUE_E_COMPRAS
_CONSUMO_MENSAL = ("O consumo é tomado como mensal (o nome mais comum nas planilhas é "
                   "\"Consumo Mensal\").")

CATALOGO += [
    DefinicaoKpi("Valor em estoque", E, "Quanto dinheiro está parado no estoque.",
                 "soma de (estoque × custo unitário)",
                 ((P.ESTOQUE,), (P.CUSTO_UNITARIO,)), _valor_em_estoque),
    DefinicaoKpi("Itens abaixo do mínimo", E,
                 "Quantos itens já passaram do ponto de repor: é a lista de compras urgente.",
                 "contagem de itens com estoque < estoque mínimo",
                 ((P.ESTOQUE,), (P.ESTOQUE_MINIMO,)), _abaixo_do_minimo),
    DefinicaoKpi("Itens sem estoque", E, "Quantos itens estão zerados (ruptura).",
                 "contagem de itens com estoque ≤ 0", ((P.ESTOQUE,),), _sem_estoque),
    DefinicaoKpi("Cobertura de estoque", E,
                 "Para quantos dias o estoque atual dá, no ritmo de consumo. " + _CONSUMO_MENSAL,
                 "soma do estoque ÷ soma do consumo × 30",
                 ((P.ESTOQUE,), (P.CONSUMO,)), _cobertura),
    DefinicaoKpi("Giro de estoque", E,
                 "Quantas vezes por ano o estoque se renova. Giro baixo é dinheiro parado; "
                 "giro alto é risco de faltar. Pesado pelo custo de cada item. " + _CONSUMO_MENSAL,
                 "soma de (consumo × custo) × 12 ÷ soma de (estoque × custo)",
                 ((P.ESTOQUE,), (P.CONSUMO,), (P.CUSTO_UNITARIO,)), _giro),
    DefinicaoKpi("Giro de estoque", E,
                 "Quantas vezes por ano o estoque se renova, contado em unidades (a planilha "
                 "não tem custo). " + _CONSUMO_MENSAL,
                 "soma do consumo × 12 ÷ soma do estoque",
                 ((P.ESTOQUE,), (P.CONSUMO,)), _giro, exceto_se=(P.CUSTO_UNITARIO,)),
    DefinicaoKpi("Itens com menor cobertura", E,
                 "Os itens que acabam primeiro, do mais urgente para o menos.",
                 "estoque ÷ consumo × 30, por item, do menor para o maior",
                 ((P.ESTOQUE,), (P.CONSUMO,), (P.PRODUTO,)), _menor_cobertura),
    DefinicaoKpi("Valor em estoque por {grupo}", E, "Os itens que mais prendem dinheiro.",
                 "soma de (estoque × custo unitário) por produto",
                 ((P.ESTOQUE,), (P.CUSTO_UNITARIO,), (P.PRODUTO,)), _valor_em_estoque_por),
    DefinicaoKpi("OTD de fornecedores", E,
                 "A porcentagem de pedidos de compra entregues até a data prometida pelo "
                 "fornecedor.",
                 "pedidos entregues até a data prevista ÷ pedidos entregues × 100",
                 _PREVISTA_E_ENTREGA, _otd),
    DefinicaoKpi("OTD por {grupo}", E,
                 "O OTD de cada fornecedor: mostra quem cumpre o prazo e quem atrasa.",
                 "OTD calculado separadamente para cada fornecedor",
                 (*_PREVISTA_E_ENTREGA, (P.FORNECEDOR,)), _otd_por),
    DefinicaoKpi("Lead time de fornecedor", E,
                 "Quantos dias, em média, vão do pedido de compra até a mercadoria chegar. "
                 "Define quando é preciso pedir para não faltar.",
                 "média de (data de entrega − data do pedido), em dias",
                 ((P.DATA_PEDIDO,), (P.DATA_ENTREGA,)), _lead_time),
    DefinicaoKpi("Pedidos de compra em aberto", E,
                 "Pedidos com data prevista, mas que ainda não chegaram.",
                 "contagem de linhas com data prevista preenchida e data de entrega vazia",
                 _PREVISTA_E_ENTREGA, _pedidos_em_aberto),
    DefinicaoKpi("Valor comprado", E, "Quanto foi comprado no período.",
                 "soma do valor", ((P.VALOR,),), _soma),
    DefinicaoKpi("Compras por {grupo}", E,
                 "Com quais fornecedores se gasta mais. Ajuda a ver dependência e onde "
                 "negociar.", "soma do valor por fornecedor",
                 ((P.VALOR,), (P.FORNECEDOR,)), _soma_por),
]


# --- RH ---
# Quando a planilha tem data de desligamento, "ativos" são as linhas sem ela.
# Cada KPI de pessoas tem duas versões: só ativos (com desligamento) e todos.

DIAS_POR_ANO = 365.25


def _ativos(d, desligamento=None):
    return d[d[desligamento].isna()] if desligamento else d


def _headcount(d, pessoa, desligamento=None):
    return Calculo(int(_ativos(d, desligamento)[pessoa].notna().sum()), "pessoas")


def _desligamentos(d, desligamento):
    return Calculo(int(d[desligamento].notna().sum()), "pessoas")


def _turnover(d, pessoa, desligamento):
    pessoas = d[pessoa].notna().sum()
    if not pessoas:
        return None
    return Calculo(_arredondar(d[desligamento].notna().sum() / pessoas * 100), "%")


def _headcount_por(d, pessoa, *resto):
    ativos = _ativos(d, resto[0] if len(resto) == 2 else None)
    grupo = resto[-1]
    return Calculo(None, "pessoas",
                   _ranking(ativos[pessoa].notna().groupby(ativos[grupo]).sum().astype(int)))


def _folha(d, salario, desligamento=None):
    return Calculo(_arredondar(_ativos(d, desligamento)[salario].sum()), "R$")


def _salario_medio(d, salario, desligamento=None):
    salarios = _ativos(d, desligamento)[salario].dropna()
    return Calculo(_arredondar(salarios.mean()), "R$") if len(salarios) else None


def _salario_medio_por(d, salario, *resto):
    ativos = _ativos(d, resto[0] if len(resto) == 2 else None)
    return Calculo(None, "R$", _ranking(ativos[salario].groupby(ativos[resto[-1]]).mean()))


def _tempo_de_casa(d, admissao, desligamento=None):
    referencia = _referencia(d)
    if referencia is None:
        return None
    ativos = _ativos(d, desligamento)
    dias = (referencia - ativos[admissao].dt.normalize()).dt.days.dropna()
    if dias.empty:
        return None
    return Calculo(_arredondar(dias.mean() / DIAS_POR_ANO), "anos")


def _absenteismo(d, faltas, dias_previstos):
    previstos = d[dias_previstos].sum()
    return Calculo(_arredondar(d[faltas].sum() / previstos * 100), "%") if previstos else None


def _faltas_por_pessoa(d, faltas):
    return Calculo(_arredondar(d[faltas].mean()), "faltas")


R = Area.RH
_PESSOA = (P.COLABORADOR, P.CODIGO)
_DESLIGAMENTO = (P.DATA_DESLIGAMENTO,)
_SO_ATIVOS = "Conta só quem está ativo (sem data de desligamento)."

CATALOGO += [
    DefinicaoKpi("Headcount", R, "Quantas pessoas estão na empresa hoje. " + _SO_ATIVOS,
                 "contagem de colaboradores sem data de desligamento",
                 (_PESSOA, _DESLIGAMENTO), _headcount),
    DefinicaoKpi("Headcount", R, "Quantas pessoas a planilha tem.",
                 "contagem de colaboradores", (_PESSOA,), _headcount, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Desligamentos", R, "Quantas pessoas saíram.",
                 "contagem de linhas com data de desligamento", (_DESLIGAMENTO,), _desligamentos),
    DefinicaoKpi("Turnover", R,
                 "A rotatividade: de todas as pessoas da planilha, quantas saíram. Turnover alto "
                 "custa caro em contratação e treinamento.",
                 "desligamentos ÷ total de pessoas na planilha × 100",
                 (_PESSOA, _DESLIGAMENTO), _turnover),
    DefinicaoKpi("Headcount por {grupo}", R, "Quantas pessoas há em cada departamento. "
                 + _SO_ATIVOS, "contagem de ativos por departamento",
                 (_PESSOA, _DESLIGAMENTO, (P.DEPARTAMENTO,)), _headcount_por),
    DefinicaoKpi("Headcount por {grupo}", R, "Quantas pessoas há em cada departamento.",
                 "contagem de colaboradores por departamento",
                 (_PESSOA, (P.DEPARTAMENTO,)), _headcount_por, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Folha salarial", R, "Quanto a empresa paga de salário por mês. " + _SO_ATIVOS,
                 "soma dos salários dos ativos", ((P.SALARIO,), _DESLIGAMENTO), _folha),
    DefinicaoKpi("Folha salarial", R, "Quanto a empresa paga de salário por mês.",
                 "soma dos salários", ((P.SALARIO,),), _folha, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Salário médio", R, "O salário médio. " + _SO_ATIVOS,
                 "média dos salários dos ativos", ((P.SALARIO,), _DESLIGAMENTO), _salario_medio),
    DefinicaoKpi("Salário médio", R, "O salário médio.", "média dos salários",
                 ((P.SALARIO,),), _salario_medio, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Salário médio por {grupo}", R, "O salário médio de cada cargo. " + _SO_ATIVOS,
                 "média dos salários dos ativos por cargo",
                 ((P.SALARIO,), _DESLIGAMENTO, (P.CARGO,)), _salario_medio_por),
    DefinicaoKpi("Salário médio por {grupo}", R, "O salário médio de cada cargo.",
                 "média dos salários por cargo", ((P.SALARIO,), (P.CARGO,)),
                 _salario_medio_por, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Tempo médio de casa", R,
                 "Há quanto tempo, em média, as pessoas estão na empresa. A referência é a data "
                 "mais recente da planilha. " + _SO_ATIVOS,
                 "média de (data de referência − admissão), em anos",
                 ((P.DATA_ADMISSAO,), _DESLIGAMENTO), _tempo_de_casa),
    DefinicaoKpi("Tempo médio de casa", R,
                 "Há quanto tempo, em média, as pessoas estão na empresa. A referência é a data "
                 "mais recente da planilha.", "média de (data de referência − admissão), em anos",
                 ((P.DATA_ADMISSAO,),), _tempo_de_casa, exceto_se=_DESLIGAMENTO),
    DefinicaoKpi("Absenteísmo", R,
                 "A porcentagem dos dias de trabalho perdidos com faltas.",
                 "soma das faltas ÷ soma dos dias previstos de trabalho × 100",
                 ((P.FALTAS,), (P.DIAS_PREVISTOS,)), _absenteismo),
    DefinicaoKpi("Faltas por pessoa", R,
                 "Quantas faltas cada pessoa teve, em média. Com os dias previstos de trabalho, "
                 "dá para calcular o absenteísmo em %.",
                 "média das faltas", ((P.FALTAS,),), _faltas_por_pessoa,
                 exceto_se=(P.DIAS_PREVISTOS,)),
]


def kpis_da_area(contexto: Contexto, area: AreaIdentificada | None) -> list[Indicador]:
    """Calcula os KPIs do catálogo da área identificada cujas colunas existem."""
    if area is None:
        return []
    indicadores = []
    for definicao in (d for d in CATALOGO if d.area is area.area):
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


def _chave(indicador: Indicador) -> tuple:
    """Dois indicadores com as mesmas colunas e o mesmo formato mostram a mesma coisa."""
    return frozenset(indicador.colunas), bool(indicador.detalhe)


# Num cadastro de pessoas, os KPIs gerais enganam: "Total de Salário" somaria quem já
# saiu, e "Salário por mês" agruparia pelo mês da admissão. Os de RH já cobrem tudo.
_SO_REGISTROS = {Area.RH}


def gerar_relatorio(resultado: ResultadoTratamento) -> Relatorio:
    contexto = Contexto(resultado)
    area = identificar_area(contexto.papeis)
    da_area = kpis_da_area(contexto, area)
    gerais = kpis_gerais(contexto)
    if area is not None and area.area in _SO_REGISTROS:
        gerais = gerais[:1]
    return Relatorio(
        area=area,
        papeis=contexto.papeis,
        indicadores=_sem_repeticao(gerais, da_area),
        sugestoes=sugestoes_da_area(contexto, area, da_area),
        linhas_fora_dos_indicadores=contexto.ignoradas,
    )


def sugestoes_da_area(contexto: Contexto, area: AreaIdentificada | None,
                      calculados: list[Indicador]) -> list[Sugestao]:
    """KPIs do catálogo da área que faltam colunas para calcular, e quais colunas."""
    if area is None:
        return []
    ja_calculados = {i.nome for i in calculados}
    sugestoes: dict[str, Sugestao] = {}
    for definicao in (d for d in CATALOGO if d.area is area.area):
        if _colunas_para(contexto, definicao) is not None:
            continue  # dá para calcular
        if any(contexto.coluna(papel) for papel in definicao.exceto_se):
            continue  # existe outra versão desse KPI para esta planilha
        nome = definicao.nome.replace("{grupo}", definicao.precisa[-1][0].value)
        if nome in ja_calculados or nome in sugestoes:
            continue
        faltam = tuple(" ou ".join(papel.value for papel in grupo)
                       for grupo in definicao.precisa
                       if not any(contexto.coluna(papel) for papel in grupo))
        if len(definicao.precisa) > 1 and len(faltam) == len(definicao.precisa):
            continue  # não tem nenhuma das colunas: é de outro tipo de planilha da área
        sugestoes[nome] = Sugestao(nome, definicao.o_que_mede, faltam)
    return list(sugestoes.values())


def _sem_repeticao(gerais: list[Indicador], da_area: list[Indicador]) -> list[Indicador]:
    """Se um KPI da área cobre o mesmo que um geral ("Faturamento" e "Total de Valor"),
    fica só o da área, que tem o nome do negócio."""
    cobertos = {_chave(i) for i in da_area}
    return [i for i in gerais if not i.colunas or _chave(i) not in cobertos] + da_area
