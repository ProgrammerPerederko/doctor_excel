"""Dados impossíveis: o que uma coluna diz contra outra, ou contra a realidade.

- Datas fora de ordem: a entrega antes do pedido, o pagamento antes da emissão, o
  desligamento antes da admissão. Uma delas está errada, e o site não sabe qual.
- Negativos onde não existe negativo: custo, preço, salário, faltas.

O diagnóstico aponta cada linha assim, e os indicadores as deixam de fora: senão saem
números como um lead time de -2,5 dias. Fica num módulo próprio porque precisa dos
papéis das colunas (papeis.py), que dependem do tratamento, que depende da qualidade.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM
from doctor_excel.papeis import Papel as P
from doctor_excel.papeis import papel_da_coluna, reconhecer_papeis
from doctor_excel.qualidade import Dimensao, Gravidade, Problema, Verificacao
from doctor_excel.tratamento import TipoColuna, converter_tipos, inferir_tipo

# (a que vem antes, a que vem depois, o que está errado quando a ordem se inverte)
ORDEM_DAS_DATAS = (
    (P.DATA_PEDIDO, P.DATA_PREVISTA, "data prevista antes do pedido"),
    (P.DATA_PEDIDO, P.DATA_EXPEDICAO, "expedição antes do pedido"),
    (P.DATA_PEDIDO, P.DATA_ENTREGA, "entrega antes do pedido"),
    (P.DATA_EXPEDICAO, P.DATA_ENTREGA, "entrega antes da expedição"),
    # no financeiro, a coluna "Emissão" tem o papel de data de expedição
    (P.DATA_EXPEDICAO, P.DATA_PAGAMENTO, "pagamento antes da emissão"),
    (P.DATA_ADMISSAO, P.DATA_DESLIGAMENTO, "desligamento antes da admissão"),
)
# Números que não existem negativos. Valor e quantidade ficam de fora de propósito:
# negativo ali pode ser estorno ou devolução.
NAO_NEGATIVOS = frozenset({
    P.CUSTO_UNITARIO, P.PRECO_UNITARIO, P.FRETE, P.PESO, P.SALARIO, P.FALTAS,
    P.DIAS_PREVISTOS, P.ESTOQUE_MINIMO, P.CONSUMO,
})
# Estoque negativo é erro de baixa, mas o item existe: o problema aparece no
# diagnóstico, e a linha continua nos indicadores (conta como "sem estoque").
SO_AVISO = frozenset({P.ESTOQUE})


@dataclass(frozen=True)
class Incoerencia:
    codigo: str
    descricao: str
    dimensao: Dimensao
    coluna: str
    linhas: pd.Series  # máscara: True nas linhas com o problema
    fora_dos_indicadores: bool


def incoerencias(dados: pd.DataFrame, tipos: dict[str, TipoColuna]) -> list[Incoerencia]:
    """As incoerências de uma planilha já convertida (datas como datas, números como números)."""
    papeis = reconhecer_papeis(tipos)

    def coluna(papel: P) -> str | None:
        return next((nome for nome, p in papeis.items() if p is papel), None)

    achadas = []
    for antes, depois, texto in ORDEM_DAS_DATAS:
        primeira, segunda = coluna(antes), coluna(depois)
        if not primeira or not segunda or tipos.get(primeira) is not TipoColuna.DATA \
                or tipos.get(segunda) is not TipoColuna.DATA:
            continue
        # Compara só o dia: pedido às 15h e entrega às 9h do mesmo dia está certo.
        mascara = dados[segunda].dt.normalize() < dados[primeira].dt.normalize()
        if mascara.any():
            achadas.append(Incoerencia(
                "datas_fora_de_ordem",
                f"{mascara.sum()} linha(s) com {texto}: '{segunda}' vem antes de '{primeira}'. "
                "Uma das duas datas está errada; essas linhas ficam fora dos indicadores",
                Dimensao.CONSISTENCIA, segunda, mascara, True))
    for nome, papel in papeis.items():
        if papel not in NAO_NEGATIVOS | SO_AVISO or tipos.get(nome) is not TipoColuna.NUMERO:
            continue
        mascara = dados[nome] < 0
        if mascara.any():
            fora = papel in NAO_NEGATIVOS
            consequencia = ("essas linhas ficam fora dos indicadores" if fora
                            else "nos indicadores, ele vale zero")
            achadas.append(Incoerencia(
                "negativo_impossivel",
                f"{mascara.sum()} valor(es) negativo(s) numa coluna de {papel.value}, que não "
                f"pode ser negativa; {consequencia}",
                Dimensao.VALIDADE, nome, mascara, fora))
    return achadas


def linhas_fora_dos_indicadores(dados: pd.DataFrame, tipos: dict[str, TipoColuna]) -> pd.Series:
    """True nas linhas que os indicadores devem ignorar."""
    fora = pd.Series(False, index=dados.index)
    for incoerencia in incoerencias(dados, tipos):
        if incoerencia.fora_dos_indicadores:
            fora |= incoerencia.linhas
    return fora


# O vencimento entra porque muda o papel de "Data de Recebimento" (ver papeis.py).
_DATAS_QUE_IMPORTAM = {p for par in ORDEM_DAS_DATAS for p in par[:2]} | {P.DATA_VENCIMENTO}


AMOSTRA = 200  # valores olhados antes de decidir se vale converter a coluna inteira


def _pode_importar(nome: str, serie: pd.Series) -> bool:
    """A coluna pode ter um papel que a coerência confere? Primeiro pelo nome; depois,
    numa amostra, pelo tipo. Sem a amostra, uma coluna "Pedido" com 50 mil códigos
    seria testada inteira como "data do pedido", em vários formatos de data cada."""
    candidatos = {papel_da_coluna(nome, TipoColuna.DATA) in _DATAS_QUE_IMPORTAM: TipoColuna.DATA,
                  papel_da_coluna(nome, TipoColuna.NUMERO) in NAO_NEGATIVOS | SO_AVISO:
                      TipoColuna.NUMERO}
    tipos_possiveis = {tipo for serve, tipo in candidatos.items() if serve}
    if not tipos_possiveis:
        return False
    return inferir_tipo(serie.dropna().head(AMOSTRA)) in tipos_possiveis


class DadosImpossiveis(Verificacao):
    """Roda no diagnóstico, sobre a planilha crua: converte uma cópia e procura incoerências."""

    def verificar(self, dados):
        # A conversão precisa de nomes únicos; colunas repetidas já têm o seu próprio problema.
        dados = dados.loc[:, ~dados.columns.duplicated()]
        # Converter é a parte cara: só as colunas que, pelo nome, podem interessar.
        colunas = [n for n in dados.columns
                   if n == COLUNA_LINHA_ORIGEM or _pode_importar(str(n), dados[n])]
        convertidos, tipos, _ = converter_tipos(dados[colunas])
        return [
            Problema(i.codigo, i.descricao, i.dimensao, Gravidade.ALTA, coluna=i.coluna,
                     linhas=tuple(int(n) for n in convertidos.loc[i.linhas, COLUNA_LINHA_ORIGEM]))
            for i in incoerencias(convertidos, tipos)
        ]


VERIFICACOES_DE_COERENCIA = [DadosImpossiveis()]
