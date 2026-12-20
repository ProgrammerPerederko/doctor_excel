"""Gera entregas_zuadas.xlsx: um controle de entregas como os exportados de um TMS.

Serve para demonstrar os KPIs de logística. As transportadoras têm
desempenhos diferentes de propósito (a Rodo Sul quase nunca atrasa, a
TransBrasil atrasa metade das vezes), e há alguns defeitos do mundo real:
data digitada como texto, frete "N/A", uma entrega lançada duas vezes.
"""
import random
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

random.seed(42)
# transportadora -> (chance de atrasar, custo do frete por kg)
TRANSPORTADORAS = {"Rodo Sul": (0.08, 0.45), "Expresso Norte": (0.25, 0.60),
                   "TransBrasil": (0.50, 0.38)}
UFS = ["SP", "SP", "SP", "RJ", "MG", "PR", "BA", "PE"]
CLIENTES = ["Construtora Alfa", "Eletro Beta", "Distribuidora Gama", "Obras Delta",
            "Comercial Épsilon", "Instaladora Zeta"]
CABECALHO = ["Nº NF", "Data Coleta", "Data Prevista Entrega", "Data Entrega",
             "Transportadora", "UF Destino", "Cliente", "Peso (kg)", "Valor NF", "Vlr Frete"]

linhas = []
inicio = datetime(2026, 1, 5)
for i in range(120):
    transportadora = random.choice(list(TRANSPORTADORAS))
    chance_atraso, custo_kg = TRANSPORTADORAS[transportadora]
    coleta = inicio + timedelta(days=i // 2)
    prevista = coleta + timedelta(days=random.choice([2, 3, 4, 5]))
    atraso = random.randint(1, 6) if random.random() < chance_atraso else -random.randint(0, 1)
    entrega = prevista + timedelta(days=atraso)
    peso = round(random.uniform(80, 2500), 1)
    valor = round(peso * random.uniform(18, 35), 2)
    frete = round(peso * custo_kg * random.uniform(0.9, 1.1), 2)
    linhas.append([45000 + i, coleta, prevista, entrega, transportadora,
                   random.choice(UFS), random.choice(CLIENTES), peso, valor, frete])

for i in (-1, -3, -6):        # entregas ainda em trânsito: sem data de entrega
    linhas[i][3] = None
linhas[10][2] = "20/01/2026"   # data prevista digitada como texto
linhas[25][9] = "N/A"          # frete não informado
linhas.insert(40, list(linhas[39]))  # entrega lançada duas vezes

wb = Workbook()
ws = wb.active
ws.title = "Entregas"
ws.append(CABECALHO)
for linha in linhas:
    ws.append(linha)
for celula in ws[1]:
    celula.font = Font(bold=True)
for linha in ws.iter_rows(min_row=2):
    for celula in linha:
        if isinstance(celula.value, datetime):
            celula.number_format = "DD/MM/YYYY"

destino = Path(__file__).parent / "entregas_zuadas.xlsx"
wb.save(destino)
print(destino)
