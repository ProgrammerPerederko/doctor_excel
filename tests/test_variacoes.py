"""Valores escritos de jeitos diferentes (#71): 'Sudeste', 'sudeste' e 'SUDESTE'
viram três categorias num gráfico ou numa tabela dinâmica."""
import pandas as pd

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM
from doctor_excel.qualidade import diagnosticar
from doctor_excel.tratamento import Opcoes, tratar


def _dados(**colunas) -> pd.DataFrame:
    tamanho = len(next(iter(colunas.values())))
    dados = pd.DataFrame({nome: pd.Series(valores, dtype=object)
                          for nome, valores in colunas.items()})
    dados[COLUNA_LINHA_ORIGEM] = range(2, tamanho + 2)  # linha 1 é o cabeçalho
    return dados


def _variacoes(dados):
    return [p for p in diagnosticar(dados) if p.codigo == "variacao_de_escrita"]


# ---------- diagnóstico ----------

def test_aponta_maiusculas_diferentes():
    dados = _dados(Regiao=["Sudeste", "Sudeste", "sudeste", "Sul", "SUDESTE", "Sudeste", "Sul"])
    (problema,) = _variacoes(dados)
    assert problema.coluna == "Regiao"
    assert problema.linhas == (4, 6)  # 'sudeste' e 'SUDESTE'; 'Sudeste' é a forma mais usada
    assert "'Sudeste'" in problema.descricao and "'sudeste'" in problema.descricao


def test_aponta_acentos_e_espacos_no_meio():
    dados = _dados(Cidade=["São Paulo", "São Paulo", "Sao Paulo", "SÃO PAULO",
                           "Rio de Janeiro", "Rio  de Janeiro"])
    (problema,) = _variacoes(dados)
    assert problema.linhas == (4, 5, 7)


def test_espaco_nas_pontas_fica_com_a_verificacao_propria():
    """'Ana ' e 'Ana' já são apontados como espaço sobrando: não contar duas vezes."""
    dados = _dados(Cliente=["Ana", "Ana ", " Ana", "Bruno"])
    assert _variacoes(dados) == []


def test_ignora_numeros_vazios_disfarcados_e_erros():
    dados = _dados(Valor=["R$ 10,00", "r$ 10,00"], Obs=["N/A", "n/a"], Formula=["#REF!", "#ref!"])
    assert _variacoes(dados) == []


def test_sem_variacoes_nao_aponta_nada():
    assert _variacoes(_dados(Regiao=["Sul", "Norte", "Sul"])) == []


# ---------- tratamento ----------

def test_tratamento_padroniza_para_a_forma_mais_usada():
    dados = _dados(Regiao=["Sudeste", "sudeste", "Sudeste", "SUDESTE", "Sul"])
    resultado = tratar(dados, Opcoes(converter_tipos=False, remover_linhas_duplicadas=False))
    assert list(resultado.dados["Regiao"]) == ["Sudeste", "Sudeste", "Sudeste", "Sudeste", "Sul"]
    mudancas = [a for a in resultado.alteracoes if "variação de escrita" in a.motivo]
    assert [(a.linha, a.antes, a.depois) for a in mudancas] == [
        (3, "sudeste", "Sudeste"), (5, "SUDESTE", "Sudeste")]


def test_empate_fica_com_a_forma_que_aparece_primeiro():
    dados = _dados(Regiao=["norte", "Norte"])
    resultado = tratar(dados, Opcoes(converter_tipos=False, remover_linhas_duplicadas=False))
    assert list(resultado.dados["Regiao"]) == ["norte", "norte"]


def test_tratamento_pode_desligar_a_padronizacao():
    dados = _dados(Regiao=["Sudeste", "sudeste"])
    resultado = tratar(dados, Opcoes(converter_tipos=False, padronizar_variacoes=False))
    assert list(resultado.dados["Regiao"]) == ["Sudeste", "sudeste"]


def test_padronizar_junta_as_linhas_que_ficaram_iguais():
    """Depois de padronizar, 'Ana;Sudeste' e 'Ana;sudeste' são a mesma linha."""
    dados = _dados(Cliente=["Ana", "Ana"], Regiao=["Sudeste", "sudeste"])
    resultado = tratar(dados, Opcoes(converter_tipos=False))
    assert len(resultado.dados) == 1
