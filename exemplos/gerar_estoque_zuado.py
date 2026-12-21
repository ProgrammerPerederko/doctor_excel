"""Gera estoque_zuado.xlsx: posição de estoque com defeitos comuns.

Os defeitos são colocados de propósito, para sabermos o que o Doctor Excel deveria achar.
"""
import random

from _planilha import salvar

random.seed(13)
ITENS = ["Cabo flexível 2,5mm", "Cabo flexível 4mm", "Cabo PP 3x1,5", "Conduíte corrugado",
         "Disjuntor 20A", "Disjuntor 32A", "Tomada 10A", "Interruptor simples", "Fita isolante",
         "Caixa 4x2", "Eletroduto 3/4", "Luva 3/4", "Quadro 12 disjuntores", "Plug macho",
         "Lâmpada LED 9W", "Bocal E27", "Abraçadeira nylon", "Terminal olhal", "Cabo PP 2x1",
         "Barramento neutro"]
CABECALHO = ["Código", "Produto", "Fornecedor", "Estoque Atual", "Estoque Mínimo",
             "Consumo Mensal", "Custo Unitário"]

linhas = []
for i, item in enumerate(ITENS):
    consumo = random.randint(5, 300)
    minimo = round(consumo * 0.5)
    estoque = random.choice((0, random.randint(0, minimo), random.randint(minimo, consumo * 4)))
    linhas.append([500 + i, item, random.choice(("Alfa Cabos", "Beta Elétrica", "Gama Distrib.")),
                   estoque, minimo, consumo, round(random.uniform(0.5, 120), 2)])

linhas[2][3] = "zero"                 # quantidade por extenso
linhas[5][6] = "12,90"                # custo com vírgula, como texto
linhas[8][3] = -4                     # estoque negativo (baixa errada)
linhas[11][2] = "-"                   # vazio disfarçado
linhas[14][2] = "beta elétrica"       # fornecedor escrito diferente
linhas.append(list(linhas[0]))        # duplicada

print(salvar("estoque_zuado.xlsx", "Estoque", "POSIÇÃO DE ESTOQUE — 31/03/2026",
             CABECALHO, linhas))
