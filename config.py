"""
Configuracoes do robo.

Os valores padrao ficam aqui. O que o usuario muda (pela interface ou editando a mao)
vai para config.json, na pasta do projeto, e sobrepoe o padrao chave a chave.
"""

import copy
import json
import os
import re
import sys
import tempfile

PASTA_PROJETO = os.path.dirname(os.path.abspath(__file__))
ARQUIVO = os.path.join(PASTA_PROJETO, "config.json")
NOME_PASTA = "retro-games-rom-downloads"


def pasta_padrao():
    """D:\\retro-games-rom-downloads no Windows com drive D:; senao, dentro da pasta do usuario (Mac/Linux)."""
    if os.name == "nt" and os.path.isdir("D:\\"):
        return "D:\\" + NOME_PASTA
    return os.path.join(os.path.expanduser("~"), NOME_PASTA)

PADRAO = {
    "site": {
        # {base}, {console} e {pagina} sao trocados pelos valores na hora
        "url_base": "https://www.retrostic.com",
        "url_listagem": "{base}/pt/roms/{console}/page/{pagina}",
        "url_consoles": "{base}/pt/roms",
        # expressoes regulares aplicadas ao caminho dos links
        "padrao_jogo": r"/pt/roms/{console}/[a-z0-9\-]+-\d+/?$",
        "padrao_paginacao": r"/pt/roms/{console}/page/(\d+)",
        "padrao_console": r"^/pt/roms/([a-z0-9\-]+)/?$",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "idioma": "pt-BR,pt;q=0.9,en;q=0.8",
    },
    "download": {
        "pasta": pasta_padrao(),
        "subpasta_por_console": False,
        "paralelo": 10,
        "espera": 0.0,
        "tentativas": 3,
        "timeout_pagina": 30,
        "timeout_arquivo": 300,
        "extensoes": [
            ".zip", ".7z", ".rar", ".sfc", ".smc", ".gba", ".nds", ".z64", ".n64", ".nes", ".iso", ".chd",
            ".ws", ".wsc", ".gb", ".gbc", ".md", ".gen", ".sms", ".gg", ".pce", ".ngp", ".ngc", ".lnx",
            ".a26", ".a78", ".vb", ".32x", ".bin", ".cue", ".cdi", ".gdi", ".cso", ".pbp",
        ],
    },
    "interface": {
        "porta": 8765,
        "console_padrao": "snes",
    },
}


def _mesclar(base, extra):
    for chave, valor in extra.items():
        if isinstance(valor, dict) and isinstance(base.get(chave), dict):
            _mesclar(base[chave], valor)
        elif chave in base:
            base[chave] = valor
    return base


def carregar():
    cfg = copy.deepcopy(PADRAO)
    if os.path.exists(ARQUIVO):
        try:
            with open(ARQUIVO, encoding="utf-8") as f:
                _mesclar(cfg, json.load(f))
        except (OSError, ValueError) as e:
            print(f"Aviso: nao consegui ler {ARQUIVO} ({e}). Usando as configuracoes padrao.", file=sys.stderr)
    return cfg


def validar(cfg):
    """Devolve a configuracao normalizada, ou levanta ValueError com uma lista de problemas."""
    cfg = _mesclar(copy.deepcopy(PADRAO), cfg)
    erros = []
    site, dl, ui = cfg["site"], cfg["download"], cfg["interface"]

    for chave in ("url_base", "url_listagem", "url_consoles", "user_agent"):
        site[chave] = str(site[chave]).strip()
        if not site[chave]:
            erros.append(f"site.{chave}: nao pode ficar vazio")
    site["url_base"] = site["url_base"].rstrip("/")
    if not re.match(r"^https?://", site["url_base"]):
        erros.append("site.url_base: precisa comecar com http:// ou https://")
    for marca in ("{console}", "{pagina}"):
        if marca not in site["url_listagem"]:
            erros.append(f"site.url_listagem: precisa ter {marca}")
    for chave in ("padrao_jogo", "padrao_paginacao", "padrao_console"):
        try:
            re.compile(site[chave].replace("{console}", "snes"))
        except re.error as e:
            erros.append(f"site.{chave}: expressao invalida ({e})")

    def numero(secao, chave, tipo, minimo, maximo):
        try:
            v = tipo(secao[chave])
        except (TypeError, ValueError):
            erros.append(f"{chave}: precisa ser um numero")
            return
        if not minimo <= v <= maximo:
            erros.append(f"{chave}: use um valor entre {minimo} e {maximo}")
        secao[chave] = v

    numero(dl, "paralelo", int, 1, 64)
    numero(dl, "espera", float, 0, 60)
    numero(dl, "tentativas", int, 1, 10)
    numero(dl, "timeout_pagina", int, 5, 300)
    numero(dl, "timeout_arquivo", int, 10, 3600)
    numero(ui, "porta", int, 1024, 65535)

    if isinstance(dl["extensoes"], str):
        dl["extensoes"] = dl["extensoes"].replace(",", " ").split()
    dl["extensoes"] = sorted({("." + e.strip().lower().lstrip(".")) for e in dl["extensoes"] if e.strip()})
    if not dl["extensoes"]:
        erros.append("extensoes: informe pelo menos uma")
    dl["subpasta_por_console"] = bool(dl["subpasta_por_console"])

    dl["pasta"] = os.path.normpath(str(dl["pasta"]).strip()) if str(dl["pasta"]).strip() else ""
    if not dl["pasta"]:
        erros.append("pasta: informe a pasta de destino")
    else:
        problema = pasta_gravavel(dl["pasta"])
        if problema:
            erros.append(f"pasta: {problema}")

    if erros:
        raise ValueError(erros)
    return cfg


def pasta_gravavel(pasta):
    """Cria a pasta se preciso e confere se da para gravar nela. Devolve None ou a mensagem de erro."""
    try:
        os.makedirs(pasta, exist_ok=True)
        with tempfile.TemporaryFile(dir=pasta):
            pass
    except OSError as e:
        return f"nao foi possivel gravar em {pasta} ({e.strerror or e})"
    return None


def salvar(cfg):
    cfg = validar(cfg)
    tmp = ARQUIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ARQUIVO)
    return cfg


def restaurar_padrao():
    if os.path.exists(ARQUIVO):
        os.remove(ARQUIVO)
    return carregar()
