"""Ingestão — camada bronze.

Responsabilidade única: ler a planilha e entregar os dados EXATAMENTE como
vieram, só descobrindo onde está o cabeçalho. Nada de converter tipo,
tirar espaço ou apagar linha: isso é trabalho das próximas camadas.

Junto com os dados vão os metadados da ingestão (nome do arquivo, hash,
horário e linha de origem). Eles permitem rastrear qualquer valor tratado
de volta até a célula original (linhagem).
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from doctor_excel.tipos import parece_valor

EXTENSOES_EXCEL = {".xlsx", ".xlsm"}
EXTENSAO_CSV = ".csv"
ENCODINGS_CSV = ("utf-8-sig", "latin-1")  # utf-8 primeiro; Excel BR costuma salvar em latin-1
LINHAS_PARA_PROCURAR_CABECALHO = 20
COLUNA_LINHA_ORIGEM = "_linha_origem"
PREFIXO_COLUNA_SEM_NOME = "coluna_"
# Um .xlsx é um zip. Um arquivo de 10 MB pode ser montado para virar gigabytes ao
# abrir ("bomba zip") e derrubar o servidor. 200 MB descompactados é folga de sobra
# para uma planilha de verdade.
TAMANHO_MAXIMO_DESCOMPACTADO = 200 * 1024 * 1024


class ErroDeIngestao(Exception):
    """Base de todos os erros desta etapa, para a API tratar de uma vez só."""


class FormatoNaoSuportado(ErroDeIngestao):
    pass


class PlanilhaVazia(ErroDeIngestao):
    pass


class ArquivoInvalido(ErroDeIngestao):
    """Arquivo corrompido ou malformado: é erro de quem enviou, não bug nosso."""


@dataclass(frozen=True)
class PlanilhaBruta:
    dados: pd.DataFrame
    arquivo: str
    hash_sha256: str
    linha_cabecalho: int
    ingerido_em: datetime


# Uma planilha enorme ocupa o banco (e a CPU) sozinha: no Supabase grátis, umas poucas
# de 100 mil linhas encheriam os 500 MB. Acima disto, a planilha é recusada.
MAXIMO_DE_LINHAS = int(os.environ.get("DOCTOR_EXCEL_MAXIMO_DE_LINHAS", "50000"))


def _numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def ler_arquivo(caminho: str | Path) -> PlanilhaBruta:
    caminho = Path(caminho)
    return ler_planilha(caminho.read_bytes(), caminho.name)


def ler_planilha(conteudo: bytes, nome_arquivo: str) -> PlanilhaBruta:
    """Recebe bytes (e não um caminho) porque no site o arquivo chega pelo upload."""
    bruto = _carregar_sem_cabecalho(conteudo, nome_arquivo)
    if len(bruto) > MAXIMO_DE_LINHAS:
        raise ArquivoInvalido(
            f"'{nome_arquivo}' tem {_numero(len(bruto))} linhas, e o limite é "
            f"{_numero(MAXIMO_DE_LINHAS)}. Divida a planilha em partes menores.")
    if bruto.dropna(how="all").empty:
        raise PlanilhaVazia(f"'{nome_arquivo}' não tem nenhum dado")

    linha_cabecalho = _detectar_linha_cabecalho(bruto)
    return PlanilhaBruta(
        dados=_aplicar_cabecalho(bruto, linha_cabecalho),
        arquivo=nome_arquivo,
        hash_sha256=hashlib.sha256(conteudo).hexdigest(),
        linha_cabecalho=linha_cabecalho,
        ingerido_em=datetime.now(UTC),
    )


def _carregar_sem_cabecalho(conteudo: bytes, nome_arquivo: str) -> pd.DataFrame:
    extensao = Path(nome_arquivo).suffix.lower()
    # dtype=object + keep_default_na=False: o pandas não converte nada sozinho.
    # Sem isso, 'N/A' viraria vazio e '00123' viraria 123 sem ninguém saber.
    opcoes = {"header": None, "dtype": object, "keep_default_na": False, "na_values": [""]}

    if extensao in EXTENSOES_EXCEL:
        _checar_tamanho_descompactado(conteudo, nome_arquivo)
        try:
            bruto = pd.read_excel(io.BytesIO(conteudo), **opcoes)
        except (ValueError, KeyError, zipfile.BadZipFile) as erro:
            raise ArquivoInvalido(
                f"'{nome_arquivo}' parece corrompido ou não é um Excel de verdade"
            ) from erro
        _recuperar_erros_do_excel(conteudo, bruto)
    elif extensao == EXTENSAO_CSV:
        texto = _decodificar(conteudo)
        if not texto.strip():
            raise PlanilhaVazia(f"'{nome_arquivo}' não tem nenhum dado")
        try:
            # sep=None: o pandas descobre sozinho se o separador é vírgula ou ponto e vírgula
            bruto = pd.read_csv(io.StringIO(texto), sep=None, engine="python", **opcoes)
        except (ValueError, csv.Error) as erro:  # ParserError do pandas herda de ValueError
            raise ArquivoInvalido(
                f"Não foi possível entender as colunas de '{nome_arquivo}'"
            ) from erro
    else:
        raise FormatoNaoSuportado(
            f"Formato '{extensao or 'sem extensão'}' não suportado. Use .xlsx ou .csv"
        )
    bruto.index = bruto.index + 1  # índice passa a ser o número da linha no Excel
    return bruto


def _checar_tamanho_descompactado(conteudo: bytes, nome_arquivo: str) -> None:
    """Soma o tamanho que cada parte do zip terá depois de aberta, sem abrir nada."""
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            total = sum(item.file_size for item in pacote.infolist())
    except zipfile.BadZipFile as erro:
        raise ArquivoInvalido(
            f"'{nome_arquivo}' parece corrompido ou não é um Excel de verdade"
        ) from erro
    if total > TAMANHO_MAXIMO_DESCOMPACTADO:
        raise ArquivoInvalido(f"'{nome_arquivo}' fica grande demais quando descompactado")


def _recuperar_erros_do_excel(conteudo: bytes, bruto: pd.DataFrame) -> None:
    """Devolve o texto das células de erro (#REF!, #DIV/0!) que o pandas apagou.

    O pandas lê uma célula de erro como vazio. Sem esta etapa, uma fórmula
    quebrada sumiria sem deixar rastro e a qualidade nunca conseguiria apontar.
    O openpyxl relê o arquivo e marca essas células com data_type "e".
    Funciona porque o pandas mantém as linhas e colunas vazias do começo, então
    a posição de cada célula bate com a do Excel.
    """
    livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    try:
        for linha in livro.worksheets[0].iter_rows():
            for celula in linha:
                if celula.data_type != "e":
                    continue
                posicao = (celula.row - 1, celula.column - 1)  # Excel conta a partir de 1
                if posicao[0] < bruto.shape[0] and posicao[1] < bruto.shape[1]:
                    bruto.iat[posicao] = str(celula.value)
    finally:
        livro.close()


def _decodificar(conteudo: bytes) -> str:
    for encoding in ENCODINGS_CSV:
        try:
            return conteudo.decode(encoding)
        except UnicodeDecodeError:
            continue
        # latin-1 aceita qualquer byte, então nunca chegamos aqui; é só garantia
    raise ErroDeIngestao("Não foi possível ler o texto do arquivo")


def _pontuar_como_cabecalho(linha: pd.Series) -> float:
    """Um cabeçalho costuma ter quase todas as células preenchidas, com texto e sem repetição."""
    preenchidas = linha.dropna()
    if preenchidas.empty:
        return 0.0
    textos = [v for v in preenchidas if isinstance(v, str) and not parece_valor(v)]
    taxa_preenchida = len(preenchidas) / len(linha)
    taxa_texto = len(textos) / len(preenchidas)
    taxa_unicos = preenchidas.astype(str).nunique() / len(preenchidas)
    return taxa_preenchida * taxa_texto * taxa_unicos


def _detectar_linha_cabecalho(bruto: pd.DataFrame) -> int:
    candidatas = bruto.head(LINHAS_PARA_PROCURAR_CABECALHO)
    return int(candidatas.apply(_pontuar_como_cabecalho, axis=1).idxmax())


def _aplicar_cabecalho(bruto: pd.DataFrame, linha_cabecalho: int) -> pd.DataFrame:
    nomes = [
        str(valor) if pd.notna(valor) else f"{PREFIXO_COLUNA_SEM_NOME}{posicao}"
        for posicao, valor in enumerate(bruto.loc[linha_cabecalho], start=1)
    ]
    dados = bruto.loc[linha_cabecalho + 1:].copy()
    dados.columns = nomes
    dados[COLUNA_LINHA_ORIGEM] = dados.index
    return dados.reset_index(drop=True)
