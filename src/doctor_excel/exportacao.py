"""Exportação da silver: a planilha tratada que a pessoa baixa.

Segurança: um texto que começa com =, +, -, @ (ou tab/enter) pode ser
executado como fórmula quando o arquivo é aberto no Excel. Isso se chama
injeção de fórmula (formula injection). Uma planilha enviada por qualquer
pessoa pode trazer, por exemplo, =HYPERLINK("http://site-malicioso", ...).

- No .xlsx, a célula é gravada explicitamente como TEXTO: aparece igual,
  mas nunca roda.
- No .csv não existe tipo de célula, então seguimos a recomendação da OWASP
  e colocamos um apóstrofo (') na frente.

Isso vale também para a aba de alterações, que mostra os valores originais.
"""
from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from openpyxl import Workbook

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM
from doctor_excel.tratamento import ResultadoTratamento

COLUNA_LINHA_ORIGINAL = "Linha no arquivo original"
_INICIO_PERIGOSO = ("=", "+", "-", "@", "\t", "\r")
_FORMATO_DATA = "DD/MM/YYYY"


def e_formula_perigosa(valor: object) -> bool:
    return isinstance(valor, str) and valor.startswith(_INICIO_PERIGOSO)


def _para_planilha(resultado: ResultadoTratamento) -> pd.DataFrame:
    dados = resultado.dados.copy()
    linha_original = dados.pop(COLUNA_LINHA_ORIGEM)
    dados[COLUNA_LINHA_ORIGINAL] = linha_original
    return dados


def _celula(valor: object) -> object:
    """Converte o valor do pandas no que o openpyxl entende (NaN/NaT viram vazio)."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    if isinstance(valor, pd.Timestamp):
        return valor.to_pydatetime()
    return valor


def _escrever_aba(aba, cabecalho: list[str], linhas) -> None:
    aba.append(cabecalho)
    for linha in linhas:
        aba.append([_celula(v) for v in linha])
    for linha in aba.iter_rows(min_row=2):
        for celula in linha:
            if e_formula_perigosa(celula.value):
                celula.data_type = "s"  # texto: aparece igual, mas o Excel não executa
            elif isinstance(celula.value, datetime):
                celula.number_format = _FORMATO_DATA


def exportar_excel(resultado: ResultadoTratamento) -> bytes:
    """Arquivo .xlsx com a aba "Dados tratados" e a aba "Alterações"."""
    dados = _para_planilha(resultado)
    livro = Workbook()
    aba_dados = livro.active
    aba_dados.title = "Dados tratados"
    _escrever_aba(aba_dados, list(dados.columns), dados.itertuples(index=False))

    aba_alteracoes = livro.create_sheet("Alterações")
    _escrever_aba(aba_alteracoes, ["Linha", "Coluna", "Antes", "Depois", "Motivo"],
                  ((a.linha, a.coluna, a.antes, a.depois, a.motivo)
                   for a in resultado.alteracoes))

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _texto_csv(valor: object) -> str:
    valor = _celula(valor)
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float):
        return f"{valor:.2f}".replace(".", ",")
    texto = str(valor)
    return f"'{texto}" if e_formula_perigosa(texto) else texto


def exportar_csv(resultado: ResultadoTratamento) -> bytes:
    """CSV no padrão do Excel brasileiro: ponto e vírgula, vírgula decimal, DD/MM/AAAA.

    Usa utf-8-sig (com BOM) para o Excel abrir os acentos certos.
    """
    dados = _para_planilha(resultado).map(_texto_csv)
    return dados.to_csv(sep=";", index=False).encode("utf-8-sig")
