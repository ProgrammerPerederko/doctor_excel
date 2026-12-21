"""Papel de cada coluna: o que ela representa no negócio.

O tipo (número, data, texto) diz como o dado é guardado. O papel diz o que
ele significa: "Dt Entrega" é a data de entrega, "Vlr Frete" é o custo de
frete. É o papel que permite escolher os KPIs certos para a planilha.

O reconhecimento usa o NOME da coluna conferido com o TIPO. Assim
"Data do Pedido" só vira data do pedido se a coluna for de datas, e
"Nº Pedido" (um número de identificação) nunca é confundido com uma data.

As regras são testadas em ordem e a primeira que bate vence. Por isso as
mais específicas vêm antes: "Valor Frete" precisa virar FRETE antes que a
regra genérica de VALOR o pegue.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from doctor_excel.tratamento import TipoColuna


class Papel(StrEnum):
    # datas
    DATA_PEDIDO = "data do pedido"
    DATA_EXPEDICAO = "data de expedição"
    DATA_PREVISTA = "data prevista de entrega"
    DATA_ENTREGA = "data de entrega"
    DATA_VENCIMENTO = "data de vencimento"
    DATA_PAGAMENTO = "data de pagamento"
    DATA_ADMISSAO = "data de admissão"
    DATA_DESLIGAMENTO = "data de desligamento"
    DATA = "data"
    # números
    VALOR = "valor"
    FRETE = "frete"
    PESO = "peso"
    QUANTIDADE = "quantidade"
    QUANTIDADE_ENTREGUE = "quantidade entregue"
    PRECO_UNITARIO = "preço unitário"
    VALOR_PAGO = "valor pago"
    CUSTO_UNITARIO = "custo unitário"
    ESTOQUE = "estoque"
    ESTOQUE_MINIMO = "estoque mínimo"
    CONSUMO = "consumo"
    SALARIO = "salário"
    FALTAS = "faltas"
    DIAS_PREVISTOS = "dias previstos de trabalho"
    # identificadores
    PEDIDO = "pedido"
    NOTA_FISCAL = "nota fiscal"
    CODIGO = "código"
    # categorias
    CLIENTE = "cliente"
    PRODUTO = "produto"
    REGIAO = "região"
    TRANSPORTADORA = "transportadora"
    VENDEDOR = "vendedor"
    FORNECEDOR = "fornecedor"
    COLABORADOR = "colaborador"
    DEPARTAMENTO = "departamento"
    CARGO = "cargo"
    STATUS = "status"


@dataclass(frozen=True)
class _Regra:
    papel: Papel
    tipos: frozenset[TipoColuna]
    padrao: re.Pattern
    exceto: re.Pattern | None = None


D = frozenset({TipoColuna.DATA})
N = frozenset({TipoColuna.NUMERO})
T = frozenset({TipoColuna.TEXTO})
N_OU_T = N | T
_NOME_DE_DATA = re.compile(r"\b(data|dt)\b")


def _r(papel, tipos, padrao, exceto=None) -> _Regra:
    return _Regra(papel, tipos, re.compile(padrao), exceto)


# Ordem importa: a primeira regra que bate vence.
_REGRAS = (
    _r(Papel.DATA_VENCIMENTO, D, r"\b(venc|vcto)"),
    _r(Papel.DATA_ADMISSAO, D, r"\b(admiss|contratac)"),
    _r(Papel.DATA_DESLIGAMENTO, D, r"\b(deslig|demiss|rescis)"),
    _r(Papel.DATA_PREVISTA, D, r"\b(previs|prometid|agendad|prazo)"),
    _r(Papel.DATA_PAGAMENTO, D, r"\b(pagament|pgto|pagto|baixa|liquidac|quitac)"),
    _r(Papel.DATA_ENTREGA, D, r"\b(entreg|receb|chegada)"),
    _r(Papel.DATA_PEDIDO, D, r"\b(pedido|venda|compra|solicitac|ordem)"),
    _r(Papel.DATA_EXPEDICAO, D, r"\b(emissao|faturament|expedic|embarque|coleta|saida|nf\b|nota)"),
    _r(Papel.DATA, D, r""),  # qualquer outra coluna de datas
    _r(Papel.FRETE, N, r"\bfrete"),
    _r(Papel.CUSTO_UNITARIO, N, r"\bcusto (unit|medio|un\b)|\bcmv unit"),
    _r(Papel.PRECO_UNITARIO, N, r"\bunitari|\b(preco|valor|vlr|vl) unit"),
    _r(Papel.PESO, N, r"\b(peso|kg|kilos?|quilos?|tonelad)"),
    # "Estoque Mínimo" antes de "Estoque"; os dois antes de QUANTIDADE ("Qtd em Estoque")
    _r(Papel.ESTOQUE_MINIMO, N, r"\b(estoque|saldo|qtd|qtde|quantidade) (minim|de seguranca)"
       r"|\bponto de (pedido|reposicao)"),
    _r(Papel.ESTOQUE, N, r"\b(estoque|em maos)\b|\bsaldo (fisico|atual|disponivel)"),
    _r(Papel.CONSUMO, N, r"\b(consumo|demanda)"),
    _r(Papel.QUANTIDADE_ENTREGUE, N,
       r"\b(qtd|qtde|quant\w*) (entregue|atendid|recebid|faturad)"),
    _r(Papel.QUANTIDADE, N, r"\b(qtd|qtde|quant|volumes?|unidades|itens)"),
    _r(Papel.SALARIO, N, r"\b(salari|remuneraca|proventos)"),
    _r(Papel.FALTAS, N, r"\b(faltas?|ausencias?|absenteismo)\b"),
    _r(Papel.DIAS_PREVISTOS, N, r"\bdias? (uteis|trabalhaveis|previstos|programados|de trabalho)"),
    _r(Papel.VALOR_PAGO, N, r"\b(valor|vlr|vl) (pago|recebido|baixado|liquidado)\b"),
    _r(Papel.VALOR, N, r"\b(valor|vlr|vl|total|montante|preco|r)\b|\b(faturament|receita)"),
    _r(Papel.PEDIDO, N_OU_T, r"\b(pedido|ordem|order|po)\b", exceto=_NOME_DE_DATA),
    _r(Papel.NOTA_FISCAL, N_OU_T, r"\b(nf|nfe|nota|danfe)\b", exceto=_NOME_DE_DATA),
    _r(Papel.CODIGO, N, r"\b(codigo|cod|id|matricula)\b"),  # número que identifica, não soma
    _r(Papel.FORNECEDOR, T, r"\b(fornecedor|fabricante|credor|favorecido)"),
    _r(Papel.COLABORADOR, T, r"\b(colaborador|funcionari|empregad)"),
    _r(Papel.DEPARTAMENTO, T, r"\b(departamento|depto|setor|area|lotacao|centro de custo)\b"),
    _r(Papel.CARGO, T, r"\b(cargo|funcao)\b"),
    _r(Papel.CLIENTE, T, r"\b(cliente|destinatari|comprador|razao social)"),
    _r(Papel.PRODUTO, T, r"\b(produto|item|material|sku|mercadoria)"),
    _r(Papel.REGIAO, T, r"\b(regiao|uf|estado|cidade|municipio|destino|rota|praca)\b"),
    _r(Papel.TRANSPORTADORA, T, r"\b(transportador|transp|carrier)"),
    _r(Papel.VENDEDOR, T, r"\b(vendedor|representante|consultor)"),
    _r(Papel.STATUS, T, r"\b(status|situacao)\b"),
)


def normalizar_nome(nome: str) -> str:
    """'  Dt. Emissão (NF) ' -> 'dt emissao nf'; 'Nº Pedido' -> 'numero pedido'."""
    texto = re.sub(r"\b[nN][º°]\s*", "numero ", nome)
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def papel_da_coluna(nome: str, tipo: TipoColuna) -> Papel | None:
    normalizado = normalizar_nome(nome)
    for regra in _REGRAS:
        if tipo not in regra.tipos or not regra.padrao.search(normalizado):
            continue
        if regra.exceto and regra.exceto.search(normalizado):
            continue
        return regra.papel
    return None


def reconhecer_papeis(tipos: dict[str, TipoColuna]) -> dict[str, Papel]:
    """Papel de cada coluna reconhecida. Colunas sem papel claro ficam de fora."""
    papeis = {nome: papel_da_coluna(nome, tipo) for nome, tipo in tipos.items()}
    papeis = {nome: papel for nome, papel in papeis.items() if papel is not None}
    # "Data de Recebimento" é a chegada da mercadoria na logística, mas, numa planilha
    # com vencimento (contas a receber), é o dia em que o dinheiro entrou.
    presentes = set(papeis.values())
    if Papel.DATA_VENCIMENTO in presentes and Papel.DATA_PAGAMENTO not in presentes:
        for nome, papel in papeis.items():
            if papel is Papel.DATA_ENTREGA and "receb" in normalizar_nome(nome):
                papeis[nome] = Papel.DATA_PAGAMENTO
    return papeis
