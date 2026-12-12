"""Monta os comandos do FFmpeg e renderiza. É o coração do editar_rapido.py, agora configurável."""
import shutil
from pathlib import Path

from . import ffmpeg, texto
from .planejador import q, tamanho_dos_trechos

TOLERANCIA = 0.05


def filtro_cor(c):
    """Com os valores padrão devolve exatamente o filtro do script original."""
    if not c["filtro"]:
        return ""
    f = [f"eq=brightness={c['brilho']:g}:gamma={c['gama']:g}:contrast={c['contraste']:g}:saturation={c['saturacao']:g}"]
    if c["vibracao"]:
        f.append(f"vibrance=intensity={c['vibracao']:g}")
    if c["tom_tiktok"]:
        f.append("colorbalance=rm=0.02:gm=-0.04:gh=-0.03:bh=0.01")
    return ",".join(f)


def cadeia_imagem(c, rotulo, zoom=0, espelhar=False):
    """Encaixe no formato final + nitidez + filtro. Entra pelo fim da cadeia anterior."""
    W, H = c["largura"], c["altura"]
    if c["encaixe"] == "desfocar":
        enc = (f"split[{rotulo}f][{rotulo}t];[{rotulo}f]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
               f"boxblur=24:2[{rotulo}b];[{rotulo}t]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos"
               f"[{rotulo}n];[{rotulo}b][{rotulo}n]overlay=(W-w)/2:(H-h)/2")
    elif c["encaixe"] == "barras":
        enc = (f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
               f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black")
    else:
        enc = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}"
    f = [enc]
    if zoom:
        k = 1 + zoom / 100
        f.append(f"crop=trunc({W}/{k:.4f}/2)*2:trunc({H}/{k:.4f}/2)*2,scale={W}:{H}:flags=lanczos")
    if espelhar:
        f.append("hflip")
    if c["nitidez"]:
        f.append(f"cas={c['nitidez']:g}")
    if filtro_cor(c):
        f.append(filtro_cor(c))
    return ",".join(f) + ",format=yuv420p,setsar=1"


def preparar_sobreposicao(c, pasta, imagem=""):
    """Caminho do PNG a sobrepor, ou None."""
    if c["sobreposicao"] == "imagem":
        if not imagem or not Path(imagem).is_file():
            raise FileNotFoundError(f"Não achei a imagem de sobreposição: {imagem or c['imagem']}")
        return Path(imagem)
    if c["sobreposicao"] == "texto":
        destino = Path(pasta) / "texto.png"
        return destino if texto.desenhar(c, destino) is not None else None
    return None


def _sobrepor(c, entrada, saida, indice):
    W, H = c["largura"], c["altura"]
    x = "(W-w)/2" if c["texto_x"] == 50 else f"min(max(0\\,W*{c['texto_x'] / 100:g}-w/2)\\,W-w)"
    esc = f"scale=trunc(iw*{W / 1080:.5f}/2)*2:-2" if c["sobreposicao"] == "imagem" and W != 1080 else "null"
    return f"[{indice}:v]{esc}[ov];[{entrada}][ov]overlay={x}:{round(c['texto_y'] * H / 1920)}[{saida}]"


def _audio_narracao(c, partes, indice, dur, rotulo):
    """Corta as partes da narração com as mesmas micro-passagens do script e ajusta à duração."""
    f, fps = [], c["fps"]
    for k, (a, b) in enumerate(partes):
        a, b = q(a, fps), q(b, fps)
        d = b - a
        f.append(f"[{indice}:a]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS,aresample=48000,"
                 f"aformat=channel_layouts=stereo,afade=t=in:d=0.012,afade=t=out:st={max(0, d - 0.012):.4f}:d=0.012[n{k}]")
    vol = f",volume={c['volume_audio'] / 100:g}" if c["volume_audio"] != 100 else ""
    f.append("".join(f"[n{k}]" for k in range(len(partes))) +
             f"concat=n={len(partes)}:v=0:a=1{vol},apad,atrim=0:{dur:.4f}[{rotulo}]")
    return f


def codificador(c, maxrate):
    s = ["-c:v", "libx264", "-crf", c["crf"], "-preset", c["preset"], "-tune", "film", "-profile:v", "high"]
    if maxrate:
        s += ["-maxrate", f"{maxrate:.2f}M", "-bufsize", f"{2 * maxrate:.2f}M"]
    s += ["-c:a", "aac", "-b:a", f"{c['audio_kbps']}k", "-ar", "48000"]
    return s + (["-movflags", "+faststart"] if c["formato"] in ("mp4", "mov") else [])


def tentativas_de_bitrate(c, dur):
    """Primeira passada com o teto do modelo; se estourar o limite de MB, tenta com tetos menores."""
    if not c["limite_mb"]:
        return [c["maxrate"]]
    cabe = max(0.3, c["limite_mb"] * 8 * 0.94 / max(dur, 0.1) - c["audio_kbps"] / 1000)
    m = c["maxrate"] or cabe * 1.2
    return [m, min(m * 10 / 12, cabe), min(m * 10 / 12, cabe) * 0.8]


def codificar(proc, c, entradas, filtros, dur, saida, progresso):
    tetos = tentativas_de_bitrate(c, dur)
    for i, teto in enumerate(tetos):
        proc.rodar([*entradas, "-filter_complex", ";".join(filtros), "-map", "[v]", "-map", "[a]",
                    *codificador(c, teto), saida], dur, progresso)
        if not c["limite_mb"] or Path(saida).stat().st_size / 1e6 <= c["limite_mb"]:
            return
    raise ffmpeg.ErroFFmpeg(f"O vídeo não coube em {c['limite_mb']:g} MB. Aumente o limite ou reduza a duração.")


def conferir(saida, dur=None):
    """Garante que o arquivo está íntegro e sincronizado antes de ir para a pasta final."""
    info = ffmpeg.medir(saida)
    v, a = info["dur_video"] or info["duracao"], info["dur_audio"] or info["duracao"]
    if abs(v - a) > TOLERANCIA:
        raise ffmpeg.ErroFFmpeg(f"Sincronia errada (vídeo {v:.2f} s, áudio {a:.2f} s). O arquivo não foi salvo.")
    if dur and abs(info["duracao"] - dur) > 0.15:
        raise ffmpeg.ErroFFmpeg(f"Duração errada: saiu {info['duracao']:.2f} s e deveria ter {dur:.2f} s.")
    return info


def montar(proc, p, pasta_tmp, progresso=None):
    """Renderiza uma versão. p: config, src, tem_audio, trechos, quadros, partes, audio, imagem."""
    c, fps = p["config"], p["config"]["fps"]
    extra = c.get("_versao", {})
    n = len(p["trechos"])
    dur = p["quadros"] / fps
    usa_original = c["audio_modo"] in ("misturar", "original")
    entradas, f = [], []
    limpeza = "hqdn3d=2:2:3:3," if c["limpar_ruido"] else ""
    for j, (ini, qd) in enumerate(zip(p["trechos"], tamanho_dos_trechos(p["quadros"], n))):
        entradas += ["-ss", f"{ini:.4f}", "-t", f"{qd / fps + 0.3:.3f}", "-i", p["src"]]
        f.append(f"[{j}:v]{limpeza}fps={fps},trim=end_frame={qd},setpts=PTS-STARTPTS,"
                 f"{cadeia_imagem(c, f'e{j}', extra.get('zoom', 0), extra.get('espelhar', False))}[v{j}]")
        if usa_original and p["tem_audio"]:
            f.append(f"[{j}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,apad,"
                     f"atrim=0:{qd / fps:.4f},afade=t=in:d=0.012,afade=t=out:st={qd / fps - 0.012:.4f}:d=0.012[o{j}]")
    f.append("".join(f"[v{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[vc]")
    prox = n
    png = preparar_sobreposicao(c, pasta_tmp, p.get("imagem", ""))
    if png:
        entradas += ["-i", png]
        f.append(_sobrepor(c, "vc", "v", prox))
        prox += 1
    else:
        f.append("[vc]null[v]")
    faixas = []
    if c["audio_modo"] in ("substituir", "misturar"):
        if not p.get("audio") or not Path(p["audio"]).is_file():
            raise FileNotFoundError(f"Não achei o áudio: {p.get('audio') or '(nenhum escolhido)'}")
        entradas += ["-i", p["audio"]]
        f += _audio_narracao(c, p["partes"], prox, dur, "narr")
        faixas.append("narr")
    if usa_original and p["tem_audio"]:
        vol = c["volume_original"] / 100 if c["audio_modo"] == "misturar" else 1
        f.append("".join(f"[o{j}]" for j in range(n)) + f"concat=n={n}:v=0:a=1,volume={vol:g}[orig]")
        faixas.append("orig")
    if not faixas:
        f.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.4f}[a]")
    elif len(faixas) == 1:
        f.append(f"[{faixas[0]}]anull[a]")
    else:
        f.append("".join(f"[{x}]" for x in faixas) + f"amix=inputs={len(faixas)}:duration=longest:normalize=0,alimiter=limit=0.97[a]")
    saida = Path(pasta_tmp) / f"parcial.{c['formato']}"
    codificar(proc, c, entradas, f, dur, saida, progresso)
    return saida, conferir(saida, dur)


def ajustar(proc, p, pasta_tmp, progresso=None):
    """Ferramentas rápidas: corte, velocidade, áudio, texto, formato e 9:16 numa passada só.
    p: config (exportação/texto), src, info, inicio, fim, velocidade, redimensionar, novo_audio, modo_audio."""
    c, info = p["config"], p["info"]
    ini, fim = p.get("inicio", 0.0), p.get("fim") or info["duracao"]
    vel = p.get("velocidade", 1.0)
    if fim - ini < 0.2:
        raise ValueError("O trecho escolhido é curto demais.")
    dur = round((fim - ini) / vel * c["fps"]) / c["fps"]
    entradas = ["-ss", f"{ini:.3f}", "-t", f"{fim - ini + 0.3:.3f}", "-i", p["src"]]
    if p.get("redimensionar"):
        corpo = cadeia_imagem(c, "r", 0, p.get("espelhar", False))
    else:
        c["largura"], c["altura"] = info["largura"] // 2 * 2, info["altura"] // 2 * 2
        corpo = ",".join(x for x in (f"scale={c['largura']}:{c['altura']}", "hflip" if p.get("espelhar") else "",
                                     filtro_cor(c), "format=yuv420p,setsar=1") if x)
    f = [f"[0:v]setpts=(PTS-STARTPTS)/{vel:g},fps={c['fps']},{corpo},tpad=stop_mode=clone:stop_duration=1,"
         f"trim=end_frame={round(dur * c['fps'])},setpts=PTS-STARTPTS[vc]"]
    prox = 1
    png = preparar_sobreposicao(c, pasta_tmp, p.get("imagem", ""))
    if png:
        entradas += ["-i", png]
        f.append(_sobrepor(c, "vc", "v", prox))
        prox += 1
    else:
        f.append("[vc]null[v]")
    modo = p.get("modo_audio", "manter")               # manter | trocar | misturar | mudo
    faixas = []
    if modo in ("manter", "misturar") and info["tem_audio"]:
        tempo, resto = [], vel
        while resto > 2 or resto < 0.5:
            passo = 2 if resto > 2 else 0.5
            tempo.append(f"atempo={passo}")
            resto /= passo
        tempo.append(f"atempo={resto:g}")
        vol = f",volume={c['volume_original'] / 100:g}" if modo == "misturar" else ""
        f.append(f"[0:a]atrim=0:{fim - ini:.4f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
                 f"{','.join(tempo)}{vol},apad,atrim=0:{dur:.4f}[orig]")
        faixas.append("orig")
    if modo in ("trocar", "misturar"):
        if not p.get("novo_audio") or not Path(p["novo_audio"]).is_file():
            raise FileNotFoundError("Escolha o áudio que vai entrar no vídeo.")
        entradas += ["-i", p["novo_audio"]]
        f += _audio_narracao(c, p["partes"], prox, dur, "narr")
        faixas.append("narr")
    if not faixas:
        f.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.4f}[a]")
    elif len(faixas) == 1:
        f.append(f"[{faixas[0]}]anull[a]")
    else:
        f.append("[orig][narr]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.97[a]")
    saida = Path(pasta_tmp) / f"parcial.{c['formato']}"
    codificar(proc, c, entradas, f, dur, saida, progresso)
    return saida, conferir(saida, dur)


def quadro_de_previa(c, src, segundo, pasta_tmp, imagem=""):
    """Um quadro com filtro, encaixe e texto: a prévia do editor de modelos usa o mesmo caminho do vídeo final."""
    extra = c.get("_versao", {})
    entradas = ["-ss", f"{segundo:.2f}", "-i", src]
    f = [f"[0:v]{cadeia_imagem(c, 'p', extra.get('zoom', 0), extra.get('espelhar', False))}[vc]"]
    png = preparar_sobreposicao(c, pasta_tmp, imagem)
    if png:
        entradas += ["-i", png]
        f.append(_sobrepor(c, "vc", "vo", 1))
    f.append(f"[{'vo' if png else 'vc'}]scale=-2:960[v]")
    saida = Path(pasta_tmp) / "previa.jpg"
    ffmpeg.Processo().rodar([*entradas, "-filter_complex", ";".join(f), "-map", "[v]", "-frames:v", "1",
                             "-update", "1", "-q:v", "3", saida])
    return saida


def mover_sem_sobrescrever(origem, destino, tentativas=20):
    """Coloca o arquivo pronto no lugar. os.rename no Windows falha se o destino já existe."""
    from .caminhos import livre
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(tentativas):
        alvo = livre(destino)
        try:
            if Path(origem).drive.lower() == alvo.drive.lower():
                Path(origem).rename(alvo)
            else:                               # outro disco: copia com nome provisório e só então renomeia
                parcial = alvo.with_name(alvo.name + ".parcial")
                shutil.copy2(origem, parcial)
                parcial.rename(alvo)
                Path(origem).unlink(missing_ok=True)
            return alvo
        except FileExistsError:
            continue
    raise FileExistsError(f"Não consegui um nome livre para {destino.name}")
