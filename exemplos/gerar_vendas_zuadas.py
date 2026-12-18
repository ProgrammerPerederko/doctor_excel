"""Gera vendas_zuadas.xlsx: uma planilha de vendas com os defeitos mais comuns do mundo real.

Cada defeito é colocado de propósito, para sabermos exatamente o que o
Doctor Excel deveria encontrar.
"""
import random
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

random.seed(7)
CLIENTES = ["Ana Souza", "Bruno Lima", "Carla Dias", "Diego Rocha", "Elisa Melo", "Fábio Nunes", "Gabi Torres"]
PRODUTOS = {"Cabo flexível 2,5mm": 189.9, "Cabo flexível 4mm": 289.5, "Cabo PP 3x1,5": 412.0,
            "Conduíte corrugado": 64.9, "Disjuntor 20A": 38.5}
REGIOES = ["Sudeste", "Sul", "Nordeste", "Centro-Oeste", "Norte"]
CABECALHO = ["Data da Venda", " Cliente ", "Nome", "Produto", "Região", "Qtd", "Valor (R$)", "Valor (R$) ", None, None]

wb = Workbook()
ws = wb.active
ws.title = "Vendas"
fonte = Font(name="Arial", size=10)

# Linhas 1 a 3: título mesclado, rodapé do sistema antigo e linha em branco
ws.append(["RELATÓRIO DE VENDAS — 1º TRIMESTRE 2026"])
ws.merge_cells("A1:J1")
ws["A1"].font = Font(name="Arial", size=14, bold=True)
ws.append(["Exportado do ERP em 02/04/2026 às 08:17 — usuário: vendas01"])
ws.append([])
ws.append(CABECALHO)  # cabeçalho na linha 4, com nomes ruins e duas colunas sem nome
for c in ws[4]:
    c.font = Font(name="Arial", size=10, bold=True)

linhas = []
inicio = datetime(2026, 1, 2)
for _ in range(72):
    cliente = random.choice(CLIENTES)
    produto, preco = random.choice(list(PRODUTOS.items()))
    qtd = random.randint(1, 30)
    linhas.append([inicio + timedelta(days=random.randint(0, 88)), cliente, cliente, produto,
                   random.choice(REGIOES), qtd, round(qtd * preco, 2), preco, None, None])

# ---- defeitos de conteúdo (Fase 2b) ----
linhas[3][0] = "15/01/2026"           # data como texto, padrão BR
linhas[8][0] = "2026-02-03"           # data como texto, padrão ISO
linhas[12][0] = "03.03.2026"          # data com ponto
linhas[19][0] = "ontem"               # data inválida
linhas[5][6] = "R$ 1.234,56"          # valor como texto com R$
linhas[9][6] = "980,10"               # vírgula decimal como texto
linhas[14][6] = "N/A"                 # vazio disfarçado
linhas[16][6] = "#REF!"               # erro do Excel colado como texto
linhas[21][6] = 999999                # outlier (dedo escorregou?)
linhas[24][5] = "dez"                 # quantidade por extenso
linhas[27][4] = "-"                   # vazio disfarçado na região
linhas[30][4] = "sudeste"             # mesma categoria escrita diferente
linhas[31][4] = "SUDESTE"
linhas[33][1] = linhas[33][2] = "Carla Dias  "   # espaços sobrando
linhas[36][3] = "cabo flexivel 2,5mm"            # produto sem acento e minúsculo
linhas[40][8] = "cliente pediu desconto"         # coluna sem nome com conteúdo
linhas[52][8] = "entregar até sexta"

# ---- defeitos de estrutura (Fase 2a) ----
linhas.insert(25, [None] * 10)        # linha vazia no meio
linhas.insert(50, [None] * 10)        # outra linha vazia
linhas.append(list(linhas[2]))        # linhas duplicadas
linhas.append(list(linhas[10]))
linhas.append(list(linhas[10]))
total = sum(l[6] for l in linhas if isinstance(l[6], (int, float)) and l[6] != 999999)
linhas.append(["TOTAL", None, None, None, None, None, round(total, 2), None, None, None])  # linha de total no meio dos dados

amarelo = PatternFill("solid", start_color="FFFF00")
for linha in linhas:
    ws.append(linha)
for row in ws.iter_rows(min_row=5):
    for c in row:
        c.font = fonte
        if isinstance(c.value, datetime):
            c.number_format = "DD/MM/YYYY"
        elif c.column == 7 and isinstance(c.value, (int, float)):
            c.number_format = "#,##0.00"
for ref in ("G10", "B38", "E31"):   # pintado de amarelo "para lembrar de ver depois"
    ws[ref].fill = amarelo
ws["A3"].alignment = Alignment(horizontal="left")
for letra, largura in zip("ABCDEFGHIJ", (14, 16, 16, 22, 13, 6, 12, 9, 24, 8)):
    ws.column_dimensions[letra].width = largura

destino = Path(__file__).parent / "vendas_zuadas.xlsx"
wb.save(destino)
print(destino)
