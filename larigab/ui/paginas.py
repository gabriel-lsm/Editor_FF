"""Painel, produtos, modelos, fila, distribuição, ferramentas, histórico e configurações."""
import copy
import datetime
import json
import shutil
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QScrollArea, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QToolTip, QWidget)

from .. import caminhos, consultas, distribuicao, ffmpeg, modelos
from ..config import ORGANIZACOES
from . import tema
from .comuns import (Coluna, Pagina, Tabela, Vazio, abrir_no_sistema, barra_progresso, botao, busca, caixa, campo, cartao,
                     coluna, confirmar, em_fundo, encher, linha, marcar, mostrar_erros, rotulo, tentar)
from .dialogos import DialogoProduto, opcoes_produto
from .editor import Editor, Numero, Previa
from .player import Player


def rolavel(layout):
    w = QWidget()
    w.setLayout(layout)
    r = QScrollArea()
    r.setWidgetResizable(True)
    r.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    r.setWidget(w)
    return r


# ============================================================================ painel
class Cartaz(QFrame):
    """Número do painel; clicar leva à tela correspondente."""

    def __init__(self, titulo, acao=None, cor=None):
        super().__init__()
        self.acao = acao
        self.setObjectName("clicavel" if acao else "cartao")
        self.v, self.d = rotulo("0", "valor"), rotulo("", "dica")
        topo = linha(rotulo(titulo, "campo"), None)
        if cor:
            p = QLabel()
            p.setFixedSize(9, 9)
            p.setStyleSheet(f"background: {cor}; border-radius: 4px;")
            topo.insertWidget(0, p)
        self.setLayout(coluna(topo, self.v, self.d, espaco=2, margem=14))
        if acao:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def por(self, valor, detalhe=""):
        self.v.setText(tema.numero(valor) if isinstance(valor, int) else valor)
        self.d.setText(detalhe)

    def mouseReleaseEvent(self, e):
        if self.acao and self.rect().contains(e.position().toPoint()):
            self.acao()


class Grafico(QWidget):
    """Vídeos por dia, empilhados por pessoa, nos últimos 14 dias."""

    def __init__(self):
        super().__init__()
        self.dias, self.series = [], []
        self.setMinimumHeight(190)
        self.setMouseTracking(True)

    def por(self, linhas, pessoas):
        hoje = datetime.date.today()
        self.dias = [hoje - datetime.timedelta(days=i) for i in range(13, -1, -1)]
        mapa = {(r["dia"], r["pessoa"]): r["n"] for r in linhas}
        nomes = list(pessoas) + sorted({r["pessoa"] for r in linhas} - set(pessoas))
        self.series = [(p or "Sem pessoa", tema.cor_pessoa(p, pessoas), [mapa.get((d.isoformat(), p), 0) for d in self.dias]) for p in nomes]
        self.series = [s for s in self.series if any(s[2]) or s[0] in pessoas]
        self.update()

    def _geo(self):
        return 8, 34, self.width() - 16, self.height() - 60

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 8
        for nome, cor, _ in self.series:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(cor))
            p.drawEllipse(x, 6, 9, 9)
            p.setPen(QColor(tema.SUAVE))
            p.drawText(x + 15, 15, nome)
            x += 15 + p.fontMetrics().horizontalAdvance(nome) + 20
        x0, y0, w, h = self._geo()
        tot = [sum(s[2][i] for s in self.series) for i in range(len(self.dias))]
        teto = max(tot, default=0) or 1
        passo = w / max(1, len(self.dias))
        larg = min(34, passo * 0.62)
        p.setPen(QColor(tema.BORDA))
        p.drawLine(x0, y0 + h, x0 + w, y0 + h)
        for i, d in enumerate(self.dias):
            cx, y = x0 + passo * (i + 0.5), y0 + h
            for _, cor, v in self.series:
                if v[i]:
                    alt = (h - 18) * v[i] / teto
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(cor))
                    p.drawRoundedRect(QRectF(cx - larg / 2, y - alt, larg, max(2, alt - 2)), 3, 3)
                    y -= alt
            p.setPen(QColor(tema.TEXTO))
            if tot[i]:
                p.drawText(QRectF(cx - 30, y - 19, 60, 16), Qt.AlignmentFlag.AlignCenter, str(tot[i]))
            p.setPen(QColor(tema.TEXTO if i == len(self.dias) - 1 else tema.APAGADO))
            p.drawText(QRectF(cx - 30, y0 + h + 6, 60, 16), Qt.AlignmentFlag.AlignCenter, f"{d:%d/%m}")

    def mouseMoveEvent(self, e):
        x0, _, w, _ = self._geo()
        i = int((e.position().x() - x0) / (w / max(1, len(self.dias))))
        if 0 <= i < len(self.dias):
            QToolTip.showText(e.globalPosition().toPoint(), f"{self.dias[i]:%d/%m/%Y}\n" +
                              "\n".join(f"{n}: {v[i]}" for n, _, v in self.series), self)


class PaginaPainel(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Painel", f"{datetime.date.today():%d/%m/%Y}")
        self.acoes.addWidget(botao("Editar vídeos", lambda: janela.ir("originais"), "raio", "principal"))
        ed = lambda **k: (lambda: janela.ver_editados(**k))         # noqa: E731
        self.c = {"pend": Cartaz("Originais pendentes", lambda: janela.ver_originais("pendente")),
                  "orig": Cartaz("Vídeos originais", lambda: janela.ver_originais("")),
                  "edit": Cartaz("Vídeos editados", ed()), "hoje": Cartaz("Editados hoje", ed(hoje=True)),
                  "prod": Cartaz("Produtos trabalhados", lambda: janela.ir("produtos")),
                  "var": Cartaz("Vídeos-base", lambda: janela.ir("distribuicao"))}
        self.grade = QGridLayout()
        self.grade.setSpacing(12)
        for i, w in enumerate(self.c.values()):
            self.grade.addWidget(w, i // 3, i % 3)
        self.linha_pessoas = linha(espaco=12)
        self.cartazes_pessoas = {}
        self.grafico = Grafico()
        self.ativ = QListWidget()
        self.ativ.setMinimumHeight(250)
        self.ativ.setWordWrap(True)
        self.recentes = Tabela([Coluna("", "", 46, "mini"), Coluna("Último processado", "titulo", estica=True),
                                Coluna("Pessoa", "pessoa", 100, "pessoa"), Coluna("Situação", "status", 100, "estado"),
                                Coluna("Quando", "fim", 120, "data")], self.pessoas, 52)
        self.recentes.setMinimumHeight(250)
        self.recentes.ativado.connect(self._abrir_recente)
        baixo = linha(self.recentes, coluna(rotulo("Últimas atividades", "secao"), self.ativ), espaco=14)
        baixo.setStretch(0, 3)
        baixo.setStretch(1, 2)
        self.corpo.addWidget(rolavel(coluna(self.grade, self.linha_pessoas,
                                            cartao(rotulo("Produção dos últimos 14 dias", "secao"), self.grafico), baixo, espaco=14)), 1)

    def _abrir_recente(self, r):
        v = self.n.banco.um("SELECT * FROM editados WHERE chave=? AND existe=1", caminhos.chave(r["destino"]))
        if v:
            self.janela.reproduzir([v])

    def atualizar(self):
        d, b = consultas.painel(self.n.banco), self.n.banco
        s = d["situacao"]
        self.c["pend"].por(s.get("pendente", 0), f"{d['erros']} com erro" if d["erros"] else "esperando edição")
        self.c["orig"].por(d["originais"], f"{s.get('editado', 0)} já editados")
        self.c["edit"].por(d["editados"], f"{tema.tamanho(d['bytes'])} em disco")
        self.c["hoje"].por(d["hoje"], f"{d['fila']} na fila")
        self.c["prod"].por(d["produtos"])
        self.c["var"].por(d["bases"], f"{tema.numero(d['variacoes'])} variações criadas")
        pessoas = self.pessoas()
        if list(self.cartazes_pessoas) != pessoas:
            for w in self.cartazes_pessoas.values():
                self.linha_pessoas.removeWidget(w)
                w.deleteLater()
            self.cartazes_pessoas = {p: Cartaz(p, lambda p=p: self.janela.ver_editados(pessoa=p), tema.cor_pessoa(p, pessoas))
                                     for p in pessoas}
            for w in self.cartazes_pessoas.values():
                self.linha_pessoas.addWidget(w)
        res = {r["pessoa"]: r for r in distribuicao.resumo(b)}
        for p, w in self.cartazes_pessoas.items():
            r = res.get(p, {})
            w.por(d["pessoas"].get(p, 0), f"vídeos · {tema.numero(r.get('bases', 0))} vídeos-base · {r.get('hoje', 0)} hoje")
        self.grafico.por(d["por_dia"], pessoas)
        self.ativ.clear()
        for e in consultas.eventos(b, limite=40):
            i = QListWidgetItem(f"{e['mensagem']}\n{tema.quando(e['quando'])}")
            if e["tipo"] == "erro":
                i.setForeground(QColor(tema.ERRO))
            self.ativ.addItem(i)
        self.recentes.trocar(b.todos("""SELECT t.id,t.titulo,t.status,t.fim,t.destino,t.erro,b.pessoa,e.miniatura FROM tarefas t
            LEFT JOIN bases b ON b.id=t.base_id LEFT JOIN editados e ON e.caminho=t.destino
            WHERE t.status IN ('concluido','erro') ORDER BY t.fim DESC LIMIT 30"""))


# ============================================================================ produtos
class PaginaProdutos(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Produtos")
        self.acoes.addWidget(botao("Novo produto", self.novo, "mais", "principal"))
        self.f = busca("Buscar produto", self.atualizar)
        self.t = Tabela([Coluna("Produto", "nome", estica=True), Coluna("Código", "codigo", 180), Coluna("Originais", "originais", 80),
                         Coluna("Editados", "editados", 80), Coluna("Áudios", lambda r: ", ".join(json.loads(r["audios"])), 180),
                         Coluna("Observações", "observacoes", 200)], altura=42)
        self.t.ativado.connect(self.editar)
        self.t.customContextMenuRequested.connect(self._menu)
        self.t.apagar.connect(self.excluir)
        self.t.selectionModel().selectionChanged.connect(self._sel)
        self.t.m.modelReset.connect(self._sel)
        self.corpo.addLayout(linha(self.f, None))
        self.corpo.addWidget(self.t, 1)
        self.b = [botao("Excluir do cadastro", self.excluir, "lixeira"), botao("Juntar em um só", self.juntar),
                  botao("Ver originais", lambda: janela.ver_originais("", self.t.ids()[0])),
                  botao("Ver editados", lambda: janela.ver_editados(produto=self.t.ids()[0])),
                  botao("Editar cadastro", lambda: self.editar(self.t.escolhidos()[0]), "lapis")]
        self.corpo.addLayout(linha(None, *self.b))
        self._sel()

    def _sel(self, *_):
        n = len(self.t.ids())
        for i, b in enumerate(self.b):
            b.setEnabled(n > 1 if i == 1 else n == 1 if i > 1 else n > 0)

    def atualizar(self):
        r = consultas.produtos(self.n.banco, self.f.text().strip())
        self.t.trocar(r)
        self.sub.setText(tema.qtd(len(r), "produto"))
        self._sel()

    def novo(self):
        DialogoProduto(self.n, None, self).exec()

    def editar(self, r):
        DialogoProduto(self.n, r, self).exec()

    def excluir(self):
        s = self.t.escolhidos()
        if s and confirmar(self, "Excluir do cadastro", f"Excluir {tema.qtd(len(s), 'produto')} do cadastro?\n\nNenhum vídeo é apagado: eles "
                           "ficam sem produto.", "Excluir", True):
            for r in s:
                self.n.biblioteca.excluir_produto(r["id"])

    def juntar(self):
        s = self.t.escolhidos()
        nome, ok = QInputDialog.getItem(self, "Juntar produtos", "Todos os vídeos ficam em:", [r["nome"] for r in s], 0, False)
        if not ok:
            return
        alvo = next(r for r in s if r["nome"] == nome)
        with self.n.banco.transacao():
            for r in s:
                if r["id"] != alvo["id"]:
                    for tab in ("originais", "editados", "bases"):
                        self.n.banco.executar(f"UPDATE {tab} SET produto_id=? WHERE produto_id=?", alvo["id"], r["id"])
                    self.n.banco.executar("DELETE FROM produtos WHERE id=?", r["id"])
            self.n.banco.evento("produto", f"{len(s)} produtos juntados em {nome}")
        self.janela.avisar("Produtos juntados. Os arquivos continuam nas pastas em que estavam.")
        self.atualizar()

    def _menu(self, pos):
        s = self.t.escolhidos()
        if len(s) == 1:
            m = QMenu(self)
            m.addAction("Editar cadastro…", lambda: self.editar(s[0]))
            m.addAction("Abrir pasta dos originais",
                        lambda: self.janela.abrir_pasta(self.n.config.originais / self.n.biblioteca.pasta_do_produto(s[0]["id"])))
            m.exec(self.t.viewport().mapToGlobal(pos))


# ============================================================================ modelos
class PaginaModelos(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Modelos de edição", "Tudo o que o vídeo final leva, pronto para reutilizar.")
        self.atual, self.sujo = None, False
        self.b_salvar = botao("Salvar", self.salvar, nome="principal")
        self.acoes.addWidget(self.b_salvar)
        self.lista = QListWidget()
        self.lista.setFixedWidth(220)
        self.lista.currentItemChanged.connect(self._trocou)
        self.nome = QLineEdit()
        self.nome.textEdited.connect(self._mexeu)
        self.editor = Editor(self.n)
        self.editor.mudou.connect(self._mexeu)
        self.previa = Previa(self.n, self.editor.ler)
        self.f_video = caixa([], acao=self._previa)
        self.f_versao = caixa([(1, "Original da edição")], acao=self._previa)
        self.b_padrao = botao("Usar como padrão", self.padrao)
        esq = coluna(self.lista, linha(botao("Novo", self.novo, "mais"), botao("Duplicar", self.duplicar)),
                     self.b_padrao, botao("Excluir", self.excluir, "lixeira"))
        meio = coluna(campo("Nome do modelo", self.nome), self.editor)
        meio.setStretch(1, 1)
        dir_ = coluna(campo("Prévia com o vídeo", self.f_video), campo("Versão", self.f_versao), self.previa)
        dir_.setStretch(2, 1)
        corpo = linha(esq, meio, dir_, espaco=18)
        corpo.setStretch(1, 5)
        corpo.setStretch(2, 3)
        self.corpo.addLayout(corpo, 1)

    def atualizar(self):
        if not self.sujo:
            self._listar()
        r = consultas.originais(self.n.banco)
        encher(self.f_video, [(x["caminho"], x["nome"]) for x in r[:200]], self.f_video.currentData())
        if self.previa.fonte != (self.f_video.currentData() or ""):
            self._previa()

    def _listar(self, marcar_id=None):
        alvo = marcar_id or self.atual or self.n.config["modelo_padrao"]
        self.lista.blockSignals(True)
        self.lista.clear()
        todos = modelos.listar(self.n.banco)
        for m in todos:
            i = QListWidgetItem(m["nome"] + ("  ·  padrão" if m["id"] == self.n.config["modelo_padrao"] else ""))
            i.setData(Qt.ItemDataRole.UserRole, m["id"])
            self.lista.addItem(i)
            if m["id"] == alvo:
                self.lista.setCurrentItem(i)
        if todos and not self.lista.currentItem():
            self.lista.setCurrentRow(0)
        self.lista.blockSignals(False)
        i = self.lista.currentItem()
        if i and (i.data(Qt.ItemDataRole.UserRole) != self.atual or marcar_id):
            self._carregar(i.data(Qt.ItemDataRole.UserRole))

    def _carregar(self, id_):
        m = modelos.carregar(self.n.banco, id_)
        if not m:
            return
        self.atual = id_
        self.nome.setText(m["nome"])
        self.editor.escrever(m["config"])
        self._limpo()
        self._versoes()
        self._previa()

    def _limpo(self):
        self.sujo = False
        self.b_salvar.setEnabled(False)
        self.b_padrao.setEnabled(self.atual != self.n.config["modelo_padrao"])

    def _trocou(self, novo, antigo):
        if not novo:
            return
        if self.sujo and not self._decidir():
            self.lista.blockSignals(True)
            self.lista.setCurrentItem(antigo)
            self.lista.blockSignals(False)
            return
        self._carregar(novo.data(Qt.ItemDataRole.UserRole))

    def _decidir(self):
        """Com mudanças não salvas: salvar ou descartar."""
        if confirmar(self, "Mudanças não salvas", f"Salvar as mudanças em “{self.nome.text()}”?\n\n“Voltar” descarta.", "Salvar"):
            return self.salvar()
        self.sujo = False
        return True

    def _mexeu(self, *_):
        self.sujo = True
        self.b_salvar.setEnabled(True)
        self._versoes()
        self._previa()

    def _versoes(self):
        c = self.editor.ler()
        encher(self.f_versao, [(1, "Original da edição")] + [(n, modelos.da_versao(c, n)["_versao"]["nome"])
                                                             for n in range(2, c["versoes"] + 1)], self.f_versao.currentData())

    def _previa(self):
        self.previa.fonte = self.f_video.currentData() or ""
        self.previa.versao = self.f_versao.currentData() or 1
        self.previa.pedir()

    def salvar(self):
        ok, id_ = tentar(self, modelos.salvar, self.n.banco, self.nome.text(), self.editor.ler(), self.atual)
        if ok:
            self._limpo()
            self._listar(id_)
            self.janela.avisar("Modelo salvo")
        return ok

    def _criar(self, config, sugestao):
        if self.sujo and not self._decidir():
            return
        nome, ok = QInputDialog.getText(self, "Novo modelo", "Nome do modelo:", text=sugestao)
        if ok:
            certo, id_ = tentar(self, modelos.salvar, self.n.banco, nome, config)
            if certo:
                self._listar(id_)

    def novo(self):
        self._criar(modelos.novo(sobreposicao="texto"), "")

    def duplicar(self):
        self._criar(self.editor.ler(), self.nome.text() + " (cópia)")

    def padrao(self):
        self.n.config["modelo_padrao"] = self.atual
        if not self.sujo:
            self._listar()
        self.b_padrao.setEnabled(False)

    def excluir(self):
        if self.lista.count() < 2:
            self.janela.avisar("É preciso ter pelo menos um modelo.", "erro")
        elif confirmar(self, "Excluir modelo", f"Excluir o modelo “{self.nome.text()}”?\n\nOs vídeos já feitos com ele não mudam.",
                       "Excluir", True):
            self.n.banco.executar("DELETE FROM modelos WHERE id=?", self.atual)
            if self.n.config["modelo_padrao"] == self.atual:
                self.n.config["modelo_padrao"] = 0
            self.atual, self.sujo = None, False
            self._listar()

    def ao_sair(self):
        if self.sujo:
            if self._decidir():
                self.atual = None


# ============================================================================ fila
class PaginaFila(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Fila de edição")
        self.b_pausa = botao("Pausar", self._pausar, "pausar", "principal")
        self.b_erros = botao("Tentar de novo os erros", lambda: self.n.fila.repetir(), "repetir")
        self.acoes.addWidget(self.b_erros)
        self.acoes.addWidget(botao("Cancelar tudo", self._cancelar_tudo, "fechar"))
        self.acoes.addWidget(self.b_pausa)
        self.geral, self.txt, self.resta = barra_progresso(), rotulo("", "secao"), rotulo("", "dica")
        self.corpo.addWidget(cartao(linha(self.txt, None, self.resta), self.geral))
        self.t = Tabela([Coluna("Vídeo", "titulo", estica=True), Coluna("Original", "original", 200), Coluna("Pessoa", "pessoa", 105, "pessoa"),
                         Coluna("Situação", "status", 105, "estado"), Coluna("Progresso", "progresso", 190, "barra"),
                         Coluna("Terminou", "fim", 120, "data")], self.pessoas, 40)
        self.t.selectionModel().selectionChanged.connect(self._sel)
        self.t.customContextMenuRequested.connect(self._menu)
        self.t.ativado.connect(self._abrir)
        self.vazio = Vazio("fila", "A fila está vazia", "Selecione vídeos originais e clique em “Editar selecionados”.",
                           botao("Ir para os originais", lambda: janela.ir("originais")))
        self.pilha = QStackedWidget()
        self.pilha.addWidget(self.t)
        self.pilha.addWidget(self.vazio)
        self.corpo.addWidget(self.pilha, 1)
        self.det = QPlainTextEdit(readOnly=True)
        self.det.setFixedHeight(110)
        self.det.hide()
        self.corpo.addWidget(self.det)
        self.b_canc = botao("Cancelar selecionados", lambda: self.n.fila.cancelar(self.t.ids()), "fechar")
        self.b_rep = botao("Refazer selecionados", lambda: self.n.fila.repetir(self.t.ids()), "repetir")
        self.corpo.addLayout(linha(botao("Limpar concluídos da lista", self.n.fila.limpar), None, self.b_canc, self.b_rep))
        self._sel()

    def _sel(self, *_):
        s = self.t.escolhidos()
        self.b_canc.setEnabled(any(r["status"] in ("pendente", "processando", "erro") for r in s))
        self.b_rep.setEnabled(any(r["status"] in ("erro", "cancelado") for r in s))
        e = s[0]["erro"] if len(s) == 1 else ""
        self.det.setVisible(bool(e))
        if self.det.toPlainText() != e:
            self.det.setPlainText(e)

    def _pausar(self):
        self.n.fila.iniciar() if self.n.fila.pausada else self.n.fila.pausar()

    def _cancelar_tudo(self):
        if consultas.painel(self.n.banco)["fila"] and confirmar(
                self, "Cancelar tudo", "Cancelar todos os vídeos que ainda não ficaram prontos?\n\nOs prontos não são afetados.",
                "Cancelar tudo", True):
            self.n.fila.cancelar_tudo()

    def _abrir(self, r):
        v = self.n.banco.um("SELECT * FROM editados WHERE chave=? AND existe=1", caminhos.chave(r["destino"]))
        if v:
            self.janela.reproduzir([v])

    def _menu(self, pos):
        if self.t.ids():
            m = QMenu(self)
            for b in (self.b_canc, self.b_rep):
                a = m.addAction(b.text(), b.click)
                a.setEnabled(b.isEnabled())
            m.exec(self.t.viewport().mapToGlobal(pos))

    def atualizar(self):
        r = consultas.tarefas(self.n.banco)
        vivos = self.janela.progressos
        for x in r:
            x["progresso"] = 1 if x["status"] == "concluido" else vivos.get(x["id"], 0) if x["status"] == "processando" else 0
        self.t.trocar(r)
        self.pilha.setCurrentIndex(0 if r else 1)
        p = self.n.fila.pausada
        self.b_pausa.setText("Continuar" if p else "Pausar")
        self.b_pausa.setIcon(tema.icone("tocar" if p else "pausar", "#1A1608"))
        self.resumo()
        self._sel()

    def progresso(self, id_, x):
        """Atualiza só a linha que andou."""
        for n, r in enumerate(self.t.m.linhas):
            if r["id"] == id_:
                r["progresso"] = x
                i = self.t.m.index(n, 4)
                self.t.m.dataChanged.emit(i, i)
                break
        self.resumo()

    def resumo(self):
        c = consultas.contagem_fila(self.n.banco)
        feitos, falta, erros = c.get("concluido", 0), c.get("pendente", 0) + c.get("processando", 0), c.get("erro", 0)
        total = feitos + falta + erros
        self.b_erros.setEnabled(bool(erros))
        andando = sum(v for k, v in self.janela.progressos.items())
        self.geral.setValue(round(1000 * min(1, (feitos + erros + andando) / total)) if total else 0)
        estado = "Pausada · " if self.n.fila.pausada and falta else ""
        self.txt.setText(f"{estado}{feitos} de {total} prontos" + (f" · {erros} com erro" if erros else "") if total else "Nada na fila")
        seg = self.n.banco.valor("""SELECT AVG((julianday(fim)-julianday(inicio))*86400) FROM (SELECT inicio,fim FROM tarefas
                                    WHERE status='concluido' ORDER BY id DESC LIMIT 12)""")
        m = round(seg * max(0, falta - andando) / self.n.fila.limite() / 60) if seg and falta else 0
        self.resta.setText(("Falta menos de 1 min" if m < 1 else f"Faltam uns {m} min") if seg and falta and not self.n.fila.pausada else "")
        self.sub.setText(f"{tema.qtd(self.n.fila.limite(), 'vídeo')} por vez. Você pode usar as outras telas enquanto isso.")


# ============================================================================ distribuição
class PaginaDistribuicao(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Distribuição", "Cada vídeo-base conta como 1. As variações acompanham a base.")
        self.linha_p, self.cartoes = linha(espaco=12), {}
        self.f_pessoa = caixa([("", "Todas as pessoas")], acao=self.atualizar, largura=150)
        self.f_produto = caixa([(0, "Todos os produtos")], acao=self.atualizar, largura=180)
        modo = {"auto": "Automática", "manual": "Manual", "importado": "Já existia"}
        self.t = Tabela([Coluna("", "", 46, "mini"), Coluna("Vídeo-base", lambda r: r["primeiro"] or f"{r['original']} · base {r['numero']}", estica=True),
                         Coluna("Pessoa", "pessoa", 110, "pessoa"), Coluna("Produto", "produto", 180), Coluna("Versões", "videos", 70),
                         Coluna("Divisão", lambda r: modo.get(r["modo"], r["modo"]), 100), Coluna("Data", "criado_em", 130, "data")],
                        self.pessoas, 54)
        self.t.ativado.connect(self._ver)
        self.t.customContextMenuRequested.connect(lambda p: self._passar(self.t.viewport().mapToGlobal(p)))
        self.t.selectionModel().selectionChanged.connect(self._sel)
        self.t.m.modelReset.connect(self._sel)
        self.b = botao("Passar para…", self._passar, "distribuicao", "principal")
        self.s = rotulo("", "dica")
        self.corpo.addLayout(self.linha_p)
        self.corpo.addLayout(linha(self.f_pessoa, self.f_produto, None))
        self.corpo.addWidget(self.t, 1)
        self.corpo.addLayout(linha(self.s, None, self.b))

    def _sel(self, *_):
        n = len(self.t.ids())
        self.b.setEnabled(bool(n))
        self.s.setText(tema.qtd(n, "vídeo-base selecionado", "vídeos-base selecionados") if n else "Selecione para trocar a pessoa. Os arquivos mudam de pasta junto.")

    def atualizar(self):
        pessoas = self.pessoas()
        encher(self.f_pessoa, [("", "Todas as pessoas")] + [(p, p) for p in pessoas], self.f_pessoa.currentData())
        encher(self.f_produto, opcoes_produto(self.n, (0, "Todos os produtos")), self.f_produto.currentData())
        if list(self.cartoes) != pessoas:
            for w in self.cartoes.values():
                self.linha_p.removeWidget(w)
                w.deleteLater()
            self.cartoes = {p: Cartaz(p, lambda p=p: marcar(self.f_pessoa, p), tema.cor_pessoa(p, pessoas)) for p in pessoas}
            for w in self.cartoes.values():
                self.linha_p.addWidget(w)
        res = {r["pessoa"]: r for r in distribuicao.resumo(self.n.banco)}
        for p, w in self.cartoes.items():
            r = res.get(p, {"bases": 0, "videos": 0, "hoje": 0, "semana": 0})
            w.por(r["bases"], f"vídeos-base · {tema.numero(r['videos'])} vídeos · hoje {r['hoje']} · 7 dias {r['semana']}")
        self.t.trocar(distribuicao.historico(self.n.banco, self.f_pessoa.currentData(), self.f_produto.currentData()))
        self._sel()

    def _ver(self, r):
        v = consultas.editados(self.n.banco, base=r["id"], ordem="antigos")
        if v:
            self.janela.reproduzir(v)

    def _passar(self, pos=None):
        if self.t.ids():
            m = QMenu(self)
            for p in self.pessoas():
                m.addAction(f"Passar para {p}", lambda p=p: self._dar(p))
            m.exec(pos or self.b.mapToGlobal(self.b.rect().topLeft()))

    def _dar(self, p):
        n = len(self.t.ids())
        ok, erros = tentar(self, self.n.biblioteca.trocar_pessoa, self.t.ids(), p)
        if ok:
            mostrar_erros(self, erros)
            self.janela.avisar(f"{tema.qtd(n, 'vídeo-base', 'vídeos-base')} com {p}")


# ============================================================================ ferramentas
class PaginaFerramentas(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Ferramentas", "Ajustes rápidos. O resultado é sempre um arquivo novo.")
        self.r = self.tabela = None
        self.acoes.addWidget(botao("Escolher vídeo…", self.escolher, "busca"))
        self.player = Player(self.n)
        self.nome = rotulo("", "secao")
        self.ini, self.fim = Numero(0, 99999, 0.1, 2, " s"), Numero(0, 99999, 0.1, 2, " s")
        self.vel = Numero(0.25, 4, 0.05, 2, "×")
        self.vel.setValue(1)
        self.dur = rotulo("", "dica")
        self.alvo = Numero(0, 9999, 0.5, 2, " s", "Não mudar")
        self.espelhar = QCheckBox("Espelhar a imagem")
        self.modo = caixa([("manter", "Manter o som"), ("trocar", "Trocar pelo áudio"), ("misturar", "Misturar com o áudio"), ("mudo", "Tirar o som")],
                          acao=self._mexeu)
        self.audio = caixa([])
        self.redim = QCheckBox("Mudar o formato da tela (ex.: 9:16)")
        self.resol = caixa([((1080, 1920), "Vertical 9:16 · 1080 × 1920"), ((720, 1280), "Vertical 9:16 · 720 × 1280"),
                            ((1080, 1080), "Quadrado · 1080 × 1080"), ((1080, 1350), "Retrato 4:5 · 1080 × 1350"),
                            ((1920, 1080), "Horizontal · 1920 × 1080")])
        self.encaixe = caixa([("cortar", "Cortar as sobras"), ("desfocar", "Fundo desfocado"), ("barras", "Barras pretas")])
        self.formato = caixa([("mp4", "MP4"), ("mov", "MOV"), ("mkv", "MKV")])
        self.com_texto = QCheckBox("Colocar texto por cima")
        self.editor = Editor(self.n, ("Texto",))
        self.editor.escrever(modelos.novo(sobreposicao="texto"))
        self.editor.setMinimumHeight(470)
        self.editor.abas.tabBar().hide()
        self.aviso_texto = rotulo("O texto gravado num vídeo pronto não pode ser apagado. Nos vídeos feitos aqui, use “Nova versão” "
                                  "em Editados: ela refaz o vídeo sem o texto ou com outro.", "dica", True)
        esq = coluna(self.nome, self.player, linha(botao("Início aqui", lambda: self.ini.setValue(self.player.segundo())),
                                                   botao("Fim aqui", lambda: self.fim.setValue(self.player.segundo())), None,
                                                   botao("Usar este quadro como miniatura", self.miniatura)))
        esq.setStretch(1, 1)
        dir_ = rolavel(coluna(
            cartao(rotulo("Corte e velocidade", "secao"), linha(campo("Começa em", self.ini), campo("Termina em", self.fim), espaco=12),
                   linha(campo("Velocidade", self.vel), campo("Ou: durar exatamente", self.alvo), espaco=12), self.dur),
            cartao(rotulo("Som", "secao"), linha(campo("O que fazer", self.modo), campo("Áudio", self.audio), espaco=12)),
            cartao(rotulo("Tela e formato", "secao"), self.redim, linha(campo("Tamanho", self.resol), campo("Encaixe", self.encaixe), espaco=12),
                   linha(campo("Arquivo", self.formato), campo(" ", self.espelhar), espaco=12)),
            cartao(rotulo("Texto", "secao"), self.aviso_texto, self.com_texto, self.editor), None, espaco=12))
        self.b = botao("Gerar vídeo", self.gerar, "raio", "principal")
        direita = coluna(dir_, linha(botao("Desfazer ajustes", self.zerar), None, self.b))
        direita.setStretch(0, 1)
        tudo = linha(esq, direita, espaco=20)
        tudo.setStretch(0, 2)
        tudo.setStretch(1, 3)
        dentro = QWidget()
        dentro.setLayout(tudo)
        self.pilha = QStackedWidget()
        self.pilha.addWidget(Vazio("ferramentas", "Escolha um vídeo", "Cortar, trocar o som, mudar a velocidade, colocar texto, "
                                   "converter e deixar em 9:16.", botao("Escolher vídeo…", self.escolher, nome="principal")))
        self.pilha.addWidget(dentro)
        self.corpo.addWidget(self.pilha, 1)
        for w in (self.ini, self.fim, self.vel, self.alvo):
            w.valueChanged.connect(self._mexeu)
        for w in (self.redim, self.com_texto):
            w.toggled.connect(self._mexeu)

    def atualizar(self):
        atual = self.audio.currentData()
        encher(self.audio, [(str(p), p.name) for p in self.n.config.arquivos_de_audio()], atual)
        if self.r and not self.n.banco.valor(f"SELECT 1 FROM {self.tabela} WHERE id=? AND existe=1", self.r["id"]):
            self.ao_sair()
            self.r = None
            self.pilha.setCurrentIndex(0)
        elif self.r and self.player.p.source().isEmpty():
            self.player.abrir(self._caminho(), False)

    def _caminho(self):
        return self.n.banco.valor(f"SELECT caminho FROM {self.tabela} WHERE id=?", self.r["id"])

    def ao_sair(self):
        self.player.soltar()

    def escolher(self):
        d = EscolherVideo(self.janela)
        if d.exec():
            self.abrir(*d.escolha)

    def abrir(self, tabela, id_):
        r = self.n.banco.um(f"SELECT * FROM {tabela} WHERE id=?", id_)
        if not r or not Path(r["caminho"]).is_file():
            self.janela.avisar("Esse arquivo não está mais na pasta.", "erro")
            return
        ok, info = tentar(self, ffmpeg.medir, r["caminho"])
        if not ok:
            return
        self.tabela, self.r = tabela, dict(r, duracao=info["duracao"])
        self.nome.setText(r["nome"])
        self.pilha.setCurrentIndex(1)
        self.player.abrir(r["caminho"], False)
        self.zerar()

    def zerar(self):
        self.ini.setValue(0)
        self.fim.setValue(self.r["duracao"])
        self.vel.setValue(1)
        self.alvo.setValue(0)
        for c in (self.redim, self.com_texto, self.espelhar):
            c.setChecked(False)
        self.modo.setCurrentIndex(0)
        self._mexeu()

    def _velocidade(self):
        corte = self.fim.value() - self.ini.value()
        return corte / self.alvo.value() if self.alvo.value() else self.vel.value()

    def _mexeu(self, *_):
        self.vel.setEnabled(not self.alvo.value())
        self.audio.setEnabled(self.modo.currentData() in ("trocar", "misturar"))
        self.resol.setEnabled(self.redim.isChecked())
        self.encaixe.setEnabled(self.redim.isChecked())
        self.editor.setVisible(self.com_texto.isChecked())
        corte, v = self.fim.value() - self.ini.value(), self._velocidade()
        bom = corte >= 0.2 and 0.25 <= v <= 4
        self.b.setEnabled(bom)
        self.dur.setText(f"O vídeo final terá {corte / v:.2f} s".replace(".", ",") + (f" (velocidade {v:.2f}×)" if self.alvo.value() else "")
                         if bom else "O fim precisa ser depois do início." if corte < 0.2 else
                         "Essa duração pede uma velocidade fora do limite (0,25× a 4×).")

    def gerar(self):
        c = self.editor.ler()
        c.update(filtro=False, nitidez=0, limpar_ruido=False, formato=self.formato.currentData(), limite_mb=0, maxrate=20.0,
                 encaixe=self.encaixe.currentData(), fps=30)
        if not self.com_texto.isChecked():
            c["sobreposicao"] = "nenhuma"
        p = {"config": c, "inicio": self.ini.value(), "fim": self.fim.value(), "velocidade": round(self._velocidade(), 4),
             "espelhar": self.espelhar.isChecked(), "modo_audio": self.modo.currentData(), "novo_audio": self.audio.currentData()}
        if self.redim.isChecked():
            c["largura"], c["altura"] = self.resol.currentData()
            p["redimensionar"] = True
        if tentar(self, self.n.producao.ferramenta, self.tabela, self.r["id"], p)[0]:
            self.n.fila.iniciar()
            self.janela.avisar("Ajuste na fila. O resultado aparece em Editados.")

    def miniatura(self):
        s, src, id_, tab = self.player.segundo(), self._caminho(), self.r["id"], self.tabela
        pasta = Path(self.n.config["pasta_projeto"]) / "Miniaturas"

        def fazer(_):
            pasta.mkdir(exist_ok=True)
            foto = ffmpeg.miniatura(src, caminhos.livre(pasta / f"{Path(src).stem}.jpg"), s, 1920)
            mini = caminhos.subpasta("miniaturas") / f"{tab[0]}{id_}-{round(s * 100)}.jpg"
            shutil.copy2(foto, mini)
            self.n.banco.atualizar(tab, id_, miniatura=str(mini))
            return foto
        em_fundo(fazer, self._mini_pronta, self._mini_falhou)

    def _mini_pronta(self, foto):
        self.janela.avisar(f"Miniatura salva em Miniaturas\\{Path(foto).name}")

    def _mini_falhou(self, m):
        self.janela.avisar(m, "erro")


class EscolherVideo(QDialog):
    def __init__(self, janela):
        super().__init__(janela)
        self.n, self.escolha = janela.n, None
        self.setWindowTitle("Escolher vídeo")
        self.resize(760, 620)
        self.tab = caixa([("editados", "Vídeos editados"), ("originais", "Vídeos originais")], acao=self._listar)
        self.f = busca("Buscar", self._listar)
        self.t = Tabela([Coluna("", "", 46, "mini"), Coluna("Nome", "nome", estica=True), Coluna("Produto", "produto", 180),
                         Coluna("Duração", "duracao", 70, "duracao")], altura=56, varias=False)
        self.t.ativado.connect(self._ok)
        v = coluna(linha(self.tab, self.f, None), self.t, linha(None, botao("Cancelar", self.reject),
                                                               botao("Abrir", self._ok, nome="principal")), margem=16)
        v.setStretch(1, 1)
        self.setLayout(v)
        self._listar()

    def _listar(self):
        self.t.trocar(getattr(consultas, self.tab.currentData())(self.n.banco, self.f.text().strip()))

    def _ok(self, *_):
        if self.t.ids():
            self.escolha = (self.tab.currentData(), self.t.ids()[0])
            self.accept()


# ============================================================================ histórico
class PaginaHistorico(Pagina):
    NOMES = {"video": "Vídeo pronto", "erro": "Erro", "fila": "Fila", "importacao": "Entrada", "arquivo": "Arquivo",
             "produto": "Produto", "distribuicao": "Distribuição"}

    def __init__(self, janela):
        super().__init__(janela, "Histórico", "Tudo o que aconteceu, guardado neste computador.")
        self.acoes.addWidget(botao("Abrir pasta de registros", lambda: abrir_no_sistema(caminhos.subpasta("logs")), "pasta"))
        self.f = busca("Buscar no histórico", self.atualizar)
        self.tipo = caixa([("", "Tudo")] + list(self.NOMES.items()), acao=self.atualizar, largura=150)
        self.t = Tabela([Coluna("Quando", "quando", 140, "data"), Coluna("Tipo", lambda r: self.NOMES.get(r["tipo"], r["tipo"]), 110),
                         Coluna("O que aconteceu", "mensagem", estica=True)], altura=36, varias=False)
        self.t.selectionModel().selectionChanged.connect(self._sel)
        self.t.ativado.connect(self._abrir)
        self.det = QPlainTextEdit(readOnly=True)
        self.det.setPlaceholderText("Selecione uma linha para ver os detalhes. Duplo clique abre o vídeo.")
        self.det.setFixedHeight(130)
        self.corpo.addLayout(linha(self.f, self.tipo, None))
        self.corpo.addWidget(self.t, 1)
        self.corpo.addWidget(self.det)

    def atualizar(self):
        self.t.trocar(consultas.eventos(self.n.banco, self.tipo.currentData(), self.f.text().strip()))

    def _sel(self, *_):
        s = self.t.escolhidos()
        self.det.setPlainText(f"{s[0]['mensagem']}\n{s[0]['detalhe']}".strip() if s else "")

    def _abrir(self, r):
        for tab, k in (("editados", r["editado_id"]), ("originais", r["original_id"])):
            v = next((x for x in getattr(consultas, tab)(self.n.banco) if x["id"] == k), None) if k else None
            if v:
                from .dialogos import DialogoDetalhes
                DialogoDetalhes(self.janela, tab, v).exec()
                return


# ============================================================================ configurações
class PaginaConfig(Pagina):
    def __init__(self, janela):
        super().__init__(janela, "Configurações")
        self.b = botao("Salvar", self.salvar, nome="principal")
        self.acoes.addWidget(self.b)
        self.sujo = False
        self.pastas = {}
        blocos = [rotulo("Pastas", "secao")]
        for k, t, dica in (("pasta_projeto", "Pasta principal", ""), ("pasta_originais", "Vídeos originais", "Videos Originais"),
                           ("pasta_editados", "Vídeos editados", "Videos Editados"), ("pasta_audios", "Áudios", "Audios"),
                           ("pasta_sobreposicoes", "Imagens de sobreposição", "Sobreposicoes")):
            e = QLineEdit()
            e.setPlaceholderText(f"Padrão: {dica}, dentro da pasta principal" if dica else "")
            self.pastas[k] = e
            blocos.append(campo(t, self._com_botao(e)))
        blocos.append(rotulo("Trocar a pasta não move nenhum arquivo. Os vídeos da pasta antiga saem das listas, mas o histórico fica.", "dica", True))
        self.org = caixa([(k, v[0]) for k, v in ORGANIZACOES.items()])
        self.separar = QCheckBox("Guardar as variações (V2, V3…) numa subpasta “Variações”, separadas das originais")
        self.ignorar = QLineEdit()
        self.pelo_nome = QCheckBox("Cadastrar o produto pelo nome do arquivo (como no script: KIT-HIDRABENE.mp4)")
        self.ff = QLineEdit()
        self.ff.setPlaceholderText("Vazio = usar o FFmpeg instalado no Windows")
        self.ff_ok = rotulo("", "dica", True)
        self.audio, self.modelo = caixa([]), caixa([])
        self.juntos = Numero(0, 12, especial="Automático")
        self.espaco = Numero(0.5, 500, 0.5, 1, " GB")
        self.avisos = QCheckBox("Avisar no Windows quando a fila terminar")
        self.gente = QTableWidget(0, 2)
        self.gente.setHorizontalHeaderLabels(["Nome", "Pasta (vazio = o nome)"])
        self.gente.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.gente.verticalHeader().hide()
        self.gente.setFixedHeight(170)
        ff = self._com_botao(self.ff)
        ff.layout().addWidget(botao("Testar", self._testar))
        self.corpo.addWidget(rolavel(coluna(
            cartao(*blocos),
            cartao(rotulo("Organização dos editados", "secao"), campo("Pastas dos vídeos novos", self.org), self.separar,
                   campo("Ignorar pastas (separe com ;)", self.ignorar), self.pelo_nome),
            cartao(rotulo("Quem recebe os vídeos", "secao"), self.gente,
                   linha(botao("Adicionar pessoa", lambda: self._pessoa("", "", ""), "mais"),
                         botao("Remover selecionada", self._tirar, "lixeira"), None),
                   rotulo("Trocar o nome atualiza o histórico. Os arquivos já feitos continuam na pasta em que estão.", "dica", True)),
            cartao(rotulo("Padrões", "secao"), linha(campo("Áudio padrão", self.audio), campo("Modelo padrão", self.modelo), espaco=12)),
            cartao(rotulo("Processamento", "secao"),
                   linha(campo("Vídeos ao mesmo tempo", self.juntos), campo("Pausar se o disco tiver menos de", self.espaco), espaco=12),
                   campo("FFmpeg", ff), self.ff_ok, self.avisos),
            cartao(rotulo("Segurança dos dados", "secao"),
                   rotulo(f"O banco fica em {caminhos.pasta_dados()}, fora do OneDrive para a sincronização não corromper. "
                          "Uma cópia vai para Banco de Dados, na pasta principal, a cada hora e ao fechar.", "dica", True),
                   linha(botao("Fazer cópia agora", self._copia), botao("Abrir pasta de dados", lambda: abrir_no_sistema(caminhos.pasta_dados()), "pasta"),
                         None)), None, espaco=14)), 1)
        for w in (*self.pastas.values(), self.ignorar, self.ff):
            w.textEdited.connect(self._mexeu)
        for w in (self.org, self.audio, self.modelo):
            w.activated.connect(self._mexeu)
        for w in (self.juntos, self.espaco):
            w.valueChanged.connect(self._mexeu)
        for w in (self.separar, self.pelo_nome, self.avisos):
            w.clicked.connect(self._mexeu)
        self.gente.itemChanged.connect(self._mexeu)

    def _com_botao(self, e):
        w = QWidget()

        def escolher():
            p = QFileDialog.getExistingDirectory(self, "Escolher pasta", e.text() or self.n.config["pasta_projeto"])
            if p:
                e.setText(str(Path(p)))
                self._mexeu()
        w.setLayout(linha(e, botao("Escolher…", escolher, "pasta")))
        return w

    def _mexeu(self, *_):
        self.sujo = True
        self.b.setEnabled(True)

    def atualizar(self):
        if self.sujo:
            return
        c = self.n.config
        for k, e in self.pastas.items():
            e.setText(c[k])
        self.ff.setText(c["ffmpeg"])
        self.ignorar.setText(c["ignorar_pastas"])
        marcar(self.org, c["organizacao"])
        self.separar.setChecked(c["separar_variacoes"])
        self.pelo_nome.setChecked(c["produto_pelo_nome"])
        self.avisos.setChecked(c["avisos_windows"])
        self.juntos.setValue(c["juntos"])
        self.espaco.setValue(c["espaco_minimo_gb"])
        encher(self.audio, [("", "Automático (se houver um só na pasta)")] + [(p.name, p.name) for p in c.arquivos_de_audio()], c["audio_padrao"])
        encher(self.modelo, [(m["id"], m["nome"]) for m in modelos.listar(self.n.banco)], c["modelo_padrao"])
        self.gente.setRowCount(0)
        for p in c["pessoas"]:
            self._pessoa(p, c["pastas_pessoas"].get(p, ""), p)
        if not self.ff_ok.text():
            self._testar()
        self.sujo = False
        self.b.setEnabled(False)

    def _pessoa(self, nome, pasta, antigo):
        n = self.gente.rowCount()
        self.gente.insertRow(n)
        i = QTableWidgetItem(nome)
        i.setData(Qt.ItemDataRole.UserRole, antigo)
        self.gente.setItem(n, 0, i)
        self.gente.setItem(n, 1, QTableWidgetItem(pasta))
        if not nome:
            self.gente.editItem(i)

    def _tirar(self):
        if self.gente.currentRow() >= 0 and self.gente.rowCount() > 1:
            self.gente.removeRow(self.gente.currentRow())
            self._mexeu()

    def _testar(self):
        antes = self.n.config["ffmpeg"]
        ffmpeg.configurar(self.ff.text().strip())
        ok, txt = ffmpeg.verificar()
        ffmpeg.configurar(antes)
        self.ff_ok.setText(txt + (" funcionando." if ok else ". Instale com o comando: winget install Gyan.FFmpeg"))

    def _copia(self):
        if tentar(self, self.n.banco.copiar_para, self.n.config.copia_banco)[0]:
            self.janela.avisar(f"Cópia salva em {self.n.config.copia_banco}")

    def salvar(self):
        return tentar(self, self._salvar)[0]

    def _salvar(self):
        c = self.n.config
        gente = [((self.gente.item(i, 0).text() if self.gente.item(i, 0) else "").strip(),
                  (self.gente.item(i, 1).text() if self.gente.item(i, 1) else "").strip(),
                  self.gente.item(i, 0).data(Qt.ItemDataRole.UserRole) or "") for i in range(self.gente.rowCount())]
        gente = [g for g in gente if g[0]]
        nomes = [g[0] for g in gente]
        if not nomes or len({n.lower() for n in nomes}) != len(nomes):
            raise ValueError("Informe ao menos uma pessoa, sem nomes repetidos.")
        for k, e in self.pastas.items():
            v = e.text().strip()
            if k == "pasta_projeto" and not v or v and not Path(v).is_absolute():
                raise ValueError(f"Pasta inválida: {v or '(vazia)'}")
            if v and not Path(v).is_dir() and k != "pasta_projeto":
                raise ValueError(f"A pasta não existe: {v}")
        orig = Path(self.pastas["pasta_originais"].text().strip() or Path(self.pastas["pasta_projeto"].text()) / "Videos Originais")
        edit = Path(self.pastas["pasta_editados"].text().strip() or Path(self.pastas["pasta_projeto"].text()) / "Videos Editados")
        if caminhos.dentro(orig, edit) or caminhos.dentro(edit, orig):
            raise ValueError("A pasta de originais e a de editados precisam ser separadas, uma fora da outra.")
        if self.ff.text().strip():
            antes = c["ffmpeg"]
            ffmpeg.configurar(self.ff.text().strip())
            if not ffmpeg.verificar()[0]:
                ffmpeg.configurar(antes)
                raise ValueError("Não encontrei o FFmpeg nessa pasta.")
        with self.n.banco.transacao():
            for k, e in self.pastas.items():
                c[k] = e.text().strip()
            c["ffmpeg"] = self.ff.text().strip()
            c["ignorar_pastas"] = self.ignorar.text()
            c["organizacao"] = self.org.currentData()
            c["separar_variacoes"] = self.separar.isChecked()
            c["produto_pelo_nome"] = self.pelo_nome.isChecked()
            c["avisos_windows"] = self.avisos.isChecked()
            c["juntos"], c["espaco_minimo_gb"] = self.juntos.valor(), self.espaco.valor()
            c["audio_padrao"], c["modelo_padrao"] = self.audio.currentData(), self.modelo.currentData()
            antigas = copy.deepcopy(c["pastas_pessoas"])
            pastas = {}
            for nome, pasta, antigo in gente:
                if antigo and antigo != nome:
                    for tab in ("bases", "editados"):
                        self.n.banco.executar(f"UPDATE {tab} SET pessoa=? WHERE pessoa=?", nome, antigo)
                    for t in self.n.banco.todos("SELECT id,params FROM tarefas WHERE status IN ('pendente','erro','cancelado')"):
                        p = json.loads(t["params"])
                        if p.get("pessoa") == antigo:
                            self.n.banco.atualizar("tarefas", t["id"], params=json.dumps(dict(p, pessoa=nome), ensure_ascii=False))
                    pasta = pasta or antigas.get(antigo, "") or antigo      # os arquivos continuam na pasta de antes
                if pasta and pasta != nome:
                    pastas[nome] = caminhos.nome_seguro(pasta)
            c["pessoas"], c["pastas_pessoas"] = nomes, pastas
        ffmpeg.configurar(c["ffmpeg"])
        c.criar_pastas()
        self.sujo = False
        self.ff_ok.setText("")
        self.atualizar()
        self.n.biblioteca.acordar()
        self.n.fila.mudou.emit()
        self.janela.avisar("Configurações salvas")

    def ao_sair(self):
        if self.sujo:
            if confirmar(self, "Mudanças não salvas", "Salvar as mudanças nas configurações?\n\n“Voltar” descarta.", "Salvar") and self.salvar():
                return
            self.sujo = False

