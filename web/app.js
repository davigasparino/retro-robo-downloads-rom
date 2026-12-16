"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const STATUS = {
  "baixado": { rotulo: "Baixado", icone: "ok" },
  "ja existia": { rotulo: "Já existia", icone: "existia" },
  "link nao encontrado": { rotulo: "Sem link", icone: "aviso" },
  "so link": { rotulo: "Só link", icone: "link" },
  "erro": { rotulo: "Erro", icone: "erro" },
};
const grupo = (s) => (s.startsWith("erro") ? "erro" : s);

// ------------------------------------------------------------ utilidades
async function api(caminho, dados) {
  const op = dados === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(dados) };
  let r;
  try {
    r = await fetch(caminho, op);
  } catch {
    throw Object.assign(new Error("A interface perdeu contato com o robô. A janela do terminal ainda está aberta?"), { rede: true });
  }
  const corpo = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(corpo.erro || `erro ${r.status}`), { detalhes: corpo.detalhes });
  return corpo;
}

function el(tag, attrs = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v);
  }
  for (const f of filhos) if (f != null) e.append(f);
  return e;
}

const icone = (tipo) => el("i", { class: `icone ${tipo}`, "aria-hidden": "true" });

function aviso(msg, tipo = "ok", ms = 4000) {
  const t = el("div", { class: "toast", role: "status" }, icone(tipo), el("div", { text: msg }));
  $("#avisos").append(t);
  setTimeout(() => { t.classList.add("saindo"); setTimeout(() => t.remove(), 300); }, ms);
}

function falha(e) {
  const extra = e.detalhes ? ": " + e.detalhes.join("; ") : "";
  aviso(e.message + extra, "erro", 7000);
}

async function ocupado(botao, fn) {
  botao.classList.add("carregando");
  try { return await fn(); } finally { botao.classList.remove("carregando"); }
}

const numero = (n) => n.toLocaleString("pt-BR");
function duracao(seg) {
  if (!isFinite(seg) || seg < 0) return "—";
  seg = Math.round(seg);
  const h = Math.floor(seg / 3600), m = Math.floor((seg % 3600) / 60), s = seg % 60;
  return h ? `${h}h ${String(m).padStart(2, "0")}min` : m ? `${m}min ${String(s).padStart(2, "0")}s` : `${s}s`;
}
function tamanho(b) {
  if (!b) return "0 MB";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toLocaleString("pt-BR", { maximumFractionDigits: i >= 3 ? 2 : 1 })} ${u[i]}`;
}
const hora = (t) => new Date(t * 1000).toLocaleTimeString("pt-BR");

// ------------------------------------------------------------ navegacao
function mostrarTela(nome) {
  $$(".nav").forEach((b) => b.classList.toggle("ativo", b.dataset.tela === nome));
  $$(".tela").forEach((s) => s.classList.toggle("ativa", s.id === `tela-${nome}`));
  history.replaceState(null, "", `#${nome}`);
  if (nome === "historico") carregarHistorico();
  if (nome === "escolher") atualizarEspaco();
  if (nome === "config") preencherConfig();
}
$$(".nav").forEach((b) => b.addEventListener("click", () => mostrarTela(b.dataset.tela)));

// ------------------------------------------------------------ estado geral
let CFG = null;
let consoles = [];

async function carregarConfig() {
  const r = await api("/api/config");
  CFG = r.config;
  $("#pasta-atual").textContent = CFG.download.pasta;
  $("#paralelo").value = CFG.download.paralelo;
  $("#paralelo-valor").textContent = CFG.download.paralelo;
  $("#espera").value = CFG.download.espera;
}

async function carregarConsoles() {
  const sel = $("#console"), teste = $("#cfg-console-teste"), escolher = $("#e-console");
  sel.replaceChildren(el("option", { text: "Carregando consoles…", value: "" }));
  try {
    const r = await api("/api/consoles");
    consoles = r.consoles;
    $("#console-aviso").textContent = r.aviso || "";
  } catch (e) {
    $("#console-aviso").textContent = e.message;
  }
  const opcoes = () => consoles.map((c) => el("option", { value: c.id, text: `${c.nome}  ·  ${c.id}` }));
  const atual = localStorage.getItem("console") || CFG.interface.console_padrao;
  sel.replaceChildren(...opcoes());
  teste.replaceChildren(...opcoes());
  sel.value = consoles.some((c) => c.id === atual) ? atual : (consoles[0] || {}).id || "";
  teste.value = sel.value;
  const anterior = escolher.value;
  escolher.replaceChildren(...opcoes());
  escolher.value = consoles.some((c) => c.id === anterior) ? anterior : sel.value;
}

$("#abrir-pasta").addEventListener("click", () => api("/api/abrir-pasta", {}).catch(falha));

// ------------------------------------------------------------ download: formulario
const ateOFim = $("#ate-o-fim");
ateOFim.addEventListener("change", () => { $("#fim").disabled = ateOFim.checked; });
$("#paralelo").addEventListener("input", (e) => { $("#paralelo-valor").textContent = e.target.value; });
$("#inicio").addEventListener("change", () => {
  const i = +$("#inicio").value || 1;
  if (+$("#fim").value < i) $("#fim").value = i;
});
$("#console").addEventListener("change", (e) => { localStorage.setItem("console", e.target.value); $("#paginas-info").textContent = ""; });

$("#ver-paginas").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  try {
    const r = await api("/api/paginas", { console: $("#console").value });
    $("#paginas-info").textContent = `${$("#console").selectedOptions[0]?.textContent.split("·")[0].trim()} tem ${numero(r.ultima)} páginas (cerca de ${numero(r.ultima * 30)} jogos).`;
    $("#fim").max = r.ultima;
    if (ateOFim.checked) $("#fim").value = r.ultima;
  } catch (err) { falha(err); }
}));

$("#form-download").addEventListener("submit", (e) => {
  e.preventDefault();
  ocupado($("#btn-iniciar"), async () => {
    try {
      await api("/api/iniciar", {
        console: $("#console").value,
        inicio: +$("#inicio").value,
        fim: +$("#fim").value,
        ate_o_fim: ateOFim.checked,
        paralelo: +$("#paralelo").value,
        espera: +$("#espera").value,
        so_links: $("#so-links").checked,
      });
      logLimpo();
      aviso("Download iniciado.");
      atualizar();
    } catch (err) { falha(err); }
  });
});

$("#btn-pausar").addEventListener("click", () => {
  const acao = ultimoEstado?.pausado ? "retomar" : "pausar";
  api(`/api/${acao}`, {}).then(atualizar).catch(falha);
});
$("#btn-parar").addEventListener("click", () => {
  if (!confirm("Parar o download? Os arquivos pela metade são descartados e o resto continua de onde parou na próxima vez.")) return;
  api("/api/parar", {}).then(() => aviso("Parando… esperando os downloads em andamento.", "aviso")).catch(falha);
});

// ------------------------------------------------------------ download: acompanhamento
let ultimoId = 0;
let ultimoEstado = null;
const LOG_MAX = 250;
$("#so-problemas").addEventListener("change", () => {
  $("#log").classList.toggle("filtrado", $("#so-problemas").checked);
  $$("#log li").forEach(filtrarLinha);
});
function filtrarLinha(li) {
  li.hidden = $("#so-problemas").checked && !li.dataset.problema;
}
function logLimpo() { $("#log").replaceChildren(); $("#log-vazio").hidden = false; }

function linhaLog(ev) {
  let li;
  if (ev.tipo === "jogo") {
    const g = grupo(ev.status), s = STATUS[g] || STATUS.erro;
    const detalhe = g === "erro" ? ev.status.replace(/^erro:\s*/, "") : g === "baixado" ? `${s.rotulo} · ${tamanho(ev.bytes)}` : s.rotulo;
    li = el("li", {}, icone(s.icone),
      el("div", { style: "min-width:0" }, el("span", { class: "titulo", text: ev.titulo }), el("span", { class: "detalhe", text: detalhe })),
      el("span", { class: "meta", text: `pág. ${ev.pagina} · ${hora(ev.hora)}` }));
    if (g === "erro" || g === "link nao encontrado") li.dataset.problema = "1";
  } else if (ev.tipo === "aviso" || ev.tipo === "erro") {
    li = el("li", { class: "mensagem" }, icone(ev.tipo === "erro" ? "erro" : "aviso"), el("span", { text: ev.msg }));
    li.dataset.problema = "1";
  } else if (ev.tipo === "fim") {
    const textos = { concluido: "Terminou.", parado: "Parado por você.", erro: `Parou com erro: ${ev.msg}` };
    li = el("li", { class: "mensagem" }, icone(ev.motivo === "erro" ? "erro" : "ok"), el("span", { text: textos[ev.motivo] || ev.motivo }));
  } else return null;
  return li;
}

function desenharEventos(eventos, primeiraVez) {
  const log = $("#log");
  for (const ev of eventos) {
    const li = linhaLog(ev);
    if (!li) continue;
    filtrarLinha(li);
    log.prepend(li);
    if (!primeiraVez && ev.tipo === "fim") {
      const t = { concluido: ["Download concluído.", "ok"], parado: ["Download parado.", "aviso"], erro: [`Parou com erro: ${ev.msg}`, "erro"] }[ev.motivo];
      if (t) aviso(t[0], t[1], 6000);
    }
  }
  while (log.children.length > LOG_MAX) log.lastChild.remove();
  $("#log-vazio").hidden = log.children.length > 0;
}

function desenharEstado(e) {
  const c = e.contagem;
  $("#c-baixado").textContent = numero(c["baixado"] || 0);
  $("#c-existia").textContent = numero(c["ja existia"] || 0);
  $("#c-semlink").textContent = numero(c["link nao encontrado"] || 0);
  $("#c-erro").textContent = numero(c["erro"] || 0);

  const pilula = $("#pilula");
  pilula.className = `pilula ${e.rodando ? (e.pausado ? "pausado" : "rodando") : "parado"}`;
  $("#pilula-texto").textContent = e.rodando ? (e.pausado ? "Pausado" : "Baixando") : "Parado";

  $("#btn-iniciar").disabled = e.rodando;
  $("#btn-pausar").disabled = !e.rodando;
  $("#btn-parar").disabled = !e.rodando;
  $("#btn-pausar span").textContent = e.pausado ? "Retomar" : "Pausar";
  $("#btn-pausar svg").innerHTML = e.pausado ? '<path d="M7 5v14l12-7z"/>' : '<path d="M8 5v14M16 5v14"/>';
  $("#btn-repetir").disabled = e.rodando;
  desenharSelecao();

  // estimativa de total: jogos ja listados + paginas que faltam ler x media por pagina
  let total = 0;
  if (e.modo === "lista" || e.modo === "escolhidos") total = e.total_lista;
  else if (e.fim != null && e.inicio != null) {
    const paginas = e.fim - e.inicio + 1;
    const media = e.paginas_lidas ? e.jogos_listados / e.paginas_lidas : 30;
    total = Math.round(e.jogos_listados + Math.max(0, paginas - e.paginas_lidas) * media);
  }
  const terminou = !e.rodando && e.motivo === "concluido";
  const pct = terminou ? 100 : total ? Math.min(99, Math.floor((e.processados / total) * 100)) : 0;
  $("#barra").style.width = `${pct}%`;
  $(".barra").setAttribute("aria-valuenow", pct);
  $("#prog-pct").textContent = `${pct}%`;
  const prog = $(".progresso");
  prog.classList.toggle("ativo", e.rodando && !e.pausado);
  prog.classList.toggle("pausado", e.pausado);

  const nome = consoles.find((x) => x.id === e.console)?.nome || e.console || "";
  if (!e.comecou) {
    $("#prog-titulo").textContent = "Nada em andamento";
    $("#prog-sub").textContent = "Configure ao lado e clique em Iniciar.";
  } else {
    const acao = e.so_links ? "Listando links" : e.modo === "lista" ? "Tentando de novo" : "Baixando";
    const titulos = { concluido: "Concluído", parado: "Parado", erro: "Parou com erro" };
    $("#prog-titulo").textContent = e.rodando ? `${e.pausado ? "Pausado · " : ""}${acao} ${nome}`.trim() : `${titulos[e.motivo] || "Terminou"} · ${nome}`;
    const partes = [];
    if (e.modo === "paginas" && e.fim != null) partes.push(`página ${e.pagina_atual ?? e.inicio} de ${e.fim}`);
    partes.push(`${numero(e.processados)}${total ? ` de ${e.modo === "paginas" ? "~" : ""}${numero(total)}` : ""} jogos`);
    if (!e.rodando && e.msg) partes.push(e.msg);
    $("#prog-sub").textContent = partes.join(" · ");
  }

  const fimT = e.rodando ? e.agora : e.terminou || e.agora;
  const decorrido = e.comecou ? fimT - e.comecou : NaN;
  const ritmo = decorrido > 5 ? e.processados / (decorrido / 60) : NaN;
  $("#m-tempo").textContent = e.comecou ? duracao(decorrido) : "—";
  $("#m-ritmo").textContent = isFinite(ritmo) ? `${numero(Math.round(ritmo))} jogos/min` : "—";
  $("#m-falta").textContent = e.rodando && isFinite(ritmo) && ritmo > 0 && total ? duracao(((total - e.processados) / ritmo) * 60) : e.comecou && !e.rodando ? "0s" : "—";
  $("#m-bytes").textContent = e.comecou ? tamanho(e.bytes) : "—";
}

let primeira = true;
let sondando = null;
async function atualizar() {
  try {
    const r = await api(`/api/estado?desde=${ultimoId}`);
    if (r.ultimo < ultimoId) { ultimoId = 0; logLimpo(); } // o servidor foi reiniciado
    desenharEventos(r.eventos, primeira);
    if (r.eventos.length) ultimoId = r.eventos[r.eventos.length - 1].id;
    else ultimoId = Math.max(ultimoId, r.ultimo);
    const terminouAgora = ultimoEstado?.rodando && !r.estado.rodando;
    ultimoEstado = r.estado;
    desenharEstado(r.estado);
    if (terminouAgora && $("#tela-historico").classList.contains("ativa")) carregarHistorico();
    primeira = false;
    $("#pilula").title = "";
  } catch (e) {
    $("#pilula").className = "pilula parado";
    $("#pilula-texto").textContent = "Sem conexão";
    $("#pilula").title = e.message;
  }
}
function sondar() {
  clearTimeout(sondando);
  atualizar().finally(() => { sondando = setTimeout(sondar, ultimoEstado?.rodando ? 700 : 2500); });
}

// ------------------------------------------------------------ escolher jogos
const E_LOTE = 200;       // linhas desenhadas por vez
const E_SIMULTANEOS = 4;  // consultas ao site ao mesmo tempo
let eJogos = [];          // {url, titulo, pagina, baixado, bytes, erro}
let eMarcados = new Set();
let eConsole = "";
let eLimite = E_LOTE;
let eLivre = null;
let eRodada = 0;          // muda a cada listagem: respostas da anterior sao ignoradas
let eFila = [];
let eAtivos = 0;
const eLinhas = new Map();

const eFiltrados = () => {
  const q = $("#e-busca").value.trim().toLowerCase();
  return q ? eJogos.filter((j) => j.titulo.toLowerCase().includes(q)) : eJogos;
};

async function atualizarEspaco() {
  try { eLivre = (await api("/api/espaco")).livre; } catch { eLivre = null; }
  desenharSelecao();
}

function pedirTamanho(j, urgente) {
  if (j.bytes != null || j.pedindo || j.erro) return;
  const i = eFila.indexOf(j);
  if (i >= 0) { if (!urgente) return; eFila.splice(i, 1); }
  if (urgente) eFila.unshift(j); else eFila.push(j);
  andarFila();
}

function andarFila() {
  while (eAtivos < E_SIMULTANEOS && eFila.length) {
    const j = eFila.shift(), rodada = eRodada;
    j.pedindo = true;
    eAtivos++;
    api("/api/tamanho", { url: j.url })
      .then((r) => { j.bytes = r.bytes; if (r.bytes == null) j.erro = "o site não informa o tamanho"; })
      .catch((e) => { j.erro = e.message; })
      .finally(() => {
        j.pedindo = false;
        eAtivos--;
        if (rodada === eRodada) { desenharLinha(j); desenharSelecao(); }
        andarFila();
      });
  }
}

// so busca o tamanho das linhas que aparecem na tela
const eVisiveis = new IntersectionObserver((entradas) => {
  for (const x of entradas) {
    if (x.isIntersecting) pedirTamanho(x.target.jogo);
    else if (!eMarcados.has(x.target.jogo.url)) eFila = eFila.filter((j) => j !== x.target.jogo);
  }
}, { rootMargin: "100px" });

function desenharLinha(j) {
  const tr = eLinhas.get(j.url);
  if (!tr) return;
  const marcado = eMarcados.has(j.url);
  tr.classList.toggle("marcado", marcado);
  $("input", tr).checked = marcado;
  const td = tr.lastChild;
  td.textContent = j.bytes != null ? tamanho(j.bytes) : j.erro ? "não deu" : "…";
  td.title = j.erro ? `${j.erro} (clique para tentar de novo)` : "";
  td.classList.toggle("apagado", j.bytes == null);
}

function marcar(j, sim) {
  if (sim) { eMarcados.add(j.url); pedirTamanho(j, true); } else eMarcados.delete(j.url);
  desenharLinha(j);
}

function criarLinha(j) {
  const caixa = el("input", { type: "checkbox", "aria-label": `Marcar ${j.titulo}` });
  const tr = el("tr", {},
    el("td", {}, caixa),
    el("td", { text: j.titulo, title: j.titulo }),
    el("td", {}, j.baixado ? el("span", { class: "selo" }, icone("ok"), "Já baixado") : null),
    el("td", { class: "num" }));
  tr.jogo = j;
  tr.addEventListener("click", (ev) => {
    if (ev.target === tr.lastChild && j.erro) { j.erro = ""; desenharLinha(j); pedirTamanho(j, true); return; }
    marcar(j, ev.target === caixa ? caixa.checked : !eMarcados.has(j.url));
    desenharSelecao();
  });
  return tr;
}

function desenharJogos() {
  const lista = eFiltrados(), mostrar = lista.slice(0, eLimite);
  eVisiveis.disconnect();
  eFila = eFila.filter((j) => eMarcados.has(j.url));
  const trs = mostrar.map((j) => {
    if (!eLinhas.has(j.url)) eLinhas.set(j.url, criarLinha(j));
    desenharLinha(j);
    return eLinhas.get(j.url);
  });
  $("#e-linhas").replaceChildren(...trs);
  trs.forEach((tr) => eVisiveis.observe(tr));
  $("#e-vazio").hidden = lista.length > 0;
  if (eJogos.length) $("#e-vazio").textContent = "Nenhum jogo com esse nome.";
  $("#e-mais-caixa").hidden = lista.length <= eLimite;
  $("#e-mais").textContent = `Mostrar mais (faltam ${numero(lista.length - mostrar.length)})`;
  desenharSelecao();
}

function desenharSelecao() {
  const marcados = eJogos.filter((j) => eMarcados.has(j.url));
  const novos = marcados.filter((j) => !j.baixado);
  const soma = novos.reduce((t, j) => t + (j.bytes || 0), 0);
  const semTamanho = novos.filter((j) => j.bytes == null).length;
  const n = marcados.length;
  $("#e-resumo").textContent = n
    ? `${numero(n)} ${n === 1 ? "jogo marcado" : "jogos marcados"} · ${semTamanho ? "pelo menos " : ""}${tamanho(soma)}`
    : "Nenhum jogo marcado";
  const naoCabe = eLivre != null && soma > eLivre;
  const partes = [];
  if (eLivre != null) partes.push(`${tamanho(eLivre)} livres no disco${naoCabe ? ": não cabe" : ""}`);
  if (semTamanho) partes.push(`${numero(semTamanho)} ainda sem tamanho`);
  if (n > novos.length) partes.push(`${numero(n - novos.length)} já ${n - novos.length === 1 ? "baixado" : "baixados"}`);
  $("#e-espaco").textContent = partes.join(" · ");
  $("#e-espaco").classList.toggle("falta", naoCabe);
  $("#e-baixar").disabled = !n || !!ultimoEstado?.rodando;
  $("#e-baixar").title = ultimoEstado?.rodando ? "Espere o download atual terminar" : "";
  $("#e-limpar").disabled = !n;
  const lista = eFiltrados(), nLista = lista.filter((j) => eMarcados.has(j.url)).length;
  const todos = $("#e-todos");
  todos.disabled = !lista.length;
  todos.checked = !!lista.length && nLista === lista.length;
  todos.indeterminate = nLista > 0 && nLista < lista.length;
  return { novos, soma, semTamanho, naoCabe };
}

$("#e-listar").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  const rodada = ++eRodada, console_ = $("#e-console").value;
  eConsole = console_;
  eJogos = []; eMarcados = new Set(); eFila = []; eLinhas.clear(); eLimite = E_LOTE;
  $("#e-busca").value = "";
  $("#e-vazio").textContent = "Carregando…";
  desenharJogos();
  atualizarEspaco();
  const vistos = new Set(), falhas = [];
  const ler = async (pagina) => {
    const r = await api("/api/jogos", { console: console_, pagina });
    if (rodada !== eRodada) return r;
    for (const j of r.jogos) if (!vistos.has(j.url)) { vistos.add(j.url); eJogos.push({ ...j, pagina }); }
    eJogos.sort((a, b) => a.titulo.localeCompare(b.titulo, "pt-BR", { numeric: true }));
    return r;
  };
  try {
    const { ultima } = await ler(1);
    let proxima = 2, lidas = 1;
    const mostrar = () => {
      if (rodada !== eRodada) return;
      $("#e-info").textContent = lidas < ultima ? `Lendo página ${numero(lidas)} de ${numero(ultima)}…` : `${numero(eJogos.length)} jogos`;
      desenharJogos();
    };
    mostrar();
    await Promise.all(Array.from({ length: E_SIMULTANEOS }, async () => {
      while (proxima <= ultima && rodada === eRodada) {
        const p = proxima++;
        try { await ler(p); } catch { falhas.push(p); }
        lidas++;
        mostrar();
      }
    }));
    if (rodada === eRodada && falhas.length) aviso(`Não consegui ler ${falhas.length === 1 ? "a página" : "as páginas"} ${falhas.sort((a, b) => a - b).join(", ")}. Clique em Listar jogos para tentar de novo.`, "aviso", 8000);
    if (rodada === eRodada && !eJogos.length) $("#e-vazio").textContent = "O site não devolveu nenhum jogo para esse console.";
  } catch (err) {
    $("#e-vazio").textContent = "Não deu para carregar a lista.";
    falha(err);
  }
}));
$("#e-busca").addEventListener("input", () => { eLimite = E_LOTE; desenharJogos(); });
$("#e-mais").addEventListener("click", () => { eLimite += E_LOTE; desenharJogos(); });
$("#e-todos").addEventListener("change", (e) => { eFiltrados().forEach((j) => marcar(j, e.target.checked)); desenharSelecao(); });
$("#e-limpar").addEventListener("click", () => {
  const antes = eJogos.filter((j) => eMarcados.has(j.url));
  eMarcados.clear();
  antes.forEach(desenharLinha);
  desenharSelecao();
});
$("#e-baixar").addEventListener("click", async (e) => {
  const botao = e.currentTarget;
  await atualizarEspaco();
  const s = desenharSelecao();
  if (s.naoCabe && !confirm(`Os jogos marcados somam ${tamanho(s.soma)}, mas só há ${tamanho(eLivre)} livres no disco. Baixar mesmo assim?`)) return;
  if (!s.naoCabe && s.semTamanho && !confirm(`Ainda não sei o tamanho de ${numero(s.semTamanho)} dos jogos marcados, então não dá para garantir que cabem no disco. Baixar mesmo assim?`)) return;
  ocupado(botao, async () => {
    try {
      const r = await api("/api/baixar-escolhidos", {
        console: eConsole,
        jogos: eJogos.filter((j) => eMarcados.has(j.url)).map((j) => ({ url: j.url, pagina: j.pagina })),
        paralelo: +$("#paralelo").value,
        espera: +$("#espera").value,
      });
      eFila = [];
      aviso(`Baixando ${numero(r.total)} ${r.total === 1 ? "jogo" : "jogos"}.`);
      logLimpo();
      mostrarTela("download");
      atualizar();
    } catch (err) { falha(err); }
  });
});

// ------------------------------------------------------------ historico
let hStatus = "";
let buscaTimer = null;
$$("#h-status button").forEach((b) => b.addEventListener("click", () => {
  hStatus = b.dataset.status;
  $$("#h-status button").forEach((x) => x.classList.toggle("ativo", x === b));
  carregarHistorico();
}));
$("#h-console").addEventListener("change", carregarHistorico);
$("#h-busca").addEventListener("input", () => { clearTimeout(buscaTimer); buscaTimer = setTimeout(carregarHistorico, 250); });

async function carregarHistorico() {
  const q = new URLSearchParams({ status: hStatus, console: $("#h-console").value, q: $("#h-busca").value });
  let r;
  try { r = await api(`/api/historico?${q}`); } catch (e) { return falha(e); }

  const sel = $("#h-console"), atual = sel.value;
  sel.replaceChildren(el("option", { value: "", text: "Todos os consoles" }),
    ...r.consoles.map((c) => el("option", { value: c, text: consoles.find((x) => x.id === c)?.nome || c })));
  sel.value = r.consoles.includes(atual) ? atual : "";

  const todos = Object.values(r.contagem).reduce((a, b) => a + b, 0);
  $$("#h-status b").forEach((b) => { b.textContent = numero(b.dataset.n === "todos" ? todos : r.contagem[b.dataset.n] || 0); });
  const nErros = (r.contagem["erro"] || 0) + (r.contagem["link nao encontrado"] || 0);
  $("#btn-repetir").disabled = !nErros || ultimoEstado?.rodando;
  $("#btn-repetir").title = nErros ? `${nErros} jogos com erro ou sem link` : "Nenhum jogo com erro";

  const linhas = r.linhas.map((l) => {
    const s = STATUS[l.grupo] || STATUS.erro;
    const nomeArq = l.arquivo ? l.arquivo.split(/[\\/]/).pop() : "";
    const arq = l.grupo === "erro"
      ? el("td", { class: "arquivo erro", text: l.status.replace(/^erro:\s*/, ""), title: l.status })
      : el("td", { class: "arquivo", text: nomeArq || "—", title: l.arquivo || l.url_arquivo || "" });
    const link = /^https?:\/\//i.test(l.url_jogo)
      ? el("a", { href: l.url_jogo, target: "_blank", rel: "noopener noreferrer", text: l.titulo || l.url_jogo, title: l.url_jogo })
      : el("span", { text: l.titulo || l.url_jogo });
    return el("tr", {},
      el("td", {}, el("span", { class: "selo" }, icone(s.icone), s.rotulo)),
      el("td", {}, link),
      el("td", { text: consoles.find((x) => x.id === l.console)?.nome || l.console }),
      el("td", { class: "num", text: l.pagina }),
      arq);
  });
  $("#h-linhas").replaceChildren(...linhas);
  $("#h-vazio").hidden = linhas.length > 0;
  $("#h-rodape").textContent = r.total > linhas.length ? `Mostrando os ${numero(linhas.length)} mais recentes de ${numero(r.total)}. Use a busca para achar outros.` : "";
}

$("#btn-repetir").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  try {
    const r = await api("/api/repetir-erros", { console: $("#h-console").value, paralelo: +$("#paralelo").value, espera: +$("#espera").value });
    aviso(`Tentando de novo ${numero(r.total)} jogos.`);
    logLimpo();
    mostrarTela("download");
    atualizar();
  } catch (err) { falha(err); }
}));

// ------------------------------------------------------------ configuracoes
const campos = () => $$("[data-cfg]", $("#form-config"));
function valorDe(obj, caminho) { return caminho.split(".").reduce((o, k) => o?.[k], obj); }

function preencherConfig(cfg = CFG) {
  if (!cfg) return;
  for (const c of campos()) {
    const v = valorDe(cfg, c.dataset.cfg);
    if (c.type === "checkbox") c.checked = !!v;
    else c.value = Array.isArray(v) ? v.join(" ") : v ?? "";
    c.classList.remove("invalido");
  }
  $("#cfg-erros").hidden = true;
}

function lerConfig() {
  const cfg = structuredClone(CFG);
  for (const c of campos()) {
    const [secao, chave] = c.dataset.cfg.split(".");
    let v = c.type === "checkbox" ? c.checked : c.value;
    if (c.type === "number") v = v === "" ? null : Number(v);
    if (chave === "extensoes") v = v.split(/[\s,]+/).filter(Boolean);
    cfg[secao][chave] = v;
  }
  return cfg;
}

function mostrarErrosConfig(e) {
  const box = $("#cfg-erros");
  const lista = e.detalhes || [e.message];
  box.replaceChildren(el("strong", { text: "Não deu para salvar:" }), el("ul", {}, ...lista.map((d) => el("li", { text: d }))));
  box.hidden = false;
  for (const c of campos()) {
    const chave = c.dataset.cfg.split(".")[1];
    c.classList.toggle("invalido", lista.some((d) => d.startsWith(chave + ":") || d.startsWith(c.dataset.cfg + ":")));
  }
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

$("#cfg-salvar").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  try {
    const r = await api("/api/config", lerConfig());
    const mudouSite = r.config.site.url_base !== CFG.site.url_base || r.config.site.url_consoles !== CFG.site.url_consoles;
    CFG = r.config;
    preencherConfig();
    await carregarConfig();
    if (mudouSite) carregarConsoles();
    aviso("Configurações salvas.");
  } catch (err) {
    if (err.rede) falha(err); else mostrarErrosConfig(err);
  }
}));

$("#cfg-restaurar").addEventListener("click", (e) => {
  if (!confirm("Voltar todas as configurações para o padrão? O config.json será apagado.")) return;
  ocupado(e.currentTarget, async () => {
    try {
      const r = await api("/api/config/padrao", {});
      CFG = r.config;
      preencherConfig();
      await carregarConfig();
      carregarConsoles();
      aviso("Configurações restauradas para o padrão.");
    } catch (err) { falha(err); }
  });
});

$("#cfg-escolher").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  try {
    const r = await api("/api/escolher-pasta", { inicial: $("#cfg-pasta").value });
    if (r.pasta) { $("#cfg-pasta").value = r.pasta; aviso("Pasta escolhida. Clique em Salvar para guardar."); }
  } catch (err) { falha(err); }
}));

$("#cfg-testar").addEventListener("click", (e) => ocupado(e.currentTarget, async () => {
  const box = $("#cfg-teste-resultado");
  try {
    const r = await api("/api/testar", { config: lerConfig(), console: $("#cfg-console-teste").value });
    const itens = [
      ["Jogos na página 1", numero(r.jogos_pagina_1)],
      ["Última página", numero(r.ultima_pagina)],
      ["Jogo testado", r.titulo || r.exemplo || "—"],
      ["Link do arquivo", r.url_arquivo || "não encontrado"],
      ["Tempo", `${r.segundos.toLocaleString("pt-BR")} s`],
    ];
    box.replaceChildren(icone(r.ok ? "ok" : "aviso"), el("div", {},
      el("strong", { text: r.ok ? "Tudo certo: o robô acha os jogos e o link de download." : "O site respondeu, mas algo não bateu. Confira os padrões." }),
      el("dl", {}, ...itens.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]))));
  } catch (err) {
    const lista = err.detalhes || [err.message];
    box.replaceChildren(icone("erro"), el("div", {}, el("strong", { text: "O teste falhou" }), el("ul", {}, ...lista.map((d) => el("li", { text: d })))));
  }
  box.hidden = false;
}));

// ------------------------------------------------------------ inicio
(async function iniciar() {
  try {
    await carregarConfig();
  } catch (e) { falha(e); return; }
  const tela = location.hash.slice(1);
  if (["download", "escolher", "historico", "config"].includes(tela)) mostrarTela(tela);
  carregarConsoles();
  sondar();
})();
