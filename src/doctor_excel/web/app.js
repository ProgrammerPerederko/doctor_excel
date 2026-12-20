// Doctor Excel — página de upload e diagnóstico.
// JavaScript puro, sem framework e sem etapa de build: o navegador lê este arquivo direto.
"use strict";

const ROTA_DIAGNOSTICO = "/diagnostico";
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
  data_em_formato_diferente: "Data em formato diferente",
  valor_nao_data: "Texto numa coluna de datas",
  outlier: "Valor muito fora do padrão",
};

const $ = (seletor) => document.querySelector(seletor);
let problemasAtuais = [];
let filtroAtual = "todos";

// ---------- navegação entre telas ----------
function mostrar(idTela) {
  for (const tela of document.querySelectorAll(".tela")) tela.hidden = tela.id !== idTela;
  window.scrollTo({ top: 0 });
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

  $("#carregando-arquivo").textContent = arquivo.name;
  mostrar("tela-carregando");

  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  try {
    const resposta = await fetch(ROTA_DIAGNOSTICO, { method: "POST", body: corpo });
    const dados = await resposta.json().catch(() => ({}));
    if (!resposta.ok) return mostrarErro(dados.detail || `Erro ${resposta.status} no servidor.`);
    mostrarDiagnostico(dados);
  } catch {
    mostrarErro("Não foi possível falar com o servidor. Confira se a API está rodando.");
  }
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

// ---------- eventos ----------
function iniciar() {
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
    if (e.target.closest("[data-acao='recomecar']")) { input.value = ""; mostrar("tela-envio"); }
  });
}

iniciar();
