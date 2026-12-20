from datetime import datetime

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


# ---------- números salvos como texto (issue #4) ----------

def problema(problemas, codigo):
    encontrados = [p for p in problemas if p.codigo == codigo]
    assert len(encontrados) == 1, f"esperava 1 problema '{codigo}', veio {codigos(problemas)}"
    return encontrados[0]


def test_numero_como_texto_no_meio_de_numeros_de_verdade(bronze):
    """O caso clássico do Excel: a soma da coluna ignora os valores em texto sem avisar."""
    dados = bronze(["Valor"], [[100.0], ["R$ 1.234,56"], [50.5], ["980,10"]])
    p = problema(diagnosticar(dados), "numero_como_texto")
    assert p.coluna == "Valor"
    assert p.linhas == (3, 5)
    assert p.dimensao is Dimensao.VALIDADE
    assert p.gravidade is Gravidade.ALTA
    assert "R$ 1.234,56" in p.descricao  # mostra um exemplo do que foi encontrado


def test_reconhece_padrao_americano_percentual_e_negativo_entre_parenteses(bronze):
    dados = bronze(["Ajuste"], [[1.0], ["1,234.56"], ["15%"], ["(150,00)"], [2.0]])
    assert problema(diagnosticar(dados), "numero_como_texto").linhas == (3, 4, 5)


def test_csv_com_numeros_simples_nao_e_problema(bronze):
    """Num CSV tudo chega como texto: '980' sozinho é normal, não defeito."""
    dados = bronze(["Qtd"], [["10"], ["20"], ["980"]])
    assert "numero_como_texto" not in codigos(diagnosticar(dados))


def test_csv_com_numeros_formatados_e_problema(bronze):
    dados = bronze(["Valor"], [["R$ 10,00"], ["R$ 20,00"], ["R$ 30,00"]])
    assert problema(diagnosticar(dados), "numero_como_texto").linhas == (2, 3, 4)


def test_texto_que_nao_e_numero_em_coluna_numerica(bronze):
    dados = bronze(["Qtd"], [[1], [2], ["dez"], [4], [5]])
    p = problema(diagnosticar(dados), "valor_nao_numerico")
    assert p.coluna == "Qtd"
    assert p.linhas == (4,)
    assert p.dimensao is Dimensao.VALIDADE
    assert "dez" in p.descricao


def test_coluna_de_texto_com_um_numero_perdido_nao_e_coluna_numerica(bronze):
    dados = bronze(["Cliente"], [["Ana"], ["Bia"], ["Caio"], ["123"]])
    resultado = codigos(diagnosticar(dados))
    assert "valor_nao_numerico" not in resultado
    assert "numero_como_texto" not in resultado


def test_datas_nao_contam_como_numero(bronze):
    dados = bronze(["Data"], [["05/01/2026"], ["06/01/2026"], ["ontem"]])
    assert diagnosticar(dados) == []


# ---------- vazios disfarçados (issue #6) ----------

def test_vazio_disfarcado_aponta_coluna_valores_e_linhas(bronze):
    dados = bronze(["Região"], [["Sul"], ["N/A"], ["Norte"], ["-"]])
    p = problema(diagnosticar(dados), "vazio_disfarcado")
    assert p.coluna == "Região"
    assert p.linhas == (3, 5)
    assert p.dimensao is Dimensao.COMPLETUDE
    assert p.gravidade is Gravidade.MEDIA
    assert "'N/A'" in p.descricao and "'-'" in p.descricao


def test_ignora_maiusculas_e_espacos(bronze):
    dados = bronze(["Cliente"], [["Ana"], ["  null "], ["n/a"], ["NA"]])
    assert problema(diagnosticar(dados), "vazio_disfarcado").linhas == (3, 4, 5)


def test_texto_comum_nao_e_vazio_disfarcado(bronze):
    """'Nadia' começa com 'na', mas não é 'NA'."""
    dados = bronze(["Cliente"], [["Nadia"], ["Ana-Clara"], ["Nonato"]])
    assert "vazio_disfarcado" not in codigos(diagnosticar(dados))


def test_vazio_disfarcado_em_coluna_numerica_nao_aparece_duas_vezes(bronze):
    """O 'N/A' é vazio disfarçado, não 'valor que não é número'."""
    dados = bronze(["Valor"], [[100.0], [200.0], ["N/A"], [300.0]])
    resultado = codigos(diagnosticar(dados))
    assert "vazio_disfarcado" in resultado
    assert "valor_nao_numerico" not in resultado


# ---------- erros do Excel (issue #27) ----------

def test_erro_do_excel_aponta_coluna_e_linhas(bronze):
    dados = bronze(["Valor"], [[100.0], ["#REF!"], [50.0], ["#DIV/0!"]])
    p = problema(diagnosticar(dados), "erro_do_excel")
    assert p.coluna == "Valor"
    assert p.linhas == (3, 5)
    assert p.dimensao is Dimensao.VALIDADE
    assert p.gravidade is Gravidade.ALTA
    assert "#REF!" in p.descricao


def test_reconhece_erros_em_portugues_e_ingles(bronze):
    dados = bronze(["Total"], [["#N/D"], ["#N/A"], ["#VALOR!"], ["#VALUE!"], ["#NOME?"]])
    assert problema(diagnosticar(dados), "erro_do_excel").linhas == (2, 3, 4, 5, 6)


def test_erro_do_excel_nao_aparece_como_valor_nao_numerico(bronze):
    dados = bronze(["Valor"], [[100.0], [200.0], ["#REF!"], [300.0]])
    resultado = codigos(diagnosticar(dados))
    assert "erro_do_excel" in resultado
    assert "valor_nao_numerico" not in resultado


# ---------- espaços sobrando (issue #7) ----------

def test_espaco_no_comeco_ou_no_fim_aponta_coluna_e_linhas(bronze):
    """'Ana ' e 'Ana' viram duas categorias diferentes numa tabela dinâmica."""
    dados = bronze(["Cliente"], [["Ana"], ["Ana "], [" Bia"], ["Caio"]])
    p = problema(diagnosticar(dados), "espaco_sobrando")
    assert p.coluna == "Cliente"
    assert p.linhas == (3, 4)
    assert p.dimensao is Dimensao.CONSISTENCIA
    assert p.gravidade is Gravidade.MEDIA
    assert "'Ana·'" in p.descricao  # espaço invisível vira '·' para dar para ver


def test_espaco_no_meio_do_texto_e_normal(bronze):
    dados = bronze(["Cliente"], [["Ana Clara"], ["Bia Souza"], ["Caio"]])
    assert "espaco_sobrando" not in codigos(diagnosticar(dados))


def test_celula_so_com_espacos_e_vazio_disfarcado(bronze):
    dados = bronze(["Cliente"], [["Ana"], ["   "], ["Bia"]])
    resultado = codigos(diagnosticar(dados))
    assert "vazio_disfarcado" in resultado
    assert "espaco_sobrando" not in resultado


def test_espaco_invisivel_do_excel_tambem_conta(bronze):
    dados = bronze(["Cliente"], [["Ana\xa0"], ["Bia"], ["Caio"]])
    assert problema(diagnosticar(dados), "espaco_sobrando").linhas == (2,)


# ---------- de onde vem a repetição (issues #24 e #25) ----------

def test_linha_duplicada_diz_de_qual_linha_e_copia(bronze):
    dados = bronze(["Cliente", "Valor"],
                   [["Ana", "100"], ["Bia", "200"], ["Ana", "100"], ["Ana", "100"]])
    p = problema(diagnosticar(dados), "linha_duplicada")
    assert p.linhas == (4, 5)  # as duas cópias
    assert p.descricao == "2 cópias da linha 2"


def test_cada_linha_original_vira_um_problema(bronze):
    dados = bronze(["Cliente"], [["Ana"], ["Bia"], ["Ana"], ["Bia"]])
    duplicadas = [p for p in diagnosticar(dados) if p.codigo == "linha_duplicada"]
    assert [(p.descricao, p.linhas) for p in duplicadas] == [
        ("Cópia da linha 2", (4,)),
        ("Cópia da linha 3", (5,)),
    ]


def test_nome_repetido_cita_a_outra_coluna_e_a_letra(bronze):
    """'Valor (R$)' e 'Valor (R$) ' só diferem por um espaço invisível."""
    dados = bronze(["Data", "Valor (R$)", "Cliente", "Valor (R$) "],
                   [["05/01/2026", 1.0, "Ana", 2.0]])
    repetidos = {p.coluna: p.descricao for p in diagnosticar(dados)
                 if p.codigo == "nome_repetido"}
    assert repetidos["Valor (R$)"] == "Mesmo nome da coluna 'Valor (R$)·' (coluna D)"
    assert repetidos["Valor (R$) "] == "Mesmo nome da coluna 'Valor (R$)' (coluna B)"


# ---------- linha de TOTAL (issue #26) ----------

def test_linha_de_total_e_apontada(bronze):
    """A linha TOTAL entra na soma da coluna e dobra o resultado."""
    dados = bronze(["Data", "Valor"],
                   [["05/01/2026", 100.0], ["06/01/2026", 50.0], ["TOTAL", 150.0]])
    p = problema(diagnosticar(dados), "linha_de_total")
    assert p.linhas == (4,)
    assert p.dimensao is Dimensao.UNICIDADE
    assert p.gravidade is Gravidade.ALTA


def test_reconhece_subtotal_soma_e_total_geral_em_qualquer_coluna(bronze):
    dados = bronze(["Região", "Cliente", "Valor"], [
        ["Sul", "Ana", 10.0],
        ["Subtotal Sul", None, 10.0],
        [None, "Soma", 10.0],
        ["Total geral:", None, 20.0],
    ])
    assert problema(diagnosticar(dados), "linha_de_total").linhas == (3, 4, 5)


def test_nome_que_so_contem_total_nao_e_linha_de_total(bronze):
    dados = bronze(["Cliente", "Valor"],
                   [["Totalmix Ltda", 10.0], ["Ana", 20.0], ["Bia", 30.0]])
    assert "linha_de_total" not in codigos(diagnosticar(dados))


def test_palavra_total_sem_numero_na_linha_nao_e_linha_de_total(bronze):
    """Um cabeçalho de seção ('Total de clientes por região') não soma nada."""
    dados = bronze(["Descrição", "Valor"],
                   [["Total de clientes por região", None], ["Sul", 10.0], ["Norte", 20.0]])
    assert "linha_de_total" not in codigos(diagnosticar(dados))


# ---------- datas em formatos diferentes (issue #5) ----------

def test_datas_fora_do_formato_principal(bronze):
    dados = bronze(["Data"], [
        [datetime(2026, 1, 2)], [datetime(2026, 1, 3)], [datetime(2026, 1, 4)],
        ["15/01/2026"], ["2026-02-03"], [datetime(2026, 1, 5)],
    ])
    p = problema(diagnosticar(dados), "data_em_formato_diferente")
    assert p.coluna == "Data"
    assert p.linhas == (5, 6)
    assert p.dimensao is Dimensao.CONSISTENCIA
    assert p.gravidade is Gravidade.MEDIA
    assert "data do Excel" in p.descricao  # diz qual é o formato principal
    assert "'15/01/2026'" in p.descricao


def test_formato_principal_pode_ser_texto(bronze):
    """Num CSV não existe 'data do Excel': o formato mais comum é o principal."""
    dados = bronze(["Data"], [["05/01/2026"], ["06/01/2026"], ["07/01/2026"], ["2026-01-08"]])
    p = problema(diagnosticar(dados), "data_em_formato_diferente")
    assert p.linhas == (5,)
    assert "DD/MM/AAAA" in p.descricao


def test_valor_que_nao_e_data_numa_coluna_de_datas(bronze):
    dados = bronze(["Data"], [["05/01/2026"], ["06/01/2026"], ["ontem"],
                              ["07/01/2026"], ["08/01/2026"]])
    p = problema(diagnosticar(dados), "valor_nao_data")
    assert p.linhas == (4,)
    assert p.dimensao is Dimensao.VALIDADE
    assert "ontem" in p.descricao


def test_coluna_com_um_formato_so_nao_tem_problema(bronze):
    dados = bronze(["Data"], [["05/01/2026"], ["06/01/2026"], ["07/01/2026"]])
    assert diagnosticar(dados) == []


# ---------- outliers com IQR (issue #8) ----------

def _vendas(*extras):
    """12 valores "normais" entre 90 e 145, mais os extras no fim."""
    normais = [[v] for v in (100.0, 120.0, 95.0, 110.0, 130.0, 105.0,
                             90.0, 115.0, 125.0, 140.0, 98.0, 145.0)]
    return normais + [[v] for v in extras]


def test_valor_muito_fora_do_padrao_e_outlier(bronze):
    dados = bronze(["Valor"], _vendas(999999.0))
    p = problema(diagnosticar(dados), "outlier")
    assert p.coluna == "Valor"
    assert p.linhas == (14,)
    assert p.dimensao is Dimensao.ACURACIA
    assert p.gravidade is Gravidade.BAIXA  # pode ser uma venda grande de verdade
    assert "999999" in p.descricao


def test_variacao_normal_nao_e_outlier(bronze):
    dados = bronze(["Valor"], _vendas(160.0, 80.0))
    assert "outlier" not in codigos(diagnosticar(dados))


def test_poucos_valores_nao_bastam_para_falar_em_outlier(bronze):
    dados = bronze(["Valor"], [[100.0], [110.0], [105.0], [999999.0]])
    assert "outlier" not in codigos(diagnosticar(dados))


def test_numero_em_texto_tambem_entra_no_calculo(bronze):
    dados = bronze(["Valor"], _vendas("R$ 999.999,00"))
    assert problema(diagnosticar(dados), "outlier").linhas == (14,)


def test_linha_de_total_nao_conta_como_outlier(bronze):
    """O total é muito maior que cada venda, mas já tem a sua própria verificação."""
    dados = bronze(["Data", "Valor"],
                   [["05/01/2026", v[0]] for v in _vendas()] + [["TOTAL", 1373.0]])
    assert "outlier" not in codigos(diagnosticar(dados))
