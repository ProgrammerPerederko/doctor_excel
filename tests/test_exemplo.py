"""Teste de ponta a ponta com a planilha de exemplo.

O gerador coloca cada defeito de propósito, então sabemos exatamente o que o
Doctor Excel deveria encontrar. Se uma mudança fizer um defeito sumir do
diagnóstico (ou aparecer um alarme falso), este teste avisa.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from doctor_excel.ingestao import ler_arquivo
from doctor_excel.qualidade import diagnosticar

GERADOR = Path(__file__).parent.parent / "exemplos" / "gerar_vendas_zuadas.py"


@pytest.fixture(scope="module")
def diagnostico():
    # roda o gerador como script, do mesmo jeito que uma pessoa rodaria
    resultado = subprocess.run([sys.executable, str(GERADOR)], check=True,
                               capture_output=True, text=True)
    planilha = ler_arquivo(Path(resultado.stdout.strip()))
    return planilha, diagnosticar(planilha.dados)


def linhas_do(problemas, codigo):
    return sorted(linha for p in problemas if p.codigo == codigo for linha in p.linhas)


def test_acha_o_cabecalho_abaixo_do_titulo(diagnostico):
    planilha, _ = diagnostico
    assert planilha.linha_cabecalho == 4


def test_aponta_cada_defeito_colocado_de_proposito(diagnostico):
    _, problemas = diagnostico
    assert linhas_do(problemas, "linha_de_total") == [82]
    assert linhas_do(problemas, "erro_do_excel") == [21]
    assert linhas_do(problemas, "linha_duplicada") == [79, 80, 81]
    assert linhas_do(problemas, "numero_como_texto") == [10, 14]
    assert linhas_do(problemas, "valor_nao_numerico") == [29]
    assert linhas_do(problemas, "linha_vazia") == [30, 55]
    assert linhas_do(problemas, "data_em_formato_diferente") == [8, 13, 17]
    assert linhas_do(problemas, "valor_nao_data") == [24]
    assert linhas_do(problemas, "outlier") == [26]


def test_tratamento_da_planilha_de_exemplo(diagnostico):
    from doctor_excel.tratamento import tratar

    planilha, _ = diagnostico
    resultado = tratar(planilha.dados)
    removidas = sorted(a.linha for a in resultado.alteracoes if a.coluna is None)
    assert removidas == [30, 55, 79, 80, 81, 82]  # 2 vazias, 3 cópias e o total
    assert len(resultado.dados) == len(planilha.dados) - 6
    # vazio disfarçado, erro do Excel e TOTAL são tratados pela regra certa,
    # e não chegam à conversão como "não é número"
    falhas = {a.antes for a in resultado.alteracoes if "não é" in a.motivo}
    assert falhas == {"ontem", "dez"}


def test_planilha_de_logistica_de_exemplo():
    """Demonstração dos KPIs de logística com o gerador de entregas."""
    from doctor_excel.areas import Area
    from doctor_excel.indicadores import gerar_relatorio
    from doctor_excel.tratamento import tratar

    gerador = GERADOR.parent / "gerar_entregas_zuadas.py"
    saida = subprocess.run([sys.executable, str(gerador)], check=True,
                           capture_output=True, text=True)
    planilha = ler_arquivo(Path(saida.stdout.strip()))
    codigos = {p.codigo for p in diagnosticar(planilha.dados)}
    assert {"linha_duplicada", "vazio_disfarcado", "data_em_formato_diferente"} <= codigos

    relatorio = gerar_relatorio(tratar(planilha.dados))
    assert relatorio.area.area is Area.LOGISTICA
    kpis = {i.nome: i for i in relatorio.indicadores}
    assert 0 < kpis["OTD (entregas no prazo)"].valor < 100
    assert kpis["Entregas pendentes"].valor == 3
    # o gerador faz a Rodo Sul ser a mais pontual e a TransBrasil a menos
    ranking = [nome for nome, _ in kpis["OTD por Transportadora"].detalhe]
    assert ranking[0] == "Rodo Sul" and ranking[-1] == "TransBrasil"
