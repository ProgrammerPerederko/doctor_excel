"""API HTTP do Doctor Excel.

Esta camada só faz a "tradução" entre a web e o pipeline: recebe o arquivo,
chama a ingestão e a qualidade, e devolve o resultado em JSON. Nenhuma regra
de dados mora aqui. Assim o mesmo pipeline serve para o site, para o terminal
e para os testes.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, ErroDeIngestao, ler_planilha
from doctor_excel.qualidade import diagnosticar

TAMANHO_MAXIMO_BYTES = 10 * 1024 * 1024  # 10 MB
TAMANHO_BLOCO = 1024 * 1024  # lê o upload de 1 em 1 MB
FOLGA_MULTIPART = 64 * 1024  # o envio pelo formulário carrega cabeçalhos além do arquivo
PASTA_WEB = Path(__file__).parent / "web"

app = FastAPI(
    title="Doctor Excel",
    description="Diagnóstico de qualidade de dados em planilhas.",
    version="0.1.0",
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


# ---------- proteção do upload ----------

@app.middleware("http")
async def barrar_corpo_grande(request: Request, call_next):
    """Primeira barreira: se o navegador já avisa um tamanho acima do limite
    (cabeçalho Content-Length), recusa antes de receber o arquivo.

    Não é suficiente sozinha (o cabeçalho pode faltar), por isso a rota também
    conta os bytes. Em produção, o servidor na frente da API (nginx, plataforma
    de nuvem) deve ter o próprio limite de tamanho.
    """
    tamanho = request.headers.get("content-length")
    if tamanho and tamanho.isdigit() and int(tamanho) > TAMANHO_MAXIMO_BYTES + FOLGA_MULTIPART:
        return JSONResponse(status_code=413, content={"detail": "Arquivo maior que 10 MB"})
    return await call_next(request)


async def ler_com_limite(arquivo: UploadFile) -> bytes:
    """Lê em blocos e para assim que passa do limite, em vez de carregar tudo
    na memória para só depois comparar o tamanho."""
    partes: list[bytes] = []
    total = 0
    while bloco := await arquivo.read(TAMANHO_BLOCO):
        total += len(bloco)
        if total > TAMANHO_MAXIMO_BYTES:
            raise HTTPException(status_code=413, detail="Arquivo maior que 10 MB")
        partes.append(bloco)
    return b"".join(partes)


# ---------- rotas ----------

@app.get("/saude")
def saude() -> dict[str, str]:
    """Health check: serviços de nuvem chamam esta rota para saber se a API está viva."""
    return {"status": "ok"}


@app.post("/diagnostico", response_model=DiagnosticoSaida)
async def diagnostico(arquivo: UploadFile) -> DiagnosticoSaida:
    conteudo = await ler_com_limite(arquivo)

    try:
        bruta = ler_planilha(conteudo, arquivo.filename or "")
    except ErroDeIngestao as erro:
        # Erro do usuário (arquivo inválido) vira 422 com mensagem clara.
        # Qualquer outro erro é bug nosso e deve aparecer como 500.
        raise HTTPException(status_code=422, detail=str(erro)) from erro

    return DiagnosticoSaida(
        arquivo=bruta.arquivo,
        hash_sha256=bruta.hash_sha256,
        linha_cabecalho=bruta.linha_cabecalho,
        total_linhas=len(bruta.dados),
        colunas=[c for c in bruta.dados.columns if c != COLUNA_LINHA_ORIGEM],
        problemas=[ProblemaSaida(**asdict(p)) for p in diagnosticar(bruta.dados)],
    )


# O site (HTML, CSS e JS) é servido pela própria API. Esta linha fica por ÚLTIMO:
# as rotas acima têm prioridade, e qualquer outro endereço cai nos arquivos da pasta web.
app.mount("/", StaticFiles(directory=PASTA_WEB, html=True), name="web")
