"""Transforma 'estes originais + este modelo' em tarefas na fila."""
import copy
import json
import random
import re
import shutil
import uuid
from pathlib import Path

from . import caminhos, distribuicao, ffmpeg, modelos, planejador
from .banco import agora, qtd
from .biblioteca import de_camera

COM_NARRACAO = ("substituir", "misturar")


class Producao:
    def __init__(self, banco, config, biblioteca):
        self.banco, self.config, self.biblioteca = banco, config, biblioteca
        self._duracoes = {}

    # ---------------------------------------------------------------- áudio e imagem
    def caminho_audio(self, nome):
        """Vazio = áudio padrão; sem padrão, usa o único áudio da pasta."""
        nome = nome or self.config["audio_padrao"]
        if not nome:
            lista = self.config.arquivos_de_audio()
            return lista[0] if len(lista) == 1 else None
        p = Path(nome)
        return p if p.is_absolute() else self.config.audios / nome

    def caminho_imagem(self, nome):
        """Procura a arte na pasta de sobreposições e na _trabalho do script antigo."""
        if not nome:
            return ""
        p = Path(nome)
        opcoes = [p] if p.is_absolute() else [self.config.sobreposicoes / nome,
                                              Path(self.config["pasta_projeto"]) / "_trabalho" / nome,
                                              caminhos.recursos() / nome]
        return str(next((c for c in opcoes if c.is_file()), opcoes[0]))

    def duracao_audio(self, p):
        if not p:
            raise ValueError("Nenhum áudio escolhido. Defina o áudio padrão em Configurações.")
        if not Path(p).is_file():
            raise ValueError(f"Não achei o áudio {Path(p).name}.")
        k = (str(p), Path(p).stat().st_mtime)
        if k not in self._duracoes:
            self._duracoes[k] = ffmpeg.medir(p)["duracao"]
        return self._duracoes[k]

    def historico(self, original_id, duracao=0):
        """Montagens já feitas (ou na fila) com este original, inclusive as do script antigo."""
        saida = []
        for r in self.banco.todos("""SELECT e.trechos, e.nome, e.origem, b.numero FROM editados e
                                     LEFT JOIN bases b ON b.id=e.base_id WHERE e.original_id=?""", original_id):
            if r["trechos"]:
                t = json.loads(r["trechos"])
                saida.append((t["inicios"], t["quadros"] / t["fps"] / len(t["inicios"])))
            elif r["origem"] == "importado" and duracao and "ultimas-unidades" in r["nome"]:
                L = 449 // 7                          # o script sempre montava 7 trechos em 449 quadros a 30 fps
                N = (int((duracao - 0.3) * 30) // L) // 7
                if N and r["numero"] <= N:
                    saida.append(([i * L / 30 for i in range(7 * N) if i % N == r["numero"] - 1], L / 30))
        for r in self.banco.todos("""SELECT params FROM tarefas WHERE original_id=? AND tipo='montagem'
                                     AND status IN ('pendente','processando','erro')""", original_id):
            p = json.loads(r["params"])
            saida.append((p["trechos"], p["quadros"] / p["config"]["fps"] / len(p["trechos"])))
        return saida

    # ---------------------------------------------------------------- planejamento
    def planejar(self, original_ids, config, pessoa="", audio="", produto_id=None):
        """Prévia completa do que será feito, sem gravar nada.
        pessoa vazia = divisão automática. produto_id troca o produto de todos."""
        c = modelos.completar(config)
        if audio:
            c["audio"] = audio
        erros = modelos.validar(c)
        if erros:
            raise ValueError("\n".join(erros))
        itens, avisos, audios = [], [], {}
        versoes = {n: modelos.da_versao(c, n) for n in range(1, max(1, c["versoes"]) + 1)}
        for n, v in versoes.items():
            audios[n] = ("", 0, "")
            if v["audio_modo"] in COM_NARRACAO:
                p = self.caminho_audio(v["audio"])
                dur = self.duracao_audio(p)
                audios[n] = (Path(p).name, dur, str(p))
            if v["sobreposicao"] == "imagem" and not Path(self.caminho_imagem(v["imagem"])).is_file():
                raise ValueError(f"Não achei a imagem de sobreposição “{v['imagem']}”.")
        for oid in original_ids:
            o = self.banco.um("SELECT * FROM originais WHERE id=?", oid)
            if not o or not Path(o["caminho"]).is_file():
                avisos.append(f"{o['nome'] if o else oid}: o arquivo não está mais na pasta")
                continue
            prod = produto_id or o["produto_id"]
            if not prod and de_camera(o["nome"]):
                avisos.append(f"{o['nome']}: escolha o produto antes de editar (o nome é de câmera)")
                continue
            try:
                if not o["duracao"]:
                    o["duracao"] = ffmpeg.medir(o["caminho"])["duracao"]
                plano = planejador.planejar(c, o["duracao"], {n: a[:2] for n, a in audios.items()},
                                            self.historico(oid, o["duracao"]), oid)
            except (ffmpeg.ErroFFmpeg, planejador.MaterialCurto) as e:
                avisos.append(f"{o['nome']}: {e}")
                continue
            avisos += [f"{o['nome']}: {a}" for a in plano.avisos]
            for versoes_base in plano.bases:
                feitas, mantidas = [], []
                for v in versoes_base:
                    visual = {k: x for k, x in versoes[v.numero].items() if k not in ("variacoes", "versoes", "bases")}
                    visual["_versao"] = {k: x for k, x in visual["_versao"].items() if k != "nome"}
                    assinatura = (v.trechos, v.quadros, json.dumps(visual, sort_keys=True))
                    if assinatura in feitas:
                        avisos.append(f"{o['nome']}: a versão {v.numero} sairia idêntica a outra e foi descartada")
                        continue
                    feitas.append(assinatura)
                    mantidas.append(v)
                itens.append({"original": o, "produto_id": prod, "versoes": mantidas})
        pessoas = self.config["pessoas"]
        if pessoa:
            nomes = [pessoa] * len(itens)
        else:
            nomes = distribuicao.dividir([i["produto_id"] or 0 for i in itens],
                                         distribuicao.de_hoje(self.banco, pessoas), pessoas)
        for i, p in zip(itens, nomes):
            i["pessoa"] = p
        videos = sum(len(i["versoes"]) for i in itens)
        segundos = sum(v.quadros / c["fps"] for i in itens for v in i["versoes"])
        tamanho = segundos * ((c["maxrate"] or 16) + c["audio_kbps"] / 1000) / 8 * 1e6
        if c["limite_mb"]:
            tamanho = min(tamanho, videos * c["limite_mb"] * 1e6)
        return {"itens": itens, "avisos": avisos, "config": c, "versoes": versoes, "audios": audios,
                "modo": "manual" if pessoa else "auto", "videos": videos, "bytes": tamanho,
                "livre": shutil.disk_usage(self.config.editados).free}

    # ---------------------------------------------------------------- gravação na fila
    def _nome_base(self, o, produto_id):
        """Nome no padrão do script: o do arquivo; com nome de câmera usa o produto + final do arquivo."""
        s = caminhos.slug(Path(o["nome"]).stem)
        if s and not de_camera(o["nome"]):
            return s[:60]
        p = self.banco.um("SELECT nome,codigo FROM produtos WHERE id=?", produto_id or 0)
        prod = caminhos.slug(p["codigo"] or p["nome"]) if p else "BRUTO"
        return f"{prod[:45]}-{s.replace('-', '')[-6:]}"

    def enfileirar(self, plano, modelo_nome=""):
        """Grava bases e tarefas numa transação só. Devolve o lote."""
        lote = uuid.uuid4().hex[:12]
        with self.banco.transacao():
            ocupados = {caminhos.chave(r["destino"]) for r in self.banco.todos(
                "SELECT destino FROM tarefas WHERE status IN ('pendente','processando','erro')")}
            for i in plano["itens"]:
                o, prod = i["original"], i["produto_id"]
                if prod and not o["produto_id"]:
                    self.banco.atualizar("originais", o["id"], produto_id=prod)
                numero = 1 + (self.banco.valor("SELECT MAX(numero) FROM bases WHERE original_id=?", o["id"]) or 0)
                base = self.banco.inserir("bases", original_id=o["id"], produto_id=prod, numero=numero,
                                          pessoa=i["pessoa"], modo=plano["modo"], criado_em=agora())
                pasta = self.biblioteca.pasta_de_saida(i["pessoa"], prod)
                nome = self._nome_base(o, prod)
                for v in i["versoes"]:
                    cv = copy.deepcopy(plano["versoes"][v.numero])
                    suf = caminhos.slug(cv["sufixo"]).lower()
                    marca = f"B{numero}-V{v.numero}" if plano["config"]["versoes"] > 1 else f"V{numero}"
                    arq = f"{nome}_{marca}" + (f"_{suf}" if suf else "") + "." + cv["formato"]
                    destino = caminhos.livre(self.biblioteca.pasta_da_versao(pasta, v.numero) / arq, ocupados)
                    ocupados.add(caminhos.chave(destino))
                    params = {"config": cv, "trechos": v.trechos, "quadros": v.quadros, "partes": v.partes,
                              "audio": plano["audios"][v.numero][2],
                              "imagem": self.caminho_imagem(cv["imagem"]) if cv["sobreposicao"] == "imagem" else "",
                              "versao": v.numero, "versao_nome": cv["_versao"]["nome"], "modelo_nome": modelo_nome,
                              "pessoa": i["pessoa"], "produto_id": prod}
                    self._tarefa("montagem", lote, destino, params, o["id"], base)
            n = len({i["original"]["id"] for i in plano["itens"]})
            self.banco.evento("fila", f"{qtd(plano['videos'], 'vídeo')} na fila, de {qtd(n, 'original', 'originais')}",
                              f"Modelo: {modelo_nome}" if modelo_nome else "")
        return lote

    def _tarefa(self, tipo, lote, destino, params, original_id, base_id):
        return self.banco.inserir("tarefas", lote=lote, tipo=tipo, titulo=Path(destino).name, original_id=original_id,
                                  base_id=base_id, destino=str(destino), criado_em=agora(),
                                  params=json.dumps(params, ensure_ascii=False))

    # ---------------------------------------------------------------- a partir de um editado
    def nova_versao(self, editado_id, config, embaralhar=False):
        """Refaz um vídeo do aplicativo com outro texto, áudio ou filtro, sempre a partir do original."""
        e = self.banco.um("SELECT * FROM editados WHERE id=?", editado_id)
        if not e or not e["trechos"]:
            raise ValueError("Este vídeo foi feito fora do aplicativo, então não há receita para refazer. "
                             "Use Ferramentas para ajustá-lo.")
        o = self.banco.um("SELECT * FROM originais WHERE id=?", e["original_id"] or 0)
        if not o or not Path(o["caminho"]).is_file():
            raise ValueError("O vídeo original não está mais na pasta.")
        c = modelos.completar(config)
        c["_versao"] = dict({"zoom": 0, "espelhar": False}, **config.get("_versao", {}), )
        c["_versao"]["nome"] = "Nova versão"
        erros = modelos.validar(c)
        if erros:
            raise ValueError("\n".join(erros))
        audio, dur_a = None, 0
        if c["audio_modo"] in COM_NARRACAO:
            audio = self.caminho_audio(c["audio"])
            dur_a = self.duracao_audio(audio)
        quadros, partes = planejador.duracao_em_quadros(c, audio.name if audio else "", dur_a)
        ini = json.loads(e["trechos"])["inicios"]
        maior = (quadros // len(ini) + quadros % len(ini)) / c["fps"]
        dur_o = o["duracao"] or ffmpeg.medir(o["caminho"])["duracao"]
        ini = [round(max(0, min(s, dur_o - planejador.FOLGA_FIM - maior)), 4) for s in ini]
        if embaralhar:
            ini = planejador.embaralhar(ini, [ini], random.Random())
        usadas = [r["v"] for r in self.banco.todos("SELECT versao v FROM editados WHERE base_id=?", e["base_id"])]
        usadas += [json.loads(r["params"])["versao"] for r in self.banco.todos(
            "SELECT params FROM tarefas WHERE base_id=? AND status<>'concluido'", e["base_id"])]
        versao = 1 + max(usadas, default=1)
        raiz = re.sub(r"_(?:B(\d+)-)?V(\d+)(?=_|$)", lambda m: f"_B{m[1] or m[2]}-V{versao}", Path(e["nome"]).stem, count=1)
        destino = self._destino_livre(self.biblioteca.pasta_da_versao(Path(e["caminho"]).parent, versao) / f"{raiz}.{c['formato']}")
        params = {"config": c, "trechos": ini, "quadros": quadros, "partes": partes, "audio": str(audio or ""),
                  "imagem": self.caminho_imagem(c["imagem"]) if c["sobreposicao"] == "imagem" else "",
                  "versao": versao, "versao_nome": "Nova versão", "modelo_nome": e["modelo_nome"],
                  "pessoa": e["pessoa"], "produto_id": e["produto_id"], "pai_id": e["id"]}
        return self._tarefa("montagem", uuid.uuid4().hex[:12], destino, params, e["original_id"], e["base_id"])

    def _destino_livre(self, caminho):
        return caminhos.livre(caminho, {caminhos.chave(r["destino"]) for r in self.banco.todos(
            "SELECT destino FROM tarefas WHERE status IN ('pendente','processando','erro')")})

    def ferramenta(self, tabela, id_, p, rotulo="ajustado"):
        """Coloca um ajuste rápido na fila. O arquivo de origem nunca é alterado."""
        r = self.banco.um(f"SELECT * FROM {tabela} WHERE id=?", id_)
        if not r or not Path(r["caminho"]).is_file():
            raise FileNotFoundError("O vídeo não está mais na pasta.")
        c = modelos.completar(p["config"])
        p = dict(p, config=c, info=ffmpeg.medir(r["caminho"]), src=r["caminho"])
        total = p["info"]["duracao"]
        p["fim"] = min(p.get("fim") or total, total)
        if p["fim"] - p.get("inicio", 0) < 0.2:
            raise ValueError("O trecho escolhido é curto demais ou está fora do vídeo.")
        if p.get("modo_audio") in ("trocar", "misturar"):
            a = self.caminho_audio(p.get("novo_audio"))
            dur = self.duracao_audio(a)
            partes = modelos.partes_audio(c["partes"].get(a.name, "")) or [(0.0, dur)]
            p.update(novo_audio=str(a), partes=[(x, min(y, dur)) for x, y in partes if x < dur])
        if c["sobreposicao"] == "imagem":
            p["imagem"] = self.caminho_imagem(c["imagem"])
            if not Path(p["imagem"]).is_file():
                raise FileNotFoundError(f"Não achei a imagem {c['imagem']}.")
        editado = tabela == "editados"
        pasta = Path(r["caminho"]).parent if editado else \
            self.config.editados / "Ajustes" / self.biblioteca.pasta_do_produto(r["produto_id"])
        destino = self._destino_livre(pasta / f"{Path(r['nome']).stem}_{rotulo}.{c['formato']}")
        p.update(pessoa=r["pessoa"] if editado else "", produto_id=r["produto_id"], versao=r["versao"] if editado else 1,
                 versao_nome=rotulo.capitalize(), modelo_nome="Ferramentas", pai_id=r["id"] if editado else None)
        return self._tarefa("ferramenta", uuid.uuid4().hex[:12], destino, p,
                            r["original_id"] if editado else r["id"], r["base_id"] if editado else None)
