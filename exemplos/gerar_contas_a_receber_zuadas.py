"""Gera contas_a_receber_zuadas.xlsx: contas a receber com defeitos comuns de ERP.

Os defeitos são colocados de propósito, para sabermos o que o Doctor Excel deveria achar.
"""
import random
from datetime import datetime, timedelta

from _planilha import salvar

random.seed(11)
CLIENTES = ["Metalúrgica Alfa", "Construtora Beta", "Elétrica Gama", "Loja Delta", "Obra Épsilon"]
CABECALHO = ["Nº Título", "Cliente", "Emissão", "Vencimento", "Data de Recebimento",
             "Valor", "Valor Recebido"]
HOJE = datetime(2026, 3, 31)

linhas = []
for i in range(60):
    emissao = datetime(2026, 1, 2) + timedelta(days=random.randint(0, 85))
    vencimento = emissao + timedelta(days=random.choice((28, 30, 45)))
    valor = round(random.uniform(300, 9000), 2)
    atraso = random.choice((0, 0, 0, -2, 3, 12, None))   # None: ainda não pagou
    pago = None if atraso is None else vencimento + timedelta(days=atraso)
    if pago and pago > HOJE:
        pago = None
    linhas.append([1000 + i, random.choice(CLIENTES), emissao, vencimento, pago, valor,
                   valor if pago else None])

linhas[4][4] = "pago"                 # texto no lugar da data de recebimento
linhas[7][2] = "05/02/2026"           # data como texto
linhas[9][5] = "R$ 2.345,10"          # valor como texto
linhas[12][1] = "metalurgica alfa"    # mesmo cliente escrito diferente
linhas[15][1] = "Construtora Beta "   # espaço sobrando
linhas.insert(20, [None] * 7)         # linha vazia
linhas.append(list(linhas[3]))        # duplicada
total = sum(linha[5] for linha in linhas if isinstance(linha[5], float))
linhas.append(["TOTAL", None, None, None, None, round(total, 2), None])

print(salvar("contas_a_receber_zuadas.xlsx", "Contas a Receber",
             "CONTAS A RECEBER — 1º TRIMESTRE 2026", CABECALHO, linhas))
