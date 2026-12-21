"""Gera colaboradores_zuados.xlsx: cadastro de RH com defeitos comuns.

Nomes inventados. Os defeitos são colocados de propósito, para sabermos o que o
Doctor Excel deveria achar.
"""
import random
from datetime import datetime, timedelta

from _planilha import salvar

random.seed(17)
NOMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabi", "Hugo", "Iara", "João",
         "Kátia", "Lucas", "Marta", "Nina", "Otávio", "Paula", "Rafa", "Sara", "Téo", "Vera",
         "Wagner", "Yara", "Zeca", "Alice", "Beto"]
SOBRENOMES = ["Souza", "Lima", "Dias", "Rocha", "Melo", "Nunes", "Torres"]
CARGOS = {"Analista": 6200.0, "Assistente": 3100.0, "Coordenador": 9800.0, "Estagiário": 1800.0}
DEPARTAMENTOS = ["Vendas", "Logística", "Financeiro", "TI"]
CABECALHO = ["Matrícula", "Colaborador", "Departamento", "Cargo", "Admissão", "Desligamento",
             "Salário", "Faltas", "Dias Úteis"]

linhas = []
for i, nome in enumerate(NOMES):
    cargo, salario = random.choice(list(CARGOS.items()))
    admissao = datetime(2019, 1, 7) + timedelta(days=random.randint(0, 2550))
    saiu = random.random() < 0.2 and admissao < datetime(2025, 12, 1)
    desligamento = admissao + timedelta(days=random.randint(60, 700)) if saiu else None
    if desligamento and desligamento > datetime(2026, 3, 31):
        desligamento = None
    linhas.append([2000 + i, f"{nome} {random.choice(SOBRENOMES)}", random.choice(DEPARTAMENTOS),
                   cargo, admissao, desligamento, round(salario * random.uniform(0.9, 1.2), 2),
                   random.choice((0, 0, 1, 2, 4)), 21])

linhas[3][4] = "15/03/2021"           # data como texto
linhas[6][6] = "R$ 4.500,00"          # salário como texto
linhas[9][2] = "logistica"            # departamento escrito diferente
linhas[12][7] = "N/A"                 # vazio disfarçado
linhas[16][3] = "Analista "           # espaço sobrando
linhas.append(list(linhas[1]))        # duplicada

print(salvar("colaboradores_zuados.xlsx", "Colaboradores", "CADASTRO DE COLABORADORES — 03/2026",
             CABECALHO, linhas))
