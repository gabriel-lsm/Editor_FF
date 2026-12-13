"""Telas de vídeos originais e editados."""
import datetime

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog, QMenu, QStackedWidget

from .. import consultas
from . import tema
from .comuns import (Coluna, Pagina, Tabela, Vazio, botao, busca, caixa, confirmar, encher, erro, linha, mostrar_erros,
                     mostrar_na_pasta, rotulo, tentar)
from .dialogos import DialogoDetalhes, DialogoEditar, DialogoVersao, escolher_produto, importar_videos, opcoes_produto


class PaginaVideos(Pagina):
    tabela = ""

    def _montar(self, colunas, filtros, vazio):
        self.t = Tabela(colunas, self.pessoas, 66)
        self.t.ativado.connect(lambda r: self.tocar())
        self.t.apagar.connect(self.excluir)
        self.t.customContextMenuRequested.connect(self._menu)
        self.t.selectionModel().selectionChanged.connect(self._selecao)
        self.t.m.modelReset.connect(self._selecao)
        self.vazio = vazio
        self.pilha = QStackedWidget()
        self.pilha.addWidget(self.t)
        self.pilha.addWidget(vazio)
        self.sel = rotulo("", "dica")
        self.corpo.addLayout(linha(*filtros, None))
        self.corpo.addWidget(self.pilha, 1)
        self.acoes_sel = linha(self.sel, None)
        self.corpo.addLayout(self.acoes_sel)
        self.botoes_sel = []

    def _botao_sel(self, *a, **k):
        b = botao(*a, **k)
        self.acoes_sel.addWidget(b)
        self.botoes_sel.append(b)
        return b

    def _selecao(self, *_):
        s = self.t.escolhidos()
        self.sel.setText(f"{tema.qtd(len(s), 'selecionado')} · {tema.tamanho(sum(r['tamanho'] or 0 for r in s))}" if s else
                         "Selecione vídeos para ver as ações. Ctrl+A seleciona todos.")
        for b in self.botoes_sel:
            b.setEnabled(bool(s))

    def _produtos(self):
        atual = self.f_produto.currentData()
        encher(self.f_produto, opcoes_produto(self.n, (0, "Todos os produtos"))[:1] + [(-1, "Sem produto")] +
               opcoes_produto(self.n, (0, ""))[1:], atual)

    # ---------------------------------------------------------------- ações comuns
    def tocar(self):
        s = self.t.escolhidos()
        if len(s) == 1:                                # com um só, dá para passar para os vizinhos
            todos = self.t.m.linhas
            self.janela.reproduzir(todos, next(i for i, r in enumerate(todos) if r["id"] == s[0]["id"]))
        elif s:
            self.janela.reproduzir(s)

    def renomear(self):
        s = self.t.escolhidos()
        if len(s) != 1:
            return
        nome, ok = QInputDialog.getText(self, "Renomear", "Novo nome:", text=s[0]["nome"].rsplit(".", 1)[0])
        if ok and nome.strip():
            tentar(self, self.n.biblioteca.renomear, self.tabela, s[0]["id"], nome)

    def excluir(self):
        s = self.t.escolhidos()
        if not s or not confirmar(self, "Enviar para a Lixeira", f"Enviar {tema.qtd(len(s), 'vídeo')} para a Lixeira do Windows?\n\n" +
                                  "\n".join(r["nome"] for r in s[:8]) + ("\n…" if len(s) > 8 else ""), "Enviar para a Lixeira", True):
            return
        erros = []
        for r in s:
            try:
                self.n.biblioteca.excluir(self.tabela, r["id"])
            except (OSError, ValueError) as e:
                erros.append(str(e))
        mostrar_erros(self, erros)
        self.janela.avisar(f"{tema.qtd(len(s) - len(erros), 'vídeo')} na Lixeira")

    def produto(self):
        ids = self.t.ids()
        ok, pid = escolher_produto(self, self.n) if ids else (False, None)
        if ok:
            certo, erros = tentar(self, self.n.biblioteca.definir_produto, self.tabela, ids, pid, True)
            if certo:
                mostrar_erros(self, erros)

    def detalhes(self):
        s = self.t.escolhidos()
        if s:
            DialogoDetalhes(self.janela, self.tabela, s[0]).exec()

    def ferramentas(self):
        s = self.t.escolhidos()
        if s:
            self.janela.abrir_ferramentas(self.tabela, s[0]["id"])

    def _menu(self, pos):
        s = self.t.escolhidos()
        if not s:
            return
        m = QMenu(self)
        for item in self.itens_menu(s):
            if item is None:
                m.addSeparator()
            elif isinstance(item, QMenu):
                m.addMenu(item)
            else:
                texto, acao, ativo = item
                a = QAction(texto, m)
                a.setEnabled(ativo)
                a.triggered.connect(lambda *_, f=acao: f())
                m.addAction(a)
        m.exec(self.t.viewport().mapToGlobal(pos))


class PaginaOriginais(PaginaVideos):
    tabela = "originais"

    def __init__(self, janela):
        super().__init__(janela, "Vídeos originais")
        self.acoes.addWidget(botao("Abrir pasta", lambda: janela.abrir_pasta(self.n.config.originais), "pasta"))
        self.acoes.addWidget(botao("Importar vídeos", lambda: importar_videos(janela), "importar"))
        self.f_busca = busca("Buscar por nome ou produto", self.atualizar)
        self.f_produto = caixa([(0, "Todos os produtos")], acao=self.atualizar, largura=170)
        self.f_sit = caixa([("", "Qualquer situação")] + [(k, tema.ESTADOS[k][0]) for k in
                                                          ("pendente", "fila", "processando", "editado", "erro")],
                           acao=self.atualizar, largura=150)
        self.f_ordem = caixa([("recentes", "Mais recentes"), ("nome", "Nome"), ("duracao", "Duração"), ("tamanho", "Tamanho"),
                              ("edicoes", "Mais editados")], acao=self.atualizar, largura=130)
        self._montar([Coluna("", "", 52, "mini"), Coluna("Nome", "nome", estica=True), Coluna("Produto", "produto", 170),
                      Coluna("Duração", "duracao", 70, "duracao"),
                      Coluna("Resolução", lambda r: f"{r['largura']}×{r['altura']}" if r["largura"] else "", 90),
                      Coluna("Tamanho", "tamanho", 80, "tamanho"), Coluna("Adicionado", "adicionado_em", 130, "data"),
                      Coluna("Situação", "situacao", 105, "estado"), Coluna("Edições", "edicoes", 65)],
                     [self.f_busca, self.f_produto, self.f_sit, self.f_ordem],
                     Vazio("originais", "Nenhum vídeo original", "", botao("Importar vídeos", lambda: importar_videos(janela), "importar")))
        self._botao_sel("Excluir", self.excluir, "lixeira")
        self._botao_sel("Definir produto", self.produto, "produtos")
        self._botao_sel("Reproduzir", self.tocar, "tocar")
        self._botao_sel("Editar selecionados", self.editar, "raio", "principal")
        self.setAcceptDrops(True)
        self._selecao()

    def atualizar(self):
        self._produtos()
        r = consultas.originais(self.n.banco, self.f_busca.text().strip(), self.f_produto.currentData(),
                                self.f_sit.currentData(), self.f_ordem.currentData())
        self.t.trocar(r)
        sem = sum(1 for x in r if not x["produto_id"])
        self.sub.setText(f"{tema.qtd(len(r), 'vídeo')} · {tema.tamanho(sum(x['tamanho'] or 0 for x in r))}" + (f" · {sem} sem produto" if sem else ""))
        filtrando = self.f_busca.text() or self.f_produto.currentData() or self.f_sit.currentData()
        if not r:
            self.vazio.dizer("Nada com esses filtros" if filtrando else "Nenhum vídeo original",
                             "Mude a busca ou os filtros acima." if filtrando else
                             f"Arraste vídeos para cá ou coloque-os em {self.n.config.originais}. Eles aparecem sozinhos.")
        self.pilha.setCurrentIndex(0 if r else 1)
        self._selecao()

    def editar(self):
        s = self.t.escolhidos()
        if s and DialogoEditar(self.n, s, self).exec():
            self.n.fila.iniciar()
            self.janela.avisar("Vídeos na fila. A edição já começou.")
            self.janela.ir("fila")

    def itens_menu(self, s):
        um = len(s) == 1
        return [("Reproduzir", self.tocar, True), ("Editar…", self.editar, True), ("Abrir em Ferramentas", self.ferramentas, um), None,
                ("Detalhes e histórico", self.detalhes, um),
                ("Ver vídeos editados", lambda: self.janela.ver_editados(original=s[0]["id"]), um and s[0]["edicoes"] > 0),
                ("Mostrar na pasta", lambda: mostrar_na_pasta(s[0]["caminho"]), um), None,
                ("Definir produto…", self.produto, True), ("Renomear…", self.renomear, um),
                ("Marcar como já editado", lambda: self._marcar(1), True), ("Marcar como pendente", lambda: self._marcar(0), True), None,
                ("Enviar para a Lixeira", self.excluir, True)]

    def _marcar(self, v):
        for i in self.t.ids():
            self.n.banco.atualizar("originais", i, ja_editado=v)
        self.atualizar()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        importar_videos(self.janela, [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])


class PaginaEditados(PaginaVideos):
    tabela = "editados"

    def __init__(self, janela):
        super().__init__(janela, "Vídeos editados")
        self.original = 0
        self.acoes.addWidget(botao("Abrir pasta", lambda: janela.abrir_pasta(self.n.config.editados), "pasta"))
        self.f_busca = busca("Buscar por nome", self.atualizar)
        self.f_busca.setMinimumWidth(150)
        self.f_pessoa = caixa([("", "Todas as pessoas")], acao=self.atualizar, largura=160)
        self.f_produto = caixa([(0, "Todos os produtos")], acao=self.atualizar, largura=160)
        self.f_versao = caixa([("", "Todas as versões"), ("originais", "Só originais"), ("variacoes", "Só variações")],
                              acao=self.atualizar, largura=152)
        self.f_status = caixa([("", "Qualquer status")] + [(k, tema.ESTADOS[k][0]) for k in ("pronto", "aprovado", "postado")],
                              acao=self.atualizar, largura=150)
        self.f_data = caixa([(None, "Qualquer data"), (0, "Hoje"), (1, "Desde ontem"), (6, "Últimos 7 dias"), (29, "Últimos 30 dias")],
                            acao=self.atualizar, largura=145)
        self.b_orig = botao("", lambda: self.so_do_original(0), "fechar", dica="Tirar este filtro")
        self.b_orig.hide()
        self.acoes.insertWidget(0, self.b_orig)
        self._montar([Coluna("", "", 52, "mini"), Coluna("Nome", "nome", estica=True), Coluna("Pessoa", "pessoa", 105, "pessoa"),
                      Coluna("Produto", "produto", 160), Coluna("Criado", "criado_em", 130, "data"),
                      Coluna("Duração", "duracao", 68, "duracao"),
                      Coluna("Versão", lambda r: "Original" if r["versao"] == 1 else f"Variação {r['versao'] - 1}", 88),
                      Coluna("Status", "status", 95, "estado"), Coluna("Pasta", lambda r: self._pasta(r), 190)],
                     [self.f_busca, self.f_pessoa, self.f_produto, self.f_versao, self.f_status, self.f_data],
                     Vazio("editados", "Nenhum vídeo editado", "", botao("Ir para os originais", lambda: janela.ir("originais"))))
        self._botao_sel("Excluir", self.excluir, "lixeira")
        self._botao_sel("Passar para…", self._passar, "distribuicao")
        self._botao_sel("Reproduzir", self.tocar, "tocar")
        self.b_versao = self._botao_sel("Nova versão", self.nova_versao, "mais")
        self.b_status = self._botao_sel("Marcar como aprovado", lambda: self.status("aprovado"), nome="principal")
        self._selecao()

    def _pasta(self, r):
        raiz = str(self.n.config.editados)
        p = r["caminho"][:-len(r["nome"]) - 1]
        return p[len(raiz) + 1:] if p.lower().startswith(raiz.lower()) else p

    def so_do_original(self, oid):
        self.original = oid
        self.b_orig.setVisible(bool(oid))
        if oid:
            self.b_orig.setText("Do original " + (self.n.banco.valor("SELECT nome FROM originais WHERE id=?", oid) or ""))
        self.atualizar()

    def atualizar(self):
        self._produtos()
        encher(self.f_pessoa, [("", "Todas as pessoas")] + [(p, p) for p in self.pessoas()] + [("-", "Sem pessoa")],
               self.f_pessoa.currentData())
        d = self.f_data.currentData()
        desde = (datetime.date.today() - datetime.timedelta(days=d)).isoformat() if d is not None else ""
        r = consultas.editados(self.n.banco, self.f_busca.text().strip(), self.f_produto.currentData(), self.f_pessoa.currentData(),
                               self.f_status.currentData(), self.original, desde=desde, versao=self.f_versao.currentData())
        self.t.trocar(r)
        self.sub.setText(f"{tema.qtd(len(r), 'vídeo')} · {tema.tamanho(sum(x['tamanho'] or 0 for x in r))}")
        if not r:
            self.vazio.dizer("Nada por aqui", "Nenhum vídeo com esses filtros. Os vídeos prontos aparecem aqui assim que saem da fila.")
        self.pilha.setCurrentIndex(0 if r else 1)
        self._selecao()

    def _selecao(self, *_):
        super()._selecao()
        if hasattr(self, "b_versao"):
            s = self.t.escolhidos()
            pode = len(s) == 1 and bool(s[0]["trechos"])
            self.b_versao.setEnabled(pode)
            self.b_versao.setToolTip("" if pode else "Selecione um único vídeo feito pelo aplicativo. Os do script antigo não têm receita guardada.")

    def status(self, v):
        ids = self.t.ids()
        for i in ids:
            self.n.banco.atualizar("editados", i, status=v)
        self.n.banco.evento("arquivo", f"{tema.qtd(len(ids), 'vídeo')}: status {tema.ESTADOS[v][0].lower()}")
        self.atualizar()

    def nova_versao(self):
        s = self.t.escolhidos()
        if len(s) != 1 or not s[0]["trechos"]:
            return
        if DialogoVersao(self.n, s[0], self).exec():
            self.janela.avisar("Nova versão na fila.")

    def separar(self):
        certo, r = tentar(self, self.n.biblioteca.separar_variacoes, self.t.ids())
        if certo:
            mostrar_erros(self, r[1])
            self.janela.avisar(f"{tema.qtd(r[0], 'variação separada', 'variações separadas')} na subpasta")

    def _menu_pessoas(self, s):
        m = QMenu("Passar para", self)
        for p in self.pessoas():
            m.addAction(p, lambda p=p: self._dar(p))
        return m

    def _passar(self):
        b = self.botoes_sel[1]
        self._menu_pessoas(self.t.escolhidos()).exec(b.mapToGlobal(b.rect().topLeft()))

    def _dar(self, pessoa):
        s = self.t.escolhidos()
        sem_base = [r for r in s if not r["base_id"]]
        bases = list({r["base_id"] for r in s if r["base_id"]})
        if bases:
            ok, erros = tentar(self, self.n.biblioteca.trocar_pessoa, bases, pessoa)
            if ok:
                mostrar_erros(self, erros)
                self.janela.avisar(f"{tema.qtd(len(bases), 'vídeo-base', 'vídeos-base')} com {pessoa}, com todas as versões")
        if sem_base:
            erro(self, f"{tema.qtd(len(sem_base), 'ajuste avulso', 'ajustes avulsos')}, sem vídeo-base, não entra na divisão.")

    def itens_menu(self, s):
        um = len(s) == 1
        ms = QMenu("Marcar como", self)
        for k in ("pronto", "aprovado", "postado"):
            ms.addAction(tema.ESTADOS[k][0], lambda k=k: self.status(k))
        return [("Reproduzir", self.tocar, True), ("Nova versão…", self.nova_versao, um and bool(s[0]["trechos"])),
                ("Abrir em Ferramentas", self.ferramentas, um), None, ms, self._menu_pessoas(s),
                ("Mover variações para a subpasta", self.separar, any(map(self.n.biblioteca.fora_da_subpasta, s))), None,
                ("Detalhes e histórico", self.detalhes, um), ("Mostrar na pasta", lambda: mostrar_na_pasta(s[0]["caminho"]), um),
                ("Definir produto…", self.produto, True), ("Renomear…", self.renomear, um), None,
                ("Enviar para a Lixeira", self.excluir, True)]

