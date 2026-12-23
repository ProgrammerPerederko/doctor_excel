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
from doctor_excel.qualidade import (
    e_erro_do_excel,
    e_vazio_disfarcado,
    formas_padronizadas,
    limites_de_outlier,
    linhas_de_total,
)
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

def _chave(valor: object) -> tuple[type, object]:
    """Chave para lembrar conversões. O tipo entra junto: 1, 1.0 e True têm o mesmo hash."""
    return type(valor), valor


def _convertidos(valores: pd.Series, converter) -> pd.Series:
    """Converte cada valor DIFERENTE uma vez só. Numa coluna de 50 mil datas, a mesma data
    aparece centenas de vezes: interpretar cada célula de novo era o que deixava lento."""
    lembrados = {}
    resultado = []
    for valor in valores:
        chave = _chave(valor)
        if chave not in lembrados:
            lembrados[chave] = converter(valor)
        resultado.append(lembrados[chave])
    return pd.Series(resultado, index=valores.index, dtype=object)


def inferir_tipo(serie: pd.Series) -> TipoColuna:
    preenchidos = serie.dropna()
    if preenchidos.empty:
        return TipoColuna.TEXTO
    if _convertidos(preenchidos, _como_numero).notna().mean() >= PROPORCAO_DO_TIPO:
        return TipoColuna.NUMERO
    if _convertidos(preenchidos, _como_data).notna().mean() >= PROPORCAO_DO_TIPO:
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
        preenchidos = dados[nome].dropna()
        ja_convertidos = dict(zip(preenchidos.index, _convertidos(preenchidos, converter),
                                  strict=True))
        for indice, linha, valor in zip(dados.index, dados[COLUNA_LINHA_ORIGEM], dados[nome],
                                        strict=True):
            if pd.isna(valor):
                novos.append(None)
                continue
            novo = ja_convertidos[indice]
            if novo is None:
                alteracoes.append(Alteracao(int(linha), nome, valor, None, motivo_falha))
            elif isinstance(valor, str):
                alteracoes.append(Alteracao(int(linha), nome, valor, novo, motivo_convertido))
            novos.append(novo)
        convertidos[nome] = pd.Series(novos, index=dados.index, dtype=dtype)
    return convertidos, tipos, alteracoes


# ---------- tratamento completo (configurável) ----------

@dataclass(frozen=True)
class Opcoes:
    """O que corrigir. Cada correção pode ser desligada.

    Limpar outliers vem desligado: um valor muito fora do padrão pode ser uma
    venda grande de verdade, então só sai se a pessoa pedir.
    """
    remover_linhas_vazias: bool = True
    remover_linhas_de_total: bool = True
    tirar_espacos: bool = True
    limpar_vazios_disfarcados: bool = True
    limpar_erros_do_excel: bool = True
    converter_tipos: bool = True
    remover_linhas_duplicadas: bool = True
    limpar_outliers: bool = False
    padronizar_variacoes: bool = True


@dataclass
class ResultadoTratamento:
    dados: pd.DataFrame
    tipos: dict[str, TipoColuna]
    alteracoes: list[Alteracao]


def _texto_curto(valor: object) -> str:
    """Valor como uma pessoa escreveria: 24/01/2026 (e não 2026-01-24 00:00:00),
    45039 (e não 45039.0)."""
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float):
        if valor.is_integer():
            return str(int(valor))
        return f"{valor:.2f}".replace(".", ",")
    return str(valor)


def _resumo_da_linha(linha: pd.Series) -> str:
    return " | ".join(_texto_curto(v) for v in linha if pd.notna(v))


def _remover_linhas(dados, mascara, motivo, alteracoes):
    """Tira as linhas marcadas e registra cada uma. `motivo` pode ser texto ou função."""
    for indice in dados.index[mascara]:
        linha = dados.loc[indice]
        texto = motivo(indice) if callable(motivo) else motivo
        alteracoes.append(Alteracao(int(linha[COLUNA_LINHA_ORIGEM]), None,
                                    _resumo_da_linha(linha.drop(COLUNA_LINHA_ORIGEM)),
                                    None, texto))
    return dados[~mascara]


def _corrigir_celulas(dados, regra, corrigir, motivo, alteracoes):
    """Aplica `corrigir` em toda célula em que `regra` é verdadeira, registrando cada uma."""
    for nome in (n for n in dados.columns if n != COLUNA_LINHA_ORIGEM):
        coluna = dados[nome]
        for indice in coluna.index[coluna.map(regra)]:
            antes = coluna.at[indice]
            depois = corrigir(antes)
            alteracoes.append(Alteracao(int(dados.at[indice, COLUNA_LINHA_ORIGEM]), nome,
                                        antes, depois, motivo))
            dados.at[indice, nome] = depois


def _padronizar_variacoes(dados, alteracoes):
    """'sudeste' e 'SUDESTE' viram 'Sudeste' (a forma mais usada na coluna)."""
    for nome in (n for n in dados.columns if n != COLUNA_LINHA_ORIGEM):
        coluna = dados[nome]
        padrao = formas_padronizadas(coluna)
        for indice in coluna.index[coluna.map(lambda v, p=padrao: isinstance(v, str)
                                              and v.strip() in p)]:
            antes = coluna.at[indice]
            depois = padrao[antes.strip()]
            linha = int(dados.at[indice, COLUNA_LINHA_ORIGEM])
            alteracoes.append(Alteracao(linha, nome, antes, depois,
                                        "variação de escrita padronizada (forma mais usada)"))
            dados.at[indice, nome] = depois


def _arrumar_nomes(dados, tirar_espacos, alteracoes):
    """Nomes de coluna sem espaço nas pontas (se pedido) e sempre únicos.

    Nome único não é opcional: sem ele, dados["Valor"] devolveria duas colunas
    e a conversão de tipos não saberia qual converter.
    """
    usados: set[str] = set()
    novos = []
    for nome in dados.columns:
        if nome == COLUNA_LINHA_ORIGEM:
            novos.append(nome)
            continue
        base = nome.strip() if tirar_espacos else nome
        final, contador = base, 2
        while final in usados:
            final, contador = f"{base} ({contador})", contador + 1
        usados.add(final)
        novos.append(final)
        if final != nome:
            motivos = []
            if base != nome:
                motivos.append("espaço no nome removido")
            if final != base:
                motivos.append("nome repetido: coluna renomeada")
            alteracoes.append(Alteracao(None, nome, nome, final, "; ".join(motivos)))
    dados.columns = novos
    return dados


def _remover_duplicadas(dados, alteracoes):
    so_dados = dados.drop(columns=COLUNA_LINHA_ORIGEM)
    preenchidas = so_dados.notna().any(axis=1)
    copias = so_dados.duplicated(keep="first") & preenchidas
    if not copias.any():
        return dados
    # para cada cópia, acha a linha original (a primeira com o mesmo conteúdo)
    chaves = so_dados.astype(str).apply(tuple, axis=1)
    primeira = {}
    for indice, chave in chaves.items():
        primeira.setdefault(chave, int(dados.at[indice, COLUNA_LINHA_ORIGEM]))
    return _remover_linhas(dados, copias,
                           lambda i: f"cópia da linha {primeira[chaves[i]]} removida",
                           alteracoes)


def _limpar_outliers(dados, tipos, alteracoes):
    for nome, tipo in tipos.items():
        if tipo is not TipoColuna.NUMERO:
            continue
        numeros = dados[nome].map(_como_numero).astype(float)
        limites = limites_de_outlier(numeros)
        if limites is None:
            continue
        minimo, maximo = limites
        fora = (numeros < minimo) | (numeros > maximo)
        for indice in dados.index[fora]:
            alteracoes.append(Alteracao(int(dados.at[indice, COLUNA_LINHA_ORIGEM]), nome,
                                        dados.at[indice, nome], None, "outlier: virou vazio"))
            dados.at[indice, nome] = float("nan")


def tratar(bronze: pd.DataFrame, opcoes: Opcoes | None = None) -> ResultadoTratamento:
    """Leva a bronze para a silver aplicando as correções escolhidas, nesta ordem:

    1. linhas vazias e linhas de total saem primeiro, para não atrapalharem o resto;
    2. espaços, vazios disfarçados, erros do Excel e variações de escrita ('sudeste' vira
       'Sudeste'), para a conversão receber valores limpos;
    3. conversão de tipos;
    4. duplicadas por último, porque "Ana " e "Ana" só viram cópias depois de limpos;
    5. outliers, só se pedido.
    """
    opcoes = opcoes or Opcoes()
    alteracoes: list[Alteracao] = []
    dados = bronze.copy()  # a bronze nunca é alterada

    if opcoes.remover_linhas_vazias:
        vazias = dados.drop(columns=COLUNA_LINHA_ORIGEM).isna().all(axis=1)
        dados = _remover_linhas(dados, vazias, "linha vazia removida", alteracoes)
    if opcoes.remover_linhas_de_total:
        dados = _remover_linhas(dados, linhas_de_total(dados),
                                "linha de total removida: contava o valor duas vezes", alteracoes)

    dados = _arrumar_nomes(dados, opcoes.tirar_espacos, alteracoes)
    if opcoes.tirar_espacos:
        _corrigir_celulas(dados, lambda v: isinstance(v, str) and v != v.strip()
                          and v.strip() != "", str.strip, "espaço sobrando removido", alteracoes)
    if opcoes.limpar_vazios_disfarcados:
        _corrigir_celulas(dados, e_vazio_disfarcado, lambda _: None,
                          "vazio disfarçado: virou vazio", alteracoes)
    if opcoes.limpar_erros_do_excel:
        _corrigir_celulas(dados, e_erro_do_excel, lambda _: None,
                          "erro do Excel: virou vazio", alteracoes)
    if opcoes.padronizar_variacoes:
        _padronizar_variacoes(dados, alteracoes)

    if opcoes.converter_tipos:
        dados, tipos, conversoes = converter_tipos(dados)
        alteracoes.extend(conversoes)
    else:
        tipos = {n: inferir_tipo(dados[n]) for n in dados.columns if n != COLUNA_LINHA_ORIGEM}

    if opcoes.remover_linhas_duplicadas:
        dados = _remover_duplicadas(dados, alteracoes)
    if opcoes.limpar_outliers:
        _limpar_outliers(dados, tipos, alteracoes)

    return ResultadoTratamento(dados.reset_index(drop=True), tipos, alteracoes)
