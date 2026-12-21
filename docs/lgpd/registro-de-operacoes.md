# Registro das operações de tratamento de dados pessoais

*Modelo simplificado para agente de pequeno porte (LGPD art. 37; Res. CD/ANPD 2/2022, art. 9º).*
**Última revisão:** 21/12/2026

## 1. Identificação

| | |
|---|---|
| Controlador | Daniel de Oliveira Perederko da Silva, mantenedor do Doctor Excel (pessoa natural, projeto sem fins lucrativos) |
| Serviço | Doctor Excel: diagnóstico e tratamento de planilhas (https://doctor-excel-987338165248.southamerica-east1.run.app) |
| Canal do titular e da ANPD (no lugar do encarregado) | doctorexceloficial@gmail.com |
| Porte | Agente de tratamento de pequeno porte (Res. CD/ANPD 2/2022) |

## 2. Operações de tratamento

### 2.1 Conta de usuário
| | |
|---|---|
| Titulares | Pessoas que criam conta |
| Dados | E-mail; senha **só como hash Argon2id** (a senha em si nunca é guardada); data de criação; data da confirmação do e-mail; versão dos Termos e da Política aceita e quando |
| Finalidade | Entrar no site, guardar o histórico, provar o aceite dos termos |
| Base legal | Execução de contrato (art. 7º, V) para a conta; cumprimento de obrigação legal e exercício regular de direitos (art. 7º, II e VI) para a prova do aceite |
| Retenção | Enquanto a conta existir. Conta não confirmada é apagada em **7 dias**. Ao excluir a conta, tudo é apagado na hora, em cascata |

### 2.2 Sessões, confirmação de e-mail e troca de senha
| | |
|---|---|
| Dados | Hash SHA-256 do token de sessão (o token fica só no cookie da pessoa); hash do link de confirmação; hash do link de "esqueci minha senha" |
| Finalidade | Manter a pessoa conectada; confirmar que o e-mail é dela; trocar a senha com segurança |
| Base legal | Execução de contrato (art. 7º, V) |
| Retenção | Sessão: **7 dias**. Link de confirmação: **24 horas**. Link de troca de senha: **30 minutos**. Todos de uso único. Trocar a senha encerra todas as sessões |

### 2.3 Histórico da conta
| | |
|---|---|
| Dados | **Só o resumo** de cada análise: nome do arquivo, número de linhas, contagem de problemas por gravidade, área detectada e indicadores calculados. **Não guarda o conteúdo da planilha** |
| Finalidade | Mostrar à pessoa as análises que ela já fez e o painel |
| Base legal | Execução de contrato (art. 7º, V) |
| Retenção | Últimos **200** itens por conta; some ao excluir a conta |

### 2.4 Planilhas enviadas
| | |
|---|---|
| Dados | O conteúdo da planilha (camadas bronze e silver), os problemas encontrados e as alterações feitas. Pode conter dados pessoais **de terceiros** que a pessoa colocou na planilha |
| Papel do Doctor Excel | Em relação ao conteúdo, a pessoa que envia é quem decide o que vai na planilha; o site só processa para devolver o diagnóstico |
| Finalidade | Diagnosticar, tratar e devolver o arquivo tratado |
| Base legal | Execução de contrato (art. 7º, V), a pedido da própria pessoa |
| Retenção | **7 dias** (`DOCTOR_EXCEL_RETENCAO_DIAS`), e antes disso se o espaço passar de 150 MB (sai o mais antigo primeiro). Limite de 10 MB e 50 mil linhas por arquivo |
| Cuidado | Os Termos pedem que não se enviem dados sensíveis (saúde, biometria etc.) |

### 2.5 Proteção contra abuso
| | |
|---|---|
| Dados | Endereço IP e e-mail tentado, **só em memória**, para contar tentativas de login (5 falhas em 15 min bloqueiam) e limitar envios de e-mail (3 links de troca de senha por hora) |
| Finalidade | Segurança: barrar adivinhação de senha e spam |
| Base legal | Legítimo interesse (art. 7º, IX) e segurança (art. 46) |
| Retenção | Some quando a janela passa ou o servidor reinicia; nada vai para o banco |

### 2.6 Logs de acesso da hospedagem
| | |
|---|---|
| Dados | IP, data e hora, endereço pedido, navegador, código de resposta (gerados pelo Google Cloud Run) |
| Finalidade | Diagnosticar falhas e investigar incidentes |
| Base legal | Legítimo interesse (art. 7º, IX); guarda de registros de acesso (Marco Civil da Internet, art. 15) |
| Retenção | Conforme a configuração do Cloud Logging (padrão de 30 dias). Os tokens de troca de senha vão depois do `#` da URL e não entram nesses logs |

## 3. Com quem os dados são compartilhados (operadores)

| Fornecedor | O que faz | Onde ficam os dados |
|---|---|---|
| Google Cloud (Cloud Run, Secret Manager, Cloud Logging) | Roda o site e guarda os segredos | São Paulo (southamerica-east1) |
| Supabase (Postgres na AWS) | Banco de dados | São Paulo (sa-east-1) |
| Google (Gmail, SMTP) | Envia os e-mails de confirmação, troca de senha e avisos | Infraestrutura global do Google |

Os dados ficam no Brasil, com exceção do envio de e-mails, que passa pela infraestrutura do Google (transferência internacional coberta pelos termos do provedor). Nenhum dado é vendido ou usado para publicidade. Não há cookies de rastreamento: só o cookie de sessão.

## 4. Medidas de segurança (art. 46)

- Senhas com Argon2id; tokens de sessão e de links guardados só como hash
- Cookie de sessão HttpOnly, SameSite=Lax e Secure em produção; proteção contra CSRF
- Bloqueio após 5 tentativas de login erradas; limite de envios de e-mail
- HTTPS obrigatório; cabeçalhos de segurança (CSP, HSTS, X-Frame-Options)
- Banco com RLS ligado e sem acesso pelos papéis públicos do Supabase; tabelas em schema próprio
- Segredos só no Google Secret Manager, nunca no código; `.env` fora do Git
- Documentação da API desligada em produção; limites de tamanho de arquivo, de linhas e de espaço
- Testes automáticos (SQLite e Postgres), CodeQL e revisão por PR antes de cada deploy

## 5. Direitos dos titulares (art. 18)

| Direito | Como a pessoa exerce |
|---|---|
| Acesso e portabilidade | Botão **Baixar meus dados** (JSON) na conta |
| Eliminação | Botão **Excluir minha conta** (apaga tudo na hora) |
| Correção, informação, revogação e demais | E-mail para doctorexceloficial@gmail.com |

Prazo de resposta pelo canal: até 15 dias (art. 19, II), contado em dobro para agente de pequeno porte onde a Res. CD/ANPD 2/2022 permite.
