"""Contas: cadastro, login e sessão.

O que este módulo garante:
- a senha nunca é guardada, só o hash Argon2id (o algoritmo recomendado pela OWASP);
- o token da sessão só existe no cookie; o banco guarda o hash SHA-256 dele;
- o login não revela quais e-mails existem: com um e-mail desconhecido, o servidor
  calcula um hash falso, para a resposta levar o mesmo tempo que uma senha errada.

As funções recebem a conexão, como no resto da persistência.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from doctor_excel.banco import ERROS_DE_INTEGRIDADE

# Parâmetros mínimos recomendados pela OWASP para o Argon2id: 19 MiB de memória e
# 2 passadas. Mais memória deixaria o ataque mais caro, mas cada login também
# consome isso no servidor, então o valor é um equilíbrio.
_HASHER = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Hash de uma senha qualquer, usado quando o e-mail não existe (ver autenticar).
_HASH_FALSO = _HASHER.hash("senha-que-nao-existe-em-conta-nenhuma")

SENHA_MINIMA = 8
SENHA_MAXIMA = 128  # sem limite, uma "senha" de 1 MB faria o servidor calcular um hash enorme
EMAIL_MAXIMO = 254  # o maior endereço de e-mail que a especificação permite
DURACAO_DA_SESSAO = timedelta(days=7)
DURACAO_DO_LINK = timedelta(hours=24)
# Quem não confirma o e-mail nesse prazo tem a conta apagada: não guardamos o e-mail de
# quem nunca usou o site (e nem o de quem foi cadastrado por outra pessoa).
PRAZO_PARA_CONFIRMAR = timedelta(days=7)
# O link de "esqueci minha senha" dá acesso à conta: vale pouco tempo.
DURACAO_DA_REDEFINICAO = timedelta(minutes=30)
# Cada parte do domínio é um bloco sem ponto, separado por pontos. Sem ambiguidade, o
# tempo é linear: a versão antiga ([^@\s]+\.[^@\s]+) podia levar tempo polinomial com
# entradas maliciosas (ReDoS, apontado pelo CodeQL).
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$")
# As senhas mais usadas no Brasil e no mundo. Uma lista curta já barra os chutes mais óbvios.
_SENHAS_COMUNS = frozenset({
    "12345678", "123456789", "1234567890", "87654321", "11111111", "00000000",
    "12341234", "senha123", "senha1234", "password", "password1", "qwertyui",
    "qwerty123", "abcdefgh", "abc12345", "iloveyou", "brasil123", "mudar123",
})


class ErroDeConta(ValueError):
    """Erro de quem está usando o site (dado inválido), e não do sistema."""


class EmailInvalido(ErroDeConta):
    pass


class SenhaFraca(ErroDeConta):
    pass


class ContaJaExiste(ErroDeConta):
    pass


@dataclass(frozen=True)
class Usuario:
    id: int
    email: str
    confirmado: bool = False


def _agora() -> datetime:
    return datetime.now(UTC)


def _hash_do_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalizar_email(email: str) -> str:
    return email.strip().lower()


def _validar(email: str, senha: str) -> None:
    if len(email) > EMAIL_MAXIMO or not _EMAIL.match(email):
        raise EmailInvalido("Digite um e-mail válido, como nome@empresa.com.")
    _validar_senha(senha)


def validar_cadastro(email: str, senha: str) -> str:
    """Confere o e-mail e a senha de um cadastro e devolve o e-mail normalizado. Não olha
    o banco: a resposta é a mesma exista ou não uma conta com esse e-mail."""
    email = normalizar_email(email)
    _validar(email, senha)
    return email


def buscar_usuario(conexao: sqlite3.Connection, email: str) -> Usuario | None:
    linha = conexao.execute(f"SELECT {_COLUNAS_DO_USUARIO} FROM usuarios u WHERE u.email = ?",
                            (normalizar_email(email),)).fetchone()
    return _usuario(linha)


def _validar_senha(senha: str) -> None:
    if len(senha) < SENHA_MINIMA:
        raise SenhaFraca(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
    if len(senha) > SENHA_MAXIMA:
        raise SenhaFraca(f"A senha pode ter no máximo {SENHA_MAXIMA} caracteres.")
    if senha.lower() in _SENHAS_COMUNS:
        raise SenhaFraca("Essa senha é muito comum. Escolha outra.")


def criar_conta(conexao: sqlite3.Connection, email: str, senha: str,
                termos_versao: str | None = None) -> Usuario:
    """Cria a conta. termos_versao: a versão dos Termos e da Política que a pessoa aceitou."""
    email = normalizar_email(email)
    _validar(email, senha)
    agora = _agora().isoformat()
    try:
        with conexao:
            cursor = conexao.execute(
                "INSERT INTO usuarios (email, senha_hash, criado_em, termos_versao, "
                "termos_aceitos_em) VALUES (?, ?, ?, ?, ?) RETURNING id",
                (email, _HASHER.hash(senha), agora, termos_versao,
                 agora if termos_versao else None))
            (usuario_id,) = cursor.fetchone()
    except ERROS_DE_INTEGRIDADE as erro:  # o UNIQUE do e-mail, no SQLite ou no Postgres
        raise ContaJaExiste("Já existe uma conta com esse e-mail.") from erro
    return Usuario(usuario_id, email)


_COLUNAS_DO_USUARIO = "u.id, u.email, u.email_confirmado_em IS NOT NULL"


def autenticar(conexao: sqlite3.Connection, email: str, senha: str) -> Usuario | None:
    """O usuário, se o e-mail e a senha conferem; senão, None (sem dizer qual errou)."""
    email = normalizar_email(email)
    linha = conexao.execute(
        f"SELECT {_COLUNAS_DO_USUARIO}, u.senha_hash FROM usuarios u WHERE u.email = ?",
        (email,)).fetchone()
    if linha is None or len(senha) > SENHA_MAXIMA:
        # Calcula um hash mesmo assim: a resposta leva o mesmo tempo que uma senha errada,
        # e não dá para descobrir pelo tempo quais e-mails têm conta.
        _conferir(_HASH_FALSO, senha[:SENHA_MAXIMA])
        return None
    usuario_id, email_guardado, confirmado, senha_hash = linha
    if not _conferir(senha_hash, senha):
        return None
    if _HASHER.check_needs_rehash(senha_hash):
        # Se os parâmetros do Argon2 aumentarem no futuro, a senha é re-hasheada no login.
        with conexao:
            conexao.execute("UPDATE usuarios SET senha_hash = ? WHERE id = ?",
                            (_HASHER.hash(senha), usuario_id))
    return Usuario(usuario_id, email_guardado, bool(confirmado))


def _conferir(senha_hash: str, senha: str) -> bool:
    try:
        return _HASHER.verify(senha_hash, senha)
    except (VerificationError, InvalidHashError):
        return False


def criar_sessao(conexao: sqlite3.Connection, usuario: Usuario) -> str:
    """Cria uma sessão e devolve o token, que vai SÓ para o cookie."""
    token = secrets.token_urlsafe(32)  # 256 bits aleatórios: impossível de adivinhar
    agora = _agora()
    with conexao:
        conexao.execute(
            "INSERT INTO sessoes (token_hash, usuario_id, criada_em, expira_em) "
            "VALUES (?, ?, ?, ?)",
            (_hash_do_token(token), usuario.id, agora.isoformat(),
             (agora + DURACAO_DA_SESSAO).isoformat()))
    return token


def usuario_da_sessao(conexao: sqlite3.Connection, token: str | None) -> Usuario | None:
    if not token:
        return None
    linha = conexao.execute(
        f"SELECT {_COLUNAS_DO_USUARIO} FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id "
        "WHERE s.token_hash = ? AND s.expira_em > ?",
        (_hash_do_token(token), _agora().isoformat())).fetchone()
    return _usuario(linha)


def _usuario(linha: tuple | None) -> Usuario | None:
    return Usuario(linha[0], linha[1], bool(linha[2])) if linha else None


def encerrar_sessao(conexao: sqlite3.Connection, token: str | None) -> None:
    if token:
        with conexao:
            conexao.execute("DELETE FROM sessoes WHERE token_hash = ?", (_hash_do_token(token),))


def apagar_sessoes_expiradas(conexao: sqlite3.Connection) -> int:
    with conexao:
        cursor = conexao.execute("DELETE FROM sessoes WHERE expira_em <= ?",
                                 (_agora().isoformat(),))
    return cursor.rowcount


# ---------- confirmação do e-mail ----------

def criar_link_de_confirmacao(conexao: sqlite3.Connection, usuario: Usuario) -> str:
    """Cria o token do link (só o hash vai para o banco). Pedir outro invalida o anterior."""
    token = secrets.token_urlsafe(32)
    with conexao:
        conexao.execute("DELETE FROM confirmacoes_email WHERE usuario_id = ?", (usuario.id,))
        conexao.execute(
            "INSERT INTO confirmacoes_email (token_hash, usuario_id, expira_em) VALUES (?, ?, ?)",
            (_hash_do_token(token), usuario.id, (_agora() + DURACAO_DO_LINK).isoformat()))
    return token


def confirmar_email(conexao: sqlite3.Connection, token: str) -> Usuario | None:
    """Confirma o e-mail do dono do link. O link vale uma vez só e vence em 24 horas."""
    if not token or len(token) > 100:
        return None
    agora = _agora().isoformat()
    with conexao:
        linha = conexao.execute(
            "SELECT usuario_id FROM confirmacoes_email WHERE token_hash = ? AND expira_em > ?",
            (_hash_do_token(token), agora)).fetchone()
        if linha is None:
            return None
        (usuario_id,) = linha
        conexao.execute("DELETE FROM confirmacoes_email WHERE usuario_id = ?", (usuario_id,))
        conexao.execute(
            "UPDATE usuarios SET email_confirmado_em = COALESCE(email_confirmado_em, ?) "
            "WHERE id = ?", (agora, usuario_id))
    return _usuario(conexao.execute(
        f"SELECT {_COLUNAS_DO_USUARIO} FROM usuarios u WHERE u.id = ?", (usuario_id,)).fetchone())


def apagar_contas_nao_confirmadas(conexao: sqlite3.Connection) -> int:
    """Apaga as contas que não confirmaram o e-mail no prazo. Devolve quantas."""
    limite = (_agora() - PRAZO_PARA_CONFIRMAR).isoformat()
    with conexao:
        cursor = conexao.execute(
            "DELETE FROM usuarios WHERE email_confirmado_em IS NULL AND criado_em < ?", (limite,))
    return cursor.rowcount


# ---------- direitos do titular (LGPD, art. 18) ----------

def excluir_conta(conexao: sqlite3.Connection, usuario_id: int) -> None:
    """Apaga a conta. O ON DELETE CASCADE leva junto sessões, links e histórico."""
    with conexao:
        conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute("DELETE FROM usuarios WHERE id = ?", (usuario_id,))


def dados_da_conta(conexao: sqlite3.Connection, usuario_id: int) -> dict:
    """Tudo o que guardamos sobre a conta, para a pessoa baixar. Fica de fora só o que
    não é informação sobre ela e seria perigoso entregar: o hash da senha e os tokens."""
    email, criado_em, confirmado_em, versao, aceito_em = conexao.execute(
        "SELECT email, criado_em, email_confirmado_em, termos_versao, termos_aceitos_em "
        "FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    sessoes = conexao.execute(
        "SELECT criada_em, expira_em FROM sessoes WHERE usuario_id = ? ORDER BY criada_em",
        (usuario_id,)).fetchall()
    return {
        "conta": {"email": email, "criado_em": criado_em, "email_confirmado_em": confirmado_em,
                  "termos_versao": versao, "termos_aceitos_em": aceito_em},
        "sessoes": [{"criada_em": c, "expira_em": e} for c, e in sessoes],
    }


# ---------- esqueci minha senha ----------

def criar_link_de_redefinicao(conexao: sqlite3.Connection,
                              email: str) -> tuple[Usuario, str] | None:
    """Cria o token do link de redefinição. Sem conta com esse e-mail, devolve None
    (quem chama NÃO deve contar isso para quem pediu). Pedir outro invalida o anterior."""
    linha = conexao.execute(
        f"SELECT {_COLUNAS_DO_USUARIO} FROM usuarios u WHERE u.email = ?",
        (normalizar_email(email),)).fetchone()
    usuario = _usuario(linha)
    if usuario is None:
        return None
    token = secrets.token_urlsafe(32)
    with conexao:
        conexao.execute("DELETE FROM redefinicoes_senha WHERE usuario_id = ? OR expira_em < ?",
                        (usuario.id, _agora().isoformat()))
        conexao.execute(
            "INSERT INTO redefinicoes_senha (token_hash, usuario_id, expira_em) VALUES (?, ?, ?)",
            (_hash_do_token(token), usuario.id,
             (_agora() + DURACAO_DA_REDEFINICAO).isoformat()))
    return usuario, token


def redefinir_senha(conexao: sqlite3.Connection, token: str, nova_senha: str) -> Usuario | None:
    """Troca a senha do dono do link. None se o link for inválido, já usado ou vencido.

    A senha nova é conferida ANTES de gastar o link (uma senha fraca não queima o link).
    Ao trocar: todas as sessões abertas são encerradas (quem tinha roubado uma sai) e o
    e-mail fica confirmado (o link chegou na caixa de entrada da pessoa)."""
    if not token or len(token) > 100:
        return None
    # Só a senha: o e-mail guardado pode ser de uma conta antiga, de antes da validação
    # de hoje, e isso não pode impedir a troca de senha.
    _validar_senha(nova_senha)
    senha_hash = _HASHER.hash(nova_senha)  # antes da transação: o Argon2 é lento de propósito
    agora = _agora().isoformat()
    with conexao:
        # Conferir e gastar o link num comando só: dois pedidos ao mesmo tempo com o mesmo
        # link não passam os dois (com um SELECT antes do DELETE, passariam).
        linha = conexao.execute(
            "DELETE FROM redefinicoes_senha WHERE token_hash = ? AND expira_em > ? "
            "RETURNING usuario_id", (_hash_do_token(token), agora)).fetchone()
        if linha is None:
            return None
        (usuario_id,) = linha
        conexao.execute("DELETE FROM redefinicoes_senha WHERE usuario_id = ?", (usuario_id,))
        conexao.execute("DELETE FROM sessoes WHERE usuario_id = ?", (usuario_id,))
        conexao.execute(
            "UPDATE usuarios SET senha_hash = ?, "
            "email_confirmado_em = COALESCE(email_confirmado_em, ?) WHERE id = ?",
            (senha_hash, agora, usuario_id))
    return _usuario(conexao.execute(
        f"SELECT {_COLUNAS_DO_USUARIO} FROM usuarios u WHERE u.id = ?", (usuario_id,)).fetchone())
