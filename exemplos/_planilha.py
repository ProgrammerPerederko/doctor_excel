"""Ajuda os geradores de exemplo a montar a planilha do mesmo jeito: título, cabeçalho
mais abaixo, datas no formato brasileiro e o arquivo salvo ao lado do script."""
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font


def salvar(nome_do_arquivo: str, aba: str, titulo: str, cabecalho: list, linhas: list) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = aba
    ws.append([titulo])
    ws["A1"].font = Font(name="Arial", size=14, bold=True)
    ws.append([])
    ws.append(cabecalho)  # cabeçalho na linha 3, abaixo do título
    for c in ws[3]:
        c.font = Font(name="Arial", size=10, bold=True)
    for linha in linhas:
        ws.append(linha)
    for row in ws.iter_rows(min_row=4):
        for c in row:
            c.font = Font(name="Arial", size=10)
            if isinstance(c.value, datetime):
                c.number_format = "DD/MM/YYYY"
    for coluna in ws.columns:
        ws.column_dimensions[coluna[0].column_letter].width = 16
    destino = Path(__file__).parent / nome_do_arquivo
    wb.save(destino)
    return destino
