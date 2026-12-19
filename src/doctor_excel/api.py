"""API HTTP do Doctor Excel.

Esta camada só faz a "tradução" entre a web e o pipeline: recebe o arquivo,
chama a ingestão e a qualidade, e devolve o resultado em JSON. Nenhuma regra
de dados mora aqui. Assim o mesmo pipeline serve para o site, para o terminal
e para os testes.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from doctor_excel.ingestao import COLUNA_LINHA_ORIGEM, ErroDeIngestao, ler_planilha
from doctor_excel.qualidade import diagnosticar

TAMANHO_MAXIMO_BYTES = 10 * 1024 * 1024  # 10 MB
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


# ---------- rotas ----------

@app.get("/saude")
def saude() -> dict[str, str]:
    """Health check: serviços de nuvem chamam esta rota para saber se a API está viva."""
    return {"status": "ok"}


@app.post("/diagnostico", response_model=DiagnosticoSaida)
async def diagnostico(arquivo: UploadFile) -> DiagnosticoSaida:
    conteudo = await arquivo.read()
    if len(conteudo) > TAMANHO_MAXIMO_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo maior que 10 MB")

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
