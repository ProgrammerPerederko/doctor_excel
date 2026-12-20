"""Regera os locks (requirements.txt e requirements-dev.txt) a partir do pyproject.toml.

Uso: pip install pip-tools && python scripts/travar_dependencias.py

O pip-compile resolve tudo para o sistema em que está rodando e descarta as condições
de sistema operacional. Por isso, depois dele, este script devolve as condições que
fazem o lock instalar em Linux, Mac e Windows:
- uvloop: só existe para Linux e Mac;
- colorama: o click precisa dele no Windows, e o pip-compile no Linux não o inclui.
"""
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OPCOES = ["--generate-hashes", "--strip-extras", "--allow-unsafe", "--quiet"]

SEM_WINDOWS = ' ; sys_platform != "win32" and sys_platform != "cygwin"'
COLORAMA = (
    'colorama==0.4.6 ; sys_platform == "win32" \\\n'
    "    --hash=sha256:08695f5cb7ed6e0531a20572697297273c47b8cae5a63ffc6d6ed5c201be6e44 \\\n"
    "    --hash=sha256:4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6\n"
    "    # via click (no Windows; incluído pelo scripts/travar_dependencias.py)\n"
)


def compilar(saida: str, *extras: str) -> None:
    comando = [sys.executable, "-m", "piptools", "compile", *OPCOES, *extras,
               "-o", saida, "pyproject.toml"]
    subprocess.run(comando, cwd=RAIZ, check=True)


def ajustar_para_todos_os_sistemas(arquivo: Path) -> None:
    texto = arquivo.read_text(encoding="utf-8")
    texto = re.sub(r"^(uvloop==[^\s;]+) \\$", rf"\1{SEM_WINDOWS} \\", texto, flags=re.M)
    tem_click = re.search(r"^click==", texto, flags=re.M)
    tem_colorama = re.search(r"^colorama==", texto, flags=re.M)
    if tem_click and not tem_colorama:
        # entra em ordem alfabética, logo depois do bloco do click
        depois_do_click = re.compile(r"(^click==.*?\n)(?=^\S)", flags=re.M | re.S)
        texto = depois_do_click.sub(rf"\1{COLORAMA}", texto, count=1)
    arquivo.write_text(texto, encoding="utf-8")


def main() -> None:
    compilar("requirements.txt")
    compilar("requirements-dev.txt", "--extra", "dev")
    for nome in ("requirements.txt", "requirements-dev.txt"):
        ajustar_para_todos_os_sistemas(RAIZ / nome)
    print("Locks regerados para Linux, Mac e Windows.")


if __name__ == "__main__":
    main()
