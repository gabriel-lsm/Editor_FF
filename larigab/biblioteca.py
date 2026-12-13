"""Catálogo: reconhece o que entra nas pastas, importa, renomeia, move e manda para a Lixeira."""
import datetime
import fnmatch
import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QFile, QObject, Signal

from . import caminhos, ffmpeg
from .banco import agora, qtd
from .config import ORGANIZACOES, PASTA_VARIACOES

VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}
NOME_DE_CAMERA = re.compile(r"^(VID|IMG|PXL|MVIMG|video|WhatsApp|Screenrecorder|\d{8})[_ -]", re.I)
NOME_EDITADO = re.compile(r"^(?P<nome>.+?)_(?:LONGO-)?(?:B(?P<base>\d+)-)?V(?P<v>\d+)(?:_(?P<suf>.*))?$", re.I)
PASTA_DATA = re.compile(r"^\d{2}-\d{2}-\d{4}")
SO_NA_NUVEM = 0x00400000                       # arquivo do OneDrive que ainda não foi baixado
SEM_CATEGORIA = "Sem Categoria"


def chave_produto(slug):
    """KIT-HIDRABENE-2 conta como KIT-HIDRABENE (regra do script)."""
    return re.sub(r"-\d{1,2}$", "", slug)


def de_camera(nome_arquivo):
    return bool(NOME_DE_CAMERA.match(Path(nome_arquivo).stem))


class Biblioteca(QObject):
    mudou = Signal()
    avanco = Signal(int, int)                  # leitura de vídeos: feitos, total
    aviso = Signal(str, str)                   # tipo, mensagem

    def __init__(self, banco, config):
        super().__init__()
        self.banco, self.config = banco, config
        self._trava = threading.RLock()
        self._parar = threading.Event()
        self._acordar = threading.Event()
        self._thread = None

    # ------------------------------------------------------------------ produtos
    def produto(self, nome, criar=True):
        """Acha pelo nome, código ou pasta (sem ligar para acento); cria se não existir."""
        nome = re.sub(r"\s+", " ", nome).strip()
        alvo = caminhos.slug(nome)
        if not nome:
            return None
        for p in self.banco.todos("SELECT id,nome,codigo,pasta FROM produtos"):
            if alvo and alvo in (caminhos.slug(p["nome"]), caminhos.slug(p["codigo"]), caminhos.slug(p["pasta"])):
                return p["id"]
        if not criar:
            return None
        return self.banco.inserir("produtos", nome=nome, codigo=alvo, pasta=caminhos.nome_seguro(nome),
                                  criado_em=agora())

    def pasta_do_produto(self, produto_id):
        p = self.banco.um("SELECT nome,pasta FROM produtos WHERE id=?", produto_id or 0)
        return caminhos.nome_seguro(p["pasta"] or p["nome"]) if p else SEM_CATEGORIA

    def salvar_produto(self, id_, **campos):
        campos["nome"] = re.sub(r"\s+", " ", campos["nome"]).strip()
        if not campos["nome"]:
            raise ValueError("Dê um nome ao produto.")
        if self.banco.valor("SELECT id FROM produtos WHERE nome=? COLLATE NOCASE AND id<>?", campos["nome"], id_ or 0):
            raise ValueError(f"Já existe um produto chamado “{campos['nome']}”.")
        campos["pasta"] = caminhos.nome_seguro(campos.get("pasta") or campos["nome"])
        for k in ("audios", "modelos"):
            if k in campos:
                campos[k] = json.dumps(campos[k], ensure_ascii=False)
        if id_:
            self.banco.atualizar("produtos", id_, **campos)
        else:
            id_ = self.banco.inserir("produtos", criado_em=agora(), **campos)
            self.banco.evento("produto", f"Produto cadastrado: {campos['nome']}")
        (self.config.originais / campos["pasta"]).mkdir(parents=True, exist_ok=True)
        self.mudou.emit()
        return id_

    def excluir_produto(self, id_):
        """Remove só o cadastro. Nenhum vídeo é apagado: eles ficam sem produto."""
        nome = self.banco.valor("SELECT nome FROM produtos WHERE id=?", id_)
        self.banco.executar("DELETE FROM produtos WHERE id=?", id_)
        self.banco.evento("produto", f"Produto removido do cadastro: {nome}")
        self.mudou.emit()

    # ------------------------------------------------------------------ varredura
    def varrer(self):
        """Confere as pastas com o catálogo. Devolve quantos vídeos novos apareceram."""
        if not self.config.configurado:
            return 0
        with self._trava:
            return self._varrer_originais() + self._varrer_editados()

    @staticmethod
    def _arquivos(raiz, ignorar=()):
        """None quando a pasta está inacessível: nesse caso nada pode ser marcado como sumido."""
        raiz = Path(raiz)
        if not raiz.is_dir():
            return None
        achados = []
        for pasta, subs, nomes in os.walk(raiz):
            subs[:] = [s for s in subs if not s.startswith(".") and
                       not any(fnmatch.fnmatch(s.upper(), x.upper()) for x in ignorar)]
            for n in nomes:
                if Path(n).suffix.lower() in VIDEOS and not n.startswith("."):
                    p = Path(pasta) / n
                    try:
                        achados.append((p, p.stat()))
                    except OSError:
                        continue
        return achados

    def _conferir(self, tabela, achados):
        """Marca sumidos, reconhece o que foi movido/renomeado por fora e devolve só os realmente novos."""
        vistos = {caminhos.chave(p): (p, st) for p, st in achados}
        conhecidos = {r["chave"]: r for r in self.banco.todos(f"SELECT id,chave,existe,tamanho,mtime FROM {tabela}")}
        mudou = False
        for k, r in list(conhecidos.items()):
            if k in vistos:
                st = vistos[k][1]
                if tabela == "originais" and r["tamanho"] != st.st_size and self._tem_historia(r["id"]):
                    self._aposentar(r["id"])             # mesmo nome, outro vídeo: PRODUTO (1) de uma leva nova
                    del conhecidos[k]
                    continue
                if not r["existe"]:
                    self.banco.atualizar(tabela, r["id"], existe=1)
                    mudou = True
                if r["tamanho"] != st.st_size:           # o conteúdo mudou: mede de novo
                    self.banco.atualizar(tabela, r["id"], tamanho=st.st_size, mtime=st.st_mtime, lido=0)
                    mudou = True
            elif r["existe"] and not Path(k).exists():
                self.banco.atualizar(tabela, r["id"], existe=0)
                r["existe"] = 0
                mudou = True
        sumidos = {(r["tamanho"], round(r["mtime"])): r["id"] for k, r in conhecidos.items()
                   if k not in vistos and not r["existe"]}
        novos = []
        for k, (p, st) in vistos.items():
            if k in conhecidos:
                continue
            antigo = sumidos.pop((st.st_size, round(st.st_mtime)), None)
            if antigo:
                self.banco.atualizar(tabela, antigo, caminho=str(p), chave=k, nome=p.name, existe=1)
                mudou = True
            elif st.st_size and time.time() - max(st.st_mtime, st.st_ctime) > 3 and self._livre_para_ler(p):
                novos.append((p, st, k))
        return novos, mudou

    def _tem_historia(self, id_):
        return self.banco.valor("""SELECT ja_editado OR EXISTS(SELECT 1 FROM editados WHERE original_id=o.id)
            OR EXISTS(SELECT 1 FROM tarefas WHERE original_id=o.id) FROM originais o WHERE id=?""", id_)

    def _aposentar(self, id_):
        """Guarda o registro antigo só como histórico e libera o caminho para o vídeo novo."""
        self.banco.executar("UPDATE originais SET chave=chave||'|antigo-'||id, existe=0 WHERE id=?", id_)

    @staticmethod
    def _livre_para_ler(p):
        """Enquanto o Windows copia um arquivo, ele fica travado para escrita."""
        try:
            with open(p, "rb+"):
                return True
        except PermissionError:
            return not os.access(p, os.W_OK)             # só leitura não é cópia em andamento
        except OSError:
            return False

    def _varrer_originais(self):
        raiz = self.config.originais
        achados = self._arquivos(raiz)
        if achados is None:
            return 0
        with self.banco.transacao():
            novos, mudou = self._conferir("originais", achados)
            ignorados = self._ignorados() if novos else {}
            for r in self.banco.todos("SELECT nome FROM originais WHERE existe=0") if ignorados else []:
                ignorados.pop(r["nome"].lower(), None)       # o catálogo já conheceu o antigo: este é outro vídeo
            for p, st, k in novos:
                rel = p.relative_to(raiz).parts
                prod = None
                if len(rel) > 1 and caminhos.slug(rel[0]) != caminhos.slug(SEM_CATEGORIA):
                    prod = self.produto(rel[0])
                elif len(rel) == 1 and self.config["produto_pelo_nome"] and not de_camera(p.name):
                    prod = self.produto(chave_produto(caminhos.slug(p.stem)))
                self.banco.inserir("originais", caminho=str(p), chave=k, nome=p.name, tamanho=st.st_size,
                                   mtime=st.st_mtime, adicionado_em=agora(), produto_id=prod,
                                   ja_editado=int(p.name.lower() in ignorados and
                                                  datetime.date.fromtimestamp(st.st_mtime) <= ignorados[p.name.lower()]))
            if novos:
                self.banco.evento("importacao", qtd(len(novos), "original novo", "originais novos") + " no catálogo",
                                  "\n".join(p.name for p, *_ in novos[:200]))
        if novos or mudou:
            self.mudou.emit()
        return len(novos)

    def _varrer_editados(self):
        raiz = self.config.editados
        achados = self._arquivos(raiz, [x.strip() for x in self.config["ignorar_pastas"].split(";") if x.strip()])
        if achados is None:
            return 0
        pessoas = {}
        for p in self.config["pessoas"]:
            pessoas[p.lower()] = pessoas[self.config.pasta_da_pessoa(p).lower()] = p
        with self.banco.transacao():
            novos, mudou = self._conferir("editados", achados)
            originais = {caminhos.slug(Path(o["nome"]).stem): o for o in
                         self.banco.todos("SELECT id,nome,produto_id,mtime FROM originais WHERE existe=1")} if novos else {}
            produtos = {}
            for p, st, k in novos:
                rel = [x for x in p.relative_to(raiz).parts[:-1] if x.lower() != PASTA_VARIACOES.lower()]
                pessoa = next((pessoas[x.lower()] for x in rel if x.lower() in pessoas), "")
                m = NOME_EDITADO.match(p.stem)
                nome = m["nome"] if m else ""
                orig = originais.get(caminhos.slug(nome)) if nome else None
                if orig and st.st_mtime < orig["mtime"]:     # editado antes de o bruto existir: é de outra leva
                    orig = None
                prod = orig["produto_id"] if orig else None
                if not prod:
                    ultima = rel[-1] if rel else ""
                    if ultima and ultima.lower() not in pessoas and not PASTA_DATA.match(ultima) \
                            and ultima not in (SEM_CATEGORIA, "Ajustes"):
                        alvo = ultima
                    else:
                        alvo = chave_produto(caminhos.slug(nome)) if nome and not de_camera(nome) else ""
                    if alvo and alvo not in produtos:
                        produtos[alvo] = self.produto(alvo)
                    prod = produtos.get(alvo)
                quando = datetime.datetime.fromtimestamp(st.st_mtime).isoformat(sep=" ", timespec="seconds")
                base = self.banco.inserir("bases", original_id=orig["id"] if orig else None, produto_id=prod,
                                          numero=int(m["base"] or m["v"]) if m else 1, pessoa=pessoa,
                                          modo="importado", criado_em=quando)
                self.banco.inserir("editados", caminho=str(p), chave=k, nome=p.name, tamanho=st.st_size,
                                   mtime=st.st_mtime, criado_em=quando, pessoa=pessoa, produto_id=prod,
                                   original_id=orig["id"] if orig else None, base_id=base,
                                   versao=int(m["v"]) if m and m["base"] else 1, origem="importado")
            if novos:
                self.banco.evento("importacao", qtd(len(novos), "editado novo", "editados novos") + " no catálogo",
                                  "\n".join(p.name for p, *_ in novos[:200]))
        if novos or mudou:
            self.mudou.emit()
        return len(novos)

    # ------------------------------------------------------------------ convivência com o script antigo
    def _ignorados(self):
        """{nome: dia em que o script o editou}. A data vem do cabeçalho de cada leva e é indispensável:
        os nomes se repetem, e PRODUTO (4).mp4 de hoje não é o PRODUTO (4).mp4 da semana passada."""
        feitos = {}
        for f in ("oferta_relampago_feitos.txt", "brutos_ignorar.txt"):
            p = Path(self.config["pasta_projeto"]) / "_trabalho" / f
            if not p.is_file():
                continue
            dia = datetime.date.fromtimestamp(p.stat().st_mtime)
            for linha in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.search(r"(\d{2})/(\d{2})/(\d{4})", linha) if linha.startswith("#") else None
                if m:
                    try:
                        dia = datetime.date(int(m[3]), int(m[2]), int(m[1]))
                    except ValueError:
                        pass
                elif linha.strip() and not linha.startswith("#"):
                    feitos[linha.strip().lower()] = dia
        return feitos

    def anotar_no_script_antigo(self, nome):
        """Mantém o EDITAR VIDEOS.bat em dia: ele não refaz o que o aplicativo já fez."""
        p = Path(self.config["pasta_projeto"]) / "_trabalho" / "brutos_ignorar.txt"
        hoje = datetime.date.today()
        if p.is_file() and self._ignorados().get(nome.lower()) != hoje:
            texto = p.read_text(encoding="utf-8", errors="ignore")
            cabecalhos = [x for x in texto.splitlines() if x.startswith("#")]
            titulo = "" if cabecalhos and f"{hoje:%d/%m/%Y}" in cabecalhos[-1] else \
                f"# Editados pelo Lari & Gab Editor em {hoje:%d/%m/%Y}\n"
            with open(p, "a", encoding="utf-8") as f:
                f.write(("" if texto.endswith("\n") or not texto else "\n") + titulo + nome + "\n")

    # ------------------------------------------------------------------ leitura em segundo plano
    def ler_pendentes(self):
        """Mede e gera miniaturas do que ainda não foi lido. Roda na thread de vigia."""
        if not (ffmpeg.achar("ffprobe") and ffmpeg.achar("ffmpeg")):
            return
        for tabela in ("originais", "editados"):
            linhas = self.banco.todos(f"SELECT id,caminho FROM {tabela} WHERE lido=0 AND existe=1 ORDER BY id DESC")
            if not linhas:
                continue
            feitos, ultimo = 0, time.time()
            with ThreadPoolExecutor(3) as ex:
                for _ in ex.map(lambda r: self._ler(tabela, r), linhas):
                    feitos += 1
                    if self._parar.is_set():
                        return
                    if time.time() - ultimo > 2 or feitos == len(linhas):
                        ultimo = time.time()
                        self.avanco.emit(feitos, len(linhas))
                        self.mudou.emit()

    def _ler(self, tabela, r):
        if self._parar.is_set():
            return
        p = Path(r["caminho"])
        try:
            if getattr(p.stat(), "st_file_attributes", 0) & SO_NA_NUVEM:
                self.banco.atualizar(tabela, r["id"], lido=2, erro="Só na nuvem (OneDrive). Baixe o arquivo para usar.")
                return
            info = ffmpeg.medir(p)
            if not info["tem_video"] or info["duracao"] <= 0:
                raise ffmpeg.ErroFFmpeg("O arquivo não tem vídeo.")
            mini = caminhos.subpasta("miniaturas") / f"{tabela[0]}{r['id']}.jpg"
            try:
                ffmpeg.miniatura(p, mini, min(1.0, info["duracao"] / 3))
            except (ffmpeg.ErroFFmpeg, OSError):
                mini = ""
            campos = dict(duracao=info["duracao"], largura=info["largura"], altura=info["altura"],
                          miniatura=str(mini), lido=1, erro="")
            if tabela == "originais":
                campos.update(fps=info["fps"], tem_audio=int(info["tem_audio"]))
            self.banco.atualizar(tabela, r["id"], **campos)
        except FileNotFoundError:
            pass
        except Exception as e:                  # um arquivo ruim não pode parar a leitura dos outros
            self.banco.atualizar(tabela, r["id"], lido=2, erro=str(e)[:500])

    # ------------------------------------------------------------------ vigia das pastas
    def iniciar_vigia(self):
        self._thread = threading.Thread(target=self._vigiar, daemon=True, name="vigia")
        self._thread.start()

    def acordar(self):
        self._acordar.set()

    def _vigiar(self):
        ultimo_erro = ""
        while not self._parar.is_set():
            self._acordar.clear()
            try:
                self.varrer()
                self.ler_pendentes()
                ultimo_erro = ""
            except Exception as e:
                if not self._parar.is_set() and str(e) != ultimo_erro:      # não repete o mesmo aviso
                    ultimo_erro = str(e)
                    self.aviso.emit("erro", f"Não consegui conferir as pastas: {e}")
            self._acordar.wait(15)

    def parar(self):
        self._parar.set()
        self._acordar.set()
        if self._thread:
            self._thread.join(15)

    # ------------------------------------------------------------------ ações nos arquivos
    def importar(self, arquivos, produto_id=None, mover=False, progresso=None):
        """Copia (ou move) vídeos para a pasta de originais. Devolve (quantos, erros)."""
        ok, erros = 0, []
        arquivos = [Path(a) for a in arquivos]
        pasta = self.config.originais / self.pasta_do_produto(produto_id)
        pasta.mkdir(parents=True, exist_ok=True)
        for n, a in enumerate(arquivos):
            if progresso:
                progresso(n, len(arquivos), a.name)
            parcial = None
            try:
                if a.suffix.lower() not in VIDEOS:
                    raise ValueError("não é um vídeo aceito")
                if caminhos.dentro(a, self.config.originais):
                    raise ValueError("já está na pasta de originais")
                if not mover and shutil.disk_usage(pasta).free < a.stat().st_size + 1e9:
                    raise OSError("não há espaço suficiente no disco")
                alvo = caminhos.livre(pasta / a.name)
                if mover:
                    shutil.move(str(a), alvo)
                else:
                    parcial = alvo.with_name(alvo.name + ".parcial")
                    shutil.copy2(a, parcial)
                    parcial.rename(alvo)
                st = alvo.stat()
                with self._trava, self.banco.transacao():
                    antigo = self.banco.um("SELECT id,tamanho FROM originais WHERE chave=?", caminhos.chave(alvo))
                    if antigo and antigo["tamanho"] != st.st_size:
                        self._aposentar(antigo["id"])
                        antigo = None
                    if antigo:
                        self.banco.atualizar("originais", antigo["id"], existe=1, lido=0, produto_id=produto_id)
                    else:
                        self.banco.inserir("originais", caminho=str(alvo), chave=caminhos.chave(alvo), nome=alvo.name,
                                           tamanho=st.st_size, mtime=st.st_mtime, adicionado_em=agora(), produto_id=produto_id)
                ok += 1
            except (OSError, ValueError) as e:
                if parcial:
                    parcial.unlink(missing_ok=True)
                erros.append(f"{a.name}: {e}")
        if ok:
            self.banco.evento("importacao", f"{qtd(ok, 'vídeo importado', 'vídeos importados')} para {pasta.name}")
            self.mudou.emit()
            self.acordar()
        return ok, erros

    def _registro(self, tabela, id_):
        r = self.banco.um(f"SELECT * FROM {tabela} WHERE id=?", id_)
        if not r:
            raise ValueError("Este vídeo não está mais no catálogo.")
        if not Path(r["caminho"]).is_file():
            raise FileNotFoundError(f"O arquivo não está mais em {r['caminho']}")
        return r

    def _mudar_caminho(self, tabela, r, alvo):
        origem, alvo = Path(r["caminho"]), Path(alvo)
        so_maiusculas = caminhos.chave(origem) == caminhos.chave(alvo)
        if alvo.exists() and not so_maiusculas:
            raise FileExistsError(f"Já existe um arquivo chamado “{alvo.name}” nessa pasta.")
        alvo.parent.mkdir(parents=True, exist_ok=True)
        try:
            if origem.drive.lower() == alvo.drive.lower():
                origem.rename(alvo)
            else:
                shutil.move(str(origem), alvo)
        except PermissionError:
            raise PermissionError(f"“{origem.name}” está em uso (sendo editado, no player ou em outro programa).") from None
        self.banco.executar(f"DELETE FROM {tabela} WHERE chave=? AND id<>?", caminhos.chave(alvo), r["id"])
        self.banco.atualizar(tabela, r["id"], caminho=str(alvo), chave=caminhos.chave(alvo), nome=alvo.name, existe=1)

    @staticmethod
    def _ids(tabela, r):
        return {"original_id": r["id"]} if tabela == "originais" else \
            {"editado_id": r["id"], "original_id": r["original_id"]}

    def renomear(self, tabela, id_, novo_nome):
        r = self._registro(tabela, id_)
        origem = Path(r["caminho"])
        nome = caminhos.nome_seguro(novo_nome, "")
        if not nome:
            raise ValueError("Digite um nome válido.")
        if Path(nome).suffix.lower() != origem.suffix.lower():
            nome += origem.suffix
        with self._trava:
            self._mudar_caminho(tabela, r, origem.with_name(nome))
        self.banco.evento("arquivo", f"Renomeado: {r['nome']} → {nome}", **self._ids(tabela, r))
        self.mudou.emit()

    def mover_para(self, tabela, id_, pasta):
        r = self._registro(tabela, id_)
        alvo = Path(pasta) / r["nome"]
        if caminhos.chave(alvo) == caminhos.chave(r["caminho"]):
            return
        with self._trava:
            self._mudar_caminho(tabela, r, caminhos.livre(alvo))
        self.banco.evento("arquivo", f"Movido: {r['nome']}", f"Para {pasta}", **self._ids(tabela, r))
        self.mudou.emit()

    def excluir(self, tabela, id_):
        """Manda para a Lixeira do Windows; o histórico continua no banco."""
        r = self.banco.um(f"SELECT * FROM {tabela} WHERE id=?", id_)
        if not r:
            return
        if tabela == "originais" and self.banco.valor(
                "SELECT COUNT(*) FROM tarefas WHERE original_id=? AND status IN ('pendente','processando')", id_):
            raise ValueError(f"“{r['nome']}” ainda tem vídeos na fila. Cancele ou espere terminar.")
        with self._trava:
            if Path(r["caminho"]).is_file() and not QFile.moveToTrash(r["caminho"]):
                raise OSError(f"Não consegui mandar “{r['nome']}” para a Lixeira. Ele pode estar em uso.")
            self.banco.atualizar(tabela, id_, existe=0)
        self.banco.evento("arquivo", f"Enviado para a Lixeira: {r['nome']}", r["caminho"], **self._ids(tabela, r))
        self.mudou.emit()

    def definir_produto(self, tabela, ids, produto_id, mover=True):
        """Associa a um produto e, se pedido, leva o arquivo para a pasta dele. Versões irmãs vão juntas."""
        erros = []
        for i in ids:
            r = self.banco.um(f"SELECT * FROM {tabela} WHERE id=?", i)
            if not r:
                continue
            if tabela == "originais":
                self.banco.atualizar(tabela, i, produto_id=produto_id)
                irmaos = [r]
            else:
                irmaos = self.banco.todos("SELECT * FROM editados WHERE existe=1 AND (id=? OR base_id=?)", i, r["base_id"])
                for e in irmaos:
                    self.banco.atualizar(tabela, e["id"], produto_id=produto_id)
                if r["base_id"]:
                    self.banco.atualizar("bases", r["base_id"], produto_id=produto_id)
            if not mover:
                continue
            for e in irmaos:
                try:
                    pasta = self.config.originais / self.pasta_do_produto(produto_id) if tabela == "originais" \
                        else self.pasta_de_saida(e["pessoa"], produto_id, e["criado_em"], e["versao"])
                    self.mover_para(tabela, e["id"], pasta)
                except (OSError, ValueError) as ex:
                    erros.append(str(ex))
        nome = self.banco.valor("SELECT nome FROM produtos WHERE id=?", produto_id or 0) or SEM_CATEGORIA
        self.banco.evento("produto", f"Produto de {qtd(len(ids), 'vídeo')} agora é {nome}")
        self.mudou.emit()
        return erros

    def pasta_de_saida(self, pessoa, produto_id, quando=None, versao=1):
        molde = ORGANIZACOES[self.config["organizacao"]][1]
        data = datetime.datetime.fromisoformat(quando) if quando else datetime.datetime.now()
        partes = {"{pessoa}": caminhos.nome_seguro(self.config.pasta_da_pessoa(pessoa) or "Sem Pessoa"),
                  "{produto}": self.pasta_do_produto(produto_id), "{data}": data.strftime("%d-%m-%Y")}
        p = self.config.editados
        for parte in molde.split("/"):
            p = p / partes[parte]
        return self.pasta_da_versao(p, versao)

    def pasta_da_versao(self, pasta, versao):
        """A original da edição (V1) fica na pasta; as variações, na subpasta delas."""
        pasta = Path(pasta)
        if versao > 1 and self.config["separar_variacoes"] and pasta.name.lower() != PASTA_VARIACOES.lower():
            return pasta / PASTA_VARIACOES
        return pasta

    @staticmethod
    def fora_da_subpasta(e):
        return e["versao"] > 1 and Path(e["caminho"]).parent.name.lower() != PASTA_VARIACOES.lower()

    def separar_variacoes(self, ids):
        """Leva variações já prontas para a subpasta, dentro da pasta em que estão. Devolve (movidas, erros)."""
        n, erros = 0, []
        for i in ids:
            e = self.banco.um("SELECT * FROM editados WHERE id=? AND existe=1", i)
            if not e or not self.fora_da_subpasta(e):
                continue
            try:
                self.mover_para("editados", i, Path(e["caminho"]).parent / PASTA_VARIACOES)
                n += 1
            except (OSError, ValueError) as ex:
                erros.append(str(ex))
        return n, erros

    def trocar_pessoa(self, base_ids, pessoa):
        """Passa o vídeo-base inteiro (com todas as versões) para outra pessoa."""
        erros = []
        for b in base_ids:
            base = self.banco.um("SELECT * FROM bases WHERE id=?", b)
            if not base or base["pessoa"] == pessoa:
                continue
            if self.banco.valor("SELECT COUNT(*) FROM tarefas WHERE base_id=? AND status='processando'", b):
                erros.append("Há versões sendo geradas agora; espere terminar para trocar a pessoa.")
                continue
            videos = self.banco.todos("SELECT * FROM editados WHERE base_id=? AND existe=1", b)
            try:
                for e in videos:
                    self.mover_para("editados", e["id"], self.pasta_de_saida(pessoa, e["produto_id"], e["criado_em"], e["versao"]))
                    self.banco.atualizar("editados", e["id"], pessoa=pessoa)
            except (OSError, ValueError) as ex:
                erros.append(str(ex))
                continue
            for t in self.banco.todos("SELECT id,destino,params FROM tarefas WHERE base_id=? AND "
                                      "status IN ('pendente','erro','cancelado')", b):
                params = dict(json.loads(t["params"]), pessoa=pessoa)
                novo = self.pasta_de_saida(pessoa, base["produto_id"], base["criado_em"], params.get("versao", 1)) / Path(t["destino"]).name
                self.banco.atualizar("tarefas", t["id"], destino=str(novo), params=json.dumps(params, ensure_ascii=False))
            self.banco.atualizar("bases", b, pessoa=pessoa, modo="manual")
            self.banco.evento("distribuicao", f"Vídeo-base passou de {base['pessoa'] or 'ninguém'} para {pessoa}",
                              "\n".join(e["nome"] for e in videos), original_id=base["original_id"])
        self.mudou.emit()
        return erros
