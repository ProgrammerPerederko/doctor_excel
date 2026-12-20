"""KPIs que a planilha quase permite calcular: o que falta para medir."""
from doctor_excel.indicadores import gerar_relatorio
from doctor_excel.papeis import Papel, papel_da_coluna
from doctor_excel.tratamento import TipoColuna, tratar
from tests.test_indicadores_logistica import COLUNAS as LOG
from tests.test_indicadores_logistica import LINHAS as LOG_LINHAS
from tests.test_indicadores_vendas import COLUNAS as VENDAS
from tests.test_indicadores_vendas import LINHAS as VENDAS_LINHAS


def _sem(colunas, linhas, tirar):
    indice = colunas.index(tirar)
    return ([c for c in colunas if c != tirar],
            [[v for i, v in enumerate(linha) if i != indice] for linha in linhas])


def _sugestoes(bronze, colunas, linhas):
    return {s.nome: s for s in gerar_relatorio(tratar(bronze(colunas, linhas))).sugestoes}


def test_reconhece_a_coluna_de_quantidade_entregue():
    assert papel_da_coluna("Qtd Entregue", TipoColuna.NUMERO) is Papel.QUANTIDADE_ENTREGUE
    assert papel_da_coluna("Quantidade Atendida", TipoColuna.NUMERO) is Papel.QUANTIDADE_ENTREGUE
    assert papel_da_coluna("Qtd", TipoColuna.NUMERO) is Papel.QUANTIDADE


def test_sugere_otif_dizendo_o_que_mede_e_o_que_falta(bronze):
    otif = _sugestoes(bronze, LOG, LOG_LINHAS)["OTIF (no prazo e completo)"]
    assert otif.faltam == ("quantidade", "quantidade entregue")
    assert "completa" in otif.o_que_mede


def test_sem_data_prevista_sugere_o_otd(bronze):
    sugestoes = _sugestoes(bronze, *_sem(LOG, LOG_LINHAS, "Data Prevista"))
    assert sugestoes["OTD (entregas no prazo)"].faltam == ("data prevista de entrega",)
    assert sugestoes["OTD por transportadora"].faltam == ("data prevista de entrega",)


def test_kpi_ja_calculado_nao_vira_sugestao(bronze):
    """Sem o número do pedido, o ticket médio é calculado por venda: não é sugestão."""
    sugestoes = _sugestoes(bronze, *_sem(VENDAS, VENDAS_LINHAS, "Pedido"))
    assert "Ticket médio" not in sugestoes
    assert sugestoes["Pedidos"].faltam == ("pedido",)


def test_alternativas_aparecem_juntas(bronze):
    """O lead time aceita a data do pedido OU a da expedição."""
    colunas, linhas = _sem(LOG, LOG_LINHAS, "Data Pedido")
    lead_time = _sugestoes(bronze, colunas, linhas)["Lead time médio"]
    assert lead_time.faltam == ("data do pedido ou data de expedição",)


def test_planilha_sem_area_nao_tem_sugestoes(bronze):
    relatorio = gerar_relatorio(tratar(bronze(["Setor", "Horas"], [["A", 1.0], ["B", 2.0]])))
    assert relatorio.sugestoes == []


def test_otif_calculado_quando_tem_as_colunas(bronze):
    colunas = ["Data Prevista", "Data Entrega", "Transportadora", "Qtd", "Qtd Entregue"]
    linhas = [
        ["05/01/2026", "04/01/2026", "A", 10, 10],   # no prazo e completo
        ["05/01/2026", "05/01/2026", "A", 10, 8],    # no prazo, mas incompleto
        ["06/01/2026", "09/01/2026", "B", 5, 5],     # completo, mas atrasado
        ["07/01/2026", "07/01/2026", "B", 4, 4],     # no prazo e completo
    ]
    kpis = {i.nome: i for i in gerar_relatorio(tratar(bronze(colunas, linhas))).indicadores}
    assert kpis["OTIF (no prazo e completo)"].valor == 50.0
    assert kpis["OTD (entregas no prazo)"].valor == 75.0  # o OTIF é sempre ≤ OTD
