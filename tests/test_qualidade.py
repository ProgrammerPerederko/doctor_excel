import pandas as pd
import pytest

from doctor_excel.qualidade import Dimensao, Gravidade, diagnosticar


@pytest.fixture
def bronze():
    """Fábrica de DataFrames no formato que a ingestão entrega.

    Em vez de devolver um DataFrame pronto, a fixture devolve uma FUNÇÃO.
    Assim cada teste monta exatamente os dados de que precisa.
    """
    def _criar(colunas, linhas, primeira_linha=2):
        dados = pd.DataFrame(linhas, columns=colunas, dtype=object)
        dados["_linha_origem"] = range(primeira_linha, primeira_linha + len(dados))
        return dados
    return _criar


def codigos(problemas):
    return [p.codigo for p in problemas]


def test_planilha_limpa_nao_tem_problemas(bronze):
    dados = bronze(["Cliente", "Valor"], [["Ana", "100"], ["Bruno", "200"]])
    assert diagnosticar(dados) == []


def test_linha_vazia_informa_a_linha_do_excel(bronze):
    dados = bronze(["Cliente", "Valor"], [["Ana", "100"], [None, None], ["Bruno", "200"]])
    [problema] = diagnosticar(dados)
    assert problema.codigo == "linha_vazia"
    assert problema.linhas == (3,)
    assert problema.dimensao == Dimensao.COMPLETUDE


def test_detecta_coluna_vazia(bronze):
    dados = bronze(["Cliente", "Obs"], [["Ana", None], ["Bruno", None]])
    [problema] = diagnosticar(dados)
    assert (problema.codigo, problema.coluna) == ("coluna_vazia", "Obs")


def test_detecta_coluna_com_dados_mas_sem_nome(bronze):
    dados = bronze(["Cliente", "coluna_2"], [["Ana", "x"], ["Bruno", "y"]])
    assert codigos(diagnosticar(dados)) == ["coluna_sem_nome"]


def test_nomes_iguais_com_espaco_e_maiuscula_contam_como_repetidos(bronze):
    dados = bronze(["Valor", "valor "], [["1", "2"], ["3", "4"]])
    problemas = diagnosticar(dados)
    assert codigos(problemas) == ["nome_repetido", "nome_repetido"]
    assert problemas[0].gravidade == Gravidade.ALTA


def test_funciona_com_duas_colunas_de_nome_identico(bronze):
    dados = bronze(["Valor", "Valor"], [["1", "2"], ["3", "4"]])
    assert codigos(diagnosticar(dados)) == ["nome_repetido", "nome_repetido"]


def test_detecta_coluna_duplicada_mesmo_com_outro_nome(bronze):
    dados = bronze(["Cliente", "Nome"], [["Ana", "Ana"], ["Bruno", "Bruno"]])
    [problema] = diagnosticar(dados)
    assert problema.codigo == "coluna_duplicada"
    assert problema.coluna == "Nome"  # a primeira fica, a cópia é o problema


def test_linha_duplicada_aponta_so_a_copia(bronze):
    dados = bronze(["Cliente", "Valor"], [["Ana", "100"], ["Bruno", "200"], ["Ana", "100"]])
    [problema] = diagnosticar(dados)
    assert problema.codigo == "linha_duplicada"
    assert problema.linhas == (4,)


def test_linhas_vazias_nao_contam_como_duplicadas(bronze):
    dados = bronze(["Cliente", "Valor"], [["Ana", "1"], [None, None], [None, None]])
    assert codigos(diagnosticar(dados)) == ["linha_vazia"]


def test_problemas_mais_graves_vem_primeiro(bronze):
    dados = bronze(["Cliente", "Obs"], [["Ana", None], ["Ana", None]])
    gravidades = [p.gravidade for p in diagnosticar(dados)]
    assert gravidades == sorted(gravidades, key=["alta", "media", "baixa"].index)
    assert gravidades[0] == Gravidade.ALTA
