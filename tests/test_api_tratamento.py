"""API de tratamento: KPIs, sugestões e download."""
import io
import re

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from doctor_excel.api import app, obter_conexao
from tests.apoio import banco_vazio, dependencia

CSV = (
    b"Pedido;Data da Venda;Cliente;Produto;Qtd;Valor Total\n"
    b"1;05/01/2026;Ana ;Cabo;10;R$ 600,00\n"
    b"2;06/01/2026;Bia;Disjuntor;5;N/A\n"
    b"1;05/01/2026;Ana ;Cabo;10;R$ 600,00\n"
    b"3;03/02/2026;Caio;Cabo;15;R$ 900,00\n"
)


@pytest.fixture
def banco(tmp_path):
    return banco_vazio(tmp_path)


@pytest.fixture
def cliente(banco):
    app.dependency_overrides[obter_conexao] = dependencia(banco)
    yield TestClient(app)
    app.dependency_overrides.clear()


def tratar(cliente, conteudo=CSV, nome="vendas.csv", **opcoes):
    return cliente.post("/tratamento", files={"arquivo": (nome, conteudo)},
                        data={k: str(v).lower() for k, v in opcoes.items()})


def test_devolve_area_kpis_sugestoes_e_alteracoes(cliente):
    resposta = tratar(cliente)
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["area"]["nome"] == "vendas"
    assert {"coluna": "Cliente", "papel": "cliente"} in corpo["area"]["evidencias"]
    kpis = {k["nome"]: k for k in corpo["indicadores"]}
    assert kpis["Faturamento"]["valor"] == 1500.0
    assert kpis["Faturamento"]["formula"]
    assert corpo["linhas_antes"] == 4 and corpo["linhas_depois"] == 3  # a cópia saiu
    motivos = {m["motivo"] for m in corpo["resumo_alteracoes"]}
    assert "cópia da linha 2 removida" in motivos
    assert corpo["total_alteracoes"] == len(corpo["alteracoes"])


def test_alteracoes_chegam_como_texto_para_a_tela(cliente):
    alteracoes = tratar(cliente).json()["alteracoes"]
    espaco = next(a for a in alteracoes if a["motivo"] == "espaço sobrando removido")
    assert (espaco["linha"], espaco["coluna"], espaco["antes"], espaco["depois"]) == (
        2, "Cliente", "Ana ", "Ana")
    data = next(a for a in alteracoes if a["coluna"] == "Data da Venda")
    assert data["depois"] == "05/01/2026"  # data no formato brasileiro


def test_mesmo_arquivo_nao_e_reprocessado(cliente, banco):
    tratar(cliente)
    tratar(cliente, nome="copia.csv")
    with banco() as con:
        assert con.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0] == 1


def test_opcoes_mudam_o_tratamento(cliente):
    corpo = tratar(cliente, remover_linhas_duplicadas=False).json()
    assert corpo["linhas_depois"] == 4


def test_resposta_nao_expoe_ids_do_banco(cliente):
    """Com um id sequencial, alguém poderia pedir o tratamento de outra pessoa."""
    corpo = tratar(cliente).text
    assert "arquivo_id" not in corpo and "tratamento_id" not in corpo


def test_download_em_excel(cliente):
    resposta = cliente.post("/tratamento/download?formato=xlsx",
                            files={"arquivo": ("vendas.csv", CSV)})
    assert resposta.status_code == 200
    assert "spreadsheetml" in resposta.headers["content-type"]
    assert 'filename="vendas_tratado.xlsx"' in resposta.headers["content-disposition"]
    livro = load_workbook(io.BytesIO(resposta.content))
    assert livro.sheetnames == ["Dados tratados", "Alterações"]


def test_download_em_csv(cliente):
    resposta = cliente.post("/tratamento/download?formato=csv",
                            files={"arquivo": ("vendas.csv", CSV)})
    assert resposta.headers["content-type"].startswith("text/csv")
    assert resposta.content.decode("utf-8-sig").startswith("Pedido;Data da Venda")


def test_nome_do_arquivo_baixado_e_limpo(cliente):
    """Aspas e ponto e vírgula no nome quebrariam o cabeçalho HTTP do download."""
    resposta = cliente.post("/tratamento/download?formato=csv",
                            files={"arquivo": ('ven"das;x\r\n.csv', CSV)})
    cabecalho = resposta.headers["content-disposition"]
    nome = re.fullmatch(r'attachment; filename="(.+)"', cabecalho).group(1)
    assert re.fullmatch(r"[\w-]+_tratado\.csv", nome)  # só letra, número, - e _


def test_formato_desconhecido_e_recusado(cliente):
    resposta = cliente.post("/tratamento/download?formato=pdf",
                            files={"arquivo": ("vendas.csv", CSV)})
    assert resposta.status_code == 422


def test_arquivo_invalido_devolve_422_e_nao_salva_nada(cliente, banco):
    resposta = tratar(cliente, conteudo=b"isso nao e excel", nome="x.xlsx")
    assert resposta.status_code == 422
    with banco() as con:
        assert con.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0] == 0


# ---------- um upload lento não pode travar o site (issue #75) ----------

@pytest.mark.parametrize(("rota", "funcao"), [("/tratamento", "processar"),
                                             ("/diagnostico", "ler_planilha")])
def test_processamento_lento_nao_trava_as_outras_requisicoes(banco, monkeypatch, rota, funcao):
    """Todas as requisições passam pelo mesmo loop de eventos. Se o pandas rodar
    dentro dele, uma planilha grande deixa o site inteiro esperando."""
    import threading
    import time

    import doctor_excel.api as api

    original = getattr(api, funcao)

    # Margem larga para não falhar numa máquina de CI lenta: se o site travasse, /saude
    # esperaria uns 1,8 s (2,0 − 0,2); sem travar, responde em milésimos. O limite de
    # 1,0 s fica longe dos dois casos.
    def lento(*args, **kwargs):
        time.sleep(2.0)  # simula uma planilha grande
        return original(*args, **kwargs)

    monkeypatch.setattr(api, funcao, lento)

    app.dependency_overrides[obter_conexao] = dependencia(banco)
    try:
        # "with" faz todas as requisições usarem o mesmo loop de eventos, como no servidor
        with TestClient(app) as cliente:
            upload = threading.Thread(
                target=lambda: cliente.post(rota, files={"arquivo": ("vendas.csv", CSV)}))
            upload.start()
            time.sleep(0.2)  # o upload já começou e está "processando"
            inicio = time.perf_counter()
            assert cliente.get("/saude").status_code == 200
            espera = time.perf_counter() - inicio
            upload.join()
    finally:
        app.dependency_overrides.clear()
    assert espera < 1.0, f"/saude esperou {espera:.2f}s pelo upload"


def test_resposta_nao_revela_se_o_arquivo_ja_tinha_sido_enviado(cliente):
    """Se a resposta mudasse para um arquivo já conhecido, bastaria enviar a cópia de uma
    planilha confidencial para descobrir se outra pessoa já a enviou (oráculo de existência)."""
    primeira = tratar(cliente).json()
    segunda = tratar(cliente).json()
    assert "reaproveitado" not in primeira
    assert primeira == segunda



# ---------- retenção (issue #68) ----------

def test_cada_conexao_apaga_o_que_passou_do_prazo(cliente, banco):
    from datetime import UTC, datetime, timedelta

    tratar(cliente)
    with banco() as con:
        velho = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        con.execute("UPDATE arquivos SET ingerido_em = ?", (velho,))
    tratar(cliente, conteudo=CSV + b"4;04/02/2026;Duda;Fita;1;R$ 5,00\n")
    with banco() as con:
        assert con.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0] == 1


def test_site_informa_o_prazo_de_retencao(cliente):
    assert cliente.get("/privacidade").json() == {"retencao_dias": 7}
    assert 'id="aviso-retencao"' in cliente.get("/").text


def test_resposta_conta_as_linhas_fora_dos_indicadores(cliente):
    import io

    from openpyxl import Workbook
    planilha = Workbook()
    for linha in (["Pedido", "Data do Pedido", "Data de Entrega"],
                  ["P1", "10/01/2026", "01/01/2026"], ["P2", "10/01/2026", "14/01/2026"]):
        planilha.active.append(linha)
    arquivo = io.BytesIO()
    planilha.save(arquivo)
    corpo = cliente.post("/tratamento", files={"arquivo": ("e.xlsx", arquivo.getvalue())}).json()
    assert corpo["linhas_fora_dos_indicadores"] == 1
