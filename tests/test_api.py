import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import TAMANHO_MAXIMO_BYTES, app


@pytest.fixture
def cliente():
    """Um 'navegador de mentira': chama a API sem precisar subir servidor."""
    return TestClient(app)


def enviar(cliente, nome, conteudo):
    return cliente.post("/diagnostico", files={"arquivo": (nome, conteudo)})


def test_saude(cliente):
    resposta = cliente.get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_diagnostico_de_planilha_valida(cliente, planilha_com_titulo):
    resposta = enviar(cliente, "vendas.xlsx", planilha_com_titulo.read_bytes())
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["linha_cabecalho"] == 4
    assert corpo["total_linhas"] == 2
    assert corpo["colunas"] == ["Data", "Cliente", "Valor"]  # sem a coluna de controle
        # a planilha de exemplo tem um "N/A" de propósito na coluna Valor
    assert [p["codigo"] for p in corpo["problemas"]] == ["vazio_disfarcado"]


def test_problema_vem_com_dimensao_gravidade_e_linhas(cliente):
    csv = b"Cliente;Valor\nAna;100\nAna;100\n"
    [problema] = enviar(cliente, "vendas.csv", csv).json()["problemas"]
    assert problema == {
        "codigo": "linha_duplicada",
        "descricao": "Cópia da linha 2",
        "dimensao": "unicidade",
        "gravidade": "alta",
        "coluna": None,
        "linhas": [3],
    }


def test_formato_nao_suportado_devolve_422(cliente):
    resposta = enviar(cliente, "relatorio.pdf", b"%PDF")
    assert resposta.status_code == 422
    assert "não suportado" in resposta.json()["detail"]


def test_arquivo_grande_demais_devolve_413(cliente):
    resposta = enviar(cliente, "grande.csv", b"a" * (TAMANHO_MAXIMO_BYTES + 1))
    assert resposta.status_code == 413


def test_arquivo_corrompido_devolve_422_e_nao_500(cliente):
    resposta = enviar(cliente, "vendas.xlsx", b"isso nao e um excel")
    assert resposta.status_code == 422


def test_upload_muito_maior_que_o_limite_e_barrado_antes_de_ler(cliente):
    """O Content-Length acima do limite já basta para recusar, sem ler o corpo inteiro."""
    resposta = enviar(cliente, "enorme.csv", b"a" * (TAMANHO_MAXIMO_BYTES * 2))
    assert resposta.status_code == 413



def test_envio_em_pedacos_sem_content_length_tambem_e_barrado(cliente):
    """Um envio "chunked" não manda Content-Length, então a primeira barreira não vê
    o tamanho. O limite precisa contar os bytes à medida que eles chegam (issue #41)."""
    def corpo_em_pedacos():
        yield (b"--limite\r\nContent-Disposition: form-data; "
               b'name="arquivo"; filename="a.csv"\r\n\r\n')
        for _ in range(12):  # 12 MB, acima dos 10 MB
            yield b"a" * (1024 * 1024)

    resposta = cliente.post(
        "/diagnostico", content=corpo_em_pedacos(),
        headers={"content-type": "multipart/form-data; boundary=limite"})
    assert "content-length" not in {k.lower() for k in resposta.request.headers}
    assert resposta.status_code == 413
