"""Pronto para produção (#111): espaço do banco, proxy da hospedagem e modo produção."""
import pytest
from fastapi.testclient import TestClient

from doctor_excel import api, ingestao, persistencia
from doctor_excel.api import app, obter_conexao, problemas_de_producao
from doctor_excel.ingestao import ArquivoInvalido, ler_planilha
from doctor_excel.persistencia import espaco_usado, processar
from tests.apoio import banco_vazio, dependencia


def _csv(linhas: int, semente: str = "a") -> bytes:
    return ("codigo;valor\n" + "".join(f"{semente}{i};{i}\n" for i in range(linhas))).encode()


# ---------- limite de linhas ----------

def test_planilha_acima_do_limite_de_linhas_e_recusada(monkeypatch):
    monkeypatch.setattr(ingestao, "MAXIMO_DE_LINHAS", 5)
    with pytest.raises(ArquivoInvalido) as erro:
        ler_planilha(_csv(10), "grande.csv")
    assert "limite" in str(erro.value)
    assert ler_planilha(_csv(4), "pequena.csv")  # dentro do limite, normal


def test_site_responde_422_para_planilha_grande_demais(monkeypatch, tmp_path):
    monkeypatch.setattr(ingestao, "MAXIMO_DE_LINHAS", 5)
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    try:
        resposta = TestClient(app).post("/diagnostico", files={"arquivo": ("g.csv", _csv(10))})
    finally:
        app.dependency_overrides.clear()
    assert resposta.status_code == 422
    assert "limite" in resposta.json()["detail"]


# ---------- teto de espaço ----------

def test_cada_planilha_guarda_o_proprio_tamanho(tmp_path):
    conexao = banco_vazio(tmp_path)()
    processar(conexao, _csv(50), "a.csv")
    assert espaco_usado(conexao) > 0


def test_passou_do_teto_saem_as_planilhas_mais_antigas(tmp_path, monkeypatch):
    conexao = banco_vazio(tmp_path)()
    processar(conexao, _csv(50, "a"), "primeira.csv")
    uma = espaco_usado(conexao)
    monkeypatch.setattr(persistencia, "ESPACO_MAXIMO_BYTES", int(uma * 2.5))

    processar(conexao, _csv(50, "b"), "segunda.csv")
    processar(conexao, _csv(50, "c"), "terceira.csv")

    nomes = [n for (n,) in conexao.execute("SELECT nome FROM arquivos ORDER BY id")]
    assert nomes == ["segunda.csv", "terceira.csv"]  # a mais antiga saiu
    assert espaco_usado(conexao) <= persistencia.ESPACO_MAXIMO_BYTES
    # e foi embora inteira: nenhuma linha órfã das camadas bronze e silver
    (orfas,) = conexao.execute(
        "SELECT COUNT(*) FROM linhas_bronze WHERE arquivo_id NOT IN (SELECT id FROM arquivos)"
    ).fetchone()
    assert orfas == 0


def test_a_planilha_que_acabou_de_chegar_nunca_sai(tmp_path, monkeypatch):
    conexao = banco_vazio(tmp_path)()
    monkeypatch.setattr(persistencia, "ESPACO_MAXIMO_BYTES", 1)  # teto menor que qualquer uma
    feito = processar(conexao, _csv(50), "unica.csv")
    assert feito.tratamento.dados.shape[0] == 50
    assert [n for (n,) in conexao.execute("SELECT nome FROM arquivos")] == ["unica.csv"]


def test_saude_mostra_o_uso_do_espaco(tmp_path):
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    try:
        dados = TestClient(app).get("/saude").json()
    finally:
        app.dependency_overrides.clear()
    assert dados["status"] == "ok"
    assert 0 <= dados["espaco_planilhas_percentual"] <= 100


# ---------- proxy da hospedagem ----------

@pytest.fixture
def cliente_atras_do_proxy(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCTOR_EXCEL_CABECALHO_DO_IP", "fly-client-ip")
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_ip_do_visitante_vem_do_cabecalho_do_proxy(cliente_atras_do_proxy):
    cliente_atras_do_proxy.post("/diagnostico", files={"arquivo": ("a.csv", _csv(3))},
                                headers={"fly-client-ip": "200.1.2.3"})
    assert "200.1.2.3" in api.limitador.envios


def test_x_forwarded_for_do_visitante_e_ignorado(cliente_atras_do_proxy):
    """Senão, quem manda um X-Forwarded-For diferente a cada envio fura o limite."""
    cliente_atras_do_proxy.post("/diagnostico", files={"arquivo": ("a.csv", _csv(3))},
                                headers={"fly-client-ip": "200.1.2.3",
                                         "x-forwarded-for": "9.9.9.9"})
    assert "9.9.9.9" not in api.limitador.envios


def test_x_forwarded_for_usa_o_ultimo_ip(tmp_path, monkeypatch):
    """Quando o proxy só manda X-Forwarded-For, o último IP é o que ele acrescentou;
    os anteriores vêm do visitante e podem ser inventados."""
    monkeypatch.setenv("DOCTOR_EXCEL_CABECALHO_DO_IP", "x-forwarded-for")
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    try:
        TestClient(app).post("/diagnostico", files={"arquivo": ("a.csv", _csv(3))},
                             headers={"x-forwarded-for": "1.1.1.1, 200.1.2.3"})
    finally:
        app.dependency_overrides.clear()
    assert "200.1.2.3" in api.limitador.envios
    assert "1.1.1.1" not in api.limitador.envios


def test_https_do_proxy_deixa_o_cookie_secure_e_liga_o_hsts(cliente_atras_do_proxy):
    cabecalhos = {"fly-client-ip": "200.1.2.3", "x-forwarded-proto": "https"}
    credenciais = {"email": "ana@exemplo.com", "senha": "cabo-flexivel-2,5mm"}
    cliente_atras_do_proxy.post("/contas", json={**credenciais, "aceite_termos": True},
                                headers=cabecalhos)
    resposta = cliente_atras_do_proxy.post("/sessao", json=credenciais, headers=cabecalhos)
    assert "secure" in resposta.headers["set-cookie"].lower()
    assert "strict-transport-security" in resposta.headers


def test_sem_configurar_o_proxy_os_cabecalhos_sao_ignorados(tmp_path, monkeypatch):
    monkeypatch.delenv("DOCTOR_EXCEL_CABECALHO_DO_IP", raising=False)
    app.dependency_overrides[obter_conexao] = dependencia(banco_vazio(tmp_path))
    try:
        TestClient(app).post("/diagnostico", files={"arquivo": ("a.csv", _csv(3))},
                             headers={"fly-client-ip": "200.1.2.3"})
    finally:
        app.dependency_overrides.clear()
    assert "200.1.2.3" not in api.limitador.envios


# ---------- modo produção ----------

PRODUCAO_COMPLETA = {
    "DOCTOR_EXCEL_PRODUCAO": "1",
    "DOCTOR_EXCEL_URL_PUBLICA": "https://doctorexcel.fly.dev",
    "DOCTOR_EXCEL_DATABASE_URL": "postgresql://u:s@h:5432/postgres",
    "DOCTOR_EXCEL_SMTP_HOST": "smtp.gmail.com",
    "DOCTOR_EXCEL_CABECALHO_DO_IP": "fly-client-ip",
}


def test_producao_completa_nao_tem_problemas():
    assert problemas_de_producao(PRODUCAO_COMPLETA) == []


@pytest.mark.parametrize(("faltando", "trecho"), [
    ("DOCTOR_EXCEL_URL_PUBLICA", "https"),
    ("DOCTOR_EXCEL_DATABASE_URL", "Postgres"),
    ("DOCTOR_EXCEL_SMTP_HOST", "e-mail"),
    ("DOCTOR_EXCEL_CABECALHO_DO_IP", "proxy"),
])
def test_producao_recusa_configuracao_incompleta(faltando, trecho):
    ambiente = {k: v for k, v in PRODUCAO_COMPLETA.items() if k != faltando}
    problemas = problemas_de_producao(ambiente)
    assert any(trecho in p for p in problemas), problemas


def test_url_publica_em_http_e_recusada():
    ambiente = {**PRODUCAO_COMPLETA, "DOCTOR_EXCEL_URL_PUBLICA": "http://127.0.0.1:8000"}
    assert problemas_de_producao(ambiente)


def test_fora_de_producao_nada_e_exigido():
    assert problemas_de_producao({}) == []


def test_documentacao_da_api_some_em_producao():
    assert api.opcoes_da_documentacao({"DOCTOR_EXCEL_PRODUCAO": "1"}) == {
        "docs_url": None, "redoc_url": None, "openapi_url": None}
    assert api.opcoes_da_documentacao({})["docs_url"] == "/docs"
