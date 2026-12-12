"""Decide QUAIS trechos entram em cada vídeo. Só contas, sem tocar em arquivos.

Vocabulário: um *original* rende vários *vídeos-base* (montagens sem trecho repetido entre si) e
cada base rende *versões* (a original da edição + variações)."""
import random
from dataclasses import dataclass, field

from .modelos import partes_audio

FOLGA_FIM = 0.3          # o script original nunca usa os últimos 0,3 s do bruto


class MaterialCurto(ValueError):
    pass


@dataclass
class Versao:
    numero: int
    trechos: list                # início de cada trecho, em segundos
    quadros: int                 # duração total em quadros
    partes: list                 # pedaços da narração


@dataclass
class Plano:
    bases: list = field(default_factory=list)      # lista de listas de Versao
    maximo: int = 0
    avisos: list = field(default_factory=list)


def q(t, fps):
    return round(t * fps) / fps


def duracao_em_quadros(c, audio_nome, dur_audio):
    """(quadros, partes da narração). Com duração 0 o vídeo segue a narração, como no script."""
    fps = c["fps"]
    partes = []
    if c["audio_modo"] in ("substituir", "misturar") and dur_audio:
        partes = partes_audio(c["partes"].get(audio_nome, "")) or [(0.0, dur_audio)]
        partes = [(a, min(b, dur_audio)) for a, b in partes if a < dur_audio]
    if c["duracao"]:
        return round(c["duracao"] * fps), partes
    total = sum(q(b, fps) - q(a, fps) for a, b in partes)
    if total <= 0:
        raise ValueError("Escolha um áudio ou informe a duração final do vídeo.")
    return round(total * fps), partes


def quantos_pedacos(c, nf):
    if c["dividir_por"] == "duracao":
        return max(1, round(nf / c["fps"] / max(0.2, c["dur_pedaco"])))
    return max(1, int(c["pedacos"]))


def semelhanca(a, b):
    """0 = nada a ver, 1 = mesma montagem. Pesa abertura igual, mesma posição e mesma sequência."""
    if not a or not b:
        return 0.0
    n = max(len(a), len(b))
    pos = sum(x == y for x, y in zip(a, b)) / n
    pares_a, pares_b = set(zip(a, a[1:])), set(zip(b, b[1:]))
    seq = len(pares_a & pares_b) / max(1, n - 1)
    return round(0.5 * pos + 0.3 * seq + 0.2 * (a[0] == b[0]), 4)


def embaralhar(ids, anteriores, sorteio, tentativas=400):
    """A ordem menos parecida com tudo o que já existe."""
    melhor, nota = list(ids), max((semelhanca(ids, x) for x in anteriores), default=0)
    for _ in range(tentativas):
        if nota == 0:
            break
        t = list(ids)
        sorteio.shuffle(t)
        n = max((semelhanca(t, x) for x in anteriores), default=0)
        if n < nota:
            melhor, nota = t, n
    return melhor


def _uso(total, dur, historico):
    """Quantos segundos de cada trecho já apareceram em vídeos feitos antes deste original."""
    uso = [0.0] * total
    for inicios, tam in historico:
        for s in inicios:
            for i in range(max(0, int(s / dur) - 1), min(total, int((s + tam) / dur) + 2)):
                uso[i] += max(0.0, min(s + tam, (i + 1) * dur) - max(s, i * dur))
    return [round(u, 2) if u > 0.1 else 0.0 for u in uso]


def planejar(c, duracao_original, audios, historico=(), semente=0):
    """audios: {versao: (nome, duração)} com a chave 1 obrigatória.
    historico: [(inícios em s, duração do trecho)] dos vídeos já feitos com este original."""
    fps = c["fps"]
    nf, partes = duracao_em_quadros(c, *audios[1])
    P = quantos_pedacos(c, nf)
    L = nf // P
    if L < 1:
        raise ValueError("Há trechos demais para essa duração.")
    total = int((duracao_original - FOLGA_FIM) * fps) // L
    maximo = total // P
    if maximo < 1:
        raise MaterialCurto(f"curto demais: tem {duracao_original:.0f} s e precisa de pelo menos "
                            f"{L * P / fps + FOLGA_FIM:.0f} s")
    plano = Plano(maximo=maximo)
    quantas = min(c["bases"] or maximo, maximo)
    if c["bases"] > maximo:
        plano.avisos.append(f"só há material para {maximo} vídeo{'s' if maximo > 1 else ''}-base sem repetir trecho")

    sorteio = random.Random(f"{semente}-{len(historico)}")
    if c["ordem"] == "sequencial":
        grupos = [list(range(v * P, (v + 1) * P)) for v in range(maximo)]
    else:
        grupos = [[i for i in range(P * maximo) if i % maximo == v] for v in range(maximo)]
        if c["ordem"] == "invertida":
            grupos = [g[::-1] for g in grupos]
        elif c["ordem"] == "aleatoria":
            for g in grupos:
                sorteio.shuffle(g)
    uso = _uso(total, L / fps, historico)
    grupos.sort(key=lambda g: sum(uso[i] for i in g))       # menos usados primeiro (ordem estável)
    antigos = [[round(s * fps / L) for s in ini] for ini, _ in historico]

    escolhidos = grupos[:quantas]
    for k, g in enumerate(escolhidos):
        if any(semelhanca(g, a) > 0.6 for a in antigos):    # já existe um vídeo praticamente igual
            escolhidos[k] = embaralhar(g, antigos, sorteio)
    usados = {i for g in escolhidos for i in g}
    reserva = sorted((i for i in range(total) if i not in usados), key=lambda i: (uso[i], sorteio.random()))

    for g in escolhidos:
        feitos, versoes = [], []
        for n in range(1, max(1, c["versoes"]) + 1):
            ids = list(g)
            if n > 1:
                if c["variar_trechos"]:
                    trocar = min(P // 2, len(reserva))
                    for pos in sorted(sorteio.sample(range(P), trocar)):
                        ids[pos] = reserva.pop(0)
                if c["variar_ordem"]:
                    ids = embaralhar(ids, feitos + antigos, sorteio)
            feitos.append(ids)
            nfv, partes_v = duracao_em_quadros(c, *audios.get(n, audios[1]))
            limite = max(0.0, duracao_original - FOLGA_FIM - (nfv // P + nfv % P) / fps)
            versoes.append(Versao(n, [round(min(i * L / fps, limite), 4) for i in ids], nfv, partes_v))
        plano.bases.append(versoes)
    return plano


def tamanho_dos_trechos(quadros, n):
    """Quadros de cada trecho; a sobra vai para o último, como no script."""
    t = [quadros // n] * n
    t[-1] += quadros - sum(t)
    return t
