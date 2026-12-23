# Doctor Excel

[![CI](https://github.com/ProgrammerPerederko/doctor_excel/actions/workflows/ci.yml/badge.svg)](https://github.com/ProgrammerPerederko/doctor_excel/actions/workflows/ci.yml)

Recebe uma planilha bagunçada, aponta cada problema e a linha onde ele está, e devolve a planilha tratada com o registro de tudo o que mudou.

**🌐 No ar:** [doctor-excel-987338165248.southamerica-east1.run.app](https://doctor-excel-987338165248.southamerica-east1.run.app) · Google Cloud Run + Supabase, os dois em São Paulo

## O problema
Planilhas com problemas deixam qualquer análise de dados lenta: cabeçalho fora do lugar, linhas duplicadas, números salvos como texto e datas em formatos diferentes. Hoje esse tratamento é feito à mão, e um erro que passa despercebido distorce os indicadores.

## O que ele já faz

### 1. Lê a planilha sem perder nada (bronze)
- Aceita `.xlsx` e `.csv` (ponto e vírgula ou vírgula, UTF-8 ou latin-1).
- Acha o cabeçalho mesmo abaixo de títulos e linhas em branco, como nos relatórios de ERP.
- Guarda a linha original de cada registro, para apontar "linha 21 do Excel".
- Recupera os erros do Excel (`#REF!`, `#DIV/0!`) que o pandas apagaria na leitura.

### 2. Diagnostica 15 tipos de problema
| Problema | Dimensão | Gravidade |
|---|---|---|
| Linha duplicada (diz de qual linha é cópia) | unicidade | alta |
| Linha de TOTAL misturada aos dados | unicidade | alta |
| Número salvo como texto (`R$ 1.234,56`) | validade | alta |
| Erro do Excel (`#REF!`, `#N/D`) | validade | alta |
| Nome de coluna repetido (diz qual é a outra coluna) | consistência | alta |
| Vazio disfarçado (`N/A`, `-`, `null`) | completude | média |
| Texto numa coluna de números (`dez`) | validade | média |
| Valor que não é data numa coluna de datas (`ontem`) | validade | média |
| Data em formato diferente do resto da coluna | consistência | média |
| Espaço sobrando no começo ou no fim (`Ana·`) | consistência | média |
| Mesmo valor escrito de jeitos diferentes (`Sudeste`, `sudeste`, `SUDESTE`) | consistência | média |
| Coluna sem nome | validade | média |
| Coluna com o mesmo conteúdo de outra | unicidade | média |
| Outlier pela regra do IQR | acurácia | baixa |
| Linha vazia | completude | baixa |
| Coluna vazia | completude | baixa |

### 3. Trata a planilha (silver)
Cada correção pode ser ligada ou desligada:
- remove linhas vazias, linhas de total e linhas duplicadas;
- tira espaços sobrando e deixa os nomes de coluna únicos;
- junta escritas diferentes do mesmo valor na forma mais usada (`sudeste` e `SUDESTE` viram `Sudeste`);
- transforma vazios disfarçados e erros do Excel em vazio;
- converte números e datas no padrão brasileiro para o tipo certo;
- limpa outliers, **só se a pessoa pedir** (pode ser uma venda real).

Toda alteração fica registrada com a linha original, a coluna, o valor antigo, o novo e o motivo. O dado original (bronze) nunca é alterado.

### 4. Exporta com segurança
Gera um `.xlsx` com as abas **Dados tratados** e **Alterações**, ou um CSV no padrão do Excel brasileiro. Textos que começam com `=`, `+`, `-` ou `@` nunca são executados como fórmula ao abrir o arquivo.

### 5. Entende de que área é a planilha e calcula os KPIs dela (gold)
O diferencial do Doctor Excel: em vez de só somar colunas, ele reconhece **o que cada coluna representa** ("Dt Entrega" é a data de entrega, "Vlr Frete" é o frete), descobre **de que área é a planilha** e entrega os indicadores daquela área. Cada KPI explica o que mede e como foi calculado.

**Logística:** OTD (entregas no prazo), OTIF (no prazo e completo), entregas atrasadas e atraso médio, entregas pendentes, lead time, frete total, frete sobre faturamento, custo de frete por kg, OTD por transportadora e por região, e peso e entregas por transportadora.

**Vendas:** faturamento, pedidos, ticket médio, clientes atendidos, preço médio por unidade, faturamento por mês, rankings por produto, cliente, região e vendedor, e curva ABC de produtos.

**"Daria para medir se...":** ele também mostra os KPIs que a planilha *quase* permite calcular e quais colunas faltam, por exemplo: "com as colunas *quantidade* e *quantidade entregue*, daria para medir o OTIF".

Planilhas que não são de nenhuma dessas áreas recebem os KPIs gerais: registros, total, média, evolução por mês e ranking por categoria.

### 6. Site
1. **Envio:** arrastar e soltar um `.xlsx` ou `.csv`.
2. **Diagnóstico:** problemas agrupados por gravidade, com a coluna e as linhas de cada um (espaços escondidos aparecem como `·`).
3. **Tratamento:** a pessoa escolhe o que corrigir (limpar outliers vem desmarcado).
4. **Resultado:** a área reconhecida e por quê, os KPIs com "como é calculado", os rankings, o "daria para medir também", cada alteração feita e o download do Excel ou do CSV tratado.

## Como funciona
O projeto segue a **arquitetura medalhão**, comum em engenharia de dados:

```
planilha ──► bronze ──────────► qualidade ──► silver ──────────► gold
             (como veio)        (diagnóstico)  (tratada + registro)  (KPIs da área)
```

| Módulo | Papel |
|---|---|
| `ingestao.py` | leitura e camada bronze |
| `tipos.py` | números e datas em texto no padrão brasileiro |
| `qualidade.py` | as verificações do diagnóstico |
| `tratamento.py` | camada silver e registro de alterações |
| `exportacao.py` | Excel e CSV tratados, sem injeção de fórmula |
| `persistencia.py` + `sql/schema.sql` | banco SQLite com as camadas, o diagnóstico e as alterações |
| `papeis.py` | o que cada coluna representa (data de entrega, frete, cliente...) |
| `coerencia.py` | dados impossíveis: datas fora de ordem (entrega antes do pedido) e negativos onde não pode (custo, salário); aparecem no diagnóstico e ficam fora dos indicadores |
| `areas.py` | de que área é a planilha (logística, vendas, financeiro, estoque e compras, RH) |
| `indicadores.py` | camada gold: catálogo de KPIs por área e sugestões |
| `api.py` + `web/` | API (FastAPI): `/diagnostico`, `/tratamento`, `/tratamento/download`, `/contas`, `/sessao`; e o site |
| `contas.py` | cadastro, login e sessão |

### Banco de dados
O SQLite guarda cada etapa, com o script de criação versionado em [`src/doctor_excel/sql/schema.sql`](src/doctor_excel/sql/schema.sql):

| Tabela | O que guarda |
|---|---|
| `arquivos` | um registro por arquivo enviado, identificado pelo hash SHA-256 |
| `linhas_bronze` | o dado exatamente como veio |
| `problemas` | o diagnóstico |
| `tratamentos` | cada tratamento do arquivo, com as opções usadas |
| `linhas_silver` | os dados tratados, com a linha de origem |
| `alteracoes` | tudo o que o tratamento mudou |

Como cada planilha tem colunas diferentes, cada linha é guardada como uma lista JSON na ordem das colunas, e os nomes das colunas ficam à parte.

**O mesmo arquivo nunca é processado duas vezes:** `processar()` calcula o hash SHA-256 do conteúdo antes de ler a planilha. Se o hash já está no banco, devolve o que já foi calculado. Tratar o mesmo arquivo com outras opções gera um tratamento novo, sem duplicar o arquivo.

## Como rodar
```bash
python -m venv .venv            # depois ative o ambiente
pip install --require-hashes -r requirements-dev.txt   # versões travadas
pip install --no-deps -e .
pytest                          # roda os testes
uvicorn doctor_excel.api:app --reload   # site em http://127.0.0.1:8000
```

Para testar com uma planilha cheia de defeitos colocados de propósito:
```bash
python exemplos/gerar_vendas_zuadas.py    # planilha de vendas
python exemplos/gerar_entregas_zuadas.py  # controle de entregas (logística)
python exemplos/gerar_contas_a_receber_zuadas.py  # contas a receber (financeiro)
python exemplos/gerar_estoque_zuado.py            # posição de estoque
python exemplos/gerar_colaboradores_zuados.py     # cadastro de colaboradores (RH)
```

Usando direto no Python:
```python
from doctor_excel.ingestao import ler_arquivo
from doctor_excel.qualidade import diagnosticar
from doctor_excel.tratamento import Opcoes, tratar
from doctor_excel.exportacao import exportar_excel
from doctor_excel.indicadores import gerar_relatorio

planilha = ler_arquivo("exemplos/vendas_zuadas.xlsx")
for problema in diagnosticar(planilha.dados):
    print(problema.gravidade, problema.descricao, problema.linhas)

resultado = tratar(planilha.dados, Opcoes(limpar_outliers=False))
open("vendas_tratadas.xlsx", "wb").write(exportar_excel(resultado))

relatorio = gerar_relatorio(resultado)
print(relatorio.area.area, relatorio.area.confianca)
for kpi in relatorio.indicadores:
    print(kpi.nome, kpi.valor, kpi.unidade, "-", kpi.formula)
for sugestao in relatorio.sugestoes:
    print("Daria para medir", sugestao.nome, "com:", ", ".join(sugestao.faltam))
```

### Configuração
| Variável | Padrão | Para quê |
|---|---|---|
| `DOCTOR_EXCEL_DATABASE_URL` | (vazio) | URL do Postgres (Supabase). Definida, o site usa Postgres com pool de conexões; vazia, usa SQLite. **Contém a senha do banco: só no `.env` ou nas variáveis do servidor** |
| `DOCTOR_EXCEL_PRODUCAO` | (vazio) | `1` liga o modo produção (ver **Produção**) |
| `DOCTOR_EXCEL_CABECALHO_DO_IP` | (vazio) | cabeçalho do proxy com o IP do visitante (Fly.io: `fly-client-ip`) |
| `DOCTOR_EXCEL_MAXIMO_DE_LINHAS` | `50000` | linhas por planilha |
| `DOCTOR_EXCEL_ESPACO_MB` | `150` | teto para as planilhas guardadas |
| `DOCTOR_EXCEL_CONEXOES` | `5` | tamanho máximo do pool de conexões com o Postgres |
| `DOCTOR_EXCEL_BANCO` | `data/doctor_excel.sqlite` | onde fica o banco SQLite (quando não há `DOCTOR_EXCEL_DATABASE_URL`) |
| `DOCTOR_EXCEL_ENVIOS_POR_MINUTO` | `20` | quantos envios cada IP pode fazer por minuto |
| `DOCTOR_EXCEL_RETENCAO_DIAS` | `7` | depois de quantos dias as planilhas tratadas são apagadas |
| `DOCTOR_EXCEL_CONTATO_PRIVACIDADE` | `doctorexceloficial@gmail.com` | canal para pedidos sobre dados pessoais, mostrado na Política de privacidade e nos Termos (LGPD, art. 9º e 41). Troque se hospedar uma cópia própria |
| `DOCTOR_EXCEL_URL_PUBLICA` | `http://127.0.0.1:8000` | endereço do site, usado no link de confirmação do e-mail. **Em produção, é obrigatório trocar.** |
| `DOCTOR_EXCEL_SMTP_HOST` | (vazio) | servidor SMTP. Vazio: o e-mail não sai, e o link aparece no terminal |
| `DOCTOR_EXCEL_SMTP_PORTA` | `587` | `587` (STARTTLS) ou `465` (TLS direto) |
| `DOCTOR_EXCEL_SMTP_USUARIO` / `_SENHA` | (vazio) | login do SMTP. Nunca no código nem no Git: só nas variáveis do servidor |
| `DOCTOR_EXCEL_SMTP_REMETENTE` | o usuário | remetente, por exemplo `Doctor Excel <nao-responda@seudominio.com>` |

**Atrás de um proxy** (como na maioria das plataformas de nuvem), rode o uvicorn com `--proxy-headers --forwarded-allow-ips=<IP do proxy>`. Assim ele usa o IP verdadeiro de quem visita no limite de envios. O cabeçalho `X-Forwarded-For` não é lido direto, porque qualquer um pode falsificá-lo.

### Dependências travadas
`requirements.txt` (só o que o site precisa, para o deploy) e `requirements-dev.txt` (mais as ferramentas de teste) travam a versão e o hash de cada pacote. São gerados a partir do `pyproject.toml` pelo [pip-tools](https://github.com/jazzband/pip-tools):

```bash
pip install pip-tools
python scripts/travar_dependencias.py
```

O script roda o `pip-compile` e depois devolve as condições de sistema que ele descarta (o `uvloop` só no Linux e no Mac; o `colorama` no Windows), para o lock instalar nos três. Instalar pelo lock, em qualquer sistema:

```bash
pip install --require-hashes -r requirements-dev.txt
pip install --no-deps -e .
```

O Dependabot abre PRs atualizando os locks, e a CI confere cada atualização antes do merge.

## Banco de dados: SQLite ou Postgres (Supabase)

No desenvolvimento e nos testes, o banco é um arquivo SQLite. Em produção, é o Postgres do **Supabase**: basta definir `DOCTOR_EXCEL_DATABASE_URL`, e o site cria as tabelas sozinho na primeira conexão.

**Configurando o Supabase**
1. Crie o projeto na região **South America (São Paulo)**: os dados ficam no Brasil.
2. Em **Connect**, copie a URI do **Session pooler** (porta 5432). A *Direct connection*, no plano grátis, só funciona com IPv6, e o *Transaction pooler* não guarda o `search_path` entre os comandos.
3. No `.env` (nunca no Git):
   ```
   DOCTOR_EXCEL_DATABASE_URL=postgresql://postgres.<projeto>:<senha>@aws-0-sa-east-1.pooler.supabase.com:5432/postgres?sslmode=require
   ```
   O `sslmode=require` obriga a conexão a ser criptografada.

**Segurança no Supabase**
- As tabelas ficam no schema `doctor_excel`, e **não no `public`**, que o Supabase expõe pela API REST automática (com a chave `anon`).
- **RLS ligado** em todas as tabelas, sem nenhuma política, e sem permissão para os papéis `anon` e `authenticated`: mesmo que alguém exponha o schema por engano, a API não lê nem escreve nada. O site conecta como dono das tabelas.

**Testes contra Postgres.** A suíte inteira roda nos dois bancos; a CI faz os dois. Para rodar no Postgres localmente:
```bash
DOCTOR_EXCEL_TESTE_POSTGRES=postgresql://postgres@127.0.0.1:5432/postgres pytest
```
Um teste confere que `schema.sql` (SQLite) e `schema_postgres.sql` têm as mesmas tabelas e colunas.

## Produção

**Imagem Docker.** O `Dockerfile` instala as dependências pelo lock (`--require-hashes`), roda com um usuário sem privilégios, em 1 processo (os limites ficam na memória) e já liga o modo produção. A CI constrói a imagem e sobe o container contra um Postgres a cada PR.

**Modo produção** (`DOCTOR_EXCEL_PRODUCAO=1`, ligado na imagem):
- `/docs`, `/redoc` e `/openapi.json` desligados;
- o site **não sobe** sem o que a produção precisa, e diz o que falta:

| Variável | Para quê |
|---|---|
| `DOCTOR_EXCEL_URL_PUBLICA` | endereço do site, com `https://` (links do e-mail) |
| `DOCTOR_EXCEL_DATABASE_URL` | Postgres do Supabase (o disco da hospedagem some a cada deploy) |
| `DOCTOR_EXCEL_SMTP_*` | envio dos e-mails de confirmação |
| `DOCTOR_EXCEL_CABECALHO_DO_IP` | cabeçalho em que o proxy da hospedagem põe o IP do visitante (Fly.io: `fly-client-ip`) |

**Atrás do proxy da hospedagem.** O IP do visitante vem **só** do cabeçalho configurado em `DOCTOR_EXCEL_CABECALHO_DO_IP`, que o proxy preenche. O `X-Forwarded-For` que o próprio visitante manda é ignorado (senão, trocar esse cabeçalho a cada envio furaria o limite). O `X-Forwarded-Proto: https` do proxy liga o cookie `Secure` e o HSTS.

**Espaço do banco.** O Supabase grátis tem 500 MB, e o banco fica só leitura se passar disso.
- Planilhas acima de `DOCTOR_EXCEL_MAXIMO_DE_LINHAS` (padrão 50.000) são recusadas.
- As planilhas guardadas têm um teto, `DOCTOR_EXCEL_ESPACO_MB` (padrão 150 MB de dados). Passou, as mais antigas saem primeiro; a que acabou de chegar nunca sai.
- `/saude` mostra quanto do teto está em uso (`espaco_planilhas_percentual`).

## Deploy no Google Cloud Run

O site roda no **Cloud Run**, em **São Paulo** (`southamerica-east1`), na mesma cidade do banco no Supabase. **Cada merge na `main` vira um deploy**: o Cloud Build constrói a imagem pelo `Dockerfile` e publica uma revisão nova.

### Arquitetura

```
GitHub (main) ──merge──▶ Cloud Build ──imagem──▶ Cloud Run (São Paulo) ──▶ Supabase Postgres (São Paulo)
                         (Dockerfile)            1 instância, 1 GiB        schema doctor_excel, RLS ligado
                                                       │
                                                       └──▶ Gmail (SMTP) — e-mails de confirmação
```

### Passo a passo (do zero)

1. **Projeto próprio no Google Cloud** (`doctor-excel`), separado de outros projetos: permissões, custos e dados isolados.
2. **Faturamento** vinculado ao projeto e **dois orçamentos**:
   - `doctor-excel`: **limite de gastos** no Cloud Run (R$ 5/mês). Ao chegar no valor, o serviço é pausado em vez de gerar cobrança.
   - `doctor-excel-alertas`: **somente alertas** (50%, 90% e 100%) no projeto inteiro, cobrindo Cloud Build e Artifact Registry.
3. **Segredos no Secret Manager**, nunca como variável comum (variável comum aparece para quem tem acesso ao projeto):

   | Secret | Conteúdo |
   |---|---|
   | `doctor-excel-database-url` | URL do Session pooler do Supabase, com a senha e `?sslmode=require` |
   | `doctor-excel-smtp-senha` | senha de app do Gmail |

4. **Permissões da conta de serviço** `NUMERO-compute@developer.gserviceaccount.com`. Em projetos novos ela vem sem papéis; sem eles, o build fica parado em "QUEUED" e a revisão não lê os secrets:

   | Onde | Papel | Para quê |
   |---|---|---|
   | em **cada secret** (não no projeto) | Acessador de secrets do Secret Manager | o site lê só os dois secrets de que precisa |
   | IAM do projeto | Conta de serviço do Cloud Build | construir a imagem e gravar os logs |
   | IAM do projeto | Administrador do Cloud Run | publicar as revisões |
   | IAM do projeto | Usuário da conta de serviço | publicar a revisão rodando com essa conta |

5. **Cloud Run → Conectar repositório** (Developer Connect): GitHub, acesso **só ao repositório `doctor_excel`**, branch `^main$`, build por **Dockerfile** (`/Dockerfile`).
6. **Configuração do serviço**:

   | Campo | Valor | Por quê |
   |---|---|---|
   | Nome | `doctor-excel` | define a URL: `https://doctor-excel-NUMERO.southamerica-east1.run.app` |
   | Região | `southamerica-east1` | perto do banco e dos usuários |
   | Autenticação | acesso público | é um site aberto |
   | Faturamento | por solicitação | só cobra enquanto atende |
   | Instâncias | mínimo **0**, máximo **1** | sem custo parado; os limites de envio e de login ficam na memória de uma instância só |
   | Memória / CPU | **1 GiB** / 1 | o pandas precisa de memória |
   | Simultaneidade | 20 | o pandas usa muita CPU: melhor enfileirar do que travar |
   | Porta / tempo limite | 8080 / 300 s | |

7. **Variáveis de ambiente**:

   | Variável | Valor |
   |---|---|
   | `DOCTOR_EXCEL_URL_PUBLICA` | `https://doctor-excel-987338165248.southamerica-east1.run.app` |
   | `DOCTOR_EXCEL_CABECALHO_DO_IP` | `x-forwarded-for` |
   | `DOCTOR_EXCEL_SMTP_HOST` | `smtp.gmail.com` |
   | `DOCTOR_EXCEL_SMTP_PORTA` | `587` |
   | `DOCTOR_EXCEL_SMTP_USUARIO` | `doctorexceloficial@gmail.com` |
   | `DOCTOR_EXCEL_SMTP_REMETENTE` | `Doctor Excel <doctorexceloficial@gmail.com>` |
   | `DOCTOR_EXCEL_DATABASE_URL` | secret `doctor-excel-database-url` |
   | `DOCTOR_EXCEL_SMTP_SENHA` | secret `doctor-excel-smtp-senha` |

   `DOCTOR_EXCEL_PRODUCAO=1` já vem ligado no `Dockerfile`. Sem alguma das variáveis acima, o site **não sobe** e o log diz qual falta.

### IP do visitante no Cloud Run

O Cloud Run **acrescenta** o IP verdadeiro no fim do `X-Forwarded-For`; o que vier antes foi mandado pelo próprio visitante. Com `DOCTOR_EXCEL_CABECALHO_DO_IP=x-forwarded-for`, o site usa só o **último** IP. Teste feito em produção, mandando 21 envios com um `X-Forwarded-For` falso diferente em cada:

```powershell
1..21 | % { curl.exe -s -o NUL -w "%{http_code} " -H "X-Forwarded-For: 10.0.0.$_" -F "arquivo=@teste.csv" $url }
# 200 × 20, depois 429: os IPs falsos foram ignorados e o limite valeu
```

### Trocar uma senha (rotação)

1. **Secret Manager** → o secret → **Nova versão** com o valor novo.
2. **Cloud Run** → **Editar e implantar nova revisão** → aponte o secret para a versão nova → **Implantar**. (O site só lê o secret quando sobe.)
3. Desative a versão antiga do secret.

### Conferindo depois do deploy

| Rota | Esperado |
|---|---|
| `/saude` | `{"status":"ok","espaco_planilhas_percentual":…}` (passa pelo banco) |
| `/docs`, `/redoc`, `/openapi.json` | 404 (modo produção) |
| `/` | tela de entrada, com Termos e Política no rodapé |

## Como o diagnóstico classifica os problemas
Cada problema tem uma **dimensão** (completude, unicidade, validade, consistência ou acurácia) e uma **gravidade**:

| Gravidade | Quando | Exemplos |
|---|---|---|
| Alta | distorce o resultado de qualquer análise | linha duplicada, linha de TOTAL, número salvo como texto, erro do Excel |
| Média | atrapalha, mas o dado continua aproveitável | vazio disfarçado, espaço sobrando, data em outro formato |
| Baixa | vale conferir, mas pode estar certo | outlier |

**Por que outlier é gravidade baixa:** um valor muito fora do padrão pode ser erro de digitação (o "dedo escorregou" e saiu 999999), mas também pode ser real, como uma venda grande para um cliente novo. O Doctor Excel usa a regra do IQR com multiplicador 3 (fora de `Q1 − 3·IQR` a `Q3 + 3·IQR`), mais rígida que o 1,5 dos livros, para apontar só o que está muito longe. Mesmo assim, só quem conhece o negócio sabe se o valor está certo, então ele avisa, mas não trata como erro.

## Roadmap
- [x] Fase 0 — Fundação
- [x] Fase 1 — Ingestão (bronze)
- [x] Fase 2 — Qualidade estrutural
- [x] Fase 2b — Qualidade de conteúdo
- [x] Fase 3 — Tratamento (silver)
- [x] Fase 4 — Persistência em SQLite
- [x] Fase 5 — Análises e KPIs (gold): logística, vendas, financeiro, estoque e compras, RH
- [x] Fase 6 — API + site
- [x] Fase 7 — Deploy na nuvem (Cloud Run + Supabase) com entrega contínua

## Como o projeto é desenvolvido
- **Testes antes do código:** cada funcionalidade começa por um teste que falha. São mais de 140 testes, incluindo um de ponta a ponta com a planilha de exemplo.
- **Uma issue por PR**, com a CI (ruff + pytest) obrigatoriamente verde antes do merge na `main`.
- **Segurança automatizada:** CodeQL, Dependabot, secret scanning e push protection.
- **Decisões explicadas no código:** o projeto também serve para aprender, então os comentários dizem o porquê, e não só o quê.
- **Skill para o Claude Code** em `.claude/skills/analise-dados-avancada`, com o fluxo de análise de dados usado no projeto.

## Segurança
- O **diagnóstico** (`/diagnostico`) lê o arquivo em memória e descarta: nada fica salvo.
- O **tratamento** (`/tratamento`) guarda o arquivo, a versão tratada e as alterações no SQLite, para não reprocessar o mesmo arquivo. **Tudo é apagado depois de 7 dias** (`DOCTOR_EXCEL_RETENCAO_DIAS`), e o site avisa isso antes do envio.
- Cabeçalhos de segurança em toda resposta: `Content-Security-Policy` só com o próprio site (sem `unsafe-inline`), proteção contra clickjacking, `nosniff`, `no-referrer` e HSTS em https.
- O site não carrega nada de fora: as fontes (IBM Plex, licença OFL) são servidas pelo próprio site, e o IP de quem visita não vai para o Google.
- **LGPD:** [Política de privacidade](/politica-de-privacidade) e [Termos de uso](/termos-de-uso) no próprio site (base legal de cada dado, prazos, operadores, cookies, direitos do art. 18), aceite registrado com versão e data, **Baixar meus dados** (JSON) e **Excluir minha conta** (pede a senha de novo; apaga conta, sessões, links e histórico). Só um cookie, essencial; nenhum rastreador, nenhuma fonte ou script de terceiros. Mudou o texto dos documentos? Troque `TERMOS_VERSAO` em `api.py`.
- **Esqueci minha senha:** link de uso único, válido por 30 minutos (o banco guarda só o hash). O token vai depois do `#` da URL (`/#redefinir=...`), parte que o navegador nunca manda ao servidor: não cai em log. A resposta é a mesma com ou sem conta, e o e-mail sai em segundo plano, para o tempo de resposta também não denunciar quem tem conta. No máximo 3 pedidos por hora por e-mail. Trocar a senha encerra todas as sessões e manda um aviso por e-mail.
- **Cadastro sem revelar quem tem conta:** a resposta do cadastro é sempre a mesma e ninguém entra na conta ali; a conta é criada depois da resposta, e quem entra é quem abre o link do e-mail. Se o e-mail já tinha conta, o dono recebe um aviso (ou o link de novo, se ainda não confirmou). As rotas que mandam e-mail têm limite de 10 por hora por IP, e uma falha no envio não vira erro na tela.
- **Confirmação do e-mail:** link de uso único, válido por 24 horas (o banco guarda só o hash). O link usa `DOCTOR_EXCEL_URL_PUBLICA`, nunca o cabeçalho `Host`, para ninguém conseguir fazer o nosso e-mail apontar para outro site. Reenviar tem limite de 3 por hora. Conta que não confirma em 7 dias é apagada.
- **Contas (opcionais):** a senha é guardada só como hash Argon2id; a sessão vive num cookie `HttpOnly`, `SameSite=Lax` e `Secure` em https, e o banco guarda só o hash do token. O login não revela quais e-mails têm conta (mesma mensagem e mesmo tempo de resposta) e bloqueia o e-mail por 15 minutos depois de 5 senhas erradas. Envios vindos de outro site são recusados (CSRF).
- Cada IP pode fazer até 20 envios por minuto; acima disso, a resposta é 429 com `Retry-After`.
- A API não expõe ids do banco: o download reenvia o arquivo em vez de pedir por um número, para ninguém baixar a planilha de outra pessoa trocando o número no endereço (IDOR).
- Uploads acima de 10 MB são recusados: pelo cabeçalho `Content-Length`, quando ele existe, e contando os bytes à medida que chegam, quando falta (envio "chunked") ou mente.
- Planilhas que ficam grandes demais ao descompactar (bomba zip) são recusadas.
- Nomes de coluna e de arquivo aparecem no site sempre como texto, nunca como HTML (evita XSS).
- A planilha exportada não executa fórmulas vindas dos dados (injeção de fórmula).

Não envie planilhas com dados pessoais ou sigilosos para versões públicas do site (o próprio site avisa isso).

## LGPD

Os papéis da LGPD ficam em [`docs/lgpd/`](docs/lgpd/README.md): o [registro das operações de tratamento](docs/lgpd/registro-de-operacoes.md) (art. 37) e o [plano de resposta a incidentes](docs/lgpd/plano-de-incidentes.md) (art. 48 e Res. CD/ANPD 15/2024). Atualize os dois sempre que o site passar a guardar um dado novo, trocar de fornecedor ou mudar um prazo.

## Licença
[MIT](LICENSE)
