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
- [x] Fase 2 — Qualidade estrutural
- [ ] Fase 2b — Qualidade de conteúdo *(em andamento: números em texto, vazios disfarçados e erros do Excel prontos)*
- [ ] Fase 3 — Tratamento (silver)
- [ ] Fase 4 — Persistência em SQLite
- [ ] Fase 5 — Análises e KPIs (gold)
- [ ] Fase 6 — API + site *(em andamento: API e telas de envio e diagnóstico prontas; falta a tela de resultado)*
- [ ] Fase 7 — Deploy na nuvem

## Segurança
- O arquivo enviado é lido em memória e descartado: nada fica salvo no servidor.
- Uploads acima de 10 MB são recusados antes de serem lidos por inteiro.
- Planilhas que ficam grandes demais ao descompactar (bomba zip) são recusadas.
- Nomes de coluna e de arquivo aparecem no site sempre como texto, nunca como HTML (evita XSS).

Não envie planilhas com dados pessoais ou sigilosos para versões públicas do site.

## Licença
[MIT](LICENSE)
