"""Fixtures: planilhas de teste criadas na hora, numa pasta temporária.

Não guardamos .xlsx de teste no repositório: o arquivo binário não mostra
diferença legível no Git, e aqui fica claro exatamente o que tem dentro.
"""
import pandas as pd
import pytest
from openpyxl import Workbook


@pytest.fixture
def planilha_com_titulo(tmp_path):
    """Título e linha em branco antes do cabeçalho, que fica na linha 4."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Relatório de Vendas"])
    ws.append(["Gerado pelo sistema antigo"])
    ws.append([])
    ws.append(["Data", "Cliente", "Valor"])
    ws.append(["05/01/2026", "Ana", "R$ 100,00"])
    ws.append(["06/01/2026", "Bruno", "N/A"])
    caminho = tmp_path / "vendas.xlsx"
    wb.save(caminho)
    return caminho


@pytest.fixture
def csv_ponto_e_virgula(tmp_path):
    """CSV no padrão do Excel brasileiro: ponto e vírgula e acento em latin-1."""
    caminho = tmp_path / "clientes.csv"
    caminho.write_bytes("nome;cidade\nAna;São Paulo\nBruno;Santos\n".encode("latin-1"))
    return caminho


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


@pytest.fixture(autouse=True)
def _zerar_limite_de_envios():
    """Todos os testes enviam do mesmo "IP de teste". Sem zerar a contagem antes de
    cada teste, os envios de um teste estourariam o limite (#77) dos seguintes."""
    from doctor_excel.api import (
        envios_de_email,
        limitador,
        pedidos_de_redefinicao,
        reenvios_de_confirmacao,
        tentativas_de_login,
    )

    limitador.zerar()
    tentativas_de_login.zerar()
    reenvios_de_confirmacao.zerar()
    envios_de_email.zerar()
    pedidos_de_redefinicao.zerar()



@pytest.fixture(autouse=True)
def _nunca_mandar_email_de_verdade(monkeypatch):
    """Mesmo que o .env de quem roda os testes tenha um SMTP configurado."""
    monkeypatch.delenv("DOCTOR_EXCEL_SMTP_HOST", raising=False)
