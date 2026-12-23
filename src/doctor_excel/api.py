"""API HTTP do Doctor Excel.

Esta camada só faz a "tradução" entre a web e o pipeline: recebe o arquivo,
chama a ingestão e a qualidade, e devolve o resultado em JSON. Nenhuma regra
de dados mora aqui. Assim o mesmo pipeline serve para o site, para o terminal
e para os testes.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import math
import os
import re
import sqlite3
import time
from collections import Counter, deque
from collections.abc import Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import pandas as pd
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from doctor_excel import correio
from doctor_excel.banco import (
    BancoInacessivel,
    conexao_postgres,
    fechar_pool,
    url_do_postgres,
    verificar_postgres,
)
from doctor_excel.contas import (
    DURACAO_DA_SESSAO,
    ContaJaExiste,
    ErroDeConta,
    Usuario,
    apagar_contas_nao_confirmadas,
    apagar_sessoes_expiradas,
    autenticar,
    buscar_usuario,
    confirmar_email,
    criar_conta,
    criar_link_de_confirmacao,
    criar_link_de_redefinicao,
    criar_sessao,
    dados_da_conta,
    encerrar_sessao,
    excluir_conta,
    normalizar_email,
    redefinir_senha,
    usuario_da_sessao,
    validar_cadastro,
)
from doctor_excel.exportacao import exportar_csv, exportar_excel
from doctor_excel.historico import Resumo, apagar_item, apagar_tudo, listar, registrar
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, ErroDeIngestao, ler_planilha
from doctor_excel.persistencia import (
    ESPACO_MAXIMO_BYTES,
    Processamento,
    apagar_antigos,
    carregar_problemas,
    criar_banco,
    espaco_usado,
    processar,
)
from doctor_excel.qualidade import Gravidade, Problema, diagnosticar
from doctor_excel.tratamento import Opcoes

TAMANHO_MAXIMO_BYTES = 10 * 1024 * 1024  # 10 MB
TAMANHO_BLOCO = 1024 * 1024  # lê o upload de 1 em 1 MB
FOLGA_MULTIPART = 64 * 1024  # o envio pelo formulário carrega cabeçalhos além do arquivo
PASTA_WEB = Path(__file__).parent / "web"
BANCO_PADRAO = Path("data") / "doctor_excel.sqlite"
# Por quantos dias uma planilha tratada fica guardada (LGPD: guardar só o necessário).
RETENCAO_DIAS = int(os.environ.get("DOCTOR_EXCEL_RETENCAO_DIAS", "7"))
LIMITE_DE_ALTERACOES_NA_TELA = 500  # a lista completa vai na aba "Alterações" do Excel

logger = logging.getLogger("doctor_excel")


def em_producao(ambiente: Mapping[str, str]) -> bool:
    return ambiente.get("DOCTOR_EXCEL_PRODUCAO", "").strip().lower() in {"1", "sim", "true"}


def problemas_de_producao(ambiente: Mapping[str, str]) -> list[str]:
    """O que falta para rodar em produção. Fora de produção, nada é exigido.

    Cada item é algo que, esquecido, quebra o site sem ninguém perceber: links de
    confirmação apontando para o PC de quem fez o deploy, contas num SQLite que some a
    cada deploy, e-mails que nunca saem, limites de envio valendo para todos juntos."""
    if not em_producao(ambiente):
        return []
    problemas = []
    if not ambiente.get("DOCTOR_EXCEL_URL_PUBLICA", "").startswith("https://"):
        problemas.append("DOCTOR_EXCEL_URL_PUBLICA precisa ser o endereço do site, com https://"
                         " (os links de confirmação do e-mail usam esse endereço).")
    if not ambiente.get("DOCTOR_EXCEL_DATABASE_URL"):
        problemas.append("DOCTOR_EXCEL_DATABASE_URL precisa apontar para o Postgres (Supabase):"
                         " o disco da hospedagem é apagado a cada deploy.")
    if not ambiente.get("DOCTOR_EXCEL_SMTP_HOST"):
        problemas.append("DOCTOR_EXCEL_SMTP_HOST precisa estar configurado: sem ele, os e-mails"
                         " de confirmação não saem.")
    if not ambiente.get("DOCTOR_EXCEL_CABECALHO_DO_IP"):
        problemas.append("DOCTOR_EXCEL_CABECALHO_DO_IP precisa dizer qual cabeçalho do proxy da"
                         " hospedagem traz o IP do visitante (no Fly.io, fly-client-ip). Sem"
                         " isso, o limite de envios vale para todos os visitantes juntos.")
    return problemas


def opcoes_da_documentacao(ambiente: Mapping[str, str]) -> dict[str, str | None]:
    """Em produção, /docs, /redoc e /openapi.json ficam desligados: o mapa completo da
    API não precisa estar aberto para qualquer pessoa."""
    if em_producao(ambiente):
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    """Ao ligar: em produção, confere a configuração; com Postgres, testa a conexão uma
    vez. Se algo falhar, o site não sobe, e a mensagem diz o que corrigir. Ao desligar:
    fecha o pool de conexões."""
    if problemas := problemas_de_producao(os.environ):
        for problema in problemas:
            logger.error("Configuração de produção: %s", problema)
        raise RuntimeError("Configuração de produção incompleta: " + " | ".join(problemas))
    if url := url_do_postgres():
        try:
            await run_in_threadpool(verificar_postgres, url)
        except BancoInacessivel as erro:
            logger.error("O site não vai subir: %s", erro)
            raise
    yield
    fechar_pool()


app = FastAPI(
    title="Doctor Excel",
    description="Diagnóstico, tratamento e KPIs de planilhas.",
    version="0.2.0",
    lifespan=ciclo_de_vida,
    **opcoes_da_documentacao(os.environ),
)


# ---------- contratos de saída ----------
# Os modelos Pydantic definem o formato exato da resposta. O FastAPI usa
# esses modelos para validar a saída e para gerar a documentação em /docs.

class ProblemaSaida(BaseModel):
    codigo: str
    descricao: str
    dimensao: str
    gravidade: str
    coluna: str | None
    linhas: list[int]


class DiagnosticoSaida(BaseModel):
    arquivo: str
    hash_sha256: str
    linha_cabecalho: int
    total_linhas: int
    colunas: list[str]
    problemas: list[ProblemaSaida]


class EvidenciaSaida(BaseModel):
    coluna: str
    papel: str


class AreaSaida(BaseModel):
    nome: str
    confianca: str
    evidencias: list[EvidenciaSaida]


class DetalheSaida(BaseModel):
    rotulo: str
    valor: float | int


class IndicadorSaida(BaseModel):
    nome: str
    area: str
    valor: float | int | None
    unidade: str
    o_que_mede: str
    formula: str
    colunas: list[str]
    detalhe: list[DetalheSaida]


class SugestaoSaida(BaseModel):
    nome: str
    o_que_mede: str
    faltam: list[str]


class AlteracaoSaida(BaseModel):
    linha: int | None
    coluna: str | None
    antes: str | None
    depois: str | None
    motivo: str


class MotivoSaida(BaseModel):
    motivo: str
    quantidade: int


class TratamentoSaida(BaseModel):
    """Repare no que NÃO está aqui:
    - nenhum id do banco: com um id sequencial, alguém poderia pedir o tratamento de
      outra pessoa só trocando o número (IDOR);
    - nada que diga se o arquivo já tinha sido enviado: senão, bastaria enviar a cópia
      de uma planilha confidencial para descobrir se outra pessoa já a enviou.
    """
    arquivo: str
    linhas_antes: int
    linhas_depois: int
    area: AreaSaida | None
    indicadores: list[IndicadorSaida]
    sugestoes: list[SugestaoSaida]
    linhas_fora_dos_indicadores: int  # linhas com dados impossíveis, fora das contas
    total_alteracoes: int
    resumo_alteracoes: list[MotivoSaida]
    alteracoes: list[AlteracaoSaida]


# ---------- banco ----------

_postgres_pronto = False


def obter_conexao() -> Iterator[sqlite3.Connection]:
    """Uma conexão por requisição.

    Com DOCTOR_EXCEL_DATABASE_URL (produção, Supabase): uma conexão emprestada do pool
    de Postgres, devolvida no fim da requisição. As tabelas são criadas uma vez só.

    Sem ela: SQLite no arquivo de DOCTOR_EXCEL_BANCO (padrão: data/). check_same_thread
    =False porque o FastAPI pode abrir a conexão numa thread e usá-la em outra. É seguro
    aqui: cada requisição tem a sua própria conexão.
    """
    global _postgres_pronto
    if url_do_postgres():
        with conexao_postgres() as conexao:
            if not _postgres_pronto:
                criar_banco(conexao)
                _postgres_pronto = True
            yield conexao
        return

    caminho = Path(os.environ.get("DOCTOR_EXCEL_BANCO", BANCO_PADRAO))
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho, check_same_thread=False)
    criar_banco(conexao)
    try:
        yield conexao
    finally:
        conexao.close()


def opcoes_do_formulario(
    remover_linhas_vazias: Annotated[bool, Form()] = True,
    remover_linhas_de_total: Annotated[bool, Form()] = True,
    tirar_espacos: Annotated[bool, Form()] = True,
    limpar_vazios_disfarcados: Annotated[bool, Form()] = True,
    limpar_erros_do_excel: Annotated[bool, Form()] = True,
    converter_tipos: Annotated[bool, Form()] = True,
    remover_linhas_duplicadas: Annotated[bool, Form()] = True,
    limpar_outliers: Annotated[bool, Form()] = False,
    padronizar_variacoes: Annotated[bool, Form()] = True,
) -> Opcoes:
    """As opções de tratamento chegam como campos do formulário, com os mesmos padrões."""
    return Opcoes(
        remover_linhas_vazias=remover_linhas_vazias,
        remover_linhas_de_total=remover_linhas_de_total, tirar_espacos=tirar_espacos,
        limpar_vazios_disfarcados=limpar_vazios_disfarcados,
        limpar_erros_do_excel=limpar_erros_do_excel, converter_tipos=converter_tipos,
        remover_linhas_duplicadas=remover_linhas_duplicadas, limpar_outliers=limpar_outliers,
        padronizar_variacoes=padronizar_variacoes)


def banco_em_dia(
    conexao: Annotated[sqlite3.Connection, Depends(obter_conexao)],
) -> sqlite3.Connection:
    """A conexão, depois de apagar o que passou do prazo de retenção.

    Fica separada de obter_conexao de propósito: os testes trocam a conexão por um
    banco temporário, e a retenção continua rodando por cima dele."""
    apagar_antigos(conexao, RETENCAO_DIAS)
    apagar_sessoes_expiradas(conexao)
    apagar_contas_nao_confirmadas(conexao)
    return conexao


Conexao = Annotated[sqlite3.Connection, Depends(banco_em_dia)]
OpcoesDoFormulario = Annotated[Opcoes, Depends(opcoes_do_formulario)]


# ---------- proteção do upload ----------

class LimiteDeCorpo:
    """Middleware ASGI que barra corpos acima do limite, de duas formas:

    1. Se o cabeçalho Content-Length já avisa um tamanho acima do limite, recusa
       antes de receber qualquer byte.
    2. Senão (o cabeçalho pode faltar, como num envio "chunked", ou mentir), conta os
       bytes à medida que chegam e interrompe assim que passam do limite.

    Na forma 2, o erro é um HTTPException: o FastAPI o deixa passar mesmo de dentro da
    leitura do formulário, e a resposta sai como 413.
    """

    def __init__(self, app, maximo: int):
        self.app = app
        self.maximo = maximo

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        cabecalhos = dict(scope["headers"])
        declarado = cabecalhos.get(b"content-length", b"")
        if declarado.isdigit() and int(declarado) > self.maximo:
            resposta = JSONResponse(status_code=413, content={"detail": MENSAGEM_ARQUIVO_GRANDE})
            return await resposta(scope, receive, send)

        recebido = 0

        async def receber_contando():
            nonlocal recebido
            mensagem = await receive()
            if mensagem["type"] == "http.request":
                recebido += len(mensagem.get("body", b""))
                if recebido > self.maximo:
                    raise HTTPException(status_code=413, detail=MENSAGEM_ARQUIVO_GRANDE)
            return mensagem

        await self.app(scope, receber_contando, send)


MENSAGEM_ARQUIVO_GRANDE = "Arquivo maior que 10 MB"
app.add_middleware(LimiteDeCorpo, maximo=TAMANHO_MAXIMO_BYTES + FOLGA_MULTIPART)


# ---------- limite de envios por IP ----------

class LimitadorDeEnvios:
    """Janela deslizante: cada IP pode fazer `maximo` envios a cada `janela` segundos.

    Fica em memória, o que basta para um servidor só. Com vários servidores, cada um
    teria a sua contagem, e aí o certo seria guardar a contagem num lugar compartilhado
    (como o Redis).
    """

    def __init__(self, maximo: int, janela: float = 60.0, relogio=time.monotonic):
        self.maximo = maximo
        self.janela = janela
        self.relogio = relogio  # nos testes, um relógio de mentira controla o tempo
        self.envios: dict[str, deque[float]] = {}
        self._ultima_limpeza = float("-inf")

    def zerar(self) -> None:
        self.envios.clear()

    def esperar(self, chave: str) -> int:
        """Registra o envio e devolve 0. Se a chave (o IP) passou do limite, não registra e
        devolve quantos segundos faltam para o envio mais antigo sair da janela."""
        if segundos := self.bloqueado(chave):
            return segundos
        self.registrar(chave)
        return 0

    def bloqueado(self, chave: str) -> int:
        """Só consulta: 0 se ainda cabe mais um, senão os segundos de espera."""
        agora = self.relogio()
        self._esquecer_ips_parados(agora)
        fila = self.envios.setdefault(chave, deque())
        while fila and fila[0] <= agora - self.janela:
            fila.popleft()
        if len(fila) >= self.maximo:
            return max(1, math.ceil(fila[0] + self.janela - agora))
        return 0

    def registrar(self, chave: str) -> None:
        self.envios.setdefault(chave, deque()).append(self.relogio())

    def liberar(self, chave: str) -> None:
        self.envios.pop(chave, None)

    def _esquecer_ips_parados(self, agora: float) -> None:
        """Sem isto, o dicionário guardaria para sempre todo IP que já enviou algo.
        A limpeza roda no máximo uma vez por janela, para não pesar em todo envio."""
        if agora - self._ultima_limpeza < self.janela:
            return
        self._ultima_limpeza = agora
        parados = [ip for ip, fila in self.envios.items()
                   if not fila or fila[-1] <= agora - self.janela]
        for ip in parados:
            del self.envios[ip]


class LimiteDeEnvios:
    """Middleware ASGI: aplica o limitador só aos envios (POST). Abrir o site e as
    consultas não contam.

    O IP vem da conexão (scope["client"]), e não do cabeçalho X-Forwarded-For, que
    qualquer um pode falsificar. No deploy atrás de um proxy, o uvicorn deve rodar com
    --proxy-headers e --forwarded-allow-ips só com o IP do proxy: aí ele mesmo coloca
    o IP verdadeiro do visitante em scope["client"].
    """

    def __init__(self, app, limitador: LimitadorDeEnvios):
        self.app = app
        self.limitador = limitador

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            ip = (scope.get("client") or ("desconhecido", 0))[0]
            if segundos := self.limitador.esperar(ip):
                resposta = JSONResponse(
                    status_code=429,
                    content={"detail": f"Muitos envios seguidos. Tente de novo em {segundos} "
                                       f"segundo{'s' if segundos > 1 else ''}."},
                    headers={"Retry-After": str(segundos)})
                return await resposta(scope, receive, send)
        await self.app(scope, receive, send)


limitador = LimitadorDeEnvios(maximo=int(os.environ.get("DOCTOR_EXCEL_ENVIOS_POR_MINUTO", "20")))
# Adicionado depois do LimiteDeCorpo = roda antes dele: recusa o envio sem receber o arquivo.
app.add_middleware(LimiteDeEnvios, limitador=limitador)


# ---------- cabeçalhos de segurança ----------

# Tudo só do próprio site. Sem 'unsafe-inline': nenhum script ou estilo escrito dentro
# do HTML roda, o que corta a maioria dos ataques de XSS mesmo se algum escapar.
POLITICA_DE_CONTEUDO = "; ".join([
    "default-src 'self'", "script-src 'self'", "style-src 'self'", "font-src 'self'",
    "img-src 'self' data:", "connect-src 'self'", "object-src 'none'", "base-uri 'self'",
    "form-action 'self'", "frame-ancestors 'none'",
])
CABECALHOS_DE_SEGURANCA = [
    (b"x-content-type-options", b"nosniff"),   # o navegador não "adivinha" o tipo do arquivo
    (b"x-frame-options", b"DENY"),             # ninguém embute o site (clickjacking)
    (b"referrer-policy", b"no-referrer"),      # não conta para outros sites de onde a pessoa veio
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
# O /docs (Swagger) carrega scripts de uma CDN: com a CSP do site, ele quebraria.
SEM_CSP = ("/docs", "/redoc")


def _politica_de_cache(caminho: str) -> bytes:
    """Sem Cache-Control, o navegador decide sozinho por quanto tempo reaproveitar o
    app.js e o estilo.css, e depois de uma atualização a pessoa vê o site antigo
    (foi assim que a caixa de aceite dos termos sumiu). "no-cache" não é "não guardar":
    o navegador guarda, mas confere com o servidor (ETag) se mudou; se não mudou, 304.
    As fontes não mudam: podem ficar uma semana em cache."""
    if caminho.startswith("/fontes/"):
        return b"public, max-age=604800"
    return b"no-cache"


class CabecalhosDeSeguranca:
    """Middleware ASGI que acrescenta os cabeçalhos de segurança a toda resposta,
    inclusive aos erros e às recusas dos outros middlewares (por isso fica por fora)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        extras = list(CABECALHOS_DE_SEGURANCA)
        if not scope["path"].startswith(SEM_CSP):
            extras.append((b"content-security-policy", POLITICA_DE_CONTEUDO.encode()))
        if scope.get("scheme") == "https":
            # HSTS: o navegador passa a usar sempre https. Em http não tem efeito.
            extras.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))

        cache = _politica_de_cache(scope["path"])

        async def enviar_com_cabecalhos(mensagem):
            if mensagem["type"] == "http.response.start":
                cabecalhos = list(mensagem.get("headers", []))
                if not any(nome.lower() == b"cache-control" for nome, _ in cabecalhos):
                    cabecalhos.append((b"cache-control", cache))
                mensagem["headers"] = [*cabecalhos, *extras]
            await send(mensagem)

        await self.app(scope, receive, enviar_com_cabecalhos)


# ---------- proteção contra CSRF ----------

class ProtecaoCsrf:
    """Recusa envios (POST, PUT, PATCH, DELETE) que venham de outro site.

    CSRF: um site malicioso faz o navegador de quem está logado no Doctor Excel mandar
    um pedido para cá, e o navegador junta o cookie da sessão. O cookie SameSite=Lax já
    impede o caso mais comum; esta é a segunda camada, como a OWASP recomenda:
    - Origin: o navegador diz de qual site o pedido saiu; precisa ser este mesmo;
    - Sec-Fetch-Site: navegadores modernos dizem "same-origin" ou "cross-site".
    Pedidos sem esses cabeçalhos (curl, testes, outros programas) não carregam o cookie de
    ninguém sozinhos, então passam.
    """

    METODOS = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in self.METODOS and self._de_fora(scope):
            resposta = JSONResponse(status_code=403,
                                    content={"detail": "Pedido vindo de outro site foi recusado."})
            return await resposta(scope, receive, send)
        await self.app(scope, receive, send)

    @staticmethod
    def _de_fora(scope) -> bool:
        cabecalhos = dict(scope["headers"])
        if cabecalhos.get(b"sec-fetch-site", b"").decode() == "cross-site":
            return True
        origem = cabecalhos.get(b"origin")
        if origem is None:
            return False
        host_da_origem = urlsplit(origem.decode()).netloc
        return not host_da_origem or host_da_origem != cabecalhos.get(b"host", b"").decode()


# ---------- proxy da hospedagem ----------

class ProxyConfiavel:
    """IP do visitante e HTTPS, quando o site roda atrás do proxy da hospedagem.

    Na hospedagem, quem conecta no site é o proxy: sem isto, todos os visitantes teriam o
    mesmo IP (o limite de envios valeria para todos juntos) e o site acharia que está em
    http (o cookie da sessão sairia sem "Secure" e o HSTS não seria enviado).

    DOCTOR_EXCEL_CABECALHO_DO_IP diz qual cabeçalho o PROXY preenche com o IP verdadeiro
    (no Fly.io, "fly-client-ip"). Os outros cabeçalhos, como o X-Forwarded-For, o próprio
    visitante pode inventar: são ignorados. Se o cabeçalho escolhido for o
    X-Forwarded-For, vale o último IP, que é o que o proxy acrescentou.
    Sem a variável (no seu PC), nada muda: nenhum cabeçalho é levado em conta.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        nome = os.environ.get("DOCTOR_EXCEL_CABECALHO_DO_IP", "").strip().lower()
        if scope["type"] == "http" and nome:
            cabecalhos = dict(scope["headers"])
            if valor := cabecalhos.get(nome.encode(), b"").decode("latin-1"):
                ip = valor.split(",")[-1].strip()
                scope = {**scope, "client": (ip, 0)}
            if cabecalhos.get(b"x-forwarded-proto", b"").decode("latin-1").strip() == "https":
                scope = {**scope, "scheme": "https"}
        await self.app(scope, receive, send)


app.add_middleware(ProtecaoCsrf)
app.add_middleware(CabecalhosDeSeguranca)
# O último adicionado fica por fora de todos: o IP e o HTTPS já estão certos quando os
# outros (limite de envios, cabeçalhos de segurança) olham para eles.
app.add_middleware(ProxyConfiavel)


async def ler_com_limite(arquivo: UploadFile) -> bytes:
    """Lê em blocos e para assim que passa do limite, em vez de carregar tudo
    na memória para só depois comparar o tamanho. É a última barreira: o
    LimiteDeCorpo já mede o corpo inteiro, e esta mede só o arquivo."""
    partes: list[bytes] = []
    total = 0
    while bloco := await arquivo.read(TAMANHO_BLOCO):
        total += len(bloco)
        if total > TAMANHO_MAXIMO_BYTES:
            raise HTTPException(status_code=413, detail=MENSAGEM_ARQUIVO_GRANDE)
        partes.append(bloco)
    return b"".join(partes)


# ---------- rotas ----------

# ---------- contas ----------

COOKIE_DA_SESSAO = "sessao"
# Senha errada para o mesmo e-mail: no máximo 5 tentativas a cada 15 minutos. Vale para
# e-mails que não existem também, senão o bloqueio revelaria quais existem.
tentativas_de_login = LimitadorDeEnvios(maximo=5, janela=15 * 60)


class CredenciaisEntrada(BaseModel):
    email: str
    senha: str


class CadastroEntrada(CredenciaisEntrada):
    aceite_termos: bool = False


class SenhaEntrada(BaseModel):
    senha: str


# Versão dos Termos de uso e da Política de privacidade. Mudou o texto? Mude a versão:
# o aceite de cada conta fica registrado com a versão que a pessoa leu.
TERMOS_VERSAO = "2026-12-20"
TERMOS_DATA = "20/12/2026"


class ContaSaida(BaseModel):
    email: str
    confirmado: bool

    @classmethod
    def de(cls, usuario: Usuario) -> ContaSaida:
        return cls(email=usuario.email, confirmado=usuario.confirmado)


# O link do e-mail usa este endereço, e NUNCA o cabeçalho Host do pedido: o Host vem de
# quem faz o pedido, e um atacante poderia fazer o nosso e-mail apontar para o site dele.
URL_PUBLICA = os.environ.get("DOCTOR_EXCEL_URL_PUBLICA", "http://127.0.0.1:8000").rstrip("/")
# Reenviar o link: no máximo 3 por hora para cada conta (não vira fábrica de spam).
reenvios_de_confirmacao = LimitadorDeEnvios(maximo=3, janela=60 * 60)
# As rotas que mandam e-mail para um endereço digitado (cadastro, esqueci a senha,
# reenvio): no máximo 10 por hora para cada IP. Sem isso, um computador só dispararia
# até 1.200 e-mails por hora pelo limite geral, e esgotaria a cota do Gmail do projeto:
# aí a confirmação e o "esqueci minha senha" parariam para todo mundo.
envios_de_email = LimitadorDeEnvios(maximo=10, janela=60 * 60)


def _limitar_envio_de_email(request: Request) -> None:
    ip = request.client.host if request.client else "desconhecido"
    if segundos := envios_de_email.esperar(ip):
        raise HTTPException(status_code=429, headers={"Retry-After": str(segundos)},
                            detail="Muitos pedidos de e-mail seguidos. Tente de novo mais tarde.")


def _em_segundo_plano(tarefa, *argumentos) -> None:
    """Roda depois da resposta, com uma conexão própria (a da requisição já foi fechada).

    Serve para o que não pode atrasar a resposta nem mudar o tempo dela: criar a conta e
    os links, e mandar os e-mails. Assim o tempo de resposta não diz se a conta existe, e
    uma falha no e-mail não vira erro na tela de ninguém. A falha fica no log, sem o texto
    do e-mail (que tem links de uso único)."""
    abrir = app.dependency_overrides.get(obter_conexao, obter_conexao)
    gerador = abrir()
    conexao = next(gerador)
    try:
        tarefa(conexao, *argumentos)
    except Exception:
        logger.exception("Falha na tarefa em segundo plano %s", tarefa.__name__)
    finally:
        gerador.close()


def _mandar_link_de_confirmacao(conexao: sqlite3.Connection, usuario: Usuario) -> None:
    link = f"{URL_PUBLICA}/confirmar-email?token={criar_link_de_confirmacao(conexao, usuario)}"
    correio.enviar(correio.Mensagem(
        para=usuario.email,
        assunto="Confirme seu e-mail no Doctor Excel",
        texto=(
            "Olá!\n\n"
            "Para ativar a sua conta no Doctor Excel, abra o link abaixo: você já entra "
            "na conta. Ele vale por 24 horas e só pode ser usado uma vez:\n\n"
            f"{link}\n\n"
            "Se não foi você quem criou a conta, ignore este e-mail: sem a confirmação, "
            "a conta e o e-mail são apagados em 7 dias.\n"
        ),
    ))


def _gravar_sessao(resposta: Response, request: Request, token: str) -> None:
    resposta.set_cookie(
        COOKIE_DA_SESSAO, token,
        max_age=int(DURACAO_DA_SESSAO.total_seconds()),
        httponly=True,    # o JavaScript não lê o cookie: um XSS não consegue roubar a sessão
        samesite="lax",   # outro site não consegue mandar o cookie num POST (CSRF)
        secure=request.url.scheme == "https",  # em produção, o cookie só viaja por https
        path="/")


# As rotas de conta são "def", e não "async def": o FastAPI já as roda numa thread,
# então o Argon2 (lento de propósito) não trava o servidor. Ver a issue #75.
RESPOSTA_DO_CADASTRO = {"detail": "Mandamos um e-mail para esse endereço. Abra o link para "
                                  "ativar a conta e entrar. Se ele já tinha conta, o e-mail "
                                  "explica como entrar."}


@app.post("/contas", status_code=202)
def cadastrar(dados: CadastroEntrada, request: Request,
              tarefas: BackgroundTasks) -> dict[str, str]:
    """A resposta é SEMPRE a mesma, com ou sem conta, e ninguém entra na conta aqui: se
    entrasse, o cookie diria que o e-mail era novo. A conta é criada depois da resposta,
    e quem entra é quem abre o link do e-mail (ver abrir_link_de_confirmacao)."""
    if not dados.aceite_termos:
        raise HTTPException(status_code=422, detail="Para criar a conta, aceite os Termos de uso "
                                                    "e a Política de privacidade.")
    try:
        email = validar_cadastro(dados.email, dados.senha)  # não olha o banco
    except ErroDeConta as erro:
        raise HTTPException(status_code=422, detail=str(erro)) from erro
    _limitar_envio_de_email(request)
    tarefas.add_task(_em_segundo_plano, _concluir_cadastro, email, dados.senha, TERMOS_VERSAO)
    return RESPOSTA_DO_CADASTRO


def _concluir_cadastro(conexao: sqlite3.Connection, email: str, senha: str, versao: str) -> None:
    try:
        usuario = criar_conta(conexao, email, senha, versao)
    except ContaJaExiste:
        existente = buscar_usuario(conexao, email)
        if existente is None:  # apagada entre um passo e outro: nada a fazer
            return
        if not existente.confirmado:
            if reenvios_de_confirmacao.esperar(str(existente.id)) == 0:
                _mandar_link_de_confirmacao(conexao, existente)
            return
        _enviar(correio.Mensagem(
            para=existente.email,
            assunto="Tentaram criar uma conta com o seu e-mail no Doctor Excel",
            texto=(
                "Olá!\n\n"
                "Alguém tentou criar uma conta no Doctor Excel com o seu e-mail, que já tem "
                "conta. Nada mudou: a sua senha continua a mesma.\n\n"
                f"Se foi você, entre em {URL_PUBLICA} com a sua senha. Se não lembra dela, "
                "use \"Esqueci minha senha\" na tela de entrada.\n\n"
                "Se não foi você, pode ignorar este e-mail.\n"
            ),
        ))
        return
    _mandar_link_de_confirmacao(conexao, usuario)


@app.get("/confirmar-email")
def abrir_link_de_confirmacao(request: Request, conexao: Conexao,
                              token: str = "") -> RedirectResponse:
    """O link do e-mail. Ativa a conta, entra nela e volta para o site.

    Só entra se ninguém estiver logado neste navegador: senão, um atacante mandaria o
    link da conta DELE e a vítima passaria a usar a conta do atacante (login CSRF)."""
    usuario = confirmar_email(conexao, token)
    resposta = RedirectResponse(f"/?confirmacao={'ok' if usuario else 'invalida'}",
                                status_code=303)
    if usuario and usuario_da_sessao(conexao, request.cookies.get(COOKIE_DA_SESSAO)) is None:
        _gravar_sessao(resposta, request, criar_sessao(conexao, usuario))
    return resposta


@app.post("/contas/confirmacao", status_code=204)
def reenviar_link(request: Request, conexao: Conexao) -> Response:
    usuario = _usuario_logado(request, conexao)
    if usuario.confirmado:
        raise HTTPException(status_code=409, detail="Seu e-mail já está confirmado.")
    if segundos := reenvios_de_confirmacao.esperar(str(usuario.id)):
        raise HTTPException(status_code=429, headers={"Retry-After": str(segundos)},
                            detail="Você já pediu vários links. Confira a caixa de spam ou "
                                   "tente de novo mais tarde.")
    _limitar_envio_de_email(request)
    try:
        _mandar_link_de_confirmacao(conexao, usuario)
    except Exception as erro:  # SMTP fora do ar, senha revogada, cota esgotada...
        logger.exception("Falha ao reenviar o link de confirmação")
        raise HTTPException(status_code=503, detail="Não conseguimos mandar o e-mail agora. "
                                                    "Tente de novo em alguns minutos.") from erro
    return Response(status_code=204)


def _usuario_logado(request: Request, conexao: sqlite3.Connection) -> Usuario:
    usuario = usuario_da_sessao(conexao, request.cookies.get(COOKIE_DA_SESSAO))
    if usuario is None:
        raise HTTPException(status_code=401, detail="Entre na sua conta.")
    return usuario


@app.post("/sessao", response_model=ContaSaida)
def entrar(dados: CredenciaisEntrada, request: Request, response: Response,
           conexao: Conexao) -> ContaSaida:
    chave = normalizar_email(dados.email)
    if segundos := tentativas_de_login.bloqueado(chave):
        minutos = math.ceil(segundos / 60)
        raise HTTPException(
            status_code=429, headers={"Retry-After": str(segundos)},
            detail=f"Muitas tentativas de login. Tente de novo em {minutos} minuto"
                   f"{'s' if minutos > 1 else ''}.")
    usuario = autenticar(conexao, dados.email, dados.senha)
    if usuario is None:
        tentativas_de_login.registrar(chave)
        # A mesma mensagem para e-mail inexistente e senha errada: não revela quais e-mails existem.
        raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.")
    tentativas_de_login.liberar(chave)
    _gravar_sessao(response, request, criar_sessao(conexao, usuario))
    return ContaSaida.de(usuario)


@app.get("/sessao", response_model=ContaSaida)
def quem_entrou(request: Request, conexao: Conexao) -> ContaSaida:
    return ContaSaida.de(_usuario_logado(request, conexao))


@app.delete("/sessao", status_code=204)
def sair(request: Request, conexao: Conexao) -> Response:
    encerrar_sessao(conexao, request.cookies.get(COOKIE_DA_SESSAO))
    resposta = Response(status_code=204)
    resposta.delete_cookie(COOKIE_DA_SESSAO, path="/", httponly=True, samesite="lax")
    return resposta


# ---------- esqueci minha senha ----------

# No máximo 3 links por hora para cada e-mail: o formulário não vira fábrica de spam
# contra a caixa de entrada de ninguém.
pedidos_de_redefinicao = LimitadorDeEnvios(maximo=3, janela=60 * 60)
RESPOSTA_DO_ESQUECI = {"detail": "Se houver uma conta com esse e-mail, mandamos um link para "
                                 "criar uma senha nova. Ele vale por 30 minutos."}


class EsqueciEntrada(BaseModel):
    email: str


class RedefinirEntrada(BaseModel):
    token: str
    senha: str


def _enviar(mensagem: correio.Mensagem) -> None:
    correio.enviar(mensagem)


@app.post("/senha/esqueci", status_code=202)
def esqueci_a_senha(dados: EsqueciEntrada, request: Request,
                    tarefas: BackgroundTasks) -> dict[str, str]:
    """A resposta é SEMPRE a mesma, com ou sem conta, dentro ou fora do limite por e-mail:
    senão, o formulário diria quem tem conta no site. Nada toca o banco antes da resposta:
    o link é criado e mandado depois, em segundo plano, para o tempo de resposta também
    não denunciar."""
    _limitar_envio_de_email(request)  # por IP: não depende de a conta existir
    tarefas.add_task(_em_segundo_plano, _mandar_link_de_redefinicao,
                     normalizar_email(dados.email))
    return RESPOSTA_DO_ESQUECI


def _mandar_link_de_redefinicao(conexao: sqlite3.Connection, email: str) -> None:
    if pedidos_de_redefinicao.esperar(email):
        return
    criado = criar_link_de_redefinicao(conexao, email)
    if not criado:
        return
    usuario, token = criado
    _enviar(correio.Mensagem(
        para=usuario.email,
        assunto="Crie uma senha nova no Doctor Excel",
        texto=(
            "Olá!\n\n"
            "Recebemos um pedido para criar uma senha nova na sua conta do Doctor Excel. "
            "Abra o link abaixo. Ele vale por 30 minutos e só pode ser usado uma vez:"
            f"\n\n{URL_PUBLICA}/#redefinir={token}\n\n"
            "Se não foi você que pediu, ignore este e-mail: a sua senha continua a mesma.\n"
        ),
    ))


@app.post("/senha/redefinir", response_model=ContaSaida)
def criar_senha_nova(dados: RedefinirEntrada, request: Request, response: Response,
                     conexao: Conexao, tarefas: BackgroundTasks) -> ContaSaida:
    try:
        usuario = redefinir_senha(conexao, dados.token, dados.senha)
    except ErroDeConta as erro:
        raise HTTPException(status_code=422, detail=str(erro)) from erro
    if usuario is None:
        raise HTTPException(status_code=400, detail="Esse link é inválido ou já venceu. Peça "
                                                    "outro em \"Esqueci minha senha\".")
    tentativas_de_login.liberar(usuario.email)
    _gravar_sessao(response, request, criar_sessao(conexao, usuario))
    tarefas.add_task(_enviar, correio.Mensagem(
        para=usuario.email,
        assunto="Sua senha do Doctor Excel foi alterada",
        texto=(
            "Olá!\n\n"
            "A senha da sua conta no Doctor Excel acabou de ser alterada, e todas as sessões "
            "abertas foram encerradas.\n\n"
            f"Se não foi você, peça uma senha nova agora em {URL_PUBLICA} (\"Esqueci minha "
            f"senha\") e escreva para {_contato_de_privacidade()}.\n"
        ),
    ))
    return ContaSaida.de(usuario)


# ---------- direitos do titular (LGPD, art. 18) ----------

@app.get("/contas/eu/dados")
def baixar_meus_dados(request: Request, conexao: Conexao) -> Response:
    """Tudo o que guardamos sobre a conta, num arquivo JSON (acesso e portabilidade)."""
    usuario = _usuario_logado(request, conexao)
    dados = {
        "gerado_em": datetime.now(UTC).isoformat(),
        "sobre": "Dados da sua conta no Doctor Excel (LGPD, art. 18). As planilhas tratadas "
                 "não ficam ligadas à conta e são apagadas automaticamente no prazo de "
                 f"{RETENCAO_DIAS} dias.",
        **dados_da_conta(conexao, usuario.id),
        "historico": [asdict(item) for item in listar(conexao, usuario.id)],
    }
    return Response(
        content=json.dumps(dados, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="meus-dados-doctor-excel.json"',
                 "Cache-Control": "no-store"})


@app.delete("/contas/eu", status_code=204)
def excluir_minha_conta(dados: SenhaEntrada, request: Request, conexao: Conexao) -> Response:
    """Apaga a conta e tudo o que está ligado a ela. Pede a senha de novo: quem pegou o
    computador aberto, ou uma sessão roubada, não consegue apagar a conta sozinho."""
    usuario = _usuario_logado(request, conexao)
    if segundos := tentativas_de_login.bloqueado(usuario.email):
        raise HTTPException(status_code=429, headers={"Retry-After": str(segundos)},
                            detail="Muitas tentativas. Tente de novo mais tarde.")
    if autenticar(conexao, usuario.email, dados.senha) is None:
        tentativas_de_login.registrar(usuario.email)
        raise HTTPException(status_code=401, detail="Senha incorreta.")
    excluir_conta(conexao, usuario.id)
    resposta = Response(status_code=204)
    resposta.delete_cookie(COOKIE_DA_SESSAO, path="/", httponly=True, samesite="lax")
    return resposta


# ---------- termos e política ----------

PASTA_PAGINAS = Path(__file__).parent / "paginas"


# O e-mail oficial do projeto, criado só para isso: nenhum e-mail pessoal no repositório.
# Quem hospedar uma cópia própria troca pela variável de ambiente.
CONTATO_PADRAO = "doctorexceloficial@gmail.com"


def _contato_de_privacidade() -> str:
    return os.environ.get("DOCTOR_EXCEL_CONTATO_PRIVACIDADE") or CONTATO_PADRAO


def _pagina(arquivo: str, titulo: str) -> HTMLResponse:
    """Monta a página com os valores da configuração. Cada valor passa pelo html.escape:
    o contato vem de uma variável de ambiente e não pode virar HTML."""
    valores = {"versao": TERMOS_VERSAO, "data": TERMOS_DATA,
               "contato": _contato_de_privacidade(), "retencao_dias": str(RETENCAO_DIAS)}
    conteudo = (PASTA_PAGINAS / arquivo).read_text("utf-8")
    for chave, valor in valores.items():
        conteudo = conteudo.replace("{{" + chave + "}}", html.escape(valor))
    pagina = (PASTA_PAGINAS / "_modelo.html").read_text("utf-8")
    pagina = pagina.replace("{{titulo}}", html.escape(titulo)).replace("{{conteudo}}", conteudo)
    return HTMLResponse(_com_versoes(pagina))


@app.get("/politica-de-privacidade", response_class=HTMLResponse)
def politica_de_privacidade() -> HTMLResponse:
    return _pagina("politica-de-privacidade.html", "Política de privacidade")


@app.get("/termos-de-uso", response_class=HTMLResponse)
def termos_de_uso() -> HTMLResponse:
    return _pagina("termos-de-uso.html", "Termos de uso")


# ---------- histórico ----------

class ItemDoHistoricoSaida(BaseModel):
    id: int
    criado_em: str
    tipo: str
    arquivo: str
    linhas: int
    problemas: dict[str, int]
    area: str | None
    indicadores: list[dict]
    linhas_depois: int | None
    total_alteracoes: int | None


def _dono_do_historico(request: Request, conexao: sqlite3.Connection) -> Usuario:
    usuario = _usuario_logado(request, conexao)
    if not usuario.confirmado:
        raise HTTPException(status_code=403,
                            detail="Confirme seu e-mail para começar a guardar o histórico.")
    return usuario


@app.get("/historico", response_model=list[ItemDoHistoricoSaida])
def ver_historico(request: Request, conexao: Conexao) -> list[ItemDoHistoricoSaida]:
    usuario = _dono_do_historico(request, conexao)
    return [ItemDoHistoricoSaida(**asdict(item)) for item in listar(conexao, usuario.id)]


@app.delete("/historico/{item_id}", status_code=204)
def apagar_do_historico(item_id: int, request: Request, conexao: Conexao) -> Response:
    usuario = _dono_do_historico(request, conexao)
    if not apagar_item(conexao, usuario.id, item_id):
        # 404 também para o item de outra pessoa: nem confirma que o id existe.
        raise HTTPException(status_code=404, detail="Item não encontrado no seu histórico.")
    return Response(status_code=204)


@app.delete("/historico", status_code=204)
def apagar_historico(request: Request, conexao: Conexao) -> Response:
    apagar_tudo(conexao, _dono_do_historico(request, conexao).id)
    return Response(status_code=204)


@app.get("/privacidade")
def privacidade() -> dict[str, int]:
    """O site usa este número no aviso, para o texto nunca contradizer a configuração."""
    return {"retencao_dias": RETENCAO_DIAS}


@app.get("/saude")
def saude(conexao: Conexao) -> dict[str, str | int]:
    """Health check: a hospedagem chama esta rota para saber se o site está vivo. Passa
    pelo banco, então também avisa se o banco caiu. Mostra quanto do teto de espaço das
    planilhas está em uso (o número, sem nada sobre as planilhas)."""
    usado = espaco_usado(conexao) / ESPACO_MAXIMO_BYTES * 100
    return {"status": "ok", "espaco_planilhas_percentual": min(100, round(usado))}


@app.post("/diagnostico", response_model=DiagnosticoSaida)
async def diagnostico(arquivo: UploadFile, request: Request,
                      conexao: Conexao) -> DiagnosticoSaida:
    conteudo = await ler_com_limite(arquivo)
    # O pandas é lento e não é async: rodar aqui dentro seguraria o loop de eventos
    # e o site inteiro esperaria. Numa thread, as outras requisições seguem atendidas.
    return await run_in_threadpool(_diagnosticar, conexao, _quem_guarda_historico(request, conexao),
                                   conteudo, arquivo.filename or "")


def _diagnosticar(conexao: sqlite3.Connection, usuario: Usuario | None, conteudo: bytes,
                  nome: str) -> DiagnosticoSaida:
    try:
        bruta = ler_planilha(conteudo, nome)
    except ErroDeIngestao as erro:
        # Erro do usuário (arquivo inválido) vira 422 com mensagem clara.
        # Qualquer outro erro é bug nosso e deve aparecer como 500.
        raise HTTPException(status_code=422, detail=str(erro)) from erro

    problemas = diagnosticar(bruta.dados)
    if usuario:
        registrar(conexao, usuario.id, Resumo(
            tipo="diagnostico", arquivo=nome, linhas=len(bruta.dados),
            problemas=_contar_por_gravidade(problemas)))
    return DiagnosticoSaida(
        arquivo=bruta.arquivo,
        hash_sha256=bruta.hash_sha256,
        linha_cabecalho=bruta.linha_cabecalho,
        total_linhas=len(bruta.dados),
        colunas=[c for c in bruta.dados.columns if c != COLUNA_LINHA_ORIGEM],
        problemas=[ProblemaSaida(**asdict(p)) for p in problemas],
    )


def _contar_por_gravidade(problemas: list[Problema]) -> dict[str, int]:
    contagem = Counter(p.gravidade for p in problemas)
    return {g.value: contagem.get(g, 0) for g in Gravidade}


def _quem_guarda_historico(request: Request, conexao: sqlite3.Connection) -> Usuario | None:
    """A conta logada, se ela confirmou o e-mail. Senão, nada vai para o histórico."""
    usuario = usuario_da_sessao(conexao, request.cookies.get(COOKIE_DA_SESSAO))
    return usuario if usuario and usuario.confirmado else None


def _processar(conexao: sqlite3.Connection, conteudo: bytes, nome: str,
               opcoes: Opcoes) -> Processamento:
    try:
        return processar(conexao, conteudo, nome, opcoes)
    except ErroDeIngestao as erro:
        raise HTTPException(status_code=422, detail=str(erro)) from erro


def _para_tela(valor: object) -> str | None:
    """Valor de uma alteração em texto, do jeito que o usuário reconhece."""
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return None
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float):
        texto = f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        return texto.removesuffix(",00")
    return str(valor)


@app.post("/tratamento", response_model=TratamentoSaida)
async def tratamento(arquivo: UploadFile, opcoes: OpcoesDoFormulario, request: Request,
                     conexao: Conexao) -> TratamentoSaida:
    """Trata a planilha e devolve a área, os KPIs, as sugestões e o que mudou.

    O mesmo arquivo com as mesmas opções não é reprocessado: vem do banco.
    """
    conteudo = await ler_com_limite(arquivo)
    nome = arquivo.filename or ""
    # Leitura, tratamento, banco e KPIs rodam numa thread (ver /diagnostico).
    return await run_in_threadpool(_montar_tratamento, conexao, conteudo, nome, opcoes,
                                   _quem_guarda_historico(request, conexao))


def _montar_tratamento(conexao: sqlite3.Connection, conteudo: bytes, nome: str,
                       opcoes: Opcoes, usuario: Usuario | None = None) -> TratamentoSaida:
    feito = _processar(conexao, conteudo, nome, opcoes)
    relatorio = gerar_relatorio(feito.tratamento)
    (linhas_antes,) = conexao.execute(
        "SELECT COUNT(*) FROM linhas_bronze WHERE arquivo_id = ?", (feito.arquivo_id,)
    ).fetchone()
    alteracoes = feito.tratamento.alteracoes
    area = relatorio.area
    if usuario:
        registrar(conexao, usuario.id, Resumo(
            tipo="tratamento", arquivo=nome, linhas=linhas_antes,
            problemas=_contar_por_gravidade(carregar_problemas(conexao, feito.arquivo_id)),
            area=area.area.value if area else None,
            indicadores=[{"nome": i.nome, "valor": i.valor, "unidade": i.unidade}
                         for i in relatorio.indicadores],
            linhas_depois=len(feito.tratamento.dados), total_alteracoes=len(alteracoes)))
    return TratamentoSaida(
        arquivo=nome,
        linhas_antes=linhas_antes,
        linhas_depois=len(feito.tratamento.dados),
        area=AreaSaida(
            nome=area.area.value, confianca=area.confianca.value,
            evidencias=[EvidenciaSaida(coluna=c, papel=p.value) for c, p in area.evidencias],
        ) if area else None,
        indicadores=[IndicadorSaida(
            nome=i.nome, area=str(i.area), valor=i.valor, unidade=i.unidade,
            o_que_mede=i.o_que_mede, formula=i.formula, colunas=list(i.colunas),
            detalhe=[DetalheSaida(rotulo=r, valor=v) for r, v in i.detalhe],
        ) for i in relatorio.indicadores],
        sugestoes=[SugestaoSaida(nome=s.nome, o_que_mede=s.o_que_mede, faltam=list(s.faltam))
                   for s in relatorio.sugestoes],
        linhas_fora_dos_indicadores=relatorio.linhas_fora_dos_indicadores,
        total_alteracoes=len(alteracoes),
        resumo_alteracoes=[MotivoSaida(motivo=m, quantidade=n)
                           for m, n in Counter(a.motivo for a in alteracoes).most_common()],
        alteracoes=[AlteracaoSaida(linha=a.linha, coluna=a.coluna, antes=_para_tela(a.antes),
                                   depois=_para_tela(a.depois), motivo=a.motivo)
                    for a in alteracoes[:LIMITE_DE_ALTERACOES_NA_TELA]],
    )


_TIPOS_DE_ARQUIVO = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def _nome_seguro(nome: str) -> str:
    """O nome vem do usuário e vai para um cabeçalho HTTP: aspas, ponto e vírgula ou
    quebra de linha ali poderiam quebrar o cabeçalho. Fica só letra, número, - e _."""
    base = re.sub(r"[^\w-]+", "_", Path(nome).stem).strip("_")
    return base or "planilha"


@app.post("/tratamento/download")
async def tratamento_download(
    arquivo: UploadFile, opcoes: OpcoesDoFormulario, conexao: Conexao,
    formato: Annotated[Literal["xlsx", "csv"], Query()] = "xlsx",
) -> Response:
    """Devolve a planilha tratada. O site reenvia o arquivo em vez de pedir por um id:
    como o banco reconhece o hash, nada é reprocessado e nenhum id fica exposto."""
    conteudo = await ler_com_limite(arquivo)
    arquivo_tratado = await run_in_threadpool(
        _exportar, conexao, conteudo, arquivo.filename or "", opcoes, formato)
    nome = f"{_nome_seguro(arquivo.filename or '')}_tratado.{formato}"
    return Response(content=arquivo_tratado, media_type=_TIPOS_DE_ARQUIVO[formato],
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def _exportar(conexao: sqlite3.Connection, conteudo: bytes, nome: str, opcoes: Opcoes,
              formato: str) -> bytes:
    feito = _processar(conexao, conteudo, nome, opcoes)
    return (exportar_excel if formato == "xlsx" else exportar_csv)(feito.tratamento)


# O site (HTML, CSS e JS) é servido pela própria API. Esta linha fica por ÚLTIMO:
# as rotas acima têm prioridade, e qualquer outro endereço cai nos arquivos da pasta web.
# ---------- página principal com os arquivos versionados ----------

def _versao(arquivo: Path) -> str:
    """Os 12 primeiros caracteres do hash do arquivo: muda sempre que o arquivo muda."""
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()[:12]


def _com_versoes(html_da_pagina: str) -> str:
    """Troca /app.js e /estilo.css por /app.js?v=<hash>. Um navegador que guardou a versão
    antiga no cache nunca a reaproveita: para ele, o endereço novo é outro arquivo."""
    for nome, atributo in (("estilo.css", "href"), ("app.js", "src")):
        html_da_pagina = html_da_pagina.replace(
            f'{atributo}="/{nome}"', f'{atributo}="/{nome}?v={_versao(PASTA_WEB / nome)}"')
    return html_da_pagina


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/index.html", response_class=HTMLResponse, include_in_schema=False)
def pagina_principal() -> HTMLResponse:
    return HTMLResponse(_com_versoes((PASTA_WEB / "index.html").read_text("utf-8")))


app.mount("/", StaticFiles(directory=PASTA_WEB, html=True), name="web")
