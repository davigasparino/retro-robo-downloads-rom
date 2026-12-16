"""
Interface do robo. Roda um servidor so na sua maquina (127.0.0.1) e abre o navegador.

    python interface.py
"""

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque

from flask import Flask, abort, jsonify, request, send_from_directory

import config
from motor import STATUS_REPETIR, Robo, console_da_url, ler_relatorio

PASTA_WEB = os.path.join(config.PASTA_PROJETO, "web")
GRUPOS = ("baixado", "ja existia", "so link", "link nao encontrado", "erro")
CONSOLES_RESERVA = [
    {"id": "snes", "nome": "SNES"}, {"id": "nes", "nome": "NES"}, {"id": "n64", "nome": "N64"},
    {"id": "gba", "nome": "GBA"}, {"id": "gbc", "nome": "GBC"}, {"id": "gb", "nome": "GB"},
    {"id": "nds", "nome": "NDS"}, {"id": "megadrive", "nome": "Megadrive"}, {"id": "ps-1", "nome": "PS 1"},
]

app = Flask(__name__, static_folder=None)


def grupo(status):
    return "erro" if status.startswith("erro") else status


# ---------------------------------------------------------------- tarefa em andamento
class Tarefa:
    def __init__(self):
        self.trava = threading.Lock()
        self.robo = None
        self.thread = None
        self.eventos = deque(maxlen=1500)
        self.seq = 0
        self.estado = self._estado_vazio()

    @staticmethod
    def _estado_vazio():
        return {
            "rodando": False, "pausado": False, "modo": "", "console": "", "inicio": None, "fim": None,
            "so_links": False, "comecou": None, "terminou": None, "motivo": "", "msg": "",
            "contagem": {g: 0 for g in GRUPOS}, "processados": 0, "bytes": 0,
            "paginas_lidas": 0, "jogos_listados": 0, "total_lista": 0, "pagina_atual": None,
        }

    def _evento(self, ev):
        with self.trava:
            e = self.estado
            t = ev["tipo"]
            if t == "paginas":
                e["inicio"], e["fim"] = ev["inicio"], ev["fim"]
            elif t == "pagina":
                e["paginas_lidas"] += 1
                e["jogos_listados"] += ev["jogos"]
                e["pagina_atual"] = ev["pagina"]
                e["fim"] = ev["fim"]
            elif t == "lista":
                e["total_lista"] = ev["total"]
            elif t == "jogo":
                e["processados"] += 1
                e["contagem"][grupo(ev["status"])] = e["contagem"].get(grupo(ev["status"]), 0) + 1
                e["bytes"] += ev.get("bytes", 0)
            self.seq += 1
            self.eventos.append({"id": self.seq, "hora": time.time(), **ev})

    def iniciar(self, cfg, modo, alvo, so_links):
        with self.trava:
            if self.estado["rodando"]:
                raise RuntimeError("ja tem um download em andamento")
            self.estado = self._estado_vazio()
            self.estado.update(rodando=True, modo=modo, so_links=so_links, comecou=time.time(),
                               console=alvo.get("console", ""))
            self.robo = robo = Robo(cfg, self._evento)

        def rodar():
            try:
                if modo == "paginas":
                    resumo = robo.executar(alvo["console"], alvo["inicio"], alvo["fim"], so_links)
                else:
                    resumo = robo.executar_lista(alvo["itens"], so_links)
            except Exception as ex:  # nao deixa a interface presa em "rodando"
                resumo = {"motivo": "erro", "msg": str(ex)}
            with self.trava:
                self.estado.update(rodando=False, pausado=False, terminou=time.time(),
                                   motivo=resumo["motivo"], msg=resumo.get("msg", ""))
            self._evento({"tipo": "fim", "motivo": resumo["motivo"], "msg": resumo.get("msg", "")})

        self.thread = threading.Thread(target=rodar, daemon=True)
        self.thread.start()

    def controlar(self, acao):
        robo = self.robo
        if not robo or not self.estado["rodando"]:
            raise RuntimeError("nenhum download em andamento")
        getattr(robo, acao)()
        with self.trava:
            self.estado["pausado"] = robo.pausado

    def foto(self, desde):
        with self.trava:
            novos = [e for e in self.eventos if e["id"] > desde]
            return {"estado": dict(self.estado, contagem=dict(self.estado["contagem"]), agora=time.time()),
                    "eventos": novos[-300:], "ultimo": self.seq}


tarefa = Tarefa()
_cache_consoles = {"lista": None, "base": None}
_cache_tamanhos = {}  # url do jogo -> bytes


# ---------------------------------------------------------------- seguranca
@app.before_request
def so_local():
    """Aceita so pedidos feitos para este computador e, nos que mudam algo, so JSON
    (assim uma pagina aberta em outro site nao consegue mandar comandos para o robo)."""
    host = (request.host or "").split(":")[0]
    if host not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method == "POST" and not request.is_json:
        abort(415)


def erro(msg, codigo=400):
    return jsonify({"erro": msg}), codigo


# ---------------------------------------------------------------- paginas
@app.get("/")
def inicio():
    return send_from_directory(PASTA_WEB, "index.html")


@app.get("/web/<path:arquivo>")
def estaticos(arquivo):
    return send_from_directory(PASTA_WEB, arquivo)


# ---------------------------------------------------------------- configuracao
@app.get("/api/config")
def ver_config():
    return jsonify({"config": config.carregar(), "padrao": config.PADRAO})


@app.post("/api/config")
def gravar_config():
    if tarefa.estado["rodando"]:
        return erro("pare o download antes de mudar as configuracoes")
    try:
        cfg = config.salvar(request.get_json())
    except ValueError as e:
        return jsonify({"erro": "configuracao invalida", "detalhes": e.args[0]}), 400
    _cache_consoles["lista"] = None
    return jsonify({"config": cfg})


@app.post("/api/config/padrao")
def config_padrao():
    if tarefa.estado["rodando"]:
        return erro("pare o download antes de mudar as configuracoes")
    _cache_consoles["lista"] = None
    return jsonify({"config": config.restaurar_padrao()})


_SELETOR = r"""
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw(); r.attributes("-topmost", True)
print(filedialog.askdirectory(initialdir=sys.argv[1] or None, title="Pasta onde salvar as ROMs") or "", end="")
"""


@app.post("/api/escolher-pasta")
def escolher_pasta():
    """Abre a janela de pastas do sistema. Roda em outro processo: no Mac a janela precisa da thread principal."""
    inicial = request.get_json().get("inicial") or ""
    if not os.path.isdir(inicial):
        inicial = os.path.expanduser("~")
    try:
        r = subprocess.run([sys.executable, "-c", _SELETOR, inicial], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return erro("a janela ficou aberta tempo demais")
    if r.returncode != 0:
        return erro("nao consegui abrir a janela de pastas; digite o caminho no campo")
    return jsonify({"pasta": os.path.normpath(r.stdout.strip()) if r.stdout.strip() else ""})


@app.post("/api/abrir-pasta")
def abrir_pasta():
    pasta = config.carregar()["download"]["pasta"]
    os.makedirs(pasta, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(pasta)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", pasta])
    return jsonify({"ok": True})


# ---------------------------------------------------------------- site
@app.get("/api/consoles")
def consoles():
    cfg = config.carregar()
    if _cache_consoles["lista"] is None or _cache_consoles["base"] != cfg["site"]["url_base"]:
        try:
            lista = Robo(cfg).consoles()
        except Exception as e:
            return jsonify({"consoles": CONSOLES_RESERVA, "aviso": f"nao consegui ler a lista do site ({e})"})
        if not lista:
            return jsonify({"consoles": CONSOLES_RESERVA, "aviso": "o site nao devolveu nenhum console; confira o padrao de console"})
        _cache_consoles.update(lista=lista, base=cfg["site"]["url_base"])
    return jsonify({"consoles": _cache_consoles["lista"]})


@app.post("/api/testar")
def testar():
    dados = request.get_json()
    cfg = dados.get("config") or config.carregar()
    try:
        cfg = config.validar(cfg)
    except ValueError as e:
        return jsonify({"erro": "configuracao invalida", "detalhes": e.args[0]}), 400
    console = dados.get("console") or cfg["interface"]["console_padrao"]
    try:
        return jsonify(Robo(cfg).testar(console))
    except Exception as e:
        return erro(f"falhou: {e}")


@app.post("/api/paginas")
def paginas():
    console = request.get_json().get("console", "")
    try:
        return jsonify({"ultima": Robo(config.carregar()).ultima_pagina(console)})
    except Exception as e:
        return erro(f"nao consegui ler a paginacao: {e}")


# ---------------------------------------------------------------- download
def _cfg_da_execucao(dados):
    cfg = config.carregar()
    for chave in ("paralelo", "espera"):
        if dados.get(chave) not in (None, ""):
            cfg["download"][chave] = dados[chave]
    return config.validar(cfg)


@app.post("/api/iniciar")
def iniciar():
    dados = request.get_json()
    try:
        cfg = _cfg_da_execucao(dados)
        console = str(dados.get("console") or "").strip()
        inicio = int(dados.get("inicio") or 1)
        fim = None if dados.get("ate_o_fim") else int(dados.get("fim") or inicio)
    except ValueError as e:
        detalhes = e.args[0] if e.args and isinstance(e.args[0], list) else [str(e)]
        return jsonify({"erro": "dados invalidos", "detalhes": detalhes}), 400
    if not console:
        return erro("escolha um console")
    if inicio < 1 or (fim is not None and fim < inicio):
        return erro("a pagina final precisa ser maior ou igual a inicial")
    try:
        tarefa.iniciar(cfg, "paginas", {"console": console, "inicio": inicio, "fim": fim}, bool(dados.get("so_links")))
    except RuntimeError as e:
        return erro(str(e), 409)
    return jsonify({"ok": True})


def _ultimos_por_jogo(cfg):
    ultimos = {}
    for linha in ler_relatorio(cfg):
        ultimos[linha["url_jogo"]] = linha
    return list(ultimos.values())


# ---------------------------------------------------------------- escolher jogos
@app.post("/api/jogos")
def jogos():
    """Uma pagina da listagem, marcando o que ja esta na pasta de destino."""
    dados = request.get_json()
    cfg = config.carregar()
    console = str(dados.get("console") or "").strip()
    if not console:
        return erro("escolha um console")
    try:
        lista, ultima = Robo(cfg).jogos_da_pagina(console, int(dados.get("pagina") or 1))
    except Exception as e:
        return erro(f"nao consegui ler a lista de jogos: {e}")
    arquivos = {l["url_jogo"]: l["arquivo"] for l in ler_relatorio(cfg) if l["arquivo"]}
    for j in lista:
        j["baixado"] = os.path.exists(arquivos.get(j["url"], ""))
        j["bytes"] = _cache_tamanhos.get(j["url"])
    return jsonify({"jogos": lista, "ultima": ultima})


@app.post("/api/tamanho")
def tamanho():
    url = str(request.get_json().get("url") or "")
    robo = Robo(config.carregar())
    if not robo.url_de_jogo(url):
        return erro("esse link nao e de um jogo do site configurado")
    if url not in _cache_tamanhos:
        try:
            valor = robo.tamanho(url)
        except Exception as e:
            return erro(f"nao consegui ver o tamanho: {e}")
        if valor is None:
            return jsonify({"bytes": None})
        _cache_tamanhos[url] = valor
    return jsonify({"bytes": _cache_tamanhos[url]})


@app.get("/api/espaco")
def espaco():
    pasta = config.carregar()["download"]["pasta"]
    try:
        os.makedirs(pasta, exist_ok=True)
        return jsonify({"livre": shutil.disk_usage(pasta).free})
    except OSError as e:
        return erro(f"nao consegui ver o espaco livre: {e}")


@app.post("/api/baixar-escolhidos")
def baixar_escolhidos():
    dados = request.get_json()
    try:
        cfg = _cfg_da_execucao(dados)
        robo = Robo(cfg)
        itens = {str(j["url"]): int(j["pagina"]) for j in dados.get("jogos") or []}
    except (KeyError, TypeError, ValueError) as e:
        detalhes = e.args[0] if e.args and isinstance(e.args[0], list) else [str(e)]
        return jsonify({"erro": "dados invalidos", "detalhes": detalhes}), 400
    if not itens:
        return erro("escolha pelo menos um jogo")
    if not all(robo.url_de_jogo(u) for u in itens):
        return erro("tem link na lista que nao e de um jogo do site configurado")
    try:
        tarefa.iniciar(cfg, "escolhidos", {"console": str(dados.get("console") or ""),
                                           "itens": [(p, u) for u, p in itens.items()]}, False)
    except RuntimeError as e:
        return erro(str(e), 409)
    return jsonify({"ok": True, "total": len(itens)})


@app.post("/api/repetir-erros")
def repetir_erros():
    dados = request.get_json()
    try:
        cfg = _cfg_da_execucao(dados)
    except ValueError as e:
        return jsonify({"erro": "dados invalidos", "detalhes": e.args[0]}), 400
    console = dados.get("console") or ""
    itens = [(l["pagina"], l["url_jogo"]) for l in _ultimos_por_jogo(cfg)
             if l["status"].startswith(STATUS_REPETIR) and (not console or console_da_url(l["url_jogo"]) == console)]
    if not itens:
        return erro("nenhum jogo com erro para tentar de novo")
    try:
        tarefa.iniciar(cfg, "lista", {"console": console, "itens": itens}, False)
    except RuntimeError as e:
        return erro(str(e), 409)
    return jsonify({"ok": True, "total": len(itens)})


@app.post("/api/<acao>")
def controlar(acao):
    if acao not in ("parar", "pausar", "retomar"):
        abort(404)
    try:
        tarefa.controlar(acao)
    except RuntimeError as e:
        return erro(str(e), 409)
    return jsonify({"ok": True})


@app.get("/api/estado")
def estado():
    return jsonify(tarefa.foto(request.args.get("desde", 0, type=int)))


# ---------------------------------------------------------------- historico
@app.get("/api/historico")
def historico():
    cfg = config.carregar()
    linhas = _ultimos_por_jogo(cfg)
    for l in linhas:
        l["console"] = console_da_url(l["url_jogo"])
        l["grupo"] = grupo(l["status"])
    consoles = sorted({l["console"] for l in linhas if l["console"]})

    console = request.args.get("console", "")
    if console:
        linhas = [l for l in linhas if l["console"] == console]
    contagem = {g: 0 for g in GRUPOS}
    for l in linhas:
        contagem[l["grupo"]] = contagem.get(l["grupo"], 0) + 1

    status = request.args.get("status", "")
    busca = request.args.get("q", "").strip().lower()
    if status:
        linhas = [l for l in linhas if l["grupo"] == status]
    if busca:
        linhas = [l for l in linhas if busca in l["titulo"].lower() or busca in l["url_jogo"].lower()]
    linhas.reverse()
    limite = min(request.args.get("limite", 300, type=int), 2000)
    return jsonify({"linhas": linhas[:limite], "total": len(linhas), "contagem": contagem, "consoles": consoles})


# ---------------------------------------------------------------- main
def main():
    porta = config.carregar()["interface"]["porta"]
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    url = f"http://127.0.0.1:{porta}/"
    print(f"Interface do robo em {url}  (feche esta janela para encerrar)")
    if "--sem-navegador" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    try:
        app.run(host="127.0.0.1", port=porta, threaded=True)
    except OSError as e:
        sys.exit(f"Nao consegui usar a porta {porta} ({e}). A interface ja esta aberta? Se nao, mude a porta no config.json.")


if __name__ == "__main__":
    main()
