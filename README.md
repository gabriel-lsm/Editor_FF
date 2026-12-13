# Lari & Gab Editor

Aplicativo para Windows que organiza, edita em lote e distribui vídeos de TikTok Shop. Evolução do script `editar_rapido.py`. Funciona sem internet.

## Como rodar

Precisa de Windows 10 ou 11, Python 3.11 ou mais novo e FFmpeg no PATH.

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
```

Na pasta do projeto:

```powershell
python -m pip install -r requirements.txt
python main.py
```

Depois disso, dois cliques em `iniciar.bat` abrem o aplicativo.

Na primeira vez ele pergunta a pasta principal. Se ela já tiver `Bruto`, `Editados` e `Meus áudios`, essas pastas são usadas como estão: nada é movido.

## Uso no dia a dia

1. Coloque os vídeos na pasta de originais ou arraste para a tela **Originais**. Eles aparecem em até 15 segundos.
2. Selecione os vídeos e clique em **Editar selecionados**.
3. Escolha produto, modelo, áudio, versões e quem recebe. A janela mostra quantos vídeos saem, o espaço e o tempo antes de começar.
4. Acompanhe na **Fila**. Dá para pausar, cancelar, refazer erros e fechar: a fila continua de onde parou.
5. Os prontos aparecem em **Editados**.

| Tela | Para quê |
|---|---|
| Painel | Números da produção, por pessoa e por dia |
| Originais / Editados | Ver, reproduzir, renomear, mover, excluir (Lixeira), detalhes |
| Produtos | Cadastro, áudios e modelos de cada produto, juntar duplicados |
| Distribuição | Quem recebeu o quê e trocar a pessoa |
| Modelos | Todas as configurações da edição, com prévia |
| Ferramentas | Cortar, velocidade, som, texto, 9:16, converter, miniatura |
| Histórico | Tudo o que aconteceu, inclusive erros |

### Vídeo-base e versão

- **Vídeo-base** é uma montagem. Dois vídeos-base do mesmo original nunca usam o mesmo trecho na mesma leva.
- **Versões** são a original da edição (V1) e as variações dela (V2, V3...), com outra ordem, trechos, texto, cor ou ajuste visual.
- As variações ficam numa subpasta `Variações`, ao lado das originais. Dá para desligar em Configurações. Em **Editados**, o filtro de versões mostra só originais ou só variações, e o menu do botão direito leva as antigas para a subpasta.
- A divisão entre as pessoas conta vídeos-base. As versões ficam sempre juntas.

Modelos que já vêm prontos:

- **Oferta Relâmpago · 3 versões**: 1 vídeo-base por original, em 3 versões.
- **Oferta Relâmpago · clássico**: igual ao script, com o máximo de vídeos-base e 1 versão de cada.

### Nomes dos arquivos

`KIT-HIDRABENE_B1-V2_ultimas-unidades.mp4` é a base 1, versão 2. Com uma versão só, o nome segue o script: `KIT-HIDRABENE_V1_ultimas-unidades.mp4`.

O produto vem da subpasta do original ou do nome do arquivo (`KIT-HIDRABENE-2` conta como `KIT-HIDRABENE`). Vídeo com nome de câmera (`VID_...`) precisa que você escolha o produto.

## Onde ficam os dados

- Banco, miniaturas e registros: `C:\Users\SEU-USUARIO\.lari-gab-editor`. Ficam fora do OneDrive porque a sincronização pode corromper o banco.
- Cópia de segurança: `Banco de Dados\copia-de-seguranca.db`, na pasta principal, a cada hora e ao fechar. Para restaurar, feche o aplicativo, apague `larigab.db`, `larigab.db-wal` e `larigab.db-shm` e coloque a cópia no lugar com o nome `larigab.db`.

## Garantias

- Nunca altera nem apaga um original sozinho. Excluir manda para a Lixeira.
- Nunca sobrescreve: se o nome existir, cria `nome (2).mp4`.
- O vídeo só vai para a pasta final depois de conferidas a duração e a sincronia.
- A fila pausa sozinha se o disco ficar com menos de 3 GB (ajustável).

## Limites

- O texto já gravado num vídeo não pode ser apagado. Nos vídeos feitos no aplicativo, **Nova versão** refaz a partir do original com outro texto ou sem texto. Os do script antigo não têm essa receita guardada.
- A edição usa o processador (x264), como o script.

## Estrutura do código

```
main.py                  entrada
larigab/
  banco.py               SQLite
  config.py              configurações e pastas
  modelos.py             modelos de edição
  planejador.py          escolha dos trechos e variações
  distribuicao.py        divisão entre as pessoas
  motor.py, texto.py     comandos do FFmpeg e texto sobreposto
  ffmpeg.py              executar, pausar, cancelar, medir
  biblioteca.py          pastas, importação, arquivos
  producao.py, fila.py   planejamento e processamento em segundo plano
  consultas.py           leituras das telas
  ui/                    interface (PySide6)
testes/                  testes com FFmpeg de verdade
ferramentas_dev/         gerador opcional do .exe portátil
```

## Testes

```powershell
python -m unittest discover testes
```

Um deles compara o resultado com o do `editar_rapido.py` original: imagem e som saem idênticos. Ele é pulado se o script não estiver no computador.

## Gerar um .exe (opcional)

```powershell
python -m pip install pyinstaller
python ferramentas_dev/gerar_exe.py
```

Cria uma pasta portátil em `dist/`, sem instalador. O FFmpeg continua necessário no PATH, ou coloque `ffmpeg.exe` e `ffprobe.exe` ao lado do `.exe`.
