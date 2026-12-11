"""
Robo simples para o Retrostic (SNES).

1. Abre as paginas de listagem  (https://www.retrostic.com/pt/roms/snes/page/N)
2. Pega o link de cada jogo     (/pt/roms/snes/<slug>-<id>)
3. Abre a pagina do jogo e segue o botao/formulario de download
4. Salva o arquivo na pasta de saida e registra tudo em um CSV

Instalar:
    pip install -r requirements.txt

Exemplos:
    python robo.py --inicio 25 --fim 25          # so a pagina 25
    python robo.py --inicio 1 --fim ultima       # todas as paginas
    python robo.py --inicio 39 --fim ultima      # da pagina 39 ate o final
    python robo.py --inicio 25 --fim 30 --so-links   # so lista os links, sem baixar
    python robo.py --inicio 1 --fim 10 --paralelo 10 --espera 1
"""

import argparse
import csv
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup

BASE = "https://www.retrostic.com"
LISTA_URL = BASE + "/pt/roms/{console}/page/{n}"
JOGO_RE = re.compile(r"/pt/roms/{console}/[a-z0-9\-]+-\d+/?$")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

PASTA_PADRAO = r"D:\retro-games-rom-downloads"

EXTENSOES = (".zip", ".7z", ".rar", ".sfc", ".smc")
JS_LINK_RE = re.compile(
    r"""(?:window\.)?location(?:\.href)?\s*=\s*["']([^"']+?\.(?:zip|7z|rar|sfc|smc))["']""", re.I
)


def sopa(sessao, url, referer=None, **kw):
    h = {"Referer": referer} if referer else {}
    r = sessao.get(url, headers=h, timeout=30, **kw)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser"), r


# ---------------------------------------------------------------- listagem
def links_dos_jogos(sessao, console, pagina):
    url = LISTA_URL.format(console=console, n=pagina)
    s, _ = sopa(sessao, url)
    padrao = re.compile(JOGO_RE.pattern.format(console=console))
    vistos, links = set(), []
    for a in s.find_all("a", href=True):
        href = urljoin(BASE, a["href"])
        caminho = urlparse(href).path
        if padrao.search(caminho) and href not in vistos:
            vistos.add(href)
            links.append(href)
    return links


def ultima_pagina(sessao, console):
    """Le a paginacao da primeira pagina da listagem e devolve o numero da ultima pagina."""
    s, _ = sopa(sessao, LISTA_URL.format(console=console, n=1))
    padrao = re.compile(r"/pt/roms/%s/page/(\d+)" % re.escape(console))
    numeros = [int(m.group(1)) for a in s.find_all("a", href=True) if (m := padrao.search(a["href"]))]
    return max(numeros, default=1)


def pagina_fim(valor):
    """Aceita um numero ou 'ultima' (vai ate a ultima pagina do console)."""
    if valor.lower() in ("ultima", "última"):
        return None
    try:
        return int(valor)
    except ValueError:
        raise argparse.ArgumentTypeError("use um numero ou 'ultima'")


# ---------------------------------------------------------------- download
def achar_link_arquivo(s, url_atual):
    """Procura um link direto para o arquivo da ROM na pagina."""
    for a in s.find_all("a", href=True):
        href = urljoin(url_atual, a["href"])
        caminho = urlparse(href).path.lower()
        if caminho.endswith(EXTENSOES):
            return href
    # links marcados como download (id/class/texto)
    for a in s.find_all("a", href=True):
        marca = " ".join([a.get("id", ""), " ".join(a.get("class", [])), a.get_text(" ", strip=True)]).lower()
        if "download-link" in marca or a.has_attr("download"):
            return urljoin(url_atual, a["href"])
    # link montado no JavaScript do contador (window.location.href = "...zip")
    for script in s.find_all("script"):
        m = JS_LINK_RE.search(script.string or script.get_text() or "")
        if m:
            return urljoin(url_atual, m.group(1))
    return None


def enviar_form_download(sessao, s, url_jogo):
    """Se a pagina do jogo tiver um <form> de download, envia ele e devolve a nova pagina."""
    forms = s.find_all("form")
    # prioriza o form cujo action aponta para /download
    forms.sort(key=lambda f: "/download" not in (f.get("action") or "").lower())
    for form in forms:
        acao = form.get("action") or ""
        texto = form.get_text(" ", strip=True).lower()
        if "download" in acao.lower() or "baixar" in texto or "download" in texto:
            destino = urljoin(url_jogo, acao or url_jogo)
            dados = {i["name"]: i.get("value", "") for i in form.find_all("input") if i.get("name")}
            metodo = form.get("method", "get").lower()
            if metodo == "post":
                r = sessao.post(destino, data=dados, headers={"Referer": url_jogo}, timeout=30)
            else:
                r = sessao.get(destino, params=dados, headers={"Referer": url_jogo}, timeout=30)
            r.raise_for_status()
            return BeautifulSoup(r.text, "html.parser"), r.url
    return None, None


def link_pagina_download(s, url_jogo):
    """Botao 'Baixar' que leva para uma pagina intermediaria."""
    for a in s.find_all("a", href=True):
        texto = a.get_text(" ", strip=True).lower()
        href = urljoin(url_jogo, a["href"])
        if ("baixar" in texto or "download" in texto or "/download" in href) and "/play" not in href:
            if href.rstrip("/") != url_jogo.rstrip("/"):
                return href
    return None


def resolver_download(sessao, url_jogo):
    """Devolve (titulo, url_do_arquivo) para a pagina de um jogo."""
    s, _ = sopa(sessao, url_jogo)
    h1 = s.find("h1")
    titulo = h1.get_text(" ", strip=True) if h1 else url_jogo.rsplit("/", 1)[-1]

    # 1) link direto ja na pagina do jogo
    arq = achar_link_arquivo(s, url_jogo)
    if arq:
        return titulo, arq

    # 2) formulario de download
    s2, url2 = enviar_form_download(sessao, s, url_jogo)
    if s2 is not None:
        arq = achar_link_arquivo(s2, url2)
        if arq:
            return titulo, arq

    # 3) botao que leva a uma pagina intermediaria
    inter = link_pagina_download(s, url_jogo)
    if inter:
        s3, r3 = sopa(sessao, inter, referer=url_jogo)
        arq = achar_link_arquivo(s3, r3.url)
        if arq:
            return titulo, arq

    return titulo, None


def nome_arquivo(resp, url):
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd)
    nome = unquote(m.group(1)) if m else unquote(os.path.basename(urlparse(url).path)) or "rom.zip"
    return re.sub(r'[\\/:*?"<>|]', "_", nome)


def baixar(sessao, url, pasta, referer):
    with sessao.get(url, headers={"Referer": referer}, stream=True, timeout=120) as r:
        r.raise_for_status()
        nome = nome_arquivo(r, r.url)
        caminho = os.path.join(pasta, nome)
        if os.path.exists(caminho):
            return caminho, "ja existia"
        tmp = f"{caminho}.{threading.get_ident()}.part"
        with open(tmp, "wb") as f:
            for bloco in r.iter_content(64 * 1024):
                f.write(bloco)
        os.replace(tmp, caminho)
        return caminho, "baixado"


# ---------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description="Robo de varredura do Retrostic")
    p.add_argument("--console", default="snes")
    p.add_argument("--inicio", type=int, default=1, help="primeira pagina da listagem")
    p.add_argument("--fim", type=pagina_fim, default=1,
                   help="ultima pagina da listagem, ou 'ultima' para ir ate o final")
    p.add_argument("--saida", default=PASTA_PADRAO, help=r"pasta onde salvar (padrao: D:\retro-games-rom-downloads)")
    p.add_argument("--espera", type=float, default=2.0, help="segundos entre requisicoes")
    p.add_argument("--so-links", action="store_true", help="nao baixa, so gera o CSV")
    p.add_argument("--paralelo", type=int, default=5, help="quantos downloads ao mesmo tempo")
    a = p.parse_args()

    os.makedirs(a.saida, exist_ok=True)
    csv_path = os.path.join(a.saida, "relatorio.csv")
    novo = not os.path.exists(csv_path)

    sessao = nova_sessao()
    trava_csv = threading.Lock()
    limitador = Limitador(a.espera)

    if a.fim is None:
        limitador.aguardar()
        a.fim = ultima_pagina(sessao, a.console)
        print(f"Ultima pagina de {a.console}: {a.fim}", flush=True)

    def processar(pagina, url_jogo, w, fcsv):
        s = sessao_da_thread()
        try:
            limitador.aguardar()  # so espaca as visitas as paginas do site; os downloads correm em paralelo
            titulo, url_arq = resolver_download(s, url_jogo)
            if not url_arq:
                status, arquivo = "link nao encontrado", ""
            elif a.so_links:
                status, arquivo = "so link", ""
            else:
                arquivo, status = baixar(s, url_arq, a.saida, url_jogo)
        except Exception as e:
            titulo, url_arq, status, arquivo = "", "", f"erro: {e}", ""
        with trava_csv:
            print(f"  {status:22} {titulo or url_jogo}", flush=True)
            w.writerow([pagina, titulo, url_jogo, url_arq or "", status, arquivo])
            fcsv.flush()

    with open(csv_path, "a", newline="", encoding="utf-8") as fcsv:
        w = csv.writer(fcsv, delimiter=";")
        if novo:
            w.writerow(["pagina", "titulo", "url_jogo", "url_arquivo", "status", "arquivo"])

        with ThreadPoolExecutor(max_workers=max(1, a.paralelo)) as pool:
            for pagina in range(a.inicio, a.fim + 1):
                try:
                    limitador.aguardar()
                    jogos = links_dos_jogos(sessao, a.console, pagina)
                except Exception as e:
                    print(f"[pagina {pagina}] erro: {e}")
                    continue
                print(f"\n=== Pagina {pagina}: {len(jogos)} jogos ({a.paralelo} em paralelo) ===", flush=True)
                tarefas = [pool.submit(processar, pagina, u, w, fcsv) for u in jogos]
                for t in tarefas:  # termina a pagina antes de ir para a proxima
                    t.result()


# ---------------------------------------------------------------- paralelismo
_local = threading.local()


def nova_sessao():
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def sessao_da_thread():
    """Cada thread usa sua propria sessao (requests.Session nao e garantidamente thread-safe)."""
    if not hasattr(_local, "sessao"):
        _local.sessao = nova_sessao()
    return _local.sessao


class Limitador:
    """Garante um intervalo minimo entre requisicoes as paginas do site, somando todas as threads."""

    def __init__(self, intervalo):
        self.intervalo = intervalo
        self.trava = threading.Lock()
        self.proximo = 0.0

    def aguardar(self):
        with self.trava:
            agora = time.monotonic()
            espera = self.proximo - agora
            self.proximo = max(agora, self.proximo) + self.intervalo
        if espera > 0:
            time.sleep(espera)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrompido.")
        os._exit(1)  # encerra na hora, sem esperar os downloads em andamento