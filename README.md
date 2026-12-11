# retro-robo-downloads-rom

Robô em Python que percorre as páginas de listagem de ROMs do [Retrostic](https://www.retrostic.com), encontra o link de download de cada jogo e salva os arquivos numa pasta, registrando tudo em um CSV.

O padrão é SNES, mas dá para trocar o console com `--console`.

## Como funciona

1. Abre as páginas de listagem (`/pt/roms/<console>/page/N`).
2. Pega o link de cada jogo.
3. Envia o formulário de download do jogo. O site mostra um contador de 6 segundos e só depois redireciona para o arquivo; o robô lê o link direto do JavaScript da página, sem precisar esperar.
4. Baixa o arquivo (vários ao mesmo tempo) e anota o resultado em `relatorio.csv`.

## Requisitos

- Python 3.10 ou mais novo

## Instalação

```powershell
git clone https://github.com/davigasparino/retro-robo-downloads-rom.git
cd retro-robo-downloads-rom
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

No Linux/macOS, ative a venv com `source .venv/bin/activate`.

Se o PowerShell disser que a execução de scripts está desabilitada, pule a ativação e chame o Python da venv direto: `.\.venv\Scripts\python.exe robo.py ...`

## Uso

```powershell
python robo.py --inicio 1 --fim 1                 # baixa só a página 1
python robo.py --inicio 1 --fim ultima            # baixa todas as páginas
python robo.py --inicio 39 --fim ultima           # da página 39 até o final
python robo.py --inicio 1 --fim 5 --so-links      # só gera o CSV com os links, sem baixar
python robo.py --inicio 1 --fim ultima --paralelo 10 --espera 1
```

### Opções

| Opção | Padrão | O que faz |
|---|---|---|
| `--inicio` | `1` | Primeira página da listagem |
| `--fim` | `1` | Última página da listagem. Use `ultima` para ir até o final (o robô lê o número na paginação do site) |
| `--console` | `snes` | Console no site (`snes`, `gba`, `n64`, `nds`, `ps-1`...) |
| `--saida` | `D:\retro-games-rom-downloads` | Pasta onde salvar |
| `--paralelo` | `5` | Quantos downloads ao mesmo tempo |
| `--espera` | `2` | Segundos entre cada visita às páginas do site (somando todos os downloads) |
| `--so-links` | — | Não baixa nada, só registra os links no CSV |

### Velocidade

Quem limita a velocidade é o `--espera`, não o `--paralelo`: o robô abre no máximo uma página de jogo a cada `--espera` segundos. Com o padrão (2 s), cada página de listagem com 30 jogos leva cerca de 1 minuto. Como os arquivos são pequenos, passar de 5 para 10 ou 20 em paralelo quase não muda o tempo; para ir mais rápido, diminua o `--espera`.

Diminuir demais o `--espera` aumenta a chance de bloqueio pelo Cloudflare do site (erros `403` ou `429`). Se acontecer, pare, espere alguns minutos e rode de novo com uma espera maior.

## Resultado

- Os arquivos vão para a pasta de saída (padrão `D:\retro-games-rom-downloads`).
- O `relatorio.csv` fica na mesma pasta, separado por `;`, com as colunas `pagina`, `titulo`, `url_jogo`, `url_arquivo`, `status` e `arquivo`.
- Os status possíveis são `baixado`, `ja existia`, `so link`, `link nao encontrado` e `erro: ...`.

## Interromper e continuar

Para parar, aperte `Ctrl+C`. Ao rodar de novo, os arquivos que já existem são pulados, então dá para continuar de onde parou. Se sobrar algum arquivo `.part` na pasta de saída, ele é de um download interrompido e pode ser apagado.

## Aviso

Baixe apenas ROMs de jogos que você possui ou que podem ser distribuídos livremente. Respeite os termos de uso do site.
