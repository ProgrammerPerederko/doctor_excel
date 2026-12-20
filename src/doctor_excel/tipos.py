"""Reconhece números e datas que chegaram como texto.

Planilha brasileira raramente traz número "limpo": vem "R$ 1.234,56", "15%",
"(150,00)" ou um "980" salvo como texto. Este módulo concentra essas regras num
lugar só, porque três partes do projeto precisam delas:
- ingestão: diferenciar a linha de cabeçalho das linhas de dados (bug #9);
- qualidade: apontar números salvos como texto (issue #4);
- tratamento: converter as colunas para o tipo certo (issue #10).
"""

from __future__ import annotations

import re
from datetime import datetime

_SIMBOLOS_IGNORADOS = ("R$", "US$", "$", "%")
_ESPACOS = re.compile(r"\s+")  # \s também pega o espaço "invisível" (\xa0) do Excel
_SO_DIGITOS_E_SEPARADORES = re.compile(r"^\d[\d.,]*$")
_MILHAR_COM_PONTO = re.compile(r"^\d{1,3}(\.\d{3})+$")    # 1.234 / 2.500.000
_MILHAR_COM_VIRGULA = re.compile(r"^\d{1,3}(,\d{3})+$")   # 1,234 / 2,500,000
_NUMERO_FINAL = re.compile(r"^\d+(\.\d+)?$")

# Formato do strptime -> nome que o usuário reconhece. A ordem importa: "%d/%m/%y"
# vem antes de "%d/%m/%Y", senão "5/1/26" seria lido como o ano 26 depois de Cristo.
_FORMATOS_DE_DATA = {
    "%d/%m/%y": "DD/MM/AA",
    "%d/%m/%Y": "DD/MM/AAAA",
    "%d-%m-%Y": "DD-MM-AAAA",
    "%d.%m.%Y": "DD.MM.AAAA",
    "%Y-%m-%d": "AAAA-MM-DD",
    "%d/%m/%Y %H:%M": "DD/MM/AAAA HH:MM",
    "%d/%m/%Y %H:%M:%S": "DD/MM/AAAA HH:MM:SS",
    "%Y-%m-%d %H:%M:%S": "AAAA-MM-DD HH:MM:SS",
}


def interpretar_numero(texto: str) -> float | None:
    """Converte um texto em número ou devolve None se ele não for número.

    Ambiguidade conhecida: "1.234" e "1,234" podem ser mil duzentos e trinta e
    quatro ou um vírgula alguma coisa. Como o projeto é para planilhas
    brasileiras, ponto com grupos de 3 dígitos é milhar e vírgula sozinha é
    decimal. A exceção é vírgula separando grupos de 3 mais de uma vez
    ("2,500,000"), que só faz sentido como milhar americano.
    """
    limpo = texto.strip()
    for simbolo in _SIMBOLOS_IGNORADOS:
        limpo = limpo.replace(simbolo, "")
    limpo = _ESPACOS.sub("", limpo)

    negativo = False
    if limpo.startswith("(") and limpo.endswith(")"):
        negativo, limpo = True, limpo[1:-1]
    elif limpo.startswith("-"):
        negativo, limpo = True, limpo[1:]

    if not _SO_DIGITOS_E_SEPARADORES.match(limpo):
        return None

    normalizado = _normalizar_separadores(limpo)
    if normalizado is None or not _NUMERO_FINAL.match(normalizado):
        return None
    valor = float(normalizado)
    return -valor if negativo else valor


def _normalizar_separadores(texto: str) -> str | None:
    """Deixa o número no formato que o Python entende: só ponto, e só como decimal."""
    tem_ponto, tem_virgula = "." in texto, "," in texto
    if tem_ponto and tem_virgula:
        # o separador que aparece por último é o decimal: 1.234,56 (BR) ou 1,234.56 (EUA)
        if texto.rfind(",") > texto.rfind("."):
            return texto.replace(".", "").replace(",", ".")
        return texto.replace(",", "")
    if tem_virgula:
        if texto.count(",") > 1:
            return texto.replace(",", "") if _MILHAR_COM_VIRGULA.match(texto) else None
        return texto.replace(",", ".")
    if tem_ponto and _MILHAR_COM_PONTO.match(texto):
        return texto.replace(".", "")
    return texto


def formato_da_data(texto: str) -> str | None:
    """Devolve o formato da data ("DD/MM/AAAA") ou None se o texto não for data.

    Usa datetime.strptime em vez de só uma expressão regular para recusar
    datas impossíveis, como 32/01/2026 ou mês 13.
    """
    limpo = texto.strip()
    for formato, nome in _FORMATOS_DE_DATA.items():
        try:
            datetime.strptime(limpo, formato)
        except ValueError:
            continue
        return nome
    return None


def interpretar_data(texto: str) -> datetime | None:
    """Converte o texto em data, usando o primeiro formato conhecido que servir."""
    limpo = texto.strip()
    for formato in _FORMATOS_DE_DATA:
        try:
            return datetime.strptime(limpo, formato)
        except ValueError:
            continue
    return None


def parece_data(texto: str) -> bool:
    """True se o texto é uma data válida num dos formatos comuns no Brasil."""
    return formato_da_data(texto) is not None


def parece_valor(texto: str) -> bool:
    """True para conteúdo típico de linha de dados (número ou data), não de cabeçalho."""
    return interpretar_numero(texto) is not None or parece_data(texto)
