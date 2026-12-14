"""
Motor do robo: varre as listagens do site e baixa as ROMs.

Nao sabe nada de tela: avisa o que acontece chamando ao_evento(dict).
Usado pela linha de comando (robo.py) e pela interface (interface.py).
"""

import csv
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

COLUNAS = ["pagina", "titulo", "url_jogo", "url_arquivo", "status", "arquivo"]
STATUS_REPETIR = ("erro", "link nao encontrado")
CODIGOS_REPETIR = {403, 408, 429, 500, 502, 503, 504, 520, 521, 522, 524}


class Parado(Exception):
    """O usuario pediu para parar."""


class Incompleto(IOError):
    """O servidor mandou menos bytes do que anunciou."""


def caminho_relatorio(cfg):
    return os.path.join(cfg["download"]["pasta"], "relatorio.csv")


def ler_relatorio(cfg):
    caminho = caminho_relatorio(cfg)
    if not os.path.exists(caminho):
        return []
    with open(caminho, newline="", encoding="utf-8", errors="replace") as f:
        leitor = csv.reader(f, delimiter=";")
        linhas = []
        for i, linha in enumerate(leitor):
            if i == 0 and linha[:1] == ["pagina"]:
                continue
            if len(linha) >= len(COLUNAS):
                linhas.append(dict(zip(COLUNAS, linha)))
        return linhas


def console_da_url(url_jogo):
    partes = urlparse(url_jogo).path.strip("/").split("/")
    return partes[-2] if len(partes) >= 2 else ""


# ---------------------------------------------------------------- arquivos .part
IDADE_PART_ESQUECIDO = 10 * 60  # um download ativo grava o tempo todo; parado ha 10 min e sobra de execucao antiga


def limpar_parts_antigos(pasta):
    """Apaga .part esquecidos por execucoes que foram encerradas a forca. Devolve (quantidade, bytes)."""
    limite = time.time() - IDADE_PART_ESQUECIDO
    n = total = 0
    for raiz, _, arquivos in os.walk(pasta):
        for nome in arquivos:
            if not nome.endswith(".part"):
                continue
            caminho = os.path.join(raiz, nome)
            try:
                info = os.stat(caminho)
                if info.st_mtime < limite:
                    os.remove(caminho)
                    n, total = n + 1, total + info.st_size
            except OSError:
                pass  # em uso por outro robo ou sumiu: deixa
    return n, total


_robos = set()
_trava_robos = threading.Lock()


def parar_todos(espera=4.0):
    """Para todos os robos deste processo e apaga os .part em andamento (ao fechar a janela, Ctrl+C...)."""
    with _trava_robos:
        robos = list(_robos)
    for r in robos:
        r.parar()
    limite = time.monotonic() + espera
    while time.monotonic() < limite and any(r._partes for r in robos):
        time.sleep(0.1)
    for r in robos:
        for caminho in list(r._partes):
            try:
                os.remove(caminho)
            except OSError:
                pass


def ao_encerrar_processo(acao):
    """Chama acao() quando a janela do terminal e fechada, o usuario sai do sistema ou o processo e terminado."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

        def tratador(evento):
            if evento in (2, 5, 6):  # fechar janela, logoff, desligar
                acao()
            return False  # segue o tratamento normal (Ctrl+C continua virando KeyboardInterrupt)

        ao_encerrar_processo._ref = tipo(tratador)  # precisa ficar vivo
        ctypes.windll.kernel32.SetConsoleCtrlHandler(ao_encerrar_processo._ref, True)
    else:
        import signal

        def tratador(sinal, quadro):
            acao()
            os._exit(1)

        for nome in ("SIGHUP", "SIGTERM"):
            if hasattr(signal, nome):
                signal.signal(getattr(signal, nome), tratador)


class Robo:
    def __init__(self, cfg, ao_evento=None):
        self.cfg = cfg
        self.ao_evento = ao_evento or (lambda e: None)
        self._partes = set()  # .part sendo gravados agora
        self._baixando = set()  # arquivos finais que alguma thread esta baixando
        self._trava_nomes = threading.Lock()
        self._parar = threading.Event()
        self._pausa = threading.Event()
        self._local = threading.local()
        self._trava_espera = threading.Lock()
        self._proxima_visita = 0.0

        site = cfg["site"]
        self.base = site["url_base"].rstrip("/")
        self.extensoes = tuple(cfg["download"]["extensoes"])
        alternativas = "|".join(re.escape(e.lstrip(".")) for e in self.extensoes)
        self.js_link_re = re.compile(
            r"""(?:window\.)?location(?:\.href)?\s*=\s*["']([^"']+?\.(?:%s))["']""" % alternativas, re.I
        )

    # ------------------------------------------------------------ controle
    def parar(self):
        self._parar.set()
        self._pausa.clear()

    def pausar(self):
        self._pausa.set()

    def retomar(self):
        self._pausa.clear()

    @property
    def pausado(self):
        return self._pausa.is_set()

    def _checar(self):
        while self._pausa.is_set() and not self._parar.is_set():
            time.sleep(0.2)
        if self._parar.is_set():
            raise Parado()

    def _dormir(self, segundos):
        if self._parar.wait(segundos):
            raise Parado()

    def _aguardar_vez(self):
        """Espaca as visitas as paginas do site (somando todas as threads) pelo valor de 'espera'."""
        self._checar()
        intervalo = float(self.cfg["download"]["espera"])
        if intervalo <= 0:
            return
        with self._trava_espera:
            agora = time.monotonic()
            espera = self._proxima_visita - agora
            self._proxima_visita = max(agora, self._proxima_visita) + intervalo
        if espera > 0:
            self._dormir(espera)

    # ------------------------------------------------------------ http
    def _sessao(self):
        if not hasattr(self._local, "sessao"):
            s = requests.Session()
            s.headers.update({
                "User-Agent": self.cfg["site"]["user_agent"],
                "Accept-Language": self.cfg["site"]["idioma"],
            })
            self._local.sessao = s
        return self._local.sessao

    def _pedir(self, metodo, url, referer=None, stream=False, timeout=None, **kw):
        """GET/POST com novas tentativas para falhas passageiras (queda de rede, 429, 5xx, 403 do Cloudflare)."""
        tentativas = int(self.cfg["download"]["tentativas"])
        timeout = timeout or self.cfg["download"]["timeout_pagina"]
        headers = {"Referer": referer} if referer else {}
        for n in range(1, tentativas + 1):
            self._checar()
            espera = min(60, 2 ** n)
            try:
                r = self._sessao().request(metodo, url, headers=headers, stream=stream, timeout=timeout, **kw)
            except (requests.ConnectionError, requests.Timeout) as e:
                if n == tentativas:
                    raise
                motivo = type(e).__name__
            else:
                if r.status_code not in CODIGOS_REPETIR or n == tentativas:
                    r.raise_for_status()
                    return r
                motivo = f"HTTP {r.status_code}"
                pedido = r.headers.get("Retry-After", "")
                if pedido.isdigit():
                    espera = min(120, int(pedido))
                r.close()
            self.ao_evento({"tipo": "aviso", "msg": f"{motivo} em {url} - nova tentativa em {espera}s ({n}/{tentativas - 1})"})
            self._dormir(espera)

    def _sopa(self, url, referer=None):
        r = self._pedir("GET", url, referer=referer)
        return BeautifulSoup(r.text, "html.parser"), r.url

    def _url(self, modelo, console="", pagina=""):
        return modelo.replace("{base}", self.base).replace("{console}", console).replace("{pagina}", str(pagina))

    def _regex(self, chave, console=""):
        return re.compile(self.cfg["site"][chave].replace("{console}", re.escape(console)))

    # ------------------------------------------------------------ site
    def consoles(self):
        """Lista de (id, nome) lida da pagina de consoles do site."""
        s, url = self._sopa(self._url(self.cfg["site"]["url_consoles"]))
        padrao = self._regex("padrao_console")
        vistos = {}
        for a in s.find_all("a", href=True):
            m = padrao.search(urlparse(urljoin(url, a["href"])).path)
            if m and m.group(1) not in vistos:
                vistos[m.group(1)] = a.get_text(" ", strip=True) or m.group(1)
        return [{"id": k, "nome": v} for k, v in vistos.items()]

    def links_dos_jogos(self, console, pagina):
        s, url = self._sopa(self._url(self.cfg["site"]["url_listagem"], console, pagina))
        padrao = self._regex("padrao_jogo", console)
        vistos, links = set(), []
        for a in s.find_all("a", href=True):
            href = urljoin(url, a["href"])
            if padrao.search(urlparse(href).path) and href not in vistos:
                vistos.add(href)
                links.append(href)
        return links, s

    def ultima_pagina(self, console, sopa=None):
        """Le a paginacao (o site nao da erro em pagina que nao existe: repete a ultima)."""
        if sopa is None:
            sopa, _ = self._sopa(self._url(self.cfg["site"]["url_listagem"], console, 1))
        padrao = self._regex("padrao_paginacao", console)
        numeros = [int(m.group(1)) for a in sopa.find_all("a", href=True) if (m := padrao.search(a["href"]))]
        return max(numeros, default=1)

    def testar(self, console):
        """Confere se as URLs e padroes configurados funcionam para um console."""
        t0 = time.monotonic()
        jogos, sopa = self.links_dos_jogos(console, 1)
        ultima = self.ultima_pagina(console, sopa)
        resultado = {"console": console, "jogos_pagina_1": len(jogos), "ultima_pagina": ultima,
                     "exemplo": jogos[0] if jogos else "", "url_arquivo": "", "ok": bool(jogos)}
        if jogos:
            titulo, arq = self.resolver_download(jogos[0])
            resultado.update(titulo=titulo, url_arquivo=arq or "", ok=bool(arq))
        resultado["segundos"] = round(time.monotonic() - t0, 1)
        return resultado

    # ------------------------------------------------------------ pagina do jogo
    def _achar_link_arquivo(self, s, url_atual):
        for a in s.find_all("a", href=True):
            href = urljoin(url_atual, a["href"])
            if urlparse(href).path.lower().endswith(self.extensoes):
                return href
        for a in s.find_all("a", href=True):
            marca = " ".join([a.get("id", ""), " ".join(a.get("class", [])), a.get_text(" ", strip=True)]).lower()
            if "download-link" in marca or a.has_attr("download"):
                return urljoin(url_atual, a["href"])
        for script in s.find_all("script"):
            m = self.js_link_re.search(script.string or script.get_text() or "")
            if m:
                return urljoin(url_atual, m.group(1))
        return None

    def _enviar_form_download(self, s, url_jogo):
        forms = s.find_all("form")
        forms.sort(key=lambda f: "/download" not in (f.get("action") or "").lower())
        for form in forms:
            acao = form.get("action") or ""
            texto = form.get_text(" ", strip=True).lower()
            if "download" in acao.lower() or "baixar" in texto or "download" in texto:
                destino = urljoin(url_jogo, acao or url_jogo)
                dados = {i["name"]: i.get("value", "") for i in form.find_all("input") if i.get("name")}
                if form.get("method", "get").lower() == "post":
                    r = self._pedir("POST", destino, referer=url_jogo, data=dados)
                else:
                    r = self._pedir("GET", destino, referer=url_jogo, params=dados)
                return BeautifulSoup(r.text, "html.parser"), r.url
        return None, None

    @staticmethod
    def _link_pagina_download(s, url_jogo):
        for a in s.find_all("a", href=True):
            texto = a.get_text(" ", strip=True).lower()
            href = urljoin(url_jogo, a["href"])
            if ("baixar" in texto or "download" in texto or "/download" in href) and "/play" not in href:
                if href.rstrip("/") != url_jogo.rstrip("/"):
                    return href
        return None

    def resolver_download(self, url_jogo):
        """Devolve (titulo, url_do_arquivo) para a pagina de um jogo."""
        s, _ = self._sopa(url_jogo)
        h1 = s.find("h1")
        titulo = h1.get_text(" ", strip=True) if h1 else url_jogo.rstrip("/").rsplit("/", 1)[-1]
        titulo = re.sub(r"^Baixar a Rom do\s+|\s+ROM$", "", titulo).strip() or titulo

        arq = self._achar_link_arquivo(s, url_jogo)
        if arq:
            return titulo, arq
        s2, url2 = self._enviar_form_download(s, url_jogo)
        if s2 is not None:
            arq = self._achar_link_arquivo(s2, url2)
            if arq:
                return titulo, arq
        inter = self._link_pagina_download(s, url_jogo)
        if inter:
            s3, url3 = self._sopa(inter, referer=url_jogo)
            arq = self._achar_link_arquivo(s3, url3)
            if arq:
                return titulo, arq
        return titulo, None

    # ------------------------------------------------------------ arquivo
    @staticmethod
    def _limpar_nome(nome):
        return re.sub(r'[\\/:*?"<>|]', "_", nome).strip() or "rom.zip"

    def _nome_arquivo(self, resp, url):
        cd = resp.headers.get("Content-Disposition", "")
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd)
        nome = unquote(m.group(1)) if m else unquote(os.path.basename(urlparse(url).path))
        return self._limpar_nome(nome)

    def pasta_destino(self, console):
        dl = self.cfg["download"]
        pasta = os.path.join(dl["pasta"], console) if dl["subpasta_por_console"] and console else dl["pasta"]
        os.makedirs(pasta, exist_ok=True)
        return pasta

    def baixar(self, url, pasta, referer):
        """Baixa o arquivo para a pasta. Devolve (caminho, status, bytes).
        Se a conexao cair no meio, comeca o arquivo de novo (ate o numero de tentativas)."""
        nome_url = self._limpar_nome(unquote(os.path.basename(urlparse(url).path)))
        if nome_url.lower().endswith(self.extensoes) and os.path.exists(os.path.join(pasta, nome_url)):
            return os.path.join(pasta, nome_url), "ja existia", 0

        tentativas = int(self.cfg["download"]["tentativas"])
        for n in range(1, tentativas + 1):
            try:
                return self._baixar_uma_vez(url, pasta, referer)
            except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError, requests.Timeout, Incompleto) as e:
                if n == tentativas:
                    raise
                espera = min(60, 2 ** n)
                self.ao_evento({"tipo": "aviso", "msg": f"Download caiu no meio ({type(e).__name__}): "
                                f"{nome_url} - comecando de novo em {espera}s ({n}/{tentativas - 1})"})
                self._dormir(espera)

    def _baixar_uma_vez(self, url, pasta, referer):
        r = self._pedir("GET", url, referer=referer, stream=True, timeout=self.cfg["download"]["timeout_arquivo"])
        with r:
            caminho = os.path.join(pasta, self._nome_arquivo(r, r.url))
            # o site lista o mesmo arquivo em links diferentes: so uma thread baixa cada arquivo
            with self._trava_nomes:
                if caminho in self._baixando or os.path.exists(caminho):
                    return caminho, "ja existia", 0
                self._baixando.add(caminho)
            tmp = f"{caminho}.{threading.get_ident()}.part"
            total = 0
            self._partes.add(tmp)
            try:
                with open(tmp, "wb") as f:
                    for bloco in r.iter_content(256 * 1024):
                        if self._parar.is_set():
                            raise Parado()
                        f.write(bloco)
                        total += len(bloco)
                esperado = r.headers.get("Content-Length")
                if esperado and esperado.isdigit() and int(esperado) != total and not r.headers.get("Content-Encoding"):
                    raise Incompleto(f"arquivo incompleto ({total} de {esperado} bytes)")
                self._mover(tmp, caminho)
            finally:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                finally:
                    self._partes.discard(tmp)
                    with self._trava_nomes:
                        self._baixando.discard(caminho)
            return caminho, "baixado", total

    def _mover(self, tmp, caminho):
        """os.replace com novas tentativas: no Windows o antivirus as vezes segura o arquivo por um instante."""
        for n in range(10):
            try:
                os.replace(tmp, caminho)
                return
            except PermissionError:
                if n == 9:
                    raise
                self._dormir(0.5)

    # ------------------------------------------------------------ execucao
    def executar(self, console, inicio=1, fim=None, so_links=False):
        """Varre as paginas de inicio ate fim (None = ate a ultima)."""

        def gerar():
            nonlocal fim
            pagina = inicio
            while fim is None or pagina <= fim:
                self._aguardar_vez()
                try:
                    jogos, sopa = self.links_dos_jogos(console, pagina)
                except Parado:
                    raise
                except Exception as e:
                    self.ao_evento({"tipo": "erro", "msg": f"pagina {pagina}: {e}"})
                    if fim is None:
                        raise RuntimeError(f"nao consegui abrir a pagina {pagina} para descobrir a ultima: {e}")
                    pagina += 1
                    continue
                if fim is None:
                    fim = max(inicio, self.ultima_pagina(console, sopa))
                    self.ao_evento({"tipo": "paginas", "inicio": inicio, "fim": fim})
                self.ao_evento({"tipo": "pagina", "pagina": pagina, "fim": fim, "jogos": len(jogos)})
                for url in jogos:
                    yield pagina, url
                pagina += 1

        if fim is not None:
            self.ao_evento({"tipo": "paginas", "inicio": inicio, "fim": fim})
        return self._rodar(gerar(), so_links)

    def executar_lista(self, itens, so_links=False):
        """Processa uma lista de (pagina, url_jogo), por exemplo para tentar de novo os erros."""
        itens = list(itens)
        self.ao_evento({"tipo": "lista", "total": len(itens)})
        return self._rodar(iter(itens), so_links)

    def _rodar(self, itens, so_links):
        cfg = self.cfg
        os.makedirs(cfg["download"]["pasta"], exist_ok=True)
        n, tam = limpar_parts_antigos(cfg["download"]["pasta"])
        if n:
            self.ao_evento({"tipo": "aviso", "msg": f"Apaguei {n} arquivo(s) .part de execucoes interrompidas ({tam / 1024 ** 2:,.0f} MB)"})
        caminho_csv = caminho_relatorio(cfg)
        novo = not os.path.exists(caminho_csv)
        trava_csv = threading.Lock()
        paralelo = max(1, int(cfg["download"]["paralelo"]))
        vagas = threading.BoundedSemaphore(paralelo * 2)  # deixa a proxima pagina engatilhada sem lotar a memoria
        resumo = {"motivo": "concluido"}

        def processar(pagina, url_jogo, w, fcsv):
            titulo, url_arq, status, arquivo, tamanho = "", "", "", "", 0
            try:
                self._aguardar_vez()
                titulo, url_arq = self.resolver_download(url_jogo)
                if not url_arq:
                    status = "link nao encontrado"
                elif so_links:
                    status = "so link"
                else:
                    arquivo, status, tamanho = self.baixar(url_arq, self.pasta_destino(console_da_url(url_jogo)), url_jogo)
            except Parado:
                return
            except Exception as e:
                status = f"erro: {e}"
            finally:
                vagas.release()
            with trava_csv:
                w.writerow([pagina, titulo, url_jogo, url_arq or "", status, arquivo])
                fcsv.flush()
            self.ao_evento({"tipo": "jogo", "pagina": pagina, "titulo": titulo or url_jogo, "url_jogo": url_jogo,
                            "url_arquivo": url_arq or "", "status": status, "arquivo": arquivo, "bytes": tamanho})

        with open(caminho_csv, "a", newline="", encoding="utf-8") as fcsv:
            w = csv.writer(fcsv, delimiter=";")
            if novo:
                w.writerow(COLUNAS)
            pool = ThreadPoolExecutor(max_workers=paralelo)
            with _trava_robos:
                _robos.add(self)
            try:
                for pagina, url_jogo in itens:
                    while not vagas.acquire(timeout=0.2):
                        self._checar()
                    self._checar()
                    pool.submit(processar, pagina, url_jogo, w, fcsv)
            except Parado:
                resumo["motivo"] = "parado"
            except KeyboardInterrupt:
                self.ao_evento({"tipo": "aviso", "msg": "Parando e apagando os arquivos pela metade..."})
                self.parar()  # os downloads em andamento param no proximo bloco e apagam o .part
                raise
            except Exception as e:
                resumo.update(motivo="erro", msg=str(e))
            finally:
                pool.shutdown(wait=True)
                with _trava_robos:
                    _robos.discard(self)
        if self._parar.is_set():
            resumo["motivo"] = "parado"
        return resumo
