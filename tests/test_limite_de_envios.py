"""Limite de envios por IP (issue #77)."""
import pytest
from fastapi.testclient import TestClient

from doctor_excel.api import LimitadorDeEnvios, app, limitador


class Relogio:
    """Relógio de mentira: o teste decide quando o tempo passa."""

    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


@pytest.fixture
def relogio(monkeypatch):
    relogio = Relogio()
    monkeypatch.setattr(limitador, "maximo", 3)
    monkeypatch.setattr(limitador, "relogio", relogio)
    limitador.zerar()
    return relogio


@pytest.fixture
def cliente(relogio):
    return TestClient(app)


def enviar(cliente):
    return cliente.post("/diagnostico", files={"arquivo": ("a.csv", b"x;y\n1;2\n")})


def test_passou_do_limite_recebe_429_com_retry_after(cliente, relogio):
    for _ in range(3):
        assert enviar(cliente).status_code == 200
    resposta = enviar(cliente)
    assert resposta.status_code == 429
    assert resposta.headers["retry-after"] == "60"
    assert "Muitos envios" in resposta.json()["detail"]


def test_depois_da_janela_volta_a_aceitar(cliente, relogio):
    for _ in range(3):
        enviar(cliente)
    relogio.agora += 61
    assert enviar(cliente).status_code == 200


def test_retry_after_diz_quando_o_envio_mais_antigo_sai_da_janela(cliente, relogio):
    enviar(cliente)
    relogio.agora += 40
    enviar(cliente)
    enviar(cliente)
    assert enviar(cliente).headers["retry-after"] == "20"


def test_paginas_e_consultas_nao_tem_limite(cliente, relogio):
    for _ in range(3):
        enviar(cliente)
    assert cliente.get("/saude").status_code == 200
    assert cliente.get("/").status_code == 200


def test_cada_ip_tem_o_proprio_limite():
    limite = LimitadorDeEnvios(maximo=2, janela=60, relogio=lambda: 0.0)
    assert limite.esperar("1.1.1.1") == 0 and limite.esperar("1.1.1.1") == 0
    assert limite.esperar("1.1.1.1") > 0
    assert limite.esperar("2.2.2.2") == 0  # outro IP não é afetado


def test_ips_que_pararam_de_enviar_sao_esquecidos():
    """Senão o dicionário de IPs cresceria para sempre (vazamento de memória)."""
    agora = [0.0]
    limite = LimitadorDeEnvios(maximo=5, janela=60, relogio=lambda: agora[0])
    for i in range(100):
        limite.esperar(f"10.0.0.{i}")
    agora[0] = 120.0
    limite.esperar("10.0.1.1")
    assert len(limite.envios) == 1
