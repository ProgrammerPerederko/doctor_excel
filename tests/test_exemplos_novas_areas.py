"""As planilhas de exemplo das áreas novas, de ponta a ponta: o gerador roda como script,
o Doctor Excel acha o cabeçalho, reconhece a área e calcula os KPIs principais."""
import subprocess
import sys
from pathlib import Path

import pytest

from doctor_excel.areas import Area
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.ingestao import ler_arquivo
from doctor_excel.qualidade import diagnosticar
from doctor_excel.tratamento import tratar

EXEMPLOS = Path(__file__).parent.parent / "exemplos"


@pytest.mark.parametrize(
    ("gerador", "area", "kpis", "defeitos"),
    [
        ("gerar_contas_a_receber_zuadas.py", Area.FINANCEIRO,
         {"Inadimplência", "Valor em aberto", "Prazo médio de pagamento"},
         {"linha_de_total", "linha_duplicada", "linha_vazia", "valor_nao_data"}),
        ("gerar_estoque_zuado.py", Area.ESTOQUE_E_COMPRAS,
         {"Valor em estoque", "Itens abaixo do mínimo", "Giro de estoque"},
         {"linha_duplicada", "valor_nao_numerico", "vazio_disfarcado"}),
        ("gerar_colaboradores_zuados.py", Area.RH,
         {"Headcount", "Turnover", "Absenteísmo", "Tempo médio de casa"},
         {"linha_duplicada", "data_em_formato_diferente", "vazio_disfarcado"}),
    ],
)
def test_planilha_de_exemplo(gerador, area, kpis, defeitos):
    saida = subprocess.run([sys.executable, str(EXEMPLOS / gerador)], check=True,
                           capture_output=True, text=True, cwd=EXEMPLOS)
    planilha = ler_arquivo(Path(saida.stdout.strip()))
    assert planilha.linha_cabecalho == 3
    assert defeitos <= {p.codigo for p in diagnosticar(planilha.dados)}
    relatorio = gerar_relatorio(tratar(planilha.dados))
    assert relatorio.area.area is area
    assert kpis <= {i.nome for i in relatorio.indicadores}
