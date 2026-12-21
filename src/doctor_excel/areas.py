"""Área da planilha: de que parte da empresa ela é.

Cada área tem um perfil de papéis com pesos. O que é muito característico
vale mais (transportadora e data prevista gritam logística; vendedor e preço
unitário gritam vendas), e o que aparece em várias áreas vale pouco (cliente,
região). A área com mais pontos vence.

A confiança é a fração do perfil que a planilha cobre: uma planilha com
transportadora, data prevista, data de entrega e frete cobre quase todo o
perfil de logística, então a confiança é alta.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from doctor_excel.papeis import Papel


class Area(StrEnum):
    LOGISTICA = "logística"
    VENDAS = "vendas"
    FINANCEIRO = "financeiro"
    ESTOQUE_E_COMPRAS = "estoque e compras"
    RH = "RH"


class Confianca(StrEnum):
    ALTA = "alta"
    MEDIA = "média"
    BAIXA = "baixa"


_PERFIS: dict[Area, dict[Papel, int]] = {
    Area.LOGISTICA: {
        Papel.DATA_PREVISTA: 3, Papel.DATA_ENTREGA: 3, Papel.FRETE: 3,
        Papel.TRANSPORTADORA: 3, Papel.DATA_EXPEDICAO: 2, Papel.PESO: 2,
        Papel.QUANTIDADE_ENTREGUE: 2,
        Papel.NOTA_FISCAL: 1, Papel.REGIAO: 1,
    },
    Area.VENDAS: {
        Papel.VENDEDOR: 3, Papel.PRECO_UNITARIO: 3, Papel.VALOR: 2, Papel.CLIENTE: 2,
        Papel.PRODUTO: 2, Papel.DATA_PEDIDO: 1, Papel.QUANTIDADE: 1, Papel.REGIAO: 1,
    },
    Area.FINANCEIRO: {
        Papel.DATA_VENCIMENTO: 3, Papel.DATA_PAGAMENTO: 3, Papel.VALOR_PAGO: 2,
        Papel.VALOR: 1, Papel.CLIENTE: 1, Papel.FORNECEDOR: 1,
    },
    # Estoque (saldo, mínimo, consumo) e compras (fornecedor, prazos) andam juntos:
    # o pedido de compra existe para repor o estoque.
    Area.ESTOQUE_E_COMPRAS: {
        Papel.FORNECEDOR: 3, Papel.ESTOQUE: 3, Papel.ESTOQUE_MINIMO: 3, Papel.CONSUMO: 2,
        Papel.CUSTO_UNITARIO: 2, Papel.PRODUTO: 1, Papel.DATA_PEDIDO: 1,
        Papel.DATA_PREVISTA: 1, Papel.DATA_ENTREGA: 1, Papel.QUANTIDADE: 1,
    },
    Area.RH: {
        Papel.COLABORADOR: 3, Papel.DATA_ADMISSAO: 3, Papel.DATA_DESLIGAMENTO: 3,
        Papel.SALARIO: 3, Papel.CARGO: 2, Papel.FALTAS: 2, Papel.DEPARTAMENTO: 1,
        Papel.DIAS_PREVISTOS: 1,
    },
}
MINIMO_DE_PONTOS = 3        # menos que isso é coincidência, não área
CONFIANCA_ALTA = 0.5        # cobre metade ou mais do perfil
CONFIANCA_MEDIA = 0.3


@dataclass(frozen=True)
class AreaIdentificada:
    area: Area
    confianca: Confianca
    evidencias: tuple[tuple[str, Papel], ...]  # (coluna, papel) que pesaram na decisão
    alternativas: tuple[Area, ...]             # outras áreas com algum sinal


def _pontos(perfil: dict[Papel, int], papeis_presentes: set[Papel]) -> int:
    return sum(peso for papel, peso in perfil.items() if papel in papeis_presentes)


def identificar_area(papeis: dict[str, Papel]) -> AreaIdentificada | None:
    """A área mais provável, ou None se a planilha não tem sinais suficientes."""
    presentes = set(papeis.values())  # duas colunas de valor contam uma vez só
    pontuacao = {area: _pontos(perfil, presentes) for area, perfil in _PERFIS.items()}
    ordem = sorted(pontuacao, key=pontuacao.get, reverse=True)
    escolhida = ordem[0]
    if pontuacao[escolhida] < MINIMO_DE_PONTOS:
        return None

    cobertura = pontuacao[escolhida] / sum(_PERFIS[escolhida].values())
    if cobertura >= CONFIANCA_ALTA:
        confianca = Confianca.ALTA
    elif cobertura >= CONFIANCA_MEDIA:
        confianca = Confianca.MEDIA
    else:
        confianca = Confianca.BAIXA

    return AreaIdentificada(
        area=escolhida,
        confianca=confianca,
        evidencias=tuple((coluna, papel) for coluna, papel in papeis.items()
                         if papel in _PERFIS[escolhida]),
        alternativas=tuple(a for a in ordem[1:] if pontuacao[a] > 0),
    )
