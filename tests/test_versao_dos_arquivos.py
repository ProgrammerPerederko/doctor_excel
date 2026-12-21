"""Endereço versionado do app.js e do estilo.css: um navegador com a cópia antiga no
cache nunca a reaproveita, porque cada versão tem um endereço diferente."""
import re

import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import app

cliente = TestClient(app)


@pytest.mark.parametrize("rota", ["/", "/index.html"])
def test_pagina_pede_os_arquivos_com_a_versao(rota):
    html = cliente.get(rota).text
    css = re.search(r'href="/estilo\.css\?v=([0-9a-f]{12})"', html)
    js = re.search(r'src="/app\.js\?v=([0-9a-f]{12})"', html)
    assert css and js
    assert css.group(1) != js.group(1)  # cada arquivo com a sua versão


def test_documentos_tambem_usam_o_css_versionado():
    assert re.search(r'href="/estilo\.css\?v=[0-9a-f]{12}"', cliente.get("/termos-de-uso").text)


def test_endereco_versionado_entrega_o_arquivo():
    html = cliente.get("/").text
    endereco = re.search(r'src="(/app\.js\?v=[0-9a-f]{12})"', html).group(1)
    resposta = cliente.get(endereco)
    assert resposta.status_code == 200
    assert "function iniciar" in resposta.text


def test_versao_muda_quando_o_arquivo_muda(tmp_path, monkeypatch):
    from doctor_excel import api

    arquivo = tmp_path / "app.js"
    arquivo.write_text("console.log(1)")
    antes = api._versao(arquivo)
    arquivo.write_text("console.log(2)")
    assert api._versao(arquivo) != antes
