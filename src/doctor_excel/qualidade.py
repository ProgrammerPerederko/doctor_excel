"""Qualidade de dados — diagnóstico estrutural.

Olha a camada bronze e aponta os problemas, SEM alterar nada. Corrigir é
trabalho do tratamento (Fase 3); aqui a gente só mede e explica.

Cada problema é classificado numa dimensão de qualidade de dados, que é
a linguagem usada na área para dizer "qual é o tipo de defeito":
completude (falta dado), unicidade (dado repetido), validade (formato
errado), consistência (o mesmo dado escrito de jeitos diferentes) e
acurácia (valor suspeito de estar errado).
"""
from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import pandas as pd

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, PREFIXO_COLUNA_SEM_NOME
from doctor_excel.tipos import formato_da_data, interpretar_numero


class Dimensao(StrEnum):
    COMPLETUDE = "completude"
    UNICIDADE = "unicidade"
    VALIDADE = "validade"
    CONSISTENCIA = "consistencia"
    ACURACIA = "acuracia"


class Gravidade(StrEnum):
    ALTA = "alta"    # distorce o resultado de qualquer análise
    MEDIA = "media"  # atrapalha, mas o dado continua aproveitável
    BAIXA = "baixa"  # cosmético ou fácil de ignorar


@dataclass(frozen=True)
class Problema:
    codigo: str
    descricao: str
    dimensao: Dimensao
    gravidade: Gravidade
    coluna: str | None = None
    linhas: tuple[int, ...] = ()  # números de linha do Excel original


class Verificacao(ABC):
    """Contrato que toda verificação segue. Para criar uma nova, basta
    herdar desta classe e colocar a instância em VERIFICACOES."""

    @abstractmethod
    def verificar(self, dados: pd.DataFrame) -> list[Problema]: ...


# ---------- funções de apoio ----------

def _colunas_de_dados(dados: pd.DataFrame) -> list[tuple[str, pd.Series]]:
    """Pares (nome, coluna) sem a coluna de controle.

    Usamos a posição (iloc) e não o nome porque a planilha pode ter duas
    colunas com o mesmo nome; aí dados["Valor"] devolveria as duas juntas.
    """
    return [
        (nome, dados.iloc[:, posicao])
        for posicao, nome in enumerate(dados.columns)
        if nome != COLUNA_LINHA_ORIGEM
    ]


def _linhas_origem(dados: pd.DataFrame, mascara: pd.Series) -> tuple[int, ...]:
    return tuple(int(n) for n in dados.loc[mascara, COLUNA_LINHA_ORIGEM])


def _normalizar(nome: str) -> str:
    return nome.strip().lower()


def _so_dados(dados: pd.DataFrame) -> pd.DataFrame:
    return dados.drop(columns=COLUNA_LINHA_ORIGEM)


def _mostrar_espacos(texto: str) -> str:
    """Troca os espaços das pontas por '·', senão eles somem na tela."""
    inicio = len(texto) - len(texto.lstrip())
    fim = len(texto) - len(texto.rstrip())
    return "·" * inicio + texto.strip() + "·" * fim


def _letra_da_coluna(posicao: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA: o mesmo nome que o Excel mostra no topo da coluna."""
    letras = ""
    posicao += 1
    while posicao:
        posicao, resto = divmod(posicao - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras


# Uma coluna é "numérica" quando pelo menos 80% dos valores preenchidos são números
# (de verdade ou em texto). Abaixo disso, é coluna de texto com um número perdido.
PROPORCAO_COLUNA_NUMERICA = 0.8
MINIMO_DE_VALORES = 3  # com menos que isso não dá para saber o "tipo" da coluna
EXEMPLOS_NA_DESCRICAO = 3
_NUMERO_SIMPLES = re.compile(r"^-?\d+(\.\d+)?$")  # "980", "-3", "12.5"
# "total", "subtotal", "soma" como palavra inteira no começo do texto.
# O \b impede que "Totalmix Ltda" seja confundido com uma linha de total.
_PALAVRA_DE_TOTAL = re.compile(r"^\s*(sub\s*-?\s*)?total\b|^\s*soma\b", re.IGNORECASE)


def _e_numero_de_verdade(valor: object) -> bool:
    # bool herda de int no Python (True == 1), por isso é excluído de propósito
    return isinstance(valor, int | float) and not isinstance(valor, bool)


def _e_numero_em_texto(valor: object) -> bool:
    return isinstance(valor, str) and interpretar_numero(valor) is not None


def _e_numero(valor: object) -> bool:
    """Número de verdade ou número em texto ("R$ 10,00")."""
    return _e_numero_de_verdade(valor) or _e_numero_em_texto(valor)


# Textos que as pessoas digitam para dizer "não tem valor". Comparados já em
# minúsculas e sem espaços nas pontas, por isso "N/A", "n/a" e " N/A " batem.
VAZIOS_DISFARCADOS = frozenset({
    "n/a", "na", "n.a.", "n/d", "nd", "-", "--", "—", "null", "none", "nan",
    "?", "s/i", "sem informação", "sem informacao", "vazio",
    "",  # célula só com espaços: depois do strip() não sobra nada
})


def e_vazio_disfarcado(valor: object) -> bool:
    return isinstance(valor, str) and valor.strip().lower() in VAZIOS_DISFARCADOS


# Erros que o Excel mostra quando uma fórmula quebra, em português e em inglês.
ERROS_DO_EXCEL = frozenset({
    "#REF!", "#DIV/0!", "#N/D", "#N/A", "#VALOR!", "#VALUE!", "#NOME?", "#NAME?",
    "#NÚM!", "#NUM!", "#NULO!", "#NULL!", "#DESPEJAR!", "#SPILL!", "#CALC!",
})


def e_erro_do_excel(valor: object) -> bool:
    return isinstance(valor, str) and valor.strip().upper() in ERROS_DO_EXCEL


def _e_palavra_de_total(valor: object) -> bool:
    return isinstance(valor, str) and bool(_PALAVRA_DE_TOTAL.match(valor))


def _tem_verificacao_propria(valor: object) -> bool:
    """Vazios disfarçados, erros do Excel e palavras de total são apontados pelas
    suas próprias verificações, então as verificações de tipo de coluna os ignoram."""
    return e_vazio_disfarcado(valor) or e_erro_do_excel(valor) or _e_palavra_de_total(valor)


def _exemplos(valores: pd.Series) -> str:
    unicos = list(dict.fromkeys(str(v) for v in valores))[:EXEMPLOS_NA_DESCRICAO]
    return ", ".join(f"'{v}'" for v in unicos)


def _colunas_numericas(dados: pd.DataFrame):
    """Gera (nome, coluna) só das colunas em que a maioria dos valores é número."""
    for nome, serie in _colunas_de_dados(dados):
        # vazio disfarçado e erro do Excel não ajudam nem atrapalham a decidir o tipo
        preenchidos = serie[serie.notna() & ~serie.map(_tem_verificacao_propria)]
        if len(preenchidos) < MINIMO_DE_VALORES:
            continue
        numericos = preenchidos.map(lambda v: _e_numero_de_verdade(v) or _e_numero_em_texto(v))
        if numericos.mean() >= PROPORCAO_COLUNA_NUMERICA:
            yield nome, serie


# ---------- verificações ----------

class LinhasVazias(Verificacao):
    def verificar(self, dados):
        mascara = _so_dados(dados).isna().all(axis=1)
        if not mascara.any():
            return []
        return [Problema("linha_vazia", f"{mascara.sum()} linha(s) totalmente vazia(s)",
                         Dimensao.COMPLETUDE, Gravidade.BAIXA,
                         linhas=_linhas_origem(dados, mascara))]


class ColunasVazias(Verificacao):
    def verificar(self, dados):
        return [Problema("coluna_vazia", "Coluna sem nenhum valor",
                         Dimensao.COMPLETUDE, Gravidade.BAIXA, coluna=nome)
                for nome, serie in _colunas_de_dados(dados) if serie.isna().all()]


class ColunasSemNome(Verificacao):
    def verificar(self, dados):
        return [Problema("coluna_sem_nome", "Coluna tem dados, mas o cabeçalho está vazio",
                         Dimensao.VALIDADE, Gravidade.MEDIA, coluna=nome)
                for nome, serie in _colunas_de_dados(dados)
                if nome.startswith(PREFIXO_COLUNA_SEM_NOME) and serie.notna().any()]


class NomesRepetidos(Verificacao):
    """'Valor' e 'valor ' são o mesmo nome para uma pessoa, mas não para o computador.

    A mensagem cita a outra coluna e a letra dela, com os espaços visíveis,
    porque a diferença entre 'Valor (R$)' e 'Valor (R$) ' não aparece na tela.
    """

    def verificar(self, dados):
        posicoes: dict[str, list[tuple[int, str]]] = {}
        for posicao, nome in enumerate(dados.columns):
            if nome != COLUNA_LINHA_ORIGEM:
                posicoes.setdefault(_normalizar(nome), []).append((posicao, nome))
        problemas = []
        for grupo in posicoes.values():
            if len(grupo) < 2:
                continue
            for posicao, nome in grupo:
                outras = ", ".join(
                    f"'{_mostrar_espacos(outro)}' (coluna {_letra_da_coluna(p)})"
                    for p, outro in grupo if p != posicao)
                problemas.append(Problema(
                    "nome_repetido", f"Mesmo nome da coluna {outras}",
                    Dimensao.CONSISTENCIA, Gravidade.ALTA, coluna=nome))
        return problemas


class ColunasDuplicadas(Verificacao):
    """Mesmo conteúdo em duas colunas, comum quando juntam planilhas no copia e cola."""

    def verificar(self, dados):
        problemas = []
        ja_vistas: dict[tuple, str] = {}
        for nome, serie in _colunas_de_dados(dados):
            if serie.isna().all():
                continue  # coluna vazia já tem a sua própria verificação
            conteudo = tuple(serie.astype(str))
            if conteudo in ja_vistas:
                problemas.append(Problema(
                    "coluna_duplicada",
                    f"Mesmo conteúdo da coluna '{_mostrar_espacos(ja_vistas[conteudo])}'",
                    Dimensao.UNICIDADE, Gravidade.MEDIA, coluna=nome))
            else:
                ja_vistas[conteudo] = nome
        return problemas


class LinhasDuplicadas(Verificacao):
    """Linha repetida soma duas vezes no total: por isso é gravidade alta.

    Gera um problema por linha original ("2 cópias da linha 7"), para o
    usuário saber qual manter e quais apagar.
    """

    def verificar(self, dados):
        so_dados = _so_dados(dados)
        preenchidas = so_dados.notna().any(axis=1)  # linha vazia não conta como duplicada
        envolvidas = so_dados.duplicated(keep=False) & preenchidas
        if not envolvidas.any():
            return []
        # Só as linhas envolvidas entram aqui, então comparar o texto de cada célula
        # é seguro: o duplicated() já garantiu que os valores são iguais de verdade.
        copias_por_original: dict[int, list[int]] = {}
        original_da_chave: dict[tuple, int] = {}
        linhas_envolvidas = so_dados[envolvidas]
        chaves = linhas_envolvidas.astype(str).itertuples(index=False)
        for indice, chave in zip(linhas_envolvidas.index, chaves, strict=True):
            linha = int(dados.at[indice, COLUNA_LINHA_ORIGEM])
            if chave in original_da_chave:
                copias_por_original[original_da_chave[chave]].append(linha)
            else:
                original_da_chave[chave] = linha
                copias_por_original[linha] = []
        return [Problema("linha_duplicada", self._descrever(original, copias),
                         Dimensao.UNICIDADE, Gravidade.ALTA, linhas=tuple(copias))
                for original, copias in copias_por_original.items()]

    @staticmethod
    def _descrever(original: int, copias: list[int]) -> str:
        if len(copias) == 1:
            return f"Cópia da linha {original}"
        return f"{len(copias)} cópias da linha {original}"


class NumerosComoTexto(Verificacao):
    """Número guardado como texto some da soma no Excel, sem aviso nenhum.

    Num CSV todo valor chega como texto, então "980" sozinho não é defeito.
    Só marcamos quando a coluna mistura números de verdade com números em
    texto (o caso clássico do Excel), ou quando o texto vem formatado
    ("R$ 10,00", "15%", "1.234,56"), que nenhuma ferramenta soma direto.
    """

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_numericas(dados):
            coluna_mista = serie.map(_e_numero_de_verdade).any()
            mascara = serie.map(lambda v, mista=coluna_mista: self._e_defeito(v, mista))
            if mascara.any():
                problemas.append(Problema(
                    "numero_como_texto",
                    f"{mascara.sum()} número(s) salvo(s) como texto, que ficam fora das somas "
                    f"(ex.: {_exemplos(serie[mascara])})",
                    Dimensao.VALIDADE, Gravidade.ALTA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas


    @staticmethod
    def _e_defeito(valor: object, coluna_mista: bool) -> bool:
        if not _e_numero_em_texto(valor):
            return False
        return coluna_mista or not _NUMERO_SIMPLES.match(valor.strip())


class ValoresNaoNumericos(Verificacao):
    """Texto no meio de uma coluna de números, como "dez" na coluna de quantidade."""

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_numericas(dados):
            mascara = serie.notna() & ~serie.map(
                lambda v: _e_numero_de_verdade(v) or _e_numero_em_texto(v)
                or _tem_verificacao_propria(v))
            if mascara.any():
                problemas.append(Problema(
                    "valor_nao_numerico",
                    f"{mascara.sum()} valor(es) que não são número numa coluna numérica "
                    f"(ex.: {_exemplos(serie[mascara])})",
                    Dimensao.VALIDADE, Gravidade.MEDIA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas


class VaziosDisfarcados(Verificacao):
    """'N/A', '-' e 'null' parecem preenchidos, mas escondem dado que falta."""

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_de_dados(dados):
            mascara = serie.map(e_vazio_disfarcado)
            if mascara.any():
                problemas.append(Problema(
                    "vazio_disfarcado",
                    f"{mascara.sum()} valor(es) que parecem preenchidos, mas indicam dado "
                    f"faltando (ex.: {_exemplos(serie[mascara])})",
                    Dimensao.COMPLETUDE, Gravidade.MEDIA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas


class ErrosDoExcel(Verificacao):
    """Fórmula quebrada (#REF!, #DIV/0!): o valor que deveria estar ali se perdeu."""

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_de_dados(dados):
            mascara = serie.map(e_erro_do_excel)
            if mascara.any():
                problemas.append(Problema(
                    "erro_do_excel",
                    f"{mascara.sum()} erro(s) de fórmula do Excel no lugar do valor "
                    f"(ex.: {_exemplos(serie[mascara])})",
                    Dimensao.VALIDADE, Gravidade.ALTA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas


class EspacosSobrando(Verificacao):
    """'Ana ' e 'Ana' parecem iguais, mas viram duas categorias numa tabela dinâmica.

    Só conta espaço no começo ou no fim: espaço no meio ("Ana Clara") é normal.
    O strip() do Python também remove o espaço invisível (\\xa0) que o Excel cola.
    """

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_de_dados(dados):
            mascara = serie.map(self._tem_espaco_sobrando)
            if mascara.any():
                problemas.append(Problema(
                    "espaco_sobrando",
                    f"{mascara.sum()} texto(s) com espaço no começo ou no fim "
                    f"(ex.: {_exemplos(serie[mascara].map(_mostrar_espacos))})",
                    Dimensao.CONSISTENCIA, Gravidade.MEDIA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas

    @staticmethod
    def _tem_espaco_sobrando(valor: object) -> bool:
        if not isinstance(valor, str) or _tem_verificacao_propria(valor):
            return False
        return valor != valor.strip()


def chave_de_variacao(texto: str) -> str:
    """Forma de comparar textos que, para uma pessoa, são o mesmo valor: sem diferença
    de maiúsculas, de acentos ou de espaços repetidos. 'SÃO  Paulo' -> 'sao paulo'."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto)
                         if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


def _pode_variar(valor: object) -> bool:
    """Só textos com letras: números, datas, vazios disfarçados e erros do Excel têm
    as suas próprias verificações."""
    return (isinstance(valor, str) and any(c.isalpha() for c in valor)
            and not _tem_verificacao_propria(valor) and not _e_numero(valor))


def formas_padronizadas(serie: pd.Series) -> dict[str, str]:
    """Para cada forma de escrever que precisa mudar, a forma padrão do grupo.

    A forma padrão é a mais usada na coluna; no empate, a que aparece primeiro.
    Compara depois de tirar os espaços das pontas: 'Ana ' e 'Ana' são problema de
    espaço sobrando, não de escrita.
    """
    grupos: dict[str, dict[str, int]] = {}
    for valor in serie:
        if _pode_variar(valor):
            forma = valor.strip()
            formas = grupos.setdefault(chave_de_variacao(forma), {})
            formas[forma] = formas.get(forma, 0) + 1
    padrao: dict[str, str] = {}
    for formas in grupos.values():
        if len(formas) > 1:
            mais_usada = max(formas, key=formas.get)  # no empate, max fica com a primeira
            padrao.update({f: mais_usada for f in formas if f != mais_usada})
    return padrao


class VariacoesDeEscrita(Verificacao):
    """'Sudeste', 'sudeste' e 'SUDESTE' viram três barras num gráfico e três linhas
    numa tabela dinâmica, e cada uma mostra só uma parte do total."""

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_de_dados(dados):
            padrao = formas_padronizadas(serie)
            if not padrao:
                continue
            mascara = serie.map(lambda v, p=padrao: isinstance(v, str) and v.strip() in p)
            grupos: dict[str, list[str]] = {}
            for forma, mais_usada in padrao.items():
                grupos.setdefault(mais_usada, [mais_usada]).append(forma)
            exemplos = "; ".join(_juntar([f"'{f}'" for f in formas])
                                 for formas in list(grupos.values())[:EXEMPLOS_NA_DESCRICAO])
            problemas.append(Problema(
                "variacao_de_escrita",
                f"{mascara.sum()} valor(es) escritos de jeitos diferentes, que viram "
                f"categorias separadas (ex.: {exemplos})",
                Dimensao.CONSISTENCIA, Gravidade.MEDIA, coluna=nome,
                linhas=_linhas_origem(dados, mascara)))
        return problemas


def _juntar(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def linhas_de_total(dados: pd.DataFrame) -> pd.Series:
    """Linhas com a palavra total/subtotal/soma e pelo menos um número."""
    so_dados = _so_dados(dados)
    tem_palavra = so_dados.map(_e_palavra_de_total).any(axis=1)
    tem_numero = so_dados.map(_e_numero).any(axis=1)
    return tem_palavra & tem_numero


class LinhasDeTotal(Verificacao):
    """Linha TOTAL no meio dos dados entra na soma da coluna e dobra o resultado.

    Para não confundir com um texto qualquer ("Total de clientes por região"),
    a linha precisa ter a palavra E pelo menos um número: é o número que soma em dobro.
    """

    def verificar(self, dados):
        mascara = linhas_de_total(dados)
        if not mascara.any():
            return []
        return [Problema(
            "linha_de_total",
            f"{mascara.sum()} linha(s) de total no meio dos dados: entram nas somas "
            "e contam o mesmo valor duas vezes",
            Dimensao.UNICIDADE, Gravidade.ALTA, linhas=_linhas_origem(dados, mascara))]


DATA_DO_EXCEL = "data do Excel"


def _formato(valor: object) -> str | None:
    """Formato de uma data: data de verdade do Excel, texto em algum formato, ou None."""
    if isinstance(valor, date):  # datetime e pd.Timestamp herdam de date
        return DATA_DO_EXCEL
    if isinstance(valor, str):
        return formato_da_data(valor)
    return None


class DatasEmFormatosDiferentes(Verificacao):
    """A mesma coluna com 05/01/2026, 2026-01-05 e 03.03.2026.

    O formato que mais aparece é o principal. Numa planilha do Excel ele costuma
    ser a data de verdade; as datas digitadas como texto ficam fora dele. Gera
    dois problemas diferentes: data em outro formato (consistência) e valor que
    nem é data (validade).
    """

    def verificar(self, dados):
        problemas = []
        for nome, serie in _colunas_de_dados(dados):
            formatos = serie.map(_formato)
            considerados = serie.notna() & ~serie.map(_tem_verificacao_propria)
            if considerados.sum() < MINIMO_DE_VALORES:
                continue
            if formatos[considerados].notna().mean() < PROPORCAO_COLUNA_NUMERICA:
                continue  # não é uma coluna de datas
            principal = formatos[considerados].mode().iloc[0]
            fora_do_formato = formatos.notna() & (formatos != principal)
            nao_e_data = considerados & formatos.isna()
            if fora_do_formato.any():
                problemas.append(Problema(
                    "data_em_formato_diferente",
                    f"{fora_do_formato.sum()} data(s) fora do formato principal da coluna "
                    f"({principal}) (ex.: {_exemplos(serie[fora_do_formato])})",
                    Dimensao.CONSISTENCIA, Gravidade.MEDIA, coluna=nome,
                    linhas=_linhas_origem(dados, fora_do_formato)))
            if nao_e_data.any():
                problemas.append(Problema(
                    "valor_nao_data",
                    f"{nao_e_data.sum()} valor(es) que não são data numa coluna de datas "
                    f"(ex.: {_exemplos(serie[nao_e_data])})",
                    Dimensao.VALIDADE, Gravidade.MEDIA, coluna=nome,
                    linhas=_linhas_origem(dados, nao_e_data)))
        return problemas


# Regra do IQR (intervalo interquartil). Os livros usam 1,5; aqui usamos 3 para só
# apontar o que está MUITO fora: com 1,5, uma venda grande legítima já viraria alarme.
MULTIPLICADOR_IQR = 3
MINIMO_PARA_OUTLIER = 10  # com poucos valores, os quartis não dizem nada


def _para_numero(valor: object) -> float | None:
    if _e_numero_de_verdade(valor):
        return float(valor)
    if isinstance(valor, str):
        return interpretar_numero(valor)
    return None


def _formatar_br(numero: float) -> str:
    """1234567.8 -> '1.234.567,80'"""
    return f"{numero:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def limites_de_outlier(numeros: pd.Series) -> tuple[float, float] | None:
    """Faixa "normal" da coluna pela regra do IQR, ou None se não dá para calcular."""
    validos = numeros.dropna()
    if len(validos) < MINIMO_PARA_OUTLIER:
        return None  # com poucos valores, os quartis não dizem nada
    q1, q3 = validos.quantile(0.25), validos.quantile(0.75)
    iqr = q3 - q1
    if iqr == 0:
        return None  # todos (quase) iguais: não dá para dizer o que é "fora do padrão"
    return q1 - MULTIPLICADOR_IQR * iqr, q3 + MULTIPLICADOR_IQR * iqr


class Outliers(Verificacao):
    """Valor muito fora do padrão da coluna, como 999999 numa coluna de vendas de ~R$ 200.

    Usa quartis em vez de média e desvio padrão porque os quartis não se deixam
    puxar pelo próprio outlier. Gravidade baixa: pode ser erro de digitação, mas
    também pode ser uma venda grande de verdade. Quem decide é a pessoa.
    """

    def verificar(self, dados):
        problemas = []
        fora_da_conta = linhas_de_total(dados)  # o total já tem a sua própria verificação
        for nome, serie in _colunas_numericas(dados):
            numeros = serie.map(_para_numero).astype(float)
            numeros[fora_da_conta] = float("nan")
            limites = limites_de_outlier(numeros)
            if limites is None:
                continue
            minimo, maximo = limites
            mascara = (numeros < minimo) | (numeros > maximo)
            if mascara.any():
                problemas.append(Problema(
                    "outlier",
                    f"{mascara.sum()} valor(es) muito fora do padrão da coluna, que vai de "
                    f"{_formatar_br(minimo)} a {_formatar_br(maximo)} "
                    f"(ex.: {_exemplos(serie[mascara])})",
                    Dimensao.ACURACIA, Gravidade.BAIXA, coluna=nome,
                    linhas=_linhas_origem(dados, mascara)))
        return problemas


VERIFICACOES: list[Verificacao] = [
    LinhasVazias(), ColunasVazias(), ColunasSemNome(),
    NomesRepetidos(), ColunasDuplicadas(), LinhasDuplicadas(),
    NumerosComoTexto(), ValoresNaoNumericos(), VaziosDisfarcados(),
    ErrosDoExcel(), EspacosSobrando(), VariacoesDeEscrita(), LinhasDeTotal(),
    DatasEmFormatosDiferentes(), Outliers(),
]

_ORDEM = {Gravidade.ALTA: 0, Gravidade.MEDIA: 1, Gravidade.BAIXA: 2}


def diagnosticar(dados: pd.DataFrame,
                 verificacoes: list[Verificacao] | None = None) -> list[Problema]:
    """Roda as verificações e devolve os problemas, do mais grave para o mais leve."""
    if verificacoes is None:
        # Importada aqui dentro: a coerência usa os papéis das colunas, que dependem
        # deste módulo (importar no topo seria uma importação circular).
        from doctor_excel.coerencia import VERIFICACOES_DE_COERENCIA
        verificacoes = VERIFICACOES + VERIFICACOES_DE_COERENCIA
    problemas = [p for v in verificacoes for p in v.verificar(dados)]
    return sorted(problemas, key=lambda p: _ORDEM[p.gravidade])
