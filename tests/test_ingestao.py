import pytest
from openpyxl import Workbook

from doctor_excel import ingestao
from doctor_excel.ingestao import (
    ArquivoInvalido,
    FormatoNaoSuportado,
    PlanilhaVazia,
    ler_arquivo,
    ler_planilha,
)


def test_detecta_cabecalho_abaixo_do_titulo(planilha_com_titulo):
    bruta = ler_arquivo(planilha_com_titulo)
    assert bruta.linha_cabecalho == 4
    assert list(bruta.dados.columns[:3]) == ["Data", "Cliente", "Valor"]


def test_preserva_valores_exatamente_como_vieram(planilha_com_titulo):
    dados = ler_arquivo(planilha_com_titulo).dados
    assert dados.loc[0, "Valor"] == "R$ 100,00"  # não converteu para número
    assert dados.loc[1, "Valor"] == "N/A"        # não virou vazio sozinho


def test_guarda_a_linha_de_origem_no_excel(planilha_com_titulo):
    dados = ler_arquivo(planilha_com_titulo).dados
    assert list(dados["_linha_origem"]) == [5, 6]


def test_registra_metadados_da_ingestao(planilha_com_titulo):
    bruta = ler_arquivo(planilha_com_titulo)
    assert bruta.arquivo == "vendas.xlsx"
    assert len(bruta.hash_sha256) == 64
    assert bruta.ingerido_em.tzinfo is not None  # data com fuso horário


def test_mesmo_arquivo_gera_mesmo_hash(planilha_com_titulo):
    primeira = ler_arquivo(planilha_com_titulo)
    segunda = ler_arquivo(planilha_com_titulo)
    assert primeira.hash_sha256 == segunda.hash_sha256


def test_le_csv_com_ponto_e_virgula_e_acento(csv_ponto_e_virgula):
    dados = ler_arquivo(csv_ponto_e_virgula).dados
    assert list(dados.columns[:2]) == ["nome", "cidade"]
    assert dados.loc[0, "cidade"] == "São Paulo"


def test_formato_nao_suportado_gera_erro():
    with pytest.raises(FormatoNaoSuportado):
        ler_planilha(b"qualquer coisa", "relatorio.pdf")


def test_planilha_vazia_gera_erro():
    with pytest.raises(PlanilhaVazia):
        ler_planilha(b"\n\n", "vazia.csv")


def test_excel_corrompido_gera_erro_de_ingestao():
    with pytest.raises(ArquivoInvalido):
        ler_planilha(b"isso nao e um excel", "vendas.xlsx")


def test_csv_malformado_gera_erro_de_ingestao():
    with pytest.raises(ArquivoInvalido):
        ler_planilha(b'a,b\n1,2,3,4\n"aspas sem fechar', "vendas.csv")


def test_excel_que_descompacta_demais_e_recusado(planilha_com_titulo, monkeypatch):
    """Bomba zip: um .xlsx pequeno que vira gigabytes ao abrir. Aqui o limite é baixado
    para a planilha de teste já passar dele, sem precisar criar um arquivo enorme."""
    monkeypatch.setattr(ingestao, "TAMANHO_MAXIMO_DESCOMPACTADO", 100)
    with pytest.raises(ArquivoInvalido, match="descompactado"):
        ler_arquivo(planilha_com_titulo)


def test_linha_com_datas_e_reais_nao_e_confundida_com_cabecalho():
    """Bug #9: com uma célula vazia no cabeçalho, a primeira linha de dados empatava
    (ou vencia), porque data e "R$ 100,00" contavam como texto de cabeçalho."""
    conteudo = (
        "Relatório de vendas;;;\n"
        "Data;Cliente;;Valor\n"
        "05/01/2026;Ana;Loja;R$ 100,00\n"
        "06/01/2026;Bia;Site;R$ 250,50\n"
    ).encode()
    bruta = ler_planilha(conteudo, "vendas.csv")
    assert bruta.linha_cabecalho == 2  # linha do Excel, contando a partir de 1
    assert list(bruta.dados.columns[:4]) == ["Data", "Cliente", "coluna_3", "Valor"]



def test_erro_do_excel_nao_some_na_leitura(tmp_path):
    """O pandas transforma célula de erro (#REF!) em vazio. A ingestão precisa
    devolver o texto do erro, senão a qualidade nunca consegue apontar."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Produto", "Valor"])
    ws.append(["Cabo", 100])
    ws.append(["Disjuntor", "#REF!"])  # o openpyxl grava como célula de erro
    caminho = tmp_path / "com_erro.xlsx"
    wb.save(caminho)
    assert ws["B3"].data_type == "e"  # garante que o teste usa uma célula de erro de verdade

    bruta = ler_arquivo(caminho)
    assert bruta.dados.loc[1, "Valor"] == "#REF!"
