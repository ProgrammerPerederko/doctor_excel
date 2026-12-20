import re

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


def _codigos_do_diagnostico() -> set[str]:
    """Todos os códigos de problema que o qualidade.py pode gerar."""
    import re
    from pathlib import Path

    import doctor_excel.qualidade as qualidade

    fonte = Path(qualidade.__file__).read_text(encoding="utf-8")
    return set(re.findall(r'Problema\(\s*"([a-z_]+)"', fonte))


def test_todo_problema_do_diagnostico_tem_titulo_no_site(cliente):
    """Sem título, o cartão mostraria o código cru ("numero_como_texto")."""
    script = cliente.get("/app.js").text
    codigos = _codigos_do_diagnostico()
    assert len(codigos) >= 15  # garante que a busca no código achou os problemas
    sem_titulo = {c for c in codigos if f"{c}:" not in script}
    assert sem_titulo == set()


def test_site_mostra_os_espacos_escondidos_no_nome_da_coluna(cliente):
    """'Valor (R$) ' precisa aparecer como 'Valor (R$)·', e não ser cortado com trim()."""
    script = cliente.get("/app.js").text
    assert "function mostrarEspacos" in script
    assert "p.coluna.trim()" not in script


def test_site_tem_a_tela_de_resultado_do_tratamento(cliente):
    pagina = cliente.get("/").text
    for trecho in ('id="tela-resultado"', 'id="form-tratamento"', 'data-formato="xlsx"',
                   'data-formato="csv"', 'name="limpar_outliers"'):
        assert trecho in pagina


def test_opcoes_desmarcadas_sao_enviadas_como_false(cliente):
    """Checkbox desmarcado não vai no formulário: sem isso, a API usaria o padrão (true)."""
    script = cliente.get("/app.js").text
    assert 'caixa.checked ? "true" : "false"' in script


def test_carregamento_mostra_etapas_e_barra_de_progresso(cliente):
    pagina = cliente.get("/").text
    assert 'id="carregando-etapas"' in pagina
    # leitor de tela anuncia a etapa atual e lê a barra como progresso
    assert 'aria-live="polite"' in pagina
    assert 'role="progressbar"' in pagina


def test_etapas_do_diagnostico_e_do_tratamento(cliente):
    script = cliente.get("/app.js").text
    assert "ETAPAS_DIAGNOSTICO" in script and "ETAPAS_TRATAMENTO" in script
    # o progresso é estimado: a barra não pode chegar a 100% antes da resposta
    assert "comEtapas(" in script


def test_botao_de_voltar_existe_e_comeca_escondido(cliente):
    """Na primeira tela não há para onde voltar (issue #88)."""
    pagina = cliente.get("/").text
    assert re.search(r'<button[^>]*data-acao="voltar"[^>]*hidden', pagina)
    assert 'data-acao="voltar-diagnostico"' not in pagina  # o "← Voltar" substitui


def test_carregamento_nao_entra_no_caminho_de_volta(cliente):
    script = cliente.get("/app.js").text
    assert "TELAS_DE_PASSAGEM" in script and '"tela-carregando"' in script
