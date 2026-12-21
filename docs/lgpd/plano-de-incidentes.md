# Plano de resposta a incidentes de segurança com dados pessoais

*LGPD art. 48; Regulamento de Comunicação de Incidente de Segurança (Res. CD/ANPD 15/2024).*
**Última revisão:** 21/12/2026

## 1. O que conta como incidente

Qualquer evento que comprometa a **confidencialidade, a integridade ou a disponibilidade** de dados pessoais. Exemplos no Doctor Excel:

- senha do banco (Supabase), segredo do Google ou senha de app do Gmail vazados (ex.: colados num commit, chat ou print);
- alguém acessando a conta ou o histórico de outra pessoa;
- tabela do banco exposta, apagada ou alterada sem querer;
- planilhas de um usuário aparecendo para outro;
- e-mail do projeto invadido, ou mensagens falsas mandadas em nome do Doctor Excel.

**Não é** incidente com dados pessoais: o site fora do ar sem perda de dados, ou um ataque barrado pelas proteções (ex.: o bloqueio após 5 senhas erradas funcionando). Mesmo assim, anote.

## 2. Quem faz o quê

Projeto de uma pessoa só: **Daniel** detecta, contém, decide e comunica. Canal: doctorexceloficial@gmail.com.

## 3. Passo a passo

### Hora zero: conter (no mesmo dia)
1. **Anote a hora** em que ficou sabendo. Os prazos contam a partir daqui.
2. **Corte o acesso** de acordo com o que vazou:
   | O que vazou | O que fazer |
   |---|---|
   | Senha do banco | Supabase → Settings → Database → Reset password; criar nova versão do segredo `doctor-excel-database-url` no Secret Manager; reimplantar o Cloud Run |
   | Senha de app do Gmail | Revogar em myaccount.google.com → Senhas de app; criar outra; nova versão de `doctor-excel-smtp-senha`; reimplantar |
   | Sessões de usuários | Apagar a tabela de sessões: `DELETE FROM doctor_excel.sessoes;` (todo mundo entra de novo) |
   | Conta Google ou GitHub | Trocar a senha, encerrar outras sessões, revisar a verificação em 2 etapas e as chaves de acesso |
   | Segredo num commit | Revogar primeiro (apagar o commit **não** basta: o segredo continua no histórico e em cópias) |
3. Se preciso, **tire o site do ar**: Cloud Run → doctor-excel → reduzir instâncias máximas a 0.
4. **Preserve evidências**: exporte os logs do Cloud Logging do período e tire prints. Não apague nada que ajude a entender o que aconteceu.

### Até 3 dias úteis: avaliar e comunicar
5. **Avalie o risco** respondendo:
   - Quais dados? (e-mail, hash de senha, resumo do histórico, planilhas)
   - Quantas pessoas?
   - Os dados estavam protegidos? (hash Argon2id de senha é bem mais difícil de quebrar do que senha em texto)
   - Pode causar dano relevante? (golpe, fraude, exposição de dado sensível de planilha, invasão de conta)
6. **Se houver risco ou dano relevante**, comunique a **ANPD** e as **pessoas afetadas** em até **3 dias úteis** da ciência. Como agente de pequeno porte, o prazo é contado em dobro, mas o plano é não depender dessa folga.
   - ANPD: formulário de Comunicação de Incidente de Segurança no site da ANPD (gov.br/anpd).
   - Pessoas: e-mail individual (modelo abaixo). Se não der para avisar uma a uma, aviso público no site por pelo menos 3 meses.
   - Informações que ainda faltarem podem ser **complementadas em até 20 dias úteis** da comunicação à ANPD.
7. Depois de avisar as pessoas, **declare à ANPD** que elas foram comunicadas e por qual meio, em até 3 dias úteis do fim do prazo de comunicação.

### Depois: corrigir e aprender
8. Corrija a causa, com teste automático que impeça o mesmo problema de voltar (no mesmo fluxo de PR do projeto).
9. **Registre o incidente** na tabela da seção 5, comunicado ou não, e **guarde por pelo menos 5 anos**.

## 4. Modelo de e-mail para as pessoas afetadas

> **Assunto:** Aviso de segurança sobre a sua conta no Doctor Excel
>
> Olá,
>
> No dia [DATA], descobrimos que [O QUE ACONTECEU, em linguagem simples]. Os dados envolvidos foram: [LISTA]. [Senhas nunca são guardadas em texto: só uma versão embaralhada (hash) que não dá para desfazer diretamente.]
>
> O que já fizemos: [MEDIDAS].
>
> O que recomendamos: [ex.: trocar a senha em "Esqueci minha senha"; se usar a mesma senha em outro site, trocar lá também; desconfiar de e-mails pedindo dados em nome do Doctor Excel].
>
> Dúvidas: doctorexceloficial@gmail.com.
>
> Daniel, Doctor Excel

## 5. Registro de incidentes

Guardar cada linha por **pelo menos 5 anos**, mesmo quando o incidente não precisou ser comunicado.

| Data da ciência | O que aconteceu | Dados e nº de pessoas | Risco relevante? | Medidas | Comunicado à ANPD e às pessoas? Quando? |
|---|---|---|---|---|---|
| — | Nenhum incidente registrado até a última revisão | — | — | — | — |

## 6. Prevenção (revisar a cada 6 meses)
- [ ] Segredos só no Secret Manager e no `.env` local; nenhum no Git (`git log -p | grep -i senha` limpo)
- [ ] Verificação em 2 etapas ligada no Google, GitHub e Supabase
- [ ] Senha de app do Gmail trocada no último ano
- [ ] Alerta de orçamento do Google Cloud ligado (gasto estranho pode ser abuso)
- [ ] Dependências atualizadas e CodeQL sem alertas abertos
