"""
Robo de download de ROMs - linha de comando.

Os padroes (pasta, paralelo, espera, URLs do site...) vem do config.json,
que pode ser editado pela interface (python interface.py).

Exemplos:
    python robo.py --inicio 25 --fim 25              # so a pagina 25
    python robo.py --inicio 1 --fim ultima           # todas as paginas
    python robo.py --inicio 39 --fim ultima          # da pagina 39 ate o final
    python robo.py --inicio 25 --fim 30 --so-links   # so lista os links, sem baixar
    python robo.py --inicio 1 --fim ultima --paralelo 30 --espera 0
"""

import argparse
import os
import sys
import threading

import config
from motor import Robo, ao_encerrar_processo, parar_todos


def pagina_fim(valor):
    """Aceita um numero ou 'ultima' (vai ate a ultima pagina do console)."""
    if valor.lower() in ("ultima", "última"):
        return None
    try:
        return int(valor)
    except ValueError:
        raise argparse.ArgumentTypeError("use um numero ou 'ultima'")


def main():
    cfg = config.carregar()
    dl = cfg["download"]
    p = argparse.ArgumentParser(description="Robo de download de ROMs")
    p.add_argument("--console", default=cfg["interface"]["console_padrao"])
    p.add_argument("--inicio", type=int, default=1, help="primeira pagina da listagem")
    p.add_argument("--fim", type=pagina_fim, default=1, help="ultima pagina da listagem, ou 'ultima' para ir ate o final")
    p.add_argument("--saida", default=dl["pasta"], help=f"pasta onde salvar (agora: {dl['pasta']})")
    p.add_argument("--espera", type=float, default=dl["espera"], help=f"segundos entre visitas ao site (agora: {dl['espera']})")
    p.add_argument("--paralelo", type=int, default=dl["paralelo"], help=f"downloads ao mesmo tempo (agora: {dl['paralelo']})")
    p.add_argument("--so-links", action="store_true", help="nao baixa, so gera o CSV")
    a = p.parse_args()

    dl.update(pasta=a.saida, espera=a.espera, paralelo=a.paralelo)
    try:
        cfg = config.validar(cfg)
    except ValueError as e:
        sys.exit("Configuracao invalida:\n  " + "\n  ".join(e.args[0]))

    trava = threading.Lock()

    def mostrar(ev):
        with trava:
            t = ev["tipo"]
            if t == "paginas":
                print(f"Paginas {ev['inicio']} a {ev['fim']} de {a.console}", flush=True)
            elif t == "pagina":
                print(f"\n=== Pagina {ev['pagina']}/{ev['fim']}: {ev['jogos']} jogos ({dl['paralelo']} em paralelo) ===", flush=True)
            elif t == "jogo":
                print(f"  {ev['status'][:60]:22} {ev['titulo']}", flush=True)
            elif t in ("aviso", "erro"):
                print(f"  [{t}] {ev['msg']}", flush=True)

    ao_encerrar_processo(parar_todos)  # fechar a janela tambem apaga os arquivos pela metade
    resumo = Robo(cfg, mostrar).executar(a.console, a.inicio, a.fim, a.so_links)
    if resumo["motivo"] == "erro":
        sys.exit(f"Erro: {resumo.get('msg')}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrompido.")
        os._exit(1)  # o motor ja parou os downloads e apagou os .part; um 2o Ctrl+C sai na hora
