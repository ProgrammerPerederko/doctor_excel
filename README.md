# Doctor Excel

## O problema
Planilhas do dia a dia chegam cheias de problemas: cabeçalho fora do lugar, números salvos como texto, datas em formatos diferentes, linhas duplicadas. Quem analisa esses dados perde horas limpando tudo à mão, e um erro passa despercebido e distorce os indicadores. O Doctor Excel recebe a planilha, mostra cada problema encontrado, corrige com regras que a pessoa escolhe e entrega os principais KPIs..

## Como rodar
1. `python -m venv .venv` e ative o ambiente
2. `pip install -e ".[dev]"`
3. `pytest`

## Roadmap
- [x] Fase 0 — Fundação
- [ ] Fase 1 — Ingestão (bronze)
- [ ] Fase 2 — Qualidade de dados
- [ ] Fase 3 — Tratamento (silver)
- [ ] Fase 4 — Persistência em SQLite
- [ ] Fase 5 — Análises e KPIs (gold)
- [ ] Fase 6 — API + site
- [ ] Fase 7 — Deploy na nuvem