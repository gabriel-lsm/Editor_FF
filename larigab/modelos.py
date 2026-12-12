"""Modelos de edição: tudo o que antes estava fixo no código do editar_rapido.py."""
import copy
import json
import re

from .banco import agora

BLOCO = {"texto": "", "tamanho": 60, "cor": "#FFFFFF", "fundo": "#000000", "fundo_ativo": True,
         "contorno": 0, "cor_contorno": "#000000"}

PADRAO = {
    # montagem
    "duracao": 0.0,                       # 0 = segue a duração do áudio
    "dividir_por": "quantidade",          # quantidade | duracao
    "pedacos": 7,
    "dur_pedaco": 2.1,
    "ordem": "intercalada",               # intercalada | sequencial | invertida | aleatoria
    "bases": 0,                           # vídeos-base por original; 0 = o máximo que o material der
    # áudio
    "audio": "",                          # nome do arquivo na pasta de áudios; vazio = áudio padrão
    "audio_modo": "substituir",           # substituir | misturar | original | mudo
    "partes": {"irma_larissa_15s.mp3": "0-6.90; 7.05-15.12"},   # por áudio: trechos usados; sem item = inteiro
    "volume_audio": 100,
    "volume_original": 20,
    # texto
    "sobreposicao": "imagem",             # nenhuma | imagem | texto
    "imagem": "texto_oferta_relampago.png",
    "blocos": [dict(BLOCO, texto="OFERTA RELÂMPAGO ⛈️", tamanho=58),
               dict(BLOCO, texto="últimas unidades!!!", tamanho=50, cor="#000000", fundo="#FFFFFF")],
    "fonte": "Segoe UI",
    "negrito": True,
    "texto_x": 50,                        # centro, em % da largura
    "texto_y": 272,                       # topo, em px num quadro de 1920
    # imagem
    "filtro": True,
    "brilho": 0.08, "gama": 1.15, "contraste": 1.06, "saturacao": 0.85, "vibracao": 0.7,
    "tom_tiktok": True,                   # colorbalance do filtro novo
    "limpar_ruido": True, "nitidez": 0.35,
    # exportação
    "largura": 1080, "altura": 1920, "encaixe": "cortar",   # cortar | desfocar | barras
    "fps": 30, "crf": 17, "preset": "medium", "maxrate": 12.0, "limite_mb": 24.5, "audio_kbps": 192,
    "formato": "mp4", "sufixo": "ultimas-unidades",
    # variações
    "versoes": 1,
    "variar_ordem": True, "variar_trechos": True, "variar_texto": True, "variar_cor": True, "variar_visual": True,
    "variacoes": [
        {"nome": "Variação 1", "texto1": "", "texto2": "acaba hoje!!!", "fundo1": "#D6002F", "fundo2": "",
         "cor1": "", "cor2": "", "brilho": 0.02, "saturacao": 0.05, "zoom": 3, "espelhar": False, "audio": ""},
        {"nome": "Variação 2", "texto1": "", "texto2": "corre que tá acabando!!!", "fundo1": "#6A1B9A", "fundo2": "",
         "cor1": "", "cor2": "", "brilho": -0.02, "saturacao": 0.0, "zoom": 5, "espelhar": False, "audio": ""},
    ],
}
VARIACAO = {"nome": "", "texto1": "", "texto2": "", "fundo1": "", "fundo2": "", "cor1": "", "cor2": "",
            "brilho": 0.0, "saturacao": 0.0, "zoom": 0, "espelhar": False, "audio": ""}


def novo(**trocas):
    c = copy.deepcopy(PADRAO)
    c.update(copy.deepcopy(trocas))
    return c


def completar(config):
    """Aceita configurações antigas/incompletas e preenche o que faltar."""
    c = novo(**{k: v for k, v in (config or {}).items() if k in PADRAO})
    c["blocos"] = [dict(BLOCO, **b) for b in c["blocos"]][:2]
    while len(c["blocos"]) < 2:
        c["blocos"].append(dict(BLOCO))
    c["variacoes"] = [dict(VARIACAO, **v) for v in c["variacoes"]]
    return c


def partes_audio(texto):
    """'0-6.90; 7.05-15.12' -> [(0.0, 6.9), (7.05, 15.12)]. Erro claro se estiver mal escrito."""
    partes = []
    for p in re.split(r"[;\n]", (texto or "").replace(",", ".")):
        if not p.strip():
            continue
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*", p)
        if not m or float(m[2]) <= float(m[1]):
            raise ValueError(f"Trecho de áudio inválido: “{p.strip()}”. Use o formato 0-6.90; 7.05-15.12")
        partes.append((float(m[1]), float(m[2])))
    return partes


def validar(c):
    erros = []
    try:
        for p in c["partes"].values():
            partes_audio(p)
    except ValueError as e:
        erros.append(str(e))
    if c["largura"] % 2 or c["altura"] % 2:
        erros.append("Largura e altura precisam ser números pares.")
    if c["audio_modo"] in ("original", "mudo") and not c["duracao"]:
        erros.append("Sem narração, informe a duração final do vídeo.")
    if c["sobreposicao"] == "imagem" and not c["imagem"]:
        erros.append("Escolha a imagem de sobreposição.")
    return erros


def da_versao(config, versao):
    """Configuração final de uma versão (1 = original da edição, 2 = primeira variação...)."""
    c = completar(config)
    extra = {"zoom": 0, "espelhar": False, "nome": "Original da edição"}
    if versao > 1:
        lista = c["variacoes"]
        v = lista[versao - 2] if versao - 2 < len(lista) else dict(VARIACAO)
        extra["nome"] = v["nome"] or f"Variação {versao - 1}"
        b1, b2 = c["blocos"]
        usa_texto = (c["variar_texto"] and (v["texto1"] or v["texto2"])) or \
                    (c["variar_cor"] and any(v[k] for k in ("fundo1", "fundo2", "cor1", "cor2")))
        if usa_texto and c["sobreposicao"] == "imagem":
            c["sobreposicao"] = "texto"       # a imagem pronta não muda de texto nem de cor
        if c["variar_texto"]:
            b1["texto"] = v["texto1"] or b1["texto"]
            b2["texto"] = v["texto2"] or b2["texto"]
        if c["variar_cor"]:
            for b, f, t in ((b1, v["fundo1"], v["cor1"]), (b2, v["fundo2"], v["cor2"])):
                b["fundo"] = f or b["fundo"]
                b["cor"] = t or b["cor"]
        if c["variar_visual"]:
            if not c["filtro"] and (v["brilho"] or v["saturacao"]):
                c.update(filtro=True, brilho=0.0, gama=1.0, contraste=1.0, saturacao=1.0, vibracao=0.0,
                         tom_tiktok=False)
            c["brilho"] = round(c["brilho"] + v["brilho"], 4)
            c["saturacao"] = round(c["saturacao"] + v["saturacao"], 4)
            extra["zoom"], extra["espelhar"] = v["zoom"], v["espelhar"]
        if v["audio"]:
            c["audio"] = v["audio"]
    c["_versao"] = extra
    return c


FABRICA = {
    "Oferta Relâmpago · 3 versões": novo(bases=1, versoes=3),
    "Oferta Relâmpago · clássico": novo(),
}


def instalar_fabrica(banco):
    if banco.valor("SELECT COUNT(*) FROM modelos"):
        return
    for nome, c in FABRICA.items():
        banco.inserir("modelos", nome=nome, config=json.dumps(c, ensure_ascii=False), fabrica=1, criado_em=agora())


def listar(banco):
    return [dict(m, config=completar(json.loads(m["config"]))) for m in banco.todos("SELECT * FROM modelos ORDER BY id")]


def carregar(banco, id_):
    m = banco.um("SELECT * FROM modelos WHERE id=?", id_)
    return dict(m, config=completar(json.loads(m["config"]))) if m else None


def salvar(banco, nome, config, id_=None):
    nome = nome.strip()
    if not nome:
        raise ValueError("Dê um nome ao modelo.")
    outro = banco.valor("SELECT id FROM modelos WHERE nome=? COLLATE NOCASE AND id<>?", nome, id_ or 0)
    if outro:
        raise ValueError(f"Já existe um modelo chamado “{nome}”.")
    erros = validar(config)
    if erros:
        raise ValueError("\n".join(erros))
    dados = json.dumps({k: v for k, v in config.items() if k in PADRAO}, ensure_ascii=False)
    if id_:
        banco.atualizar("modelos", id_, nome=nome, config=dados)
        return id_
    return banco.inserir("modelos", nome=nome, config=dados, criado_em=agora())
