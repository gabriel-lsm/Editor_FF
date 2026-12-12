"""Fila de processamento em segundo plano. O estado vive no banco, então sobrevive a quedas."""
import json
import logging
import os
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import caminhos, ffmpeg, motor
from .banco import agora, qtd

log = logging.getLogger("larigab.fila")


class Fila(QObject):
    mudou = Signal()                     # entrou, saiu ou trocou de estado
    progresso = Signal(int, float)       # tarefa, 0 a 1
    terminou = Signal(int, bool, str)    # tarefa, ok, mensagem
    vazia = Signal(int, int)             # prontos e erros desta rodada
    aviso = Signal(str, str)

    def __init__(self, banco, config, biblioteca):
        super().__init__()
        self.banco, self.config, self.biblioteca = banco, config, biblioteca
        self.cond = threading.Condition()
        self.pausada = True
        self._sair = False
        self._ativos = {}                # tarefa -> Processo
        self._threads = {}
        self._rodada = [0, 0]
        self._preparar_retomada()
        self._t = threading.Thread(target=self._despachar, daemon=True, name="fila")
        self._t.start()

    # ------------------------------------------------------------------ retomada
    def _preparar_retomada(self):
        """O que estava 'processando' quando o programa caiu volta para a fila."""
        n = self.banco.executar("UPDATE tarefas SET status='pendente', progresso=0 WHERE status='processando'").rowcount
        if n:
            self.banco.evento("fila", f"De volta à fila: {qtd(n, 'vídeo interrompido', 'vídeos interrompidos')}")
        shutil.rmtree(caminhos.pasta_dados() / "tmp", ignore_errors=True)
        if not self.pendentes():
            self.pausada = False

    def pendentes(self):
        return self.banco.valor("SELECT COUNT(*) FROM tarefas WHERE status='pendente'")

    @property
    def trabalhando(self):
        return bool(self._ativos)

    def limite(self):
        return self.config["juntos"] or max(1, min(3, (os.cpu_count() or 4) // 8))

    # ------------------------------------------------------------------ controles
    def iniciar(self):
        with self.cond:
            self.pausada = False
            for p in self._ativos.values():
                p.continuar()
            self.cond.notify_all()
        self.mudou.emit()

    def pausar(self):
        """Pausa de verdade: congela os FFmpeg em andamento, que depois continuam do mesmo ponto."""
        with self.cond:
            self.pausada = True
            for p in self._ativos.values():
                p.pausar()
        self.mudou.emit()

    def cancelar(self, ids):
        with self.cond:
            for i in ids:
                self.banco.executar("UPDATE tarefas SET status='cancelado', fim=? "
                                    "WHERE id=? AND status IN ('pendente','erro')", agora(), i)
                if i in self._ativos:
                    self._ativos[i].cancelar()
        self.mudou.emit()

    def cancelar_tudo(self):
        self.cancelar([r["id"] for r in self.banco.todos(
            "SELECT id FROM tarefas WHERE status IN ('pendente','processando')")])

    def repetir(self, ids=None):
        """Volta para a fila o que deu erro (ou as tarefas escolhidas, inclusive canceladas)."""
        with self.cond:
            if ids is None:
                ids = [r["id"] for r in self.banco.todos("SELECT id FROM tarefas WHERE status='erro' AND oculto=0")]
            for i in ids:
                self.banco.executar("UPDATE tarefas SET status='pendente', progresso=0, erro='' "
                                    "WHERE id=? AND status IN ('erro','cancelado')", i)
        self.iniciar()

    def limpar(self):
        """Tira da lista o que já acabou; o histórico continua guardado."""
        self.banco.executar("UPDATE tarefas SET oculto=1 WHERE status IN ('concluido','cancelado')")
        self.mudou.emit()

    def encerrar(self):
        """Fecha o programa: o que estava rodando volta a ser pendente."""
        with self.cond:
            self._sair = True
            for p in self._ativos.values():
                p.cancelar()
            self.cond.notify_all()
        self._t.join(5)
        for t in list(self._threads.values()):
            t.join(10)

    # ------------------------------------------------------------------ trabalho
    def _despachar(self):
        while True:
            with self.cond:
                if self._sair:
                    return
                try:
                    iniciou = self._proxima()
                except Exception:
                    log.exception("Falha ao buscar a próxima tarefa")
                    iniciou = False
                if not iniciou:
                    self.cond.wait(2)
                    continue
            self.mudou.emit()

    def _proxima(self):
        """Começa uma tarefa se houver vaga. Chamado com a trava em mãos."""
        if self.pausada or len(self._ativos) >= self.limite():
            return False
        r = self.banco.um("SELECT * FROM tarefas WHERE status='pendente' ORDER BY id LIMIT 1")
        if not r:
            if not self._ativos and any(self._rodada):
                self.vazia.emit(*self._rodada)
                self._rodada = [0, 0]
            return False
        livre = self._espaco()
        if livre < self.config["espaco_minimo_gb"]:
            self.pausada = True
            for p in self._ativos.values():
                p.pausar()
            self.aviso.emit("erro", f"Fila pausada: só há {livre:.1f} GB livres no disco. Libere espaço e continue.")
            self.banco.evento("erro", f"Fila pausada por falta de espaço ({livre:.1f} GB livres)")
            return True
        self.banco.atualizar("tarefas", r["id"], status="processando", inicio=agora(), progresso=0,
                             tentativas=r["tentativas"] + 1)
        proc = self._ativos[r["id"]] = ffmpeg.Processo()
        t = self._threads[r["id"]] = threading.Thread(target=self._executar, args=(r, proc), daemon=True)
        t.start()
        return True

    def _espaco(self):
        livres = []
        for p in (self.config.editados, caminhos.pasta_dados()):
            try:
                livres.append(shutil.disk_usage(p).free / 1e9)
            except OSError:
                pass
        return min(livres, default=999)

    def _executar(self, r, proc):
        pasta = caminhos.subpasta("tmp") / str(r["id"])
        final, msg = "erro", ""
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            self._fazer(r, proc, pasta)
            final, msg = "concluido", r["titulo"]
        except ffmpeg.Cancelado:
            final = "pendente" if self._sair else "cancelado"
        except Exception as e:
            msg = str(e) or type(e).__name__
            log.error("Tarefa %s (%s) falhou: %s", r["id"], r["titulo"], msg,
                      exc_info=not isinstance(e, (ffmpeg.ErroFFmpeg, FileNotFoundError, ValueError)))
        finally:
            shutil.rmtree(pasta, ignore_errors=True)
            try:
                if final != "concluido":                    # o sucesso já foi gravado junto com o vídeo
                    self.banco.atualizar("tarefas", r["id"], status=final, progresso=0,
                                         erro=msg if final == "erro" else "", fim=agora())
                if final == "erro":
                    self.banco.evento("erro", f"Erro em {r['titulo']}", msg, original_id=r["original_id"])
            finally:
                with self.cond:
                    self._ativos.pop(r["id"], None)
                    self._threads.pop(r["id"], None)
                    if final in ("concluido", "erro"):
                        self._rodada[final == "erro"] += 1
                    self.cond.notify_all()
        if not self._sair:
            if final in ("concluido", "erro"):
                self.terminou.emit(r["id"], final == "concluido", msg)
            self.mudou.emit()

    def _fazer(self, r, proc, pasta):
        p = json.loads(r["params"])
        ultimo = [-1.0]

        def andou(x):
            if abs(x - ultimo[0]) >= 0.01 or x >= 1:
                ultimo[0] = x
                self.progresso.emit(r["id"], x)

        pronto, info = self._ja_pronto(r, p)
        if not pronto:
            if r["tipo"] == "montagem":
                o = self.banco.um("SELECT caminho FROM originais WHERE id=?", r["original_id"] or 0)
                if not o or not Path(o["caminho"]).is_file():
                    raise FileNotFoundError("O vídeo original não está mais na pasta.")
                p["src"] = o["caminho"]
                p["tem_audio"] = p["config"]["audio_modo"] in ("original", "misturar") and \
                    ffmpeg.medir(o["caminho"])["tem_audio"]
                parcial, info = motor.montar(proc, p, pasta, andou)
            else:
                parcial, info = motor.ajustar(proc, p, pasta, andou)
            if proc.cancelado:
                raise ffmpeg.Cancelado()
            pronto = motor.mover_sem_sobrescrever(parcial, r["destino"])
        self._registrar(r, p, pronto, info)

    def _ja_pronto(self, r, p):
        """Se o programa caiu depois de salvar o vídeo e antes de anotar no banco, aproveita o arquivo."""
        destino = Path(r["destino"])
        if r["tentativas"] and destino.is_file():
            try:
                info = motor.conferir(destino)
                if "quadros" not in p or abs(info["duracao"] - p["quadros"] / p["config"]["fps"]) < 0.1:
                    return destino, info
            except ffmpeg.ErroFFmpeg:
                pass
        return None, None

    def _registrar(self, r, p, arquivo, info):
        c, st = p["config"], arquivo.stat()
        campos = dict(
            caminho=str(arquivo), chave=caminhos.chave(arquivo), nome=arquivo.name, tamanho=st.st_size, mtime=st.st_mtime,
            duracao=info["duracao"], largura=info["largura"], altura=info["altura"], criado_em=agora(),
            pessoa=p.get("pessoa", ""), produto_id=p.get("produto_id"), original_id=r["original_id"],
            base_id=r["base_id"], pai_id=p.get("pai_id"), versao=p.get("versao", 1), versao_nome=p.get("versao_nome", ""),
            config=json.dumps(c, ensure_ascii=False),
            trechos=json.dumps({"inicios": p["trechos"], "quadros": p["quadros"], "fps": c["fps"]}) if "trechos" in p else "",
            audio=Path(p.get("audio") or p.get("novo_audio") or "").name, modelo_nome=p.get("modelo_nome", ""),
            origem="app" if r["tipo"] == "montagem" else "ferramenta", lido=0, existe=1, status="pronto")
        if campos["produto_id"] and not self.banco.valor("SELECT 1 FROM produtos WHERE id=?", campos["produto_id"]):
            campos["produto_id"] = None                     # o produto foi removido enquanto estava na fila
        if campos["pai_id"] and not self.banco.valor("SELECT 1 FROM editados WHERE id=?", campos["pai_id"]):
            campos["pai_id"] = None
        falta = 1
        with self.banco.transacao():
            antigo = self.banco.valor("SELECT id FROM editados WHERE chave=?", campos["chave"])
            if antigo:                                      # a vigia das pastas viu o arquivo antes
                self.banco.atualizar("editados", antigo, **campos)
            eid = antigo or self.banco.inserir("editados", **campos)
            self.banco.atualizar("tarefas", r["id"], status="concluido", progresso=1, erro="", fim=agora(),
                                 destino=str(arquivo), titulo=arquivo.name)
            self.banco.evento("video", f"Vídeo pronto: {arquivo.name}", p.get("versao_nome", ""),
                              original_id=r["original_id"], editado_id=eid)
            if r["tipo"] == "montagem":
                falta = self.banco.valor("SELECT COUNT(*) FROM tarefas WHERE original_id=? AND lote=? AND status<>'concluido'",
                                         r["original_id"], r["lote"])
        if not falta:
            nome = self.banco.valor("SELECT nome FROM originais WHERE id=?", r["original_id"])
            try:
                self.biblioteca.anotar_no_script_antigo(nome)
            except OSError as e:
                log.warning("Não anotei %s na lista do script antigo: %s", nome, e)
        self.biblioteca.acordar()
        self.biblioteca.mudou.emit()
