# Imagem de produção do Doctor Excel.
#
#   docker build -t doctor-excel .
#   docker run -p 8080:8080 --env-file .env.producao doctor-excel
#
# A configuração (banco, e-mail, URL) vem só de variáveis de ambiente: nenhuma senha
# entra na imagem.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DOCTOR_EXCEL_PRODUCAO=1

WORKDIR /app

# As dependências vêm antes do código: mudar o código não reinstala tudo.
# --require-hashes recusa qualquer pacote que não seja byte a byte o travado no lock.
COPY requirements.txt .
RUN pip install --require-hashes -r requirements.txt

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-deps . && rm -rf /app/src

# Sem privilégios: se alguém achar uma falha no site, não vira dono do container.
RUN useradd --create-home --uid 10001 doctor
USER doctor

EXPOSE 8080
# 1 processo só: os limites de envio e de login ficam na memória do processo.
# --no-server-header: não conta para todo mundo qual servidor e versão o site usa.
CMD ["uvicorn", "doctor_excel.api:app", "--host", "0.0.0.0", "--port", "8080", \
     "--workers", "1", "--no-server-header"]
