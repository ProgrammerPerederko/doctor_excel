import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import app


@pytest.fixture
def cliente():
    return TestClient(app)


def test_pagina_inicial_e_html(cliente):
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    assert "Doctor" in resposta.text


@pytest.mark.parametrize("arquivo", ["/app.js", "/estilo.css", "/favicon.svg"])
def test_arquivos_do_site_existem(cliente, arquivo):
    assert cliente.get(arquivo).status_code == 200


def test_rotas_da_api_continuam_funcionando(cliente):
    assert cliente.get("/saude").json() == {"status": "ok"}


def test_endereco_inexistente_devolve_404(cliente):
    assert cliente.get("/nao-existe").status_code == 404
