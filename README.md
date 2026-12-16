# Doctor Excel

## O problema
Planilhas com problemas deixam qualquer análise de dados lenta: cabeçalho fora do lugar, linhas duplicadas, números salvos como texto e datas em formatos diferentes. Hoje esse tratamento é feito à mão, e um erro que passa despercebido distorce os indicadores.

O Doctor Excel recebe a planilha, aponta cada problema e onde ele está, faz o tratamento e entrega os principais KPIs.

## Como rodar
1. `python -m venv .venv` e ative o ambiente
2. `pip install -e ".[dev]"`
3. `pytest`

## Roadmap
- [x] Fase 0 — Fundação
- [x] Fase 1 — Ingestão (bronze)
- [Em andamento] Fase 2 — Qualidade de dados
- [ ] Fase 3 — Tratamento (silver)
- [ ] Fase 4 — Persistência em SQLite
- [ ] Fase 5 — Análises e KPIs (gold)
- [ ] Fase 6 — API + site
- [ ] Fase 7 — Deploy na nuvem