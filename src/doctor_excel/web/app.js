// Doctor Excel — upload, diagnóstico, tratamento e indicadores.
// JavaScript puro, sem framework e sem etapa de build: o navegador lê este arquivo direto.
"use strict";

const ROTA_DIAGNOSTICO = "/diagnostico";
const ROTA_TRATAMENTO = "/tratamento";
const ROTA_DOWNLOAD = "/tratamento/download";
const TAMANHO_MAXIMO = 10 * 1024 * 1024; // o mesmo limite da API
const EXTENSOES = [".xlsx", ".xlsm", ".csv"];

const ICONES = {
  alta: '<svg viewBox="0 0 24 24"><path d="M12 16h.01"/><path d="M12 8v4"/><path d="M15.312 2a2 2 0 0 1 1.414.586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414.586H8.688a2 2 0 0 1-1.414-.586l-4.688-4.688A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2z"/></svg>',
  media: '<svg viewBox="0 0 24 24"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
  baixa: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>',
  planilha: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M8 13h2"/><path d="M14 13h2"/><path d="M8 17h2"/><path d="M14 17h2"/></svg>',
};
const GRAVIDADES = [
  { chave: "alta", rotulo: "Alta", grupo: "Gravidade alta" },
  { chave: "media", rotulo: "Média", grupo: "Gravidade média" },
  { chave: "baixa", rotulo: "Baixa", grupo: "Gravidade baixa" },
];
const DIMENSOES = ["completude", "unicidade", "validade", "consistencia", "acuracia"];
const NOMES_DIMENSAO = { consistencia: "consistência", acuracia: "acurácia" };
const TITULOS = {
  linha_vazia: "Linhas vazias",
  coluna_vazia: "Coluna vazia",
  coluna_sem_nome: "Coluna com dados, mas sem nome",
  nome_repetido: "Nome de coluna repetido",
  coluna_duplicada: "Coluna duplicada",
  linha_duplicada: "Linhas repetidas",
  linha_de_total: "Linha de total no meio dos dados",
  numero_como_texto: "Número salvo como texto",
  valor_nao_numerico: "Texto numa coluna de números",
  vazio_disfarcado: "Vazio disfarçado",
  erro_do_excel: "Erro de fórmula do Excel",
  espaco_sobrando: "Espaço sobrando",
  variacao_de_escrita: "Mesmo valor escrito de jeitos diferentes",
  data_em_formato_diferente: "Data em formato diferente",
  valor_nao_data: "Texto numa coluna de datas",
  datas_fora_de_ordem: "Datas em ordem impossível",
  negativo_impossivel: "Número negativo onde não pode",
  outlier: "Valor muito fora do padrão",
};

const $ = (seletor) => document.querySelector(seletor);
let problemasAtuais = [];
let filtroAtual = "todos";
let arquivoAtual = null;   // guardado para tratar e baixar sem pedir o arquivo de novo
let opcoesAtuais = null;

// Etapas mostradas no carregamento. A API faz tudo numa requisição só, então o site
// não sabe em que ponto o servidor está: as etapas avançam por TEMPO, e a última
// fica "em andamento" até a resposta chegar. A barra nunca chega a 100% antes disso.
const ETAPAS_DIAGNOSTICO = ["Enviando o arquivo", "Achando o cabeçalho",
  "Verificando a qualidade dos dados", "Montando o diagnóstico"];
const ETAPAS_TRATAMENTO = ["Enviando o arquivo", "Corrigindo os problemas escolhidos",
  "Reconhecendo a área da planilha", "Calculando os indicadores"];
const TEMPO_POR_ETAPA = 650; // ms: o mínimo para a pessoa conseguir ler cada etapa
const SEM_ANIMACAO = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const ICONE_CHECK = '<svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"/></svg>';

const MOEDA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const NUMERO = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });

// ---------- navegação entre telas ----------
// Pilha das telas visitadas, para o botão "← Voltar". O carregamento é só uma
// passagem: se entrasse na pilha, voltar do resultado cairia no círculo girando.
const TELAS_DE_PASSAGEM = new Set(["tela-carregando"]);
const historicoDeTelas = [];

function telaAtual() {
  const visivel = document.querySelector(".tela:not([hidden])");
  return visivel ? visivel.id : null;
}

function exibir(idTela) {
  for (const tela of document.querySelectorAll(".tela")) tela.hidden = tela.id !== idTela;
  marcarNavegacao(idTela);
  $("[data-acao='voltar']").hidden = historicoDeTelas.length === 0 || TELAS_DE_PASSAGEM.has(idTela);
  window.scrollTo({ top: 0 });
}

function mostrar(idTela) {
  const atual = telaAtual();
  if (atual && atual !== idTela && !TELAS_DE_PASSAGEM.has(atual)) historicoDeTelas.push(atual);
  exibir(idTela);
}

function voltar() {
  const anterior = historicoDeTelas.pop();
  if (anterior) exibir(anterior);
  if (anterior === "tela-entrada") $("#conta-entrar").hidden = true;
  else if ($("#conta-logada").hidden) $("#conta-entrar").hidden = false;
}

// "Enviar outra planilha": começa do zero, sem caminho de volta.
function recomecar() {
  historicoDeTelas.length = 0;
  exibir("tela-envio");
}

// ---------- envio ----------
function validar(arquivo) {
  const nome = arquivo.name.toLowerCase();
  if (!EXTENSOES.some((ext) => nome.endsWith(ext))) return `Formato não suportado: "${arquivo.name}". Use .xlsx ou .csv.`;
  if (arquivo.size > TAMANHO_MAXIMO) return "Arquivo maior que 10 MB.";
  return null;
}

async function enviar(arquivo) {
  // Validar no navegador poupa uma ida ao servidor, mas a API valida de novo:
  // nunca confie só na validação do lado do cliente.
  const erro = validar(arquivo);
  if (erro) return mostrarErro(erro);

  arquivoAtual = arquivo;
  // Limpa o campo: o navegador só avisa "arquivo escolhido" quando o arquivo muda,
  // então, sem isso, voltar e escolher o mesmo arquivo de novo não faria nada.
  // O arquivo continua guardado em arquivoAtual para o tratamento e o download.
  $("#arquivo").value = "";
  mostrarCarregando("Examinando sua planilha…");
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  try {
    mostrarDiagnostico(await comEtapas(ETAPAS_DIAGNOSTICO, () => pedir(ROTA_DIAGNOSTICO, corpo)));
  } catch (erro) {
    mostrarErro(mensagemDeErro(erro));
  }
}

// ---------- pedidos à API ----------
class ErroDoServidor extends Error {}

async function pedir(rota, corpo) {
  const resposta = await fetch(rota, { method: "POST", body: corpo });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) throw new ErroDoServidor(dados.detail || `Erro ${resposta.status} no servidor.`);
  return dados;
}

function mensagemDeErro(erro) {
  return erro instanceof ErroDoServidor
    ? erro.message
    : "Não foi possível falar com o servidor. Confira se a API está rodando.";
}

function mostrarCarregando(titulo) {
  $("#carregando-titulo").textContent = titulo;
  $("#carregando-arquivo").textContent = arquivoAtual ? arquivoAtual.name : "";
  mostrar("tela-carregando");
}

// ---------- etapas do carregamento ----------
const esperar = (ms) => new Promise((resolver) => setTimeout(resolver, SEM_ANIMACAO ? 0 : ms));

function desenharEtapas(etapas) {
  const lista = $("#carregando-etapas");
  lista.replaceChildren();
  for (const texto of etapas) {
    const item = elemento("li", "etapa");
    const marca = elemento("span", "etapa-marca");
    marca.innerHTML = ICONE_CHECK; // ícone fixo do código, não vem do usuário
    item.append(marca, elemento("span", null, texto));
    lista.append(item);
  }
}

// Marca as etapas antes de `atual` como feitas e `atual` como em andamento.
// Com atual === total, todas estão feitas e a barra chega a 100%.
function marcarEtapa(atual, total) {
  document.querySelectorAll("#carregando-etapas .etapa").forEach((item, i) => {
    item.className = `etapa ${i < atual ? "feita" : i === atual ? "atual" : ""}`;
  });
  const porcentagem = Math.round((atual / total) * 100);
  $("#carregando-barra").style.width = `${porcentagem}%`;
  $(".progresso").setAttribute("aria-valuenow", String(porcentagem));
  $("#carregando-porcentagem").textContent = `${porcentagem}%`;
}

// Roda `tarefa` (o pedido à API) enquanto anima as etapas. Se a resposta vier rápido,
// as etapas que faltam são concluídas depressa; se demorar, a última espera por ela.
async function comEtapas(etapas, tarefa) {
  desenharEtapas(etapas);
  let atual = 0;
  marcarEtapa(atual, etapas.length);
  let terminou = false;
  const pedido = tarefa().finally(() => { terminou = true; });

  while (!terminou && atual < etapas.length - 1) {
    await Promise.race([esperar(TEMPO_POR_ETAPA), pedido.catch(() => {})]);
    if (!terminou) marcarEtapa(++atual, etapas.length);
  }
  const resultado = await pedido; // se der erro, ele sobe para quem chamou
  for (atual += 1; atual <= etapas.length; atual += 1) {
    marcarEtapa(atual, etapas.length);
    await esperar(160);
  }
  await esperar(250); // um instante com tudo ✓ antes de trocar de tela
  return resultado;
}

function mostrarErro(mensagem) {
  $("#erro-mensagem").textContent = mensagem;
  mostrar("tela-erro");
}

// ---------- diagnóstico ----------
function mostrarDiagnostico(dados) {
  problemasAtuais = dados.problemas;
  filtroAtual = "todos";

  $("#diag-titulo").textContent = `Diagnóstico de ${dados.arquivo}`;
  $("#diag-meta").textContent =
    `Cabeçalho encontrado na linha ${dados.linha_cabecalho} · ${dados.total_linhas} linhas · ${dados.colunas.length} colunas`;

  const total = problemasAtuais.length;
  $("#resumo-total").textContent = total;
  $("#resumo-total-rotulo").textContent = total === 1 ? "problema" : "problemas";
  const status = $("#resumo-status");
  const temAlta = problemasAtuais.some((p) => p.gravidade === "alta");
  status.className = "status " + (total === 0 ? "ok" : temAlta ? "grave" : "atencao");
  status.textContent = total === 0 ? "Planilha saudável" : temAlta ? "Precisa de tratamento" : "Pequenos ajustes";

  preencherContagens("#resumo-gravidade", GRAVIDADES.map((g) => [g.chave, contar("gravidade", g.chave)]), true);
  preencherContagens("#resumo-dimensao", DIMENSOES.map((d) => [d, contar("dimensao", d)]), false);
  montarFiltros();
  desenharLista();
  mostrar("tela-diagnostico");
}

function contar(campo, valor) {
  return problemasAtuais.filter((p) => p[campo] === valor).length;
}

function preencherContagens(seletor, pares, comBadge) {
  const lista = $(seletor);
  lista.replaceChildren();
  const maior = Math.max(1, ...pares.map(([, n]) => n));
  for (const [chave, n] of pares) {
    const item = document.createElement("li");
    if (comBadge) item.append(criarBadge(chave));
    else {
      const nome = elemento("span", "nome", NOMES_DIMENSAO[chave] || chave);
      const barra = elemento("span", "barra");
      const preenchido = document.createElement("span");
      preenchido.style.width = `${(n / maior) * 100}%`;
      barra.append(preenchido);
      item.append(nome, barra);
    }
    item.append(elemento("span", "numero", String(n)));
    lista.append(item);
  }
}

function montarFiltros() {
  const filtros = $("#filtros");
  filtros.replaceChildren();
  const opcoes = [["todos", `Todos · ${problemasAtuais.length}`],
    ...GRAVIDADES.map((g) => [g.chave, `${g.rotulo} · ${contar("gravidade", g.chave)}`])];
  for (const [chave, texto] of opcoes) {
    const botao = elemento("button", "filtro", texto);
    botao.type = "button";
    botao.setAttribute("aria-pressed", String(chave === filtroAtual));
    botao.addEventListener("click", () => { filtroAtual = chave; montarFiltros(); desenharLista(); });
    filtros.append(botao);
  }
}

function desenharLista() {
  const lista = $("#lista-problemas");
  lista.replaceChildren();
  if (problemasAtuais.length === 0) {
    lista.append(elemento("div", "cartao vazio", "Nenhum problema encontrado. Essa planilha está saudável! 🎉"));
    return;
  }
  for (const g of GRAVIDADES) {
    if (filtroAtual !== "todos" && filtroAtual !== g.chave) continue;
    const doGrupo = problemasAtuais.filter((p) => p.gravidade === g.chave);
    if (doGrupo.length === 0) continue;
    lista.append(elemento("h3", "grupo-titulo", `${g.grupo} · ${doGrupo.length}`));
    for (const p of doGrupo) lista.append(criarCartao(p));
  }
}

// ---------- tratamento ----------
// Checkbox desmarcado NÃO vai no formulário. Se o formulário fosse enviado direto,
// a API usaria o padrão (true) e desmarcar não teria efeito. Por isso cada opção
// é enviada explicitamente como "true" ou "false".
function lerOpcoes() {
  const opcoes = {};
  for (const caixa of document.querySelectorAll("#form-tratamento input[type=checkbox]")) {
    opcoes[caixa.name] = caixa.checked ? "true" : "false";
  }
  return opcoes;
}

function corpoDoEnvio() {
  const corpo = new FormData();
  corpo.append("arquivo", arquivoAtual);
  for (const [nome, valor] of Object.entries(opcoesAtuais)) corpo.append(nome, valor);
  return corpo;
}

async function tratar() {
  opcoesAtuais = lerOpcoes();
  mostrarCarregando("Tratando sua planilha…");
  try {
    mostrarResultado(await comEtapas(ETAPAS_TRATAMENTO, () => pedir(ROTA_TRATAMENTO, corpoDoEnvio())));
  } catch (erro) {
    mostrarErro(mensagemDeErro(erro));
  }
}

async function baixar(botao) {
  const formato = botao.dataset.formato;
  const textoOriginal = botao.textContent;
  botao.disabled = true;
  botao.textContent = "Preparando…";
  try {
    const resposta = await fetch(`${ROTA_DOWNLOAD}?formato=${formato}`, { method: "POST", body: corpoDoEnvio() });
    if (!resposta.ok) throw new Error();
    const nome = /filename="([^"]+)"/.exec(resposta.headers.get("content-disposition") || "");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resposta.blob());
    link.download = nome ? nome[1] : `planilha_tratada.${formato}`;
    link.click();
    URL.revokeObjectURL(link.href);
  } catch {
    alert("Não foi possível baixar o arquivo. Tente de novo.");
  } finally {
    botao.disabled = false;
    botao.textContent = textoOriginal;
  }
}

// ---------- resultado ----------
function formatar(valor, unidade) {
  if (valor === null || valor === undefined) return "—";
  if (unidade === "R$") return MOEDA.format(valor);
  if (unidade === "R$/kg") return `${MOEDA.format(valor)}/kg`;
  if (unidade === "%") return `${NUMERO.format(valor)}%`;
  return unidade ? `${NUMERO.format(valor)} ${unidade}` : NUMERO.format(valor);
}

function mostrarResultado(dados) {
  $("#res-titulo").textContent = `Resultado de ${dados.arquivo}`;
  const partes = [`${dados.linhas_antes} linhas → ${dados.linhas_depois} linhas`,
    `${dados.total_alteracoes} ${dados.total_alteracoes === 1 ? "alteração" : "alterações"}`];
  $("#res-meta").textContent = partes.join(" · ");

  desenharArea(dados.area);
  const fora = dados.linhas_fora_dos_indicadores || 0;
  const aviso = $("#res-aviso-impossiveis");
  aviso.hidden = fora === 0;
  aviso.textContent = fora === 1
    ? "1 linha com dados impossíveis (como uma entrega antes do pedido) ficou fora dos indicadores. Ela aparece no diagnóstico."
    : `${fora} linhas com dados impossíveis (como uma entrega antes do pedido) ficaram fora dos indicadores. Elas aparecem no diagnóstico.`;
  desenharKpis(dados.indicadores);
  desenharSugestoes(dados.sugestoes);
  desenharAlteracoes(dados);
  resultadoAtual = dados;
  trocarVisao(visaoAtual); // a escolha (relatório ou dashboard) vale para o próximo resultado também
  mostrar("tela-resultado");
}

function desenharArea(area) {
  const caixa = $("#res-area");
  caixa.replaceChildren();
  if (!area) {
    caixa.append(elemento("h2", null, "Não reconhecemos a área desta planilha"),
      elemento("p", "suave", "Mostrando os indicadores gerais. Hoje o Doctor Excel reconhece planilhas de logística, vendas, financeiro, estoque e compras, e RH."));
    return;
  }
  const topo = elemento("div", "area-topo");
  const classe = { "média": "media", baixa: "baixa" }[area.confianca] || "";
  topo.append(elemento("h2", null, `Planilha de ${area.nome}`),
    elemento("span", `confianca ${classe}`, `confiança ${area.confianca}`));
  const evidencias = elemento("div", "evidencias");
  for (const e of area.evidencias) evidencias.append(elemento("span", "chip", `${mostrarEspacos(e.coluna)} → ${e.papel}`));
  caixa.append(topo, elemento("p", "suave", "Reconhecida pelas colunas:"), evidencias);
}

function desenharKpis(indicadores) {
  const kpis = $("#res-kpis");
  const detalhes = $("#res-detalhes");
  kpis.replaceChildren();
  detalhes.replaceChildren();
  for (const i of indicadores) {
    if (i.detalhe.length) detalhes.append(criarDetalhe(i));
    else kpis.append(criarKpi(i));
  }
}

function comoECalculado(i) {
  const bloco = document.createElement("details");
  bloco.append(elemento("summary", null, "Como é calculado"),
    elemento("p", "formula mono", i.formula));
  if (i.colunas.length) bloco.append(elemento("p", "suave", `Colunas usadas: ${i.colunas.map(mostrarEspacos).join(", ")}`));
  return bloco;
}

function criarKpi(i) {
  const cartao = elemento("article", "kpi");
  const topo = elemento("div", "kpi-topo");
  topo.append(elemento("p", "rotulo", i.nome), elemento("span", "chip", i.area));
  cartao.append(topo, elemento("p", "kpi-valor", formatar(i.valor, i.unidade)),
    elemento("p", "suave", i.o_que_mede), comoECalculado(i));
  return cartao;
}

function criarDetalhe(i) {
  const cartao = elemento("article", "cartao detalhe");
  const topo = elemento("div", "kpi-topo");
  topo.append(elemento("h3", null, i.nome), elemento("span", "chip", i.area));
  const lista = elemento("ul", "lista-contagem lista-detalhe");
  const maior = Math.max(...i.detalhe.map((d) => Math.abs(d.valor)), 1);
  for (const d of i.detalhe) {
    const item = document.createElement("li");
    const nome = elemento("span", "nome", d.rotulo);
    nome.title = d.rotulo;
    const barra = elemento("span", "barra");
    const preenchido = document.createElement("span");
    preenchido.style.width = `${(Math.abs(d.valor) / maior) * 100}%`;
    barra.append(preenchido);
    item.append(nome, barra, elemento("span", "numero", formatar(d.valor, i.unidade)));
    lista.append(item);
  }
  cartao.append(topo, elemento("p", "suave", i.o_que_mede), lista, comoECalculado(i));
  return cartao;
}

function desenharSugestoes(sugestoes) {
  $("#bloco-sugestoes").hidden = sugestoes.length === 0;
  const caixa = $("#res-sugestoes");
  caixa.replaceChildren();
  for (const s of sugestoes) {
    const cartao = elemento("article", "sugestao");
    const falta = elemento("p", "falta");
    falta.append(elemento("strong", null, s.faltam.length === 1 ? "Falta a coluna: " : "Faltam as colunas: "),
      s.faltam.join(", "));
    cartao.append(elemento("h3", null, s.nome), elemento("p", "suave", s.o_que_mede), falta);
    caixa.append(cartao);
  }
}

function desenharAlteracoes(dados) {
  const resumo = $("#res-resumo-alteracoes");
  resumo.replaceChildren();
  if (dados.total_alteracoes === 0) resumo.append(elemento("li", "suave", "Nenhuma alteração: a planilha já estava em ordem."));
  for (const m of dados.resumo_alteracoes) {
    const item = document.createElement("li");
    item.append(elemento("span", "nome", m.motivo), elemento("span", "numero", String(m.quantidade)));
    resumo.append(item);
  }
  const mostradas = dados.alteracoes.length;
  $("#res-aviso-alteracoes").textContent = mostradas < dados.total_alteracoes
    ? `Mostrando as primeiras ${mostradas} de ${dados.total_alteracoes}. A lista completa está na aba "Alterações" do Excel tratado.`
    : `${mostradas} ${mostradas === 1 ? "alteração" : "alterações"}. Elas também vêm na aba "Alterações" do Excel tratado.`;
  const corpo = $("#res-alteracoes");
  corpo.replaceChildren();
  for (const a of dados.alteracoes) {
    const linha = document.createElement("tr");
    linha.append(elemento("td", "mono", a.linha === null ? "cabeçalho" : String(a.linha)),
      elemento("td", null, a.coluna === null ? "linha inteira" : mostrarEspacos(a.coluna)),
      elemento("td", "mono", a.antes === null ? "(vazio)" : mostrarEspacos(a.antes)),
      elemento("td", "mono", a.depois === null ? "(vazio)" : a.depois),
      elemento("td", null, a.motivo));
    corpo.append(linha);
  }
}

// ---------- componentes ----------
// Atenção à segurança: nome de arquivo e nome de coluna vêm da planilha do usuário.
// Por isso o texto entra sempre com textContent, nunca com innerHTML. Assim, uma
// coluna chamada "<script>..." aparece como texto e não é executada (evita XSS).
function elemento(tag, classe, texto) {
  const el = document.createElement(tag);
  if (classe) el.className = classe;
  if (texto !== undefined) el.textContent = texto;
  return el;
}

// "Valor (R$) " e "Valor (R$)" parecem iguais na tela. Trocar os espaços das pontas
// por "·" mostra a diferença (a mesma regra que a API usa nas descrições).
function mostrarEspacos(texto) {
  const inicio = texto.length - texto.trimStart().length;
  const fim = texto.length - texto.trimEnd().length;
  return "·".repeat(inicio) + texto.trim() + "·".repeat(fim);
}

function criarBadge(gravidade) {
  const g = GRAVIDADES.find((x) => x.chave === gravidade);
  const badge = elemento("span", `badge badge-${gravidade}`);
  badge.innerHTML = ICONES[gravidade]; // ícone fixo do código, não vem do usuário
  badge.append(g ? g.rotulo : gravidade);
  return badge;
}

function criarCartao(p) {
  const cartao = elemento("article", "problema");
  const topo = elemento("div", "problema-topo");
  topo.append(criarBadge(p.gravidade), elemento("span", "chip", NOMES_DIMENSAO[p.dimensao] || p.dimensao));
  cartao.append(topo, elemento("h3", null, TITULOS[p.codigo] || p.codigo), elemento("p", "suave", p.descricao));

  const partes = [];
  if (p.coluna) partes.push(mostrarEspacos(p.coluna));
  if (p.linhas.length) partes.push(`${p.linhas.length === 1 ? "linha" : "linhas"} ${p.linhas.join(", ")}`);
  if (partes.length) {
    const local = elemento("p", "problema-local mono");
    local.innerHTML = ICONES.planilha;
    local.append(partes.join(" · "));
    cartao.append(local);
  }
  return cartao;
}

// ---------- conta (opcional) ----------
// A sessão vive num cookie HttpOnly: o JavaScript não lê o cookie, só pergunta ao
// servidor quem entrou. Assim, um XSS não consegue roubar a sessão.
const CHAVE_SEM_CONTA = "doctor-excel:sem-conta";
let modoEntrada = "entrar";

async function pedirJson(metodo, rota, corpo) {
  const resposta = await fetch(rota, {
    method: metodo,
    headers: corpo ? { "Content-Type": "application/json" } : {},
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    // Erros de validação do FastAPI vêm como lista; os nossos, como texto.
    const mensagem = typeof dados.detail === "string" ? dados.detail : "Confira o e-mail e a senha.";
    throw new ErroDoServidor(mensagem);
  }
  return dados;
}

let contaAtual = null; // { email, confirmado } ou null

function definirConta(conta) {
  contaAtual = conta;
  const email = conta ? conta.email : null;
  $("#conta-logada").hidden = !email;
  $("#conta-entrar").hidden = Boolean(email) || telaAtual() === "tela-entrada";
  $("#conta-email").textContent = email || "";
  $(".conta-avatar").dataset.inicial = email ? email[0] : "";
  if (conta && !conta.confirmado) {
    avisar(`Confirme seu e-mail: mandamos um link para ${email}. Até confirmar, o histórico não é guardado.`,
      { reenviar: true });
  } else if ($("#aviso-conta").dataset.tipo === "confirmar") {
    fecharAviso();
  }
}

// ---------- avisos no topo ----------
// textContent, nunca innerHTML: o e-mail digitado aparece aqui.
function avisar(texto, { reenviar = false, sucesso = false } = {}) {
  const aviso = $("#aviso-conta");
  $("#aviso-conta-texto").textContent = texto;
  $("[data-acao='reenviar']").hidden = !reenviar;
  aviso.dataset.tipo = reenviar ? "confirmar" : "";
  aviso.classList.toggle("sucesso", sucesso);
  aviso.hidden = false;
}

function fecharAviso() {
  $("#aviso-conta").hidden = true;
  $("#aviso-conta").dataset.tipo = "";
}

async function reenviarConfirmacao(botao) {
  botao.disabled = true;
  try {
    await pedirJson("POST", "/contas/confirmacao");
    avisar(`Mandamos um link novo para ${contaAtual.email}. Confira também a caixa de spam.`,
      { reenviar: true });
  } catch (erro) {
    avisar(mensagemDeErro(erro), { reenviar: true });
  } finally {
    botao.disabled = false;
  }
}

// Volta do link do e-mail: /?confirmacao=ok ou /?confirmacao=invalida
function lerVoltaDoLink() {
  const resultado = new URLSearchParams(window.location.search).get("confirmacao");
  if (!resultado) return null;
  history.replaceState(null, "", "/"); // tira o parâmetro do endereço
  return resultado;
}

function lembrarSemConta(sim) {
  // sessionStorage: vale só nesta aba. Pode falhar (modo privado, bloqueio): sem problema.
  try {
    if (sim) sessionStorage.setItem(CHAVE_SEM_CONTA, "1");
    else sessionStorage.removeItem(CHAVE_SEM_CONTA);
  } catch { /* segue sem lembrar */ }
}

function escolheuSemConta() {
  try { return sessionStorage.getItem(CHAVE_SEM_CONTA) === "1"; } catch { return false; }
}

async function verificarSessao() {
  if (lerLinkDeRedefinicao()) {
    contaAtual = null;
    abrirTelaDeRedefinir();
    return;
  }
  const voltaDoLink = lerVoltaDoLink();
  try {
    const conta = await pedirJson("GET", "/sessao");
    exibir("tela-envio");
    definirConta(conta);
  } catch {
    exibir(escolheuSemConta() ? "tela-envio" : "tela-entrada");
    definirConta(null);
  }
  if (window.location.hash === "#historico") abrirHistorico();
  if (voltaDoLink === "ok") {
    avisar("Conta ativada! Você já entrou, e a partir de agora suas planilhas entram no histórico.", { sucesso: true });
  } else if (voltaDoLink === "invalida") {
    avisar("Esse link é inválido ou já venceu. Entre na sua conta e peça outro.");
  }
}

function trocarModo(modo) {
  modoEntrada = modo;
  const criando = modo === "criar";
  for (const botao of document.querySelectorAll("[data-modo]")) {
    botao.setAttribute("aria-pressed", String(botao.dataset.modo === modo));
  }
  // "new-password" faz o gerenciador de senhas sugerir uma senha forte ao criar a conta.
  $("#entrada-senha").autocomplete = criando ? "new-password" : "current-password";
  $("#entrada-dica").hidden = !criando;
  $("#entrada-aceite-caixa").hidden = !criando;
  $("[data-acao='esqueci-senha']").hidden = criando;
  $("#entrada-enviar").textContent = criando ? "Criar conta" : "Entrar";
  mostrarErroDeEntrada(null);
}

function mostrarErroDeEntrada(mensagem) {
  const caixa = $("#entrada-erro");
  caixa.hidden = !mensagem;
  caixa.textContent = mensagem || "";
}

function conferirFormulario(email, senha) {
  if (!email || !$("#entrada-email").checkValidity()) return "Digite um e-mail válido.";
  if (!senha) return "Digite a senha.";
  if (modoEntrada === "criar" && senha.length < 8) return "A senha precisa ter pelo menos 8 caracteres.";
  if (modoEntrada === "criar" && !$("#entrada-aceite").checked) {
    return "Para criar a conta, aceite os Termos de uso e a Política de privacidade.";
  }
  return null;
}

async function entrar() {
  const email = $("#entrada-email").value.trim();
  const senha = $("#entrada-senha").value;
  const problema = conferirFormulario(email, senha);
  if (problema) return mostrarErroDeEntrada(problema);

  const botao = $("#entrada-enviar");
  botao.disabled = true;
  botao.textContent = modoEntrada === "criar" ? "Criando conta…" : "Entrando…";
  try {
    if (modoEntrada === "criar") {
      // O cadastro não entra na conta: a resposta é sempre a mesma, para não revelar
      // quem já tem conta. Quem entra é quem abre o link que vai por e-mail.
      await pedirJson("POST", "/contas", { email, senha, aceite_termos: $("#entrada-aceite").checked });
      $("#form-entrada").reset();
      trocarModo("entrar");
      $("#entrada-email").value = email;
      avisar(`Pronto! Mandamos um e-mail para ${email}. Abra o link para ativar a conta e entrar (confira também o spam).`, { sucesso: true });
      return;
    }
    const dados = await pedirJson("POST", "/sessao", { email, senha });
    $("#form-entrada").reset();
    mostrarErroDeEntrada(null);
    lembrarSemConta(false);
    historicoDeTelas.length = 0; // depois de entrar, voltar para o login não faz sentido
    exibir("tela-envio");
    definirConta(dados);
  } catch (erro) {
    mostrarErroDeEntrada(mensagemDeErro(erro));
    $("#entrada-senha").select();
  } finally {
    botao.disabled = false;
    botao.textContent = modoEntrada === "criar" ? "Criar conta" : "Entrar";  // o modo pode ter mudado
  }
}

function continuarSemConta() {
  lembrarSemConta(true);
  mostrar("tela-envio");
  definirConta(null);
}

function irParaEntrada() {
  mostrar("tela-entrada");
  definirConta(null);
  $("#entrada-email").focus();
}

async function sair() {
  try { await pedirJson("DELETE", "/sessao"); } catch { /* o cookie expira sozinho */ }
  fecharAviso();
  lembrarSemConta(false);
  historicoDeTelas.length = 0;
  trocarModo("entrar");
  exibir("tela-entrada");
  definirConta(null);
}

function alternarSenhaVisivel(botao) {
  const campo = document.getElementById(botao.dataset.campo || "entrada-senha");
  const mostrando = campo.type === "text";
  campo.type = mostrando ? "password" : "text";
  botao.textContent = mostrando ? "Mostrar" : "Ocultar";
  botao.setAttribute("aria-pressed", String(!mostrando));
}

// ---------- esqueci minha senha ----------
// O token do link vem depois do "#" (/#redefinir=...): essa parte do endereço nunca é
// enviada ao servidor, então não aparece em nenhum log. Ele fica só numa variável.
let tokenDeRedefinicao = null;

function lerLinkDeRedefinicao() {
  const achado = window.location.hash.match(/^#redefinir=([\w-]+)$/);
  if (!achado) return false;
  tokenDeRedefinicao = achado[1];
  history.replaceState(null, "", "/"); // tira o token do endereço (e do histórico)
  return true;
}

function abrirTelaDeRedefinir() {
  historicoDeTelas.length = 0;
  exibir("tela-redefinir");
  definirConta(contaAtual);
  $("#redefinir-erro").hidden = true;
  $("#redefinir-senha").focus();
}

function abrirEsqueci() {
  $("#form-esqueci").reset();
  $("#esqueci-email").value = $("#entrada-email").value.trim();
  $("#esqueci-erro").hidden = true;
  $("#esqueci-resultado").hidden = true;
  mostrar("tela-esqueci");
  $("#esqueci-email").focus();
}

async function pedirLinkDeRedefinicao() {
  const email = $("#esqueci-email").value.trim();
  const erro = $("#esqueci-erro");
  const resultado = $("#esqueci-resultado");
  erro.hidden = true;
  resultado.hidden = true;
  if (!email || !$("#esqueci-email").checkValidity()) {
    erro.textContent = "Digite um e-mail válido.";
    erro.hidden = false;
    return;
  }
  try {
    const dados = await pedirJson("POST", "/senha/esqueci", { email });
    resultado.textContent = `${dados.detail} Confira também a caixa de spam.`;
    resultado.hidden = false;
  } catch (falha) {
    erro.textContent = mensagemDeErro(falha);
    erro.hidden = false;
  }
}

async function salvarSenhaNova() {
  const senha = $("#redefinir-senha").value;
  const erro = $("#redefinir-erro");
  erro.hidden = true;
  if (senha.length < 8) {
    erro.textContent = "A senha precisa ter pelo menos 8 caracteres.";
    erro.hidden = false;
    return;
  }
  try {
    const conta = await pedirJson("POST", "/senha/redefinir", { token: tokenDeRedefinicao, senha });
    tokenDeRedefinicao = null;
    $("#form-redefinir").reset();
    lembrarSemConta(false);
    historicoDeTelas.length = 0;
    exibir("tela-envio");
    definirConta(conta);
    avisar("Senha alterada. Por segurança, todas as outras sessões da conta foram encerradas.",
      { sucesso: true });
  } catch (falha) {
    erro.textContent = mensagemDeErro(falha);
    erro.hidden = false;
  }
}

// ---------- minha conta (LGPD) ----------
function abrirConta() {
  if (!contaAtual) return irParaEntrada();
  $("#conta-tela-email").textContent = contaAtual.email;
  $("#conta-tela-status").textContent = contaAtual.confirmado ? "e-mail confirmado" : "e-mail ainda não confirmado";
  $("#form-excluir").reset();
  $("#excluir-erro").hidden = true;
  mostrar("tela-conta");
}

async function baixarMeusDados(botao) {
  botao.disabled = true;
  try {
    const resposta = await fetch("/contas/eu/dados");
    if (!resposta.ok) throw new ErroDoServidor("Não foi possível gerar o arquivo. Entre de novo e tente outra vez.");
    const url = URL.createObjectURL(await resposta.blob());
    const link = Object.assign(document.createElement("a"), { href: url, download: "meus-dados-doctor-excel.json" });
    link.click();
    URL.revokeObjectURL(url);
  } catch (erro) {
    avisar(mensagemDeErro(erro));
  } finally {
    botao.disabled = false;
  }
}

async function excluirMinhaConta() {
  const senha = $("#excluir-senha").value;
  const erro = $("#excluir-erro");
  if (!senha) {
    erro.textContent = "Digite a sua senha para confirmar.";
    erro.hidden = false;
    return;
  }
  try {
    await pedirJson("DELETE", "/contas/eu", { senha });
    lembrarSemConta(false);
    historicoDeTelas.length = 0;
    trocarModo("entrar");
    exibir("tela-entrada");
    definirConta(null);
    avisar("Sua conta foi excluída, junto com o histórico. Obrigado por ter usado o Doctor Excel.", { sucesso: true });
  } catch (falha) {
    erro.textContent = mensagemDeErro(falha);
    erro.hidden = false;
  }
}

// ---------- histórico ----------
const DATA_E_HORA = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

function marcarNavegacao(idTela) {
  const ativo = idTela === "tela-historico" ? "ir-historico" : "ir-diagnosticar";
  for (const link of document.querySelectorAll(".topo nav a")) {
    if (link.dataset.acao === ativo) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

function estadoDoHistorico(mensagem, acao) {
  $("#historico-lista").replaceChildren();
  $("[data-acao='apagar-historico']").hidden = true;
  $("#historico-estado").hidden = false;
  $("#historico-mensagem").textContent = mensagem;
  const botao = $("#historico-acao");
  botao.hidden = !acao;
  if (acao) {
    botao.textContent = acao.texto;
    botao.dataset.acao = acao.acao;
  }
}

async function abrirHistorico() {
  mostrar("tela-historico");
  if (!contaAtual) {
    return estadoDoHistorico("Entre na sua conta para guardar e ver o histórico das suas planilhas.",
      { texto: "Entrar", acao: "ir-entrar" });
  }
  if (!contaAtual.confirmado) {
    return estadoDoHistorico(`Confirme seu e-mail para começar o histórico. O link foi para ${contaAtual.email}.`,
      { texto: "Reenviar link", acao: "reenviar" });
  }
  try {
    desenharHistorico(await pedirJson("GET", "/historico"));
  } catch (erro) {
    estadoDoHistorico(mensagemDeErro(erro));
  }
}

function desenharHistorico(itens) {
  if (itens.length === 0) {
    return estadoDoHistorico("Nenhuma planilha ainda. As próximas que você enviar aparecem aqui.",
      { texto: "Enviar uma planilha", acao: "recomecar" });
  }
  $("#historico-estado").hidden = true;
  $("[data-acao='apagar-historico']").hidden = false;
  $("#historico-lista").replaceChildren(...itens.map(criarItemDoHistorico));
}

function criarItemDoHistorico(item) {
  // Tudo com textContent (dentro de elemento()): o nome do arquivo vem de quem enviou.
  const li = elemento("li", "cartao item-historico");
  const topo = elemento("div", "item-topo");
  const titulo = elemento("div", "item-titulo");
  titulo.append(elemento("span", "mono item-arquivo", item.arquivo || "(sem nome)"),
    elemento("span", `tipo tipo-${item.tipo}`, item.tipo === "tratamento" ? "Tratamento" : "Diagnóstico"));
  const apagar = elemento("button", "link-botao apagar-item", "Apagar");
  apagar.type = "button";
  apagar.dataset.acao = "apagar-item";
  apagar.dataset.id = String(item.id);
  apagar.setAttribute("aria-label", `Apagar ${item.arquivo} do histórico`);
  topo.append(titulo, apagar);

  const fatos = elemento("p", "suave");
  const linhas = item.linhas_depois == null
    ? `${NUMERO.format(item.linhas)} linhas`
    : `${NUMERO.format(item.linhas)} → ${NUMERO.format(item.linhas_depois)} linhas`;
  const partes = [DATA_E_HORA.format(new Date(item.criado_em)), linhas];
  if (item.area) partes.push(`planilha de ${item.area}`);
  if (item.total_alteracoes != null) partes.push(`${NUMERO.format(item.total_alteracoes)} alterações`);
  fatos.textContent = partes.join(" · ");

  const problemas = elemento("div", "item-problemas");
  const total = Object.values(item.problemas).reduce((a, b) => a + b, 0);
  if (total === 0) problemas.append(elemento("span", "chip", "nenhum problema"));
  for (const g of GRAVIDADES) {
    const n = item.problemas[g.chave] || 0;
    if (n) problemas.append(elemento("span", `contagem contagem-${g.chave}`, `${n} ${g.rotulo.toLowerCase()}`));
  }

  li.append(topo, fatos, problemas);
  // Indicadores que só têm detalhamento (por mês, por cliente) não têm um valor único.
  const comValor = item.indicadores.filter((i) => i.valor !== null && i.valor !== undefined);
  if (comValor.length) {
    const kpis = elemento("dl", "item-kpis");
    for (const i of comValor.slice(0, 4)) {
      const par = elemento("div");
      par.append(elemento("dt", null, i.nome), elemento("dd", null, formatar(i.valor, i.unidade)));
      kpis.append(par);
    }
    li.append(kpis);
  }
  return li;
}

async function apagarDoHistorico(botao) {
  // Dois cliques: o primeiro troca o texto para "Confirmar", o segundo apaga.
  if (botao.dataset.confirmando !== "1") {
    botao.dataset.confirmando = "1";
    botao.textContent = "Confirmar";
    setTimeout(() => { botao.dataset.confirmando = ""; botao.textContent = "Apagar"; }, 4000);
    return;
  }
  try {
    await pedirJson("DELETE", `/historico/${encodeURIComponent(botao.dataset.id)}`);
    desenharHistorico(await pedirJson("GET", "/historico"));
  } catch (erro) {
    avisar(mensagemDeErro(erro));
  }
}

async function apagarHistorico(botao) {
  if (botao.dataset.confirmando !== "1") {
    botao.dataset.confirmando = "1";
    botao.textContent = "Clique de novo para apagar tudo";
    setTimeout(() => { botao.dataset.confirmando = ""; botao.textContent = "Apagar todo o histórico"; }, 4000);
    return;
  }
  botao.dataset.confirmando = "";
  botao.textContent = "Apagar todo o histórico";
  try {
    await pedirJson("DELETE", "/historico");
    desenharHistorico([]);
  } catch (erro) {
    avisar(mensagemDeErro(erro));
  }
}

// ---------- dashboard ----------
// Gráficos feitos à mão, em HTML: nenhuma biblioteca externa (a CSP bloquearia, e os
// dados da planilha não saem do site). Todo texto entra com textContent: rótulos como
// nome de cliente e de produto vêm da planilha de quem enviou.
const MOEDA_CURTA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", notation: "compact", maximumFractionDigits: 1 });
const NUMERO_CURTO = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const E_MES = /^(\d{2})\/(\d{4})$/;
let resultadoAtual = null;
let visaoAtual = "relatorio";

// Valor curto para cartões e rótulos de barra; o valor completo vai na dica e na tabela.
function formatarCurto(valor, unidade) {
  if (valor === null || valor === undefined) return "—";
  if (Math.abs(valor) < 100000) return formatar(valor, unidade);
  if (unidade === "R$") return MOEDA_CURTA.format(valor);
  return unidade ? `${NUMERO_CURTO.format(valor)} ${unidade}` : NUMERO_CURTO.format(valor);
}

function rotuloDoMes(rotulo) {
  const [, mes, ano] = rotulo.match(E_MES);
  return `${MESES[Number(mes) - 1]}/${ano.slice(2)}`;
}

function trocarVisao(visao) {
  visaoAtual = visao;
  for (const botao of document.querySelectorAll("[data-visao]")) {
    botao.setAttribute("aria-pressed", String(botao.dataset.visao === visao));
  }
  $("#res-relatorio").hidden = visao !== "relatorio";
  $("#res-dashboard").hidden = visao !== "dashboard";
  esconderDica();
  if (visao === "dashboard" && resultadoAtual) desenharDashboard(resultadoAtual);
}

function desenharDashboard(dados) {
  const painel = $("#res-dashboard");
  painel.replaceChildren();

  const comValor = dados.indicadores.filter((i) => i.valor !== null && i.valor !== undefined);
  if (comValor.length) {
    const cartoes = elemento("div", "dash-cartoes");
    for (const i of comValor) cartoes.append(criarCartaoDeIndicador(i));
    painel.append(cartoes);
  }
  painel.append(criarQualidade(dados));

  // Indicadores com o mesmo detalhamento (ex.: "por Nome" e "por Cliente" da mesma
  // coluna) viram um gráfico só.
  const vistos = new Set();
  const graficos = elemento("div", "dash-graficos");
  for (const i of dados.indicadores) {
    if (!i.detalhe.length) continue;
    const chave = JSON.stringify(i.detalhe);
    if (vistos.has(chave)) continue;
    vistos.add(chave);
    graficos.append(criarGrafico(i));
  }
  if (graficos.children.length) {
    painel.append(graficos);
  } else {
    painel.append(elemento("p", "suave", "Esta planilha não tem colunas de data ou de categoria para montar gráficos. Os números acima valem para ela inteira."));
  }
}

function criarCartaoDeIndicador(i) {
  const cartao = elemento("div", "cartao dash-cartao");
  const valor = elemento("p", "dash-valor", formatarCurto(i.valor, i.unidade));
  valor.title = formatar(i.valor, i.unidade);
  cartao.append(elemento("p", "dash-rotulo", i.nome), valor);
  cartao.title = i.o_que_mede;
  return cartao;
}

function criarQualidade(dados) {
  const cartao = elemento("section", "cartao dash-qualidade");
  const titulo = elemento("h3", null, "Qualidade dos dados");
  const contagem = { alta: 0, media: 0, baixa: 0 };
  for (const p of problemasAtuais) contagem[p.gravidade] = (contagem[p.gravidade] || 0) + 1;
  const total = contagem.alta + contagem.media + contagem.baixa;
  const resumo = elemento("p", "suave",
    `${NUMERO.format(dados.linhas_antes)} → ${NUMERO.format(dados.linhas_depois)} linhas · ` +
    `${NUMERO.format(dados.total_alteracoes)} alterações · ${total} ${total === 1 ? "problema encontrado" : "problemas encontrados"}`);
  cartao.append(titulo, resumo);
  if (!total) {
    cartao.append(elemento("p", "suave", "Nenhum problema encontrado no diagnóstico."));
    return cartao;
  }

  // Barra segmentada: um todo (os problemas) dividido por gravidade.
  const barra = elemento("div", "dash-segmentos");
  barra.setAttribute("role", "img");
  barra.setAttribute("aria-label", "Problemas por gravidade: " +
    GRAVIDADES.map((g) => `${contagem[g.chave]} de gravidade ${g.rotulo.toLowerCase()}`).join(", "));
  const legenda = elemento("ul", "dash-legenda");
  for (const g of GRAVIDADES) {
    const n = contagem[g.chave];
    const item = elemento("li");
    item.append(elemento("span", `dash-amostra segmento-${g.chave}`), elemento("span", null, `${g.rotulo}: ${n}`));
    legenda.append(item);
    if (!n) continue;
    const parte = elemento("span", `dash-segmento segmento-${g.chave}`);
    parte.style.flexGrow = String(n);
    const porcento = Math.round((n / total) * 100);
    if (porcento >= 12) parte.append(elemento("span", "dash-segmento-texto", `${porcento}%`));
    ligarDica(parte, `${n} (${porcento}%)`, `Gravidade ${g.rotulo.toLowerCase()}`);
    barra.append(parte);
  }
  cartao.append(barra, legenda);
  return cartao;
}

function criarGrafico(i) {
  const cartao = elemento("section", "cartao dash-grafico");
  cartao.append(elemento("h3", null, i.nome), elemento("p", "suave", i.o_que_mede));
  const porMes = i.detalhe.every((d) => E_MES.test(String(d.rotulo)));
  cartao.append(porMes ? criarColunas(i) : criarBarras(i), criarTabela(i, porMes));
  return cartao;
}

// Ranking: barras horizontais, do maior para o menor (a ordem que a API já manda).
function criarBarras(i) {
  const lista = elemento("div", "dash-barras");
  lista.setAttribute("role", "list");
  const maximo = i.unidade === "%" ? 100 : Math.max(...i.detalhe.map((d) => d.valor), 0);
  for (const { rotulo, valor } of i.detalhe) {
    const linha = elemento("div", "dash-barra-linha");
    linha.setAttribute("role", "listitem");
    linha.tabIndex = 0;
    const trilho = elemento("span", "dash-trilho");
    const barra = elemento("span", "dash-barra");
    barra.style.width = `${maximo > 0 ? Math.max(0, (valor / maximo) * 100) : 0}%`;
    trilho.append(barra, elemento("span", "dash-barra-valor", formatarCurto(valor, i.unidade)));
    linha.append(elemento("span", "dash-barra-rotulo", String(rotulo)), trilho);
    linha.setAttribute("aria-label", `${rotulo}: ${formatar(valor, i.unidade)}`);
    ligarDica(linha, formatar(valor, i.unidade), String(rotulo));
    lista.append(linha);
  }
  return lista;
}

// Série por mês: colunas crescendo da mesma linha de base.
function criarColunas(i) {
  const caixa = elemento("div", "dash-colunas");
  caixa.setAttribute("role", "list");
  const maximo = Math.max(...i.detalhe.map((d) => d.valor), 0);
  const indiceDoMaior = i.detalhe.findIndex((d) => d.valor === maximo);
  const poucos = i.detalhe.length <= 6;
  i.detalhe.forEach(({ rotulo, valor }, n) => {
    const coluna = elemento("div", "dash-coluna");
    coluna.setAttribute("role", "listitem");
    coluna.tabIndex = 0;
    const area = elemento("div", "dash-coluna-area");
    // Com muitos meses, só o maior e o último ganham número (o resto fica na dica e na tabela).
    const comNumero = poucos || n === indiceDoMaior || n === i.detalhe.length - 1;
    const numero = elemento("span", "dash-coluna-valor", comNumero ? formatarCurto(valor, i.unidade) : "");
    const barra = elemento("span", "dash-coluna-barra");
    // 20px ficam livres em cima para o número da coluna mais alta.
    const fracao = maximo > 0 ? Math.max(0, valor / maximo) : 0;
    barra.style.height = `calc((100% - 20px) * ${fracao.toFixed(4)})`;
    area.append(numero, barra);
    coluna.append(area, elemento("span", "dash-coluna-rotulo", rotuloDoMes(String(rotulo))));
    coluna.setAttribute("aria-label", `${rotulo}: ${formatar(valor, i.unidade)}`);
    ligarDica(coluna, formatar(valor, i.unidade), String(rotulo));
    caixa.append(coluna);
  });
  return caixa;
}

// A tabela garante que nenhum número dependa do mouse nem da cor.
function criarTabela(i, porMes) {
  const detalhes = elemento("details", "dash-tabela");
  detalhes.append(elemento("summary", null, "Ver tabela"));
  const tabela = elemento("table");
  const cabeca = elemento("tr");
  cabeca.append(elemento("th", null, porMes ? "Mês" : "Item"), elemento("th", "numero-col", "Valor"));
  const thead = elemento("thead");
  thead.append(cabeca);
  const corpo = elemento("tbody");
  for (const { rotulo, valor } of i.detalhe) {
    const linha = elemento("tr");
    linha.append(elemento("td", null, String(rotulo)), elemento("td", "numero-col", formatar(valor, i.unidade)));
    corpo.append(linha);
  }
  tabela.append(thead, corpo);
  detalhes.append(tabela);
  return detalhes;
}

// Uma dica só, para todo o dashboard: o valor em destaque e o rótulo embaixo.
function ligarDica(alvo, valor, rotulo) {
  const mostrarDica = (x, y) => {
    $("#dash-dica-valor").textContent = valor;
    $("#dash-dica-rotulo").textContent = rotulo;
    const dica = $("#dash-dica");
    dica.hidden = false;
    const largura = dica.offsetWidth;
    dica.style.left = `${Math.min(Math.max(8, x - largura / 2), window.innerWidth - largura - 8)}px`;
    dica.style.top = `${Math.max(8, y - dica.offsetHeight - 12)}px`;
  };
  alvo.addEventListener("pointermove", (e) => mostrarDica(e.clientX, e.clientY));
  alvo.addEventListener("pointerleave", esconderDica);
  alvo.addEventListener("focus", () => {
    const caixa = alvo.getBoundingClientRect();
    mostrarDica(caixa.left + caixa.width / 2, caixa.top);
  });
  alvo.addEventListener("blur", esconderDica);
}

function esconderDica() {
  const dica = $("#dash-dica");
  if (dica) dica.hidden = true;
}
// ---------- fim do dashboard ----------

// ---------- privacidade ----------
// O prazo vem da API, para o aviso nunca contradizer a configuração do servidor.
async function mostrarPrazoDeRetencao() {
  try {
    const { retencao_dias: dias } = await (await fetch("/privacidade")).json();
    if (Number.isInteger(dias)) $("#dias-retencao").textContent = String(dias);
  } catch {
    // sem a API, fica o padrão escrito no HTML
  }
}

// ---------- eventos ----------
function iniciar() {
  verificarSessao();
  mostrarPrazoDeRetencao();
  const zona = $("#zona");
  const input = $("#arquivo");
  input.addEventListener("change", () => input.files[0] && enviar(input.files[0]));

  for (const evento of ["dragenter", "dragover"]) {
    zona.addEventListener(evento, (e) => { e.preventDefault(); zona.classList.add("arrastando"); });
  }
  for (const evento of ["dragleave", "drop"]) {
    zona.addEventListener(evento, (e) => { e.preventDefault(); zona.classList.remove("arrastando"); });
  }
  zona.addEventListener("drop", (e) => { const arquivo = e.dataTransfer.files[0]; if (arquivo) enviar(arquivo); });

  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-acao='recomecar']")) recomecar();
    if (e.target.closest("[data-acao='voltar']")) voltar();
    const botaoBaixar = e.target.closest("[data-acao='baixar']");
    if (botaoBaixar) baixar(botaoBaixar);
    const botaoVisao = e.target.closest("[data-visao]");
    if (botaoVisao) trocarVisao(botaoVisao.dataset.visao);
    const botaoModo = e.target.closest("[data-modo]");
    if (botaoModo) trocarModo(botaoModo.dataset.modo);
    if (e.target.closest("[data-acao='sem-conta']")) continuarSemConta();
    if (e.target.closest("[data-acao='ir-entrar']")) irParaEntrada();
    if (e.target.closest("[data-acao='sair']")) sair();
    const botaoReenviar = e.target.closest("[data-acao='reenviar']");
    if (botaoReenviar) reenviarConfirmacao(botaoReenviar);
    if (e.target.closest("[data-acao='fechar-aviso']")) fecharAviso();
    const linkHistorico = e.target.closest("[data-acao='ir-historico']");
    if (linkHistorico) { e.preventDefault(); abrirHistorico(); }
    const linkDiagnosticar = e.target.closest("[data-acao='ir-diagnosticar']");
    if (linkDiagnosticar) { e.preventDefault(); historicoDeTelas.length = 0; mostrar("tela-envio"); }
    const botaoApagarItem = e.target.closest("[data-acao='apagar-item']");
    if (botaoApagarItem) apagarDoHistorico(botaoApagarItem);
    const botaoApagarTudo = e.target.closest("[data-acao='apagar-historico']");
    if (botaoApagarTudo) apagarHistorico(botaoApagarTudo);
    if (e.target.closest("[data-acao='ir-conta']")) abrirConta();
    if (e.target.closest("[data-acao='esqueci-senha']")) abrirEsqueci();
    const botaoDados = e.target.closest("[data-acao='baixar-dados']");
    if (botaoDados) baixarMeusDados(botaoDados);
    const botaoSenha = e.target.closest("[data-acao='mostrar-senha']");
    if (botaoSenha) alternarSenhaVisivel(botaoSenha);
  });
  window.addEventListener("scroll", esconderDica, { passive: true });
  // Com o site já aberto, colar o link do e-mail só muda o "#": a página não recarrega.
  window.addEventListener("hashchange", () => {
    if (lerLinkDeRedefinicao()) abrirTelaDeRedefinir();
    else if (window.location.hash === "#historico") abrirHistorico();
  });
  $("#form-entrada").addEventListener("submit", (e) => { e.preventDefault(); entrar(); });
  $("#form-excluir").addEventListener("submit", (e) => { e.preventDefault(); excluirMinhaConta(); });
  $("#form-esqueci").addEventListener("submit", (e) => { e.preventDefault(); pedirLinkDeRedefinicao(); });
  $("#form-redefinir").addEventListener("submit", (e) => { e.preventDefault(); salvarSenhaNova(); });
  $("#form-tratamento").addEventListener("submit", (e) => { e.preventDefault(); tratar(); });
}

iniciar();
