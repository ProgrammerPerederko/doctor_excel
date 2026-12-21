-- Banco do Doctor Excel (SQLite).
--
-- Cada planilha tem colunas diferentes, então os dados não viram colunas SQL:
-- cada linha é guardada como uma LISTA JSON, na ordem das colunas, e os nomes
-- das colunas ficam à parte. Lista (e não {"coluna": valor}) porque a planilha
-- pode ter duas colunas com o mesmo nome.
--
-- Datas vão no JSON como {"$data": "2026-01-05T00:00:00"} para voltarem como data.

PRAGMA foreign_keys = ON;

-- Um registro por arquivo enviado. O hash SHA-256 identifica o conteúdo:
-- o mesmo arquivo, mesmo com outro nome, tem o mesmo hash.
CREATE TABLE IF NOT EXISTS arquivos (
    id              INTEGER PRIMARY KEY,
    hash_sha256     TEXT    NOT NULL UNIQUE,
    nome            TEXT    NOT NULL,
    linha_cabecalho INTEGER NOT NULL,
    ingerido_em     TEXT    NOT NULL,   -- ISO 8601, em UTC
    colunas         TEXT    NOT NULL,   -- lista JSON com os nomes, na ordem
    tamanho_bytes   INTEGER NOT NULL DEFAULT 0  -- quanto as camadas bronze e silver ocupam
);

-- A retenção apaga os arquivos mais antigos que o prazo: o índice deixa essa busca rápida.
CREATE INDEX IF NOT EXISTS idx_arquivos_ingerido_em ON arquivos (ingerido_em);

-- Camada bronze: o dado exatamente como veio, uma linha por linha da planilha.
CREATE TABLE IF NOT EXISTS linhas_bronze (
    arquivo_id   INTEGER NOT NULL REFERENCES arquivos (id) ON DELETE CASCADE,
    linha_origem INTEGER NOT NULL,      -- linha no Excel original
    valores      TEXT    NOT NULL,      -- lista JSON, na ordem de arquivos.colunas
    PRIMARY KEY (arquivo_id, linha_origem)
);

-- Diagnóstico: um registro por problema encontrado.
CREATE TABLE IF NOT EXISTS problemas (
    id         INTEGER PRIMARY KEY,
    arquivo_id INTEGER NOT NULL REFERENCES arquivos (id) ON DELETE CASCADE,
    codigo     TEXT    NOT NULL,        -- ex.: linha_duplicada
    descricao  TEXT    NOT NULL,
    dimensao   TEXT    NOT NULL,        -- completude, unicidade, validade...
    gravidade  TEXT    NOT NULL,        -- alta, media, baixa
    coluna     TEXT,                    -- NULL quando o problema é da linha inteira
    linhas     TEXT    NOT NULL         -- lista JSON com as linhas do Excel
);

-- Um tratamento é um arquivo tratado com um conjunto de opções.
-- O mesmo arquivo pode ser tratado com opções diferentes (ex.: com e sem outliers).
CREATE TABLE IF NOT EXISTS tratamentos (
    id         INTEGER PRIMARY KEY,
    arquivo_id INTEGER NOT NULL REFERENCES arquivos (id) ON DELETE CASCADE,
    opcoes     TEXT    NOT NULL,        -- objeto JSON com as opções usadas
    colunas    TEXT    NOT NULL,        -- lista JSON de {"nome", "tipo"}, na ordem
    UNIQUE (arquivo_id, opcoes)
);

-- Camada silver: os dados tratados.
CREATE TABLE IF NOT EXISTS linhas_silver (
    tratamento_id INTEGER NOT NULL REFERENCES tratamentos (id) ON DELETE CASCADE,
    posicao       INTEGER NOT NULL,     -- ordem da linha nos dados tratados
    linha_origem  INTEGER NOT NULL,     -- linha no Excel original (linhagem)
    valores       TEXT    NOT NULL,
    PRIMARY KEY (tratamento_id, posicao)
);

-- Registro de alterações: tudo o que o tratamento mudou.
CREATE TABLE IF NOT EXISTS alteracoes (
    id            INTEGER PRIMARY KEY,
    tratamento_id INTEGER NOT NULL REFERENCES tratamentos (id) ON DELETE CASCADE,
    linha         INTEGER,              -- NULL quando a alteração é no cabeçalho
    coluna        TEXT,                 -- NULL quando é na linha inteira
    antes         TEXT,                 -- valor JSON
    depois        TEXT,                 -- valor JSON
    motivo        TEXT    NOT NULL
);

-- ---------- contas (Fase 8) ----------

-- A senha nunca é guardada: só o hash Argon2id, que já inclui o "sal" aleatório.
-- COLLATE NOCASE: Ana@Exemplo.com e ana@exemplo.com são o mesmo e-mail.
CREATE TABLE IF NOT EXISTS usuarios (
    id          INTEGER PRIMARY KEY,
    email       TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    senha_hash  TEXT    NOT NULL,
    criado_em   TEXT    NOT NULL,
    email_confirmado_em TEXT,         -- NULL enquanto a pessoa não abrir o link
    termos_versao       TEXT,         -- versão dos Termos e da Política aceitos no cadastro
    termos_aceitos_em   TEXT          -- quando aceitou (prova do aceite, LGPD art. 8º)
);

-- O token da sessão só existe no cookie de quem entrou. Aqui fica o hash SHA-256
-- dele: se o banco vazar, as sessões guardadas não servem para entrar.
CREATE TABLE IF NOT EXISTS sessoes (
    token_hash  TEXT    PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    criada_em   TEXT    NOT NULL,
    expira_em   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessoes_expira_em ON sessoes (expira_em);

-- Links de confirmação do e-mail. Como nas sessões, só o hash do token.
CREATE TABLE IF NOT EXISTS confirmacoes_email (
    token_hash  TEXT    PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    expira_em   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_confirmacoes_usuario ON confirmacoes_email (usuario_id);

-- Histórico de cada conta: só o resumo de cada planilha, nunca o conteúdo.
-- Vai embora junto com a conta (ON DELETE CASCADE).
CREATE TABLE IF NOT EXISTS historico (
    id                INTEGER PRIMARY KEY,
    usuario_id        INTEGER NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    criado_em         TEXT    NOT NULL,
    tipo              TEXT    NOT NULL CHECK (tipo IN ('diagnostico', 'tratamento')),
    arquivo           TEXT    NOT NULL,
    linhas            INTEGER NOT NULL,
    problemas         TEXT    NOT NULL,   -- JSON: {"alta": 2, "media": 1, "baixa": 0}
    area              TEXT,
    indicadores       TEXT    NOT NULL,   -- JSON: [{"nome", "valor", "unidade"}]
    linhas_depois     INTEGER,
    total_alteracoes  INTEGER
);
CREATE INDEX IF NOT EXISTS idx_historico_usuario ON historico (usuario_id, id);

-- Índices nas chaves estrangeiras: apagar uma planilha ou uma conta (ON DELETE CASCADE)
-- não precisa varrer as tabelas inteiras.
CREATE INDEX IF NOT EXISTS idx_problemas_arquivo ON problemas (arquivo_id);
CREATE INDEX IF NOT EXISTS idx_alteracoes_tratamento ON alteracoes (tratamento_id);
CREATE INDEX IF NOT EXISTS idx_sessoes_usuario ON sessoes (usuario_id);

-- Links de "esqueci minha senha". Só o hash do token; vale 30 minutos e uma vez só.
CREATE TABLE IF NOT EXISTS redefinicoes_senha (
    token_hash  TEXT    PRIMARY KEY,
    usuario_id  INTEGER NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    expira_em   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_redefinicoes_usuario ON redefinicoes_senha (usuario_id);
