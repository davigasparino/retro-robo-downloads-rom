# retro-robo-downloads-rom

Robô em Python que percorre as páginas de listagem de ROMs do [Retrostic](https://www.retrostic.com), encontra o link de download de cada jogo e salva os arquivos numa pasta, registrando tudo em um CSV.

Tem uma **interface** no navegador (escolher console e páginas, acompanhar o progresso, ver o histórico, tentar de novo os erros, editar as configurações) e também a **linha de comando**.

Roda no Windows, no Mac e no Linux.

## Requisitos

- Python 3.10 ou mais novo ([python.org](https://www.python.org/downloads/)). No Windows, marque "Add python.exe to PATH" na instalação.

## Abrir a interface

**Windows:** dê dois cliques em `iniciar.bat`.

**Mac:** no Terminal, uma vez só, rode `chmod +x iniciar.command` na pasta do projeto. Depois é só dar dois cliques em `iniciar.command` (se o Mac bloquear, clique com o botão direito > Abrir).

Na primeira vez ele cria o ambiente (`.venv`) e instala as dependências. Depois abre o navegador em `http://127.0.0.1:8765`. Para encerrar, feche a janela do terminal.

A interface só aceita conexões do próprio computador.

### Telas

- **Download:** console (a lista vem do site), página inicial e final ou "até a última página", downloads ao mesmo tempo, espera entre visitas. Botões para iniciar, pausar/retomar e parar. Mostra progresso, ritmo, tempo que falta e cada jogo processado.
- **Histórico:** último resultado de cada jogo, com filtro por console, resultado e busca. O botão "Tentar de novo os erros" refaz só os jogos que deram erro ou ficaram sem link.
- **Configurações:** pasta de destino (com botão "Escolher…" que abre a janela de pastas do sistema), velocidade, tentativas, tempos limite, extensões aceitas e as URLs e padrões do site. O botão "Testar com estes valores" confere se o robô ainda acha os jogos e o link de download antes de salvar.

## Configurações

Ficam em `config.json`, na pasta do projeto. O arquivo é criado quando você salva pela interface e não vai para o git, então cada computador tem as suas. Sem ele, valem os padrões:

| Configuração | Padrão |
|---|---|
| Pasta de destino | `D:\retro-games-rom-downloads` no Windows com drive D:; senão `retro-games-rom-downloads` dentro da pasta do usuário (ex.: `/Users/voce/retro-games-rom-downloads` no Mac) |
| Downloads ao mesmo tempo | 10 |
| Espera entre visitas ao site | 0 s |
| Tentativas quando o site falha | 3 |
| URL base | `https://www.retrostic.com` |
| Página de listagem | `{base}/pt/roms/{console}/page/{pagina}` |

Se o site mudar de endereço ou de formato, ajuste as URLs e os padrões na tela de Configurações e use o botão de teste.

## Linha de comando

Usa as mesmas configurações do `config.json`; as opções abaixo valem só para aquela execução.

```bash
# Windows: .\.venv\Scripts\python.exe   Mac/Linux: .venv/bin/python
python robo.py --inicio 1 --fim 1                  # só a página 1
python robo.py --inicio 1 --fim ultima             # todas as páginas
python robo.py --inicio 39 --fim ultima            # da página 39 até o final
python robo.py --inicio 1 --fim 5 --so-links       # só gera o CSV com os links
python robo.py --inicio 1 --fim ultima --paralelo 30 --espera 0
```

| Opção | O que faz |
|---|---|
| `--console` | Console no site (`snes`, `gba`, `n64`, `nds`, `ps-1`...) |
| `--inicio` | Primeira página da listagem |
| `--fim` | Última página, ou `ultima` para ir até o final (o robô lê o número na paginação do site) |
| `--saida` | Pasta onde salvar |
| `--paralelo` | Quantos jogos ao mesmo tempo |
| `--espera` | Segundos entre visitas às páginas do site, somando todos os downloads (0 = sem freio) |
| `--so-links` | Não baixa nada, só registra os links no CSV |

## Velocidade e bloqueios

Com `espera` 0, quem manda na velocidade é o número de downloads ao mesmo tempo. Se começarem a aparecer erros `403` ou `429`, o site está freando: o robô já tenta de novo sozinho, mas se continuar, pare, espere alguns minutos e use uma espera de 0.3 a 0.5 s.

## Resultado

- Os arquivos vão para a pasta de destino (ou uma subpasta por console, se ligar essa opção).
- O `relatorio.csv` fica na pasta de destino, separado por `;`, com as colunas `pagina`, `titulo`, `url_jogo`, `url_arquivo`, `status` e `arquivo`.
- Os status possíveis são `baixado`, `ja existia`, `so link`, `link nao encontrado` e `erro: ...`.

## Interromper e continuar

Pare pela interface, com `Ctrl+C` ou fechando a janela do terminal: os downloads em andamento são cancelados e os pedaços (`.part`) apagados. Ao rodar de novo, os arquivos que já existem são pulados.

Se o processo morrer de vez (queda de energia, processo finalizado pelo Gerenciador de Tarefas), os `.part` que sobrarem são apagados automaticamente na próxima execução (os que estão há mais de 10 minutos sem mudar).

## Arquivos

| Arquivo | O que é |
|---|---|
| `interface.py` + `web/` | Interface (servidor local + página) |
| `robo.py` | Linha de comando |
| `motor.py` | O robô em si, usado pelos dois |
| `config.py` | Padrões e validação das configurações |

## Aviso

Baixe apenas ROMs de jogos que você possui ou que podem ser distribuídos livremente. Respeite os termos de uso do site.
