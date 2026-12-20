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
- [x] Fase 2b — Qualidade de conteúdo
- [x] Fase 3 — Tratamento (silver)
- [ ] Fase 4 — Persistência em SQLite
- [ ] Fase 5 — Análises e KPIs (gold)
- [ ] Fase 6 — API + site *(em andamento: API e telas de envio e diagnóstico prontas; falta a tela de resultado)*
- [ ] Fase 7 — Deploy na nuvem

## Como o diagnóstico classifica os problemas
Cada problema tem uma **dimensão** (completude, unicidade, validade, consistência ou acurácia) e uma **gravidade**:

| Gravidade | Quando | Exemplos |
|---|---|---|
| Alta | distorce o resultado de qualquer análise | linha duplicada, linha de TOTAL, número salvo como texto, erro do Excel |
| Média | atrapalha, mas o dado continua aproveitável | vazio disfarçado, espaço sobrando, data em outro formato |
| Baixa | vale conferir, mas pode estar certo | outlier |

**Por que outlier é gravidade baixa:** um valor muito fora do padrão pode ser erro de digitação (o "dedo escorregou" e saiu 999999), mas também pode ser real, como uma venda grande para um cliente novo. O Doctor Excel usa a regra do IQR com multiplicador 3 (fora de `Q1 − 3·IQR` a `Q3 + 3·IQR`), mais rígida que o 1,5 dos livros, para apontar só o que está muito longe. Mesmo assim, só quem conhece o negócio sabe se o valor está certo, então ele avisa, mas não trata como erro.

## Segurança
- O arquivo enviado é lido em memória e descartado: nada fica salvo no servidor.
- Uploads acima de 10 MB são recusados antes de serem lidos por inteiro.
- Planilhas que ficam grandes demais ao descompactar (bomba zip) são recusadas.
- Nomes de coluna e de arquivo aparecem no site sempre como texto, nunca como HTML (evita XSS).

Não envie planilhas com dados pessoais ou sigilosos para versões públicas do site.

## Licença
[MIT](LICENSE)
