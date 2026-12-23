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
    assert cliente.get("/saude").json()["status"] == "ok"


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


# ---------- página inicial de login (#90) ----------

def _html(cliente) -> str:
    return cliente.get("/").text


def test_pagina_inicial_tem_login_com_email_e_senha(cliente):
    html = _html(cliente)
    assert 'id="tela-entrada"' in html
    # type="email" e type="password" escondem a senha e trazem o teclado certo no celular;
    # o autocomplete deixa o gerenciador de senhas preencher e sugerir senhas fortes.
    assert re.search(r'<input[^>]*type="email"[^>]*autocomplete="email"', html)
    assert re.search(r'<input[^>]*type="password"[^>]*autocomplete="current-password"', html)


def test_login_e_opcional(cliente):
    html = _html(cliente)
    assert 'data-acao="sem-conta"' in html
    assert "Continuar sem conta" in html


def test_formulario_tem_entrar_e_criar_conta(cliente):
    html = _html(cliente)
    assert 'data-modo="entrar"' in html
    assert 'data-modo="criar"' in html


def test_senha_tem_os_mesmos_limites_da_api(cliente):
    from doctor_excel.contas import SENHA_MAXIMA, SENHA_MINIMA

    campo = re.search(r'<input[^>]*type="password"[^>]*>', _html(cliente)).group(0)
    assert f'minlength="{SENHA_MINIMA}"' in campo
    assert f'maxlength="{SENHA_MAXIMA}"' in campo


def test_topo_mostra_a_conta_e_o_botao_de_sair(cliente):
    html = _html(cliente)
    assert 'id="conta-email"' in html
    assert 'data-acao="sair"' in html


def test_site_usa_as_rotas_de_conta(cliente):
    js = cliente.get("/app.js").text
    assert '"/sessao"' in js
    assert '"/contas"' in js
    # O e-mail vem do servidor: textContent, nunca innerHTML (XSS).
    assert "conta-email\").textContent" in js


def test_elementos_com_display_proprio_respeitam_o_hidden(cliente):
    """Um "display: flex" no CSS passa por cima do atributo hidden. Todo elemento que o JS
    esconde e que tem display próprio precisa de uma regra [hidden] { display: none }."""
    css = cliente.get("/estilo.css").text
    for seletor in (".tela", ".voltar", ".conta-logada", ".aviso-conta"):
        assert f"{seletor}[hidden] {{ display: none; }}" in css


def test_aviso_de_confirmacao_com_reenviar(cliente):
    html = _html(cliente)
    assert 'id="aviso-conta"' in html
    assert 'data-acao="reenviar"' in html
    js = cliente.get("/app.js").text
    assert '"/contas/confirmacao"' in js
    assert "aviso-conta-texto\").textContent" in js


def test_tela_de_historico(cliente):
    html = _html(cliente)
    assert 'id="tela-historico"' in html
    assert 'data-acao="ir-historico"' in html
    assert "em-breve" not in html  # o histórico deixou de ser "em breve"
    js = cliente.get("/app.js").text
    assert '"/historico"' in js
    # o nome do arquivo vem de quem enviou: nada de innerHTML no histórico
    inicio = js.index("function criarItemDoHistorico")
    trecho = js[inicio:js.index("async function apagarDoHistorico")]
    assert "innerHTML" not in trecho


def test_aviso_de_privacidade_fala_do_historico(cliente):
    assert "o histórico guarda só um resumo" in _html(cliente)


def test_cadastro_tem_aceite_dos_termos(cliente):
    html = _html(cliente)
    assert re.search(r'<input[^>]*id="entrada-aceite"[^>]*type="checkbox"', html)
    assert 'href="/termos-de-uso"' in html
    assert 'href="/politica-de-privacidade"' in html
    assert "aceite_termos" in cliente.get("/app.js").text


def test_rodape_com_os_documentos_em_toda_tela(cliente):
    rodape = re.search(r"<footer.*?</footer>", _html(cliente), flags=re.S).group(0)
    assert "/termos-de-uso" in rodape and "/politica-de-privacidade" in rodape


def test_tela_minha_conta_com_baixar_e_excluir(cliente):
    html = _html(cliente)
    assert 'id="tela-conta"' in html
    assert 'data-acao="baixar-dados"' in html
    assert 'id="form-excluir"' in html
    js = cliente.get("/app.js").text
    assert '"/contas/eu"' in js and '"/contas/eu/dados"' in js


# ---------- dashboard (#100) ----------

def test_resultado_tem_relatorio_e_dashboard(cliente):
    html = _html(cliente)
    assert 'data-visao="relatorio"' in html
    assert 'data-visao="dashboard"' in html
    assert 'id="res-dashboard"' in html


def test_dashboard_nao_usa_innerhtml_nem_biblioteca_externa(cliente):
    """Rótulos dos gráficos vêm da planilha (nomes de cliente, produto): só textContent.
    E nada de script de fora: a CSP do site bloquearia, e o dado não sai do site."""
    js = cliente.get("/app.js").text
    inicio = js.index("// ---------- dashboard ----------")
    trecho = js[inicio:js.index("// ---------- fim do dashboard ----------")]
    assert "innerHTML" not in trecho
    assert "<script src=\"http" not in _html(cliente)


def test_cada_grafico_tem_tabela(cliente):
    js = cliente.get("/app.js").text
    assert "Ver tabela" in js


def test_tela_de_esqueci_minha_senha(cliente):
    html = _html(cliente)
    assert 'data-acao="esqueci-senha"' in html
    assert 'id="form-esqueci"' in html
    assert 'id="tela-redefinir"' in html
    assert re.search(r'<input[^>]*id="redefinir-senha"[^>]*autocomplete="new-password"', html)
    js = cliente.get("/app.js").text
    assert '"/senha/esqueci"' in js and '"/senha/redefinir"' in js
    assert "#redefinir=" in js or "redefinir=" in js


def test_link_de_redefinicao_funciona_com_o_site_ja_aberto(cliente):
    """Colar o link numa aba já aberta só muda o '#': sem recarregar a página."""
    assert 'addEventListener("hashchange"' in cliente.get("/app.js").text


def test_opcao_de_padronizar_variacoes(cliente):
    html = _html(cliente)
    assert re.search(r'<input type="checkbox" name="padronizar_variacoes" checked>', html)
    assert "variacao_de_escrita" in cliente.get("/app.js").text


def test_tela_avisa_das_linhas_fora_dos_indicadores(cliente):
    """O resultado diz quantas linhas impossíveis ficaram fora das contas."""
    assert 'id="res-aviso-impossiveis"' in cliente.get("/").text
    js = cliente.get("/app.js").text
    assert "linhas_fora_dos_indicadores" in js
    assert 'datas_fora_de_ordem: "' in js and 'negativo_impossivel: "' in js
