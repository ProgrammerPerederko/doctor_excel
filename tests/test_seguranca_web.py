"""Cabeçalhos de segurança e fontes servidas pelo próprio site (issue #78)."""
import re

import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import app

CABECALHOS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}


@pytest.fixture
def cliente():
    return TestClient(app)


@pytest.mark.parametrize("caminho", ["/", "/app.js", "/estilo.css", "/saude"])
def test_respostas_trazem_os_cabecalhos_de_seguranca(cliente, caminho):
    resposta = cliente.get(caminho)
    for nome, valor in CABECALHOS.items():
        assert resposta.headers[nome] == valor
    assert "content-security-policy" in resposta.headers


def test_erros_da_api_tambem_trazem_os_cabecalhos(cliente):
    resposta = cliente.post("/diagnostico", files={"arquivo": ("x.pdf", b"x")})
    assert resposta.status_code == 422
    assert resposta.headers["x-content-type-options"] == "nosniff"


def test_csp_so_permite_o_proprio_site(cliente):
    """Script, estilo e fonte só do próprio site; ninguém pode embutir o site (clickjacking)."""
    politica = cliente.get("/").headers["content-security-policy"]
    diretivas = dict(d.strip().split(" ", 1) for d in politica.split(";") if d.strip())
    for fonte in ("default-src", "script-src", "style-src", "font-src", "connect-src"):
        assert diretivas[fonte] == "'self'"
    assert diretivas["frame-ancestors"] == "'none'"
    assert diretivas["object-src"] == "'none'"
    assert "unsafe-inline" not in politica and "unsafe-eval" not in politica


def test_documentacao_da_api_fica_fora_da_csp(cliente):
    """O /docs (Swagger) carrega scripts de uma CDN: com a CSP do site, ele quebraria."""
    resposta = cliente.get("/docs")
    assert resposta.status_code == 200
    assert "content-security-policy" not in resposta.headers
    assert resposta.headers["x-content-type-options"] == "nosniff"


def test_hsts_so_vale_em_https(cliente):
    """Mandar HSTS em http não tem efeito e atrapalha o desenvolvimento local."""
    assert "strict-transport-security" not in cliente.get("/").headers
    seguro = TestClient(app, base_url="https://testserver")
    assert "max-age=" in seguro.get("/").headers["strict-transport-security"]


def test_site_nao_carrega_nada_de_fora(cliente):
    """Fontes do Google mandavam o IP de cada visitante para o Google."""
    pagina = cliente.get("/").text
    assert not re.search(r"https?://", pagina.split("<body", 1)[0])
    assert "fonts.googleapis" not in pagina


def test_fontes_sao_servidas_pelo_site_com_a_licenca(cliente):
    css = cliente.get("/estilo.css").text
    urls = re.findall(r"url\(([^)]+\.woff2)\)", css)
    assert len(urls) == 6
    for url in urls:
        resposta = cliente.get(url)
        assert resposta.status_code == 200
        assert resposta.content[:4] == b"wOF2"
    assert "SIL Open Font License" in cliente.get("/fontes/OFL.txt").text
