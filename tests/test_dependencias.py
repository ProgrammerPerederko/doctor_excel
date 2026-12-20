"""O lock precisa acompanhar o pyproject.toml (issue #79)."""
import re
import tomllib
from pathlib import Path

RAIZ = Path(__file__).parent.parent


def _nomes(dependencias: list[str]) -> set[str]:
    """'uvicorn[standard]>=0.30' -> 'uvicorn' (nome normalizado como o pip faz)."""
    return {re.split(r"[\[<>=!~ ;]", d, maxsplit=1)[0].lower().replace("_", "-")
            for d in dependencias}


def _travados(arquivo: str) -> set[str]:
    texto = (RAIZ / arquivo).read_text(encoding="utf-8")
    return {m.lower() for m in re.findall(r"^([A-Za-z0-9._-]+)==", texto, flags=re.M)}


def test_toda_dependencia_esta_travada_no_lock():
    """Quem acrescenta uma dependência no pyproject.toml e esquece de regerar o lock
    descobre aqui, e não com um ImportError no deploy."""
    projeto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    principais = _nomes(projeto["dependencies"])
    de_dev = _nomes(projeto["optional-dependencies"]["dev"])
    assert principais <= _travados("requirements.txt")
    assert principais | de_dev <= _travados("requirements-dev.txt")


def test_lock_tem_hash_de_cada_pacote():
    for arquivo in ("requirements.txt", "requirements-dev.txt"):
        texto = (RAIZ / arquivo).read_text(encoding="utf-8")
        pacotes = re.findall(r"^[A-Za-z0-9._-]+==\S+ \\$", texto, flags=re.M)
        assert pacotes
        assert texto.count("--hash=sha256:") >= len(pacotes)
