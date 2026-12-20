"""Exportação da silver: a planilha tratada que a pessoa baixa."""
import csv
import io
from datetime import datetime

from openpyxl import load_workbook

from doctor_excel.exportacao import exportar_csv, exportar_excel
from doctor_excel.tratamento import tratar

PERIGOSO = '=HYPERLINK("http://site-malicioso.com","Clique aqui")'


def _resultado(bronze):
    return tratar(bronze(["Cliente", "Valor", "Data"], [
        [PERIGOSO, "R$ 10,00", "05/01/2026"],
        ["@SOMA(A1:A9)", -5.0, "06/01/2026"],
        ["Ana ", 20.0, "07/01/2026"],
    ]))


def _abrir(conteudo):
    return load_workbook(io.BytesIO(conteudo))


def test_excel_tem_os_dados_tratados_e_as_alteracoes(bronze):
    livro = _abrir(exportar_excel(_resultado(bronze)))
    assert livro.sheetnames == ["Dados tratados", "Alterações"]
    dados = livro["Dados tratados"]
    assert [c.value for c in dados[1]] == ["Cliente", "Valor", "Data", "Linha no arquivo original"]
    assert dados["B2"].value == 10.0
    assert dados["C2"].value == datetime(2026, 1, 5)
    assert [c.value for c in livro["Alterações"][1]] == [
        "Linha", "Coluna", "Antes", "Depois", "Motivo"]


def test_formula_maliciosa_vira_texto_e_nao_roda(bronze):
    dados = _abrir(exportar_excel(_resultado(bronze)))["Dados tratados"]
    for celula in (dados["A2"], dados["A3"]):
        assert celula.data_type == "s"  # texto, nunca "f" (fórmula)
    assert dados["A2"].value == PERIGOSO  # aparece igualzinho, só não executa


def test_numero_negativo_continua_numero(bronze):
    dados = _abrir(exportar_excel(_resultado(bronze)))["Dados tratados"]
    assert dados["B3"].value == -5.0
    assert dados["B3"].data_type == "n"


def test_aba_de_alteracoes_tambem_e_protegida(bronze):
    """Os valores originais da planilha aparecem na aba de alterações."""
    resultado = tratar(bronze(["Valor"], [["=1+1"], ["10"], ["20"], ["30"]]))
    alteracoes = _abrir(exportar_excel(resultado))["Alterações"]
    antes = [linha[2] for linha in alteracoes.iter_rows(min_row=2)]
    assert all(c.data_type != "f" for c in antes)


def test_csv_no_padrao_brasileiro_com_formulas_neutralizadas(bronze):
    texto = exportar_csv(_resultado(bronze)).decode("utf-8-sig")
    # lê o CSV como o Excel leria: campo por campo, respeitando as aspas
    cabecalho, primeira, segunda, _ = list(csv.reader(io.StringIO(texto), delimiter=";"))
    assert cabecalho == ["Cliente", "Valor", "Data", "Linha no arquivo original"]
    assert primeira[0] == "'" + PERIGOSO  # o ' impede o Excel de rodar a fórmula
    assert segunda[0] == "'@SOMA(A1:A9)"
    assert primeira[1:3] == ["10,00", "05/01/2026"]  # vírgula decimal e data DD/MM/AAAA
    assert segunda[1] == "-5,00"  # negativo de verdade não leva '
