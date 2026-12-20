---
name: analise-dados-avancada
description: Análise de dados avançada em Python/SQL: entender a pergunta, checar qualidade, tratar de forma reprodutível, analisar com estatística correta e entregar conclusões com ressalvas. Use para analisar planilhas, CSVs ou bases, e ao evoluir as camadas de qualidade, tratamento e KPIs do Doctor Excel.
---

# Análise de dados avançada

Um fluxo para transformar dados em uma resposta confiável. A ordem importa: quem pula a qualidade analisa dado errado com muita precisão.

Regras que valem em todas as etapas:
- **Nunca conserte em silêncio.** Todo ajuste no dado é registrado (o quê, quantas linhas, por quê).
- **Números são calculados em código, não estimados no texto.** Se aparece na resposta, saiu de uma execução.
- **Rastreabilidade:** guarde o número da linha original (`_linha_origem`) para conseguir apontar "linha 21 do Excel".
- **Formato brasileiro na entrega:** `R$ 1.234,56`, `12,5%`, `05/01/2026`.

## Neste repositório

O Doctor Excel já implementa boa parte deste fluxo. Reaproveite em vez de reescrever:

| Etapa | Onde está |
|---|---|
| Leitura crua, cabeçalho fora do lugar, erros do Excel, `_linha_origem` | `src/doctor_excel/ingestao.py` (camada bronze) |
| Número e data em texto no padrão brasileiro | `src/doctor_excel/tipos.py` |
| Diagnóstico por dimensão e gravidade | `src/doctor_excel/qualidade.py` |
| Tratamento (silver) e KPIs (gold) | Fases 3 e 5 do roadmap, ainda em construção |

Convenções do projeto: teste antes do código (pytest), `ruff check src tests` limpo, uma issue por PR com `Closes #N`, e explicação das decisões no próprio código, porque o projeto também serve para aprender.

## 1. Entender a pergunta

Antes de abrir o arquivo, deixe claro:
- **Qual decisão** a análise vai apoiar? ("cortar o fornecedor X?" é melhor que "analisar fornecedores")
- **Qual métrica** responde a pergunta, e como ela é calculada (soma, média, mediana, taxa)?
- **Granularidade:** uma linha é um pedido, um item, um cliente, um dia?
- **Período e recorte:** quais datas, unidades, produtos entram?

Se a pergunta for vaga e refazer for caro, faça uma pergunta curta. Se for barato, assuma a leitura mais provável e diga qual foi.

## 2. Carregar sem perder informação

O pandas "ajuda" demais na leitura padrão e esconde problemas. Leia cru primeiro:

```python
import pandas as pd

# CSV brasileiro: ponto e vírgula, vírgula decimal, encoding variável
df = pd.read_csv(caminho, sep=None, engine="python", dtype=str,
                 keep_default_na=False, na_values=[""], encoding="utf-8-sig")
# Se der UnicodeDecodeError, tente encoding="latin-1" (comum em exportação de ERP)

# Excel: tudo como objeto, sem converter "N/A" em vazio automaticamente
df = pd.read_excel(caminho, header=None, dtype=object,
                   keep_default_na=False, na_values=[""])
df["_linha_origem"] = df.index + 1  # ajuste conforme a linha do cabeçalho
```

Cuidados:
- **O cabeçalho pode não estar na linha 1** (relatórios de ERP trazem título e linhas em branco antes).
- **Células de erro do Excel** (`#REF!`, `#DIV/0!`) viram vazio no pandas. Para não perdê-las, releia com `openpyxl` e procure `cell.data_type == "e"`.
- Arquivo grande: confira o tamanho e use `usecols`/`chunksize` antes de carregar tudo.

## 3. Perfil e qualidade (antes de qualquer análise)

Classifique cada problema numa dimensão de qualidade e numa gravidade:

| Dimensão | Exemplos |
|---|---|
| Completude | vazios, vazios disfarçados (`N/A`, `-`, `null`), linhas ou colunas vazias |
| Unicidade | linhas duplicadas, colunas com o mesmo conteúdo |
| Validade | número salvo como texto, texto em coluna numérica, erros do Excel, datas impossíveis |
| Consistência | mesmo valor escrito de jeitos diferentes (`SP`, `sp`, `São Paulo`), datas em formatos misturados, espaços sobrando |
| Acurácia | outliers, linha de TOTAL misturada aos dados, valores fora do domínio (idade 250) |

Gravidade: **alta** distorce qualquer análise (duplicados, número como texto fora da soma); **média** atrapalha, mas o dado é aproveitável; **baixa** é cosmética.

Checklist mínimo:
- [ ] `df.shape` e o tipo real de cada coluna (não confie em `dtypes` com `object`)
- [ ] % de vazios por coluna, contando os disfarçados
- [ ] duplicados exatos e por chave de negócio (`df.duplicated(subset=[...])`)
- [ ] números em texto: `R$ 1.234,56`, `15%`, `(150,00)` = negativo contábil
- [ ] valores distintos das colunas categóricas (`value_counts()`), procurando grafias diferentes
- [ ] mínimo, máximo e outliers das numéricas (IQR: fora de `Q1 - 1,5·IQR` a `Q3 + 1,5·IQR`)
- [ ] linhas de total ou subtotal no meio dos dados
- [ ] período coberto e buracos na série temporal

Mostre um resumo da qualidade ao usuário antes de tratar, com coluna, linhas e exemplos.

## 4. Tratar de forma reprodutível

- Tratamento em **funções** (dado entra, dado sai), nunca editando célula na mão.
- Ordem segura: cabeçalho → nomes de coluna (`strip`, sem duplicar) → vazios disfarçados viram `NaN` → tipos (números e datas no padrão BR) → padronização de categorias → duplicados → outliers (marcar, não apagar, salvo decisão explícita).
- **Registro de alterações:** para cada etapa, quantas linhas ou células mudaram.
- Confira **antes e depois**: contagem de linhas e soma das métricas principais. Se a soma mudou, saiba explicar por quê.
- Ao exportar, neutralize textos que começam com `=`, `+`, `-` ou `@`, que o Excel pode executar como fórmula.

Para converter número em texto, use `tipos.interpretar_numero`. Ambiguidade documentada: `1.234` é lido como mil duzentos e trinta e quatro (padrão brasileiro).

## 5. Analisar

Comece simples e só aprofunde se a pergunta pedir.

**Descritiva:** contagem, soma, média **e mediana** (a média engana com assimetria), percentis, por segmento.

**Técnicas por tipo de pergunta:**
- *Onde está o volume?* Pareto / curva ABC (quantos itens fazem 80% do total).
- *Está melhorando?* Série temporal com comparação justa: mês contra o mesmo mês do ano anterior, média móvel, atenção à sazonalidade e aos dias úteis.
- *Os clientes voltam?* Coortes por mês da primeira compra.
- *Os grupos são diferentes?* Teste estatístico + tamanho do efeito.
- *Uma coisa acompanha a outra?* Correlação (Pearson para relação linear, Spearman para ordem ou outliers), lembrando que correlação não é causa.

**Escolha do teste:**

| Situação | Teste |
|---|---|
| 2 grupos, numérico, aprox. normal | t de Student (Welch, se as variâncias forem diferentes) |
| 2 grupos, numérico, assimétrico | Mann-Whitney |
| 3+ grupos, numérico | ANOVA / Kruskal-Wallis |
| 2 categóricas | qui-quadrado (Fisher se as contagens forem pequenas) |
| antes/depois no mesmo grupo | t pareado / Wilcoxon |

Sempre reporte **tamanho do efeito e intervalo de confiança**, não só o p-valor. Com muitas comparações, corrija (Bonferroni ou Holm) ou deixe claro que é exploratório.

**Armadilhas para checar:**
- Paradoxo de Simpson: o total aponta para um lado e cada segmento para o outro. Quebre por segmento.
- Média de médias, ou de porcentagens, com grupos de tamanhos diferentes. Recalcule a partir dos totais.
- Viés de sobrevivência: só aparecem no dado os clientes ou pedidos que "chegaram ao fim".
- Período incompleto: o mês atual sempre parece pior.
- Mudança de definição no meio da série (sistema novo, cadastro novo).

**SQL:** use CTEs para separar etapas, funções de janela (`ROW_NUMBER`, `LAG`, `SUM() OVER`) para deduplicar, comparar períodos e acumular, e confira a granularidade depois de cada `JOIN` (contagem antes e depois, para não multiplicar linhas).

**Power BI:** cálculos que dependem do filtro são **medidas** DAX, não colunas calculadas. Use `DIVIDE` em vez de `/` e uma tabela calendário marcada como tabela de datas.

## 6. Validar antes de concluir

- O total bate com a fonte (relatório do sistema, fechamento contábil)?
- Recalcule o número principal por um segundo caminho (outra agregação, SQL e pandas).
- Os valores fazem sentido no mundo real? (ticket médio, prazo de entrega, margem)
- Uma amostra de linhas, conferida à mão, confirma a regra aplicada?

## 7. Visualizar

- Um gráfico, uma mensagem. O título diz a conclusão ("Vendas do Sul caíram 12% em novembro"), não o tema.
- Comparação entre categorias: barras (ordenadas). Evolução no tempo: linhas. Distribuição: histograma ou boxplot. Relação: dispersão.
- O eixo de barras começa no zero. Evite pizza com mais de 3 fatias.

## 8. Entregar

Estrutura da resposta:
1. **A resposta** em uma ou duas frases, com o número principal.
2. **Evidência:** a tabela ou o gráfico que sustenta.
3. **Ressalvas:** problemas de qualidade encontrados e como foram tratados, limitações, o que não dá para afirmar.
4. **Próximo passo** recomendado, se houver um de verdade.

Não transforme hipótese em fato: escreva "os dados sugerem" quando for correlação ou amostra pequena.

Para análises que serão revisitadas, entregue também o script ou notebook que reproduz tudo, do arquivo bruto até o resultado.
