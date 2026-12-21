"""Cache dos arquivos do site: depois de uma atualização, o navegador não pode continuar
usando o app.js antigo (foi assim que a caixa de aceite dos termos "sumiu")."""
import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import app

cliente = TestClient(app)


@pytest.mark.parametrize("rota", ["/", "/app.js", "/estilo.css", "/politica-de-privacidade"])
def test_paginas_e_codigo_sao_conferidos_a_cada_visita(rota):
    # no-cache não é "não guardar": o navegador guarda, mas pergunta ao servidor se mudou
    # (ETag). Se não mudou, a resposta é um 304 rápido; se mudou, vem o arquivo novo.
    assert cliente.get(rota).headers["cache-control"] == "no-cache"


def test_resposta_que_ja_define_cache_nao_e_alterada():
    resposta = cliente.get("/contas/eu/dados")  # 401, mas sem cache de qualquer jeito
    assert resposta.headers["cache-control"].count("no-") == 1


def test_fontes_podem_ficar_em_cache():
    resposta = cliente.get("/fontes/ibm-plex-sans-latin-400-normal.woff2")
    assert resposta.status_code == 200
    assert resposta.headers["cache-control"] == "public, max-age=604800"
