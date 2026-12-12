"""Janelas de apoio: editar, nova versão, detalhes, importar, produto e boas-vindas."""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QProgressDialog)

from .. import caminhos, consultas, modelos
from ..biblioteca import VIDEOS
from . import tema
from .comuns import (Coluna, Tabela, botao, caixa, campo, cartao, coluna, em_fundo, encher, erro, linha, marcar,
                     miniatura, mostrar_erros, mostrar_na_pasta, rotulo, tentar)
from .editor import Editor, Numero, Previa


def opcoes_produto(n, primeiro):
    return [primeiro] + [(p["id"], p["nome"]) for p in consultas.produtos(n.banco)]


def escolher_produto(pai, n, titulo="Escolher produto"):
    """Devolve (ok, id). Digitar um nome novo cadastra o produto."""
    nomes = ["(Sem Categoria)"] + [p["nome"] for p in consultas.produtos(n.banco)]
    nome, ok = QInputDialog.getItem(pai, titulo, "Escolha um produto ou digite um nome novo:", nomes, 0, True)
    if not ok or not nome.strip():
        return False, None
    if nome == nomes[0]:
        return True, None
    existente = n.biblioteca.produto(nome, criar=False)
    if existente:
        return True, existente
    ok, pid = tentar(pai, n.biblioteca.salvar_produto, None, nome=nome, codigo=caminhos.slug(nome), pasta="")
    return ok, pid


class DialogoEditar(QDialog):
    """Escolhas de uma leva de edições, com o resultado calculado antes de começar."""

    def __init__(self, nucleo, originais, pai=None):
        super().__init__(pai)
        self.n, self.ids, self.plano, self.modelo = nucleo, [o["id"] for o in originais], None, None
        self.setWindowTitle(f"Editar {tema.qtd(len(originais), 'vídeo')}")
        self.setMinimumSize(860, 590)
        self.lista = modelos.listar(nucleo.banco)
        produtos = {o["produto_id"] for o in originais}
        unico = next(iter(produtos)) if len(produtos) == 1 else None
        sem = sum(1 for o in originais if not o["produto_id"])
        texto = "Manter o produto de cada vídeo" + (f" ({sem} sem produto)" if sem else "")
        self.produto = caixa(opcoes_produto(nucleo, (0, texto)), unico or 0, self._trocou_produto)
        self.cmodelo = caixa([(m["id"], m["nome"]) for m in self.lista], nucleo.config["modelo_padrao"], self._trocou_modelo)
        self.audio = caixa([], acao=self._recalcular)
        self.pessoa = caixa([("", "Automática e equilibrada")] + [(p, f"Tudo para {p}") for p in nucleo.config["pessoas"]],
                            acao=self._recalcular)
        self.bases = Numero(0, 200, especial="O máximo possível")
        self.versoes = Numero(1, 10)
        self.marcas = {k: QCheckBox(t) for k, t in (("variar_ordem", "Ordem dos trechos"), ("variar_trechos", "Trechos novos"),
                                                    ("variar_texto", "Texto"), ("variar_cor", "Cores"),
                                                    ("variar_visual", "Ajustes visuais"))}
        self.mover = QCheckBox("Mover os originais para a pasta do produto")
        ja = sum(1 for o in originais if o["situacao"] == "editado")
        form = coluna(campo("Produto", self.produto), self.mover, campo("Modelo de edição", self.cmodelo),
                      campo("Áudio", self.audio),
                      linha(campo("Vídeos-base por original", self.bases), campo("Versões de cada base", self.versoes), espaco=12),
                      rotulo("O que muda entre as versões", "campo"),
                      linha(*list(self.marcas.values())[:3], None, espaco=14), linha(*list(self.marcas.values())[3:], None, espaco=14),
                      campo("Quem recebe", self.pessoa), None, espaco=12)
        self.total = rotulo("", "valor")
        self.resumo = rotulo("", "", True)
        self.avisos = QPlainTextEdit(readOnly=True)
        self.avisos.setPlaceholderText("Nenhum aviso.")
        self.ok = botao("Colocar na fila", self._confirmar, "raio", "principal")
        self.ok.setDefault(True)
        painel = cartao(rotulo("O que vai ser feito", "secao"), self.total, self.resumo, rotulo("Avisos", "campo"), self.avisos)
        painel.setMinimumWidth(340)
        if ja:
            painel.layout().insertWidget(3, rotulo(f"{tema.qtd(ja, 'vídeo já foi editado', 'vídeos já foram editados')} antes. O app escolhe os trechos menos usados.",
                                                   "dica", True))
        topo = linha(form, painel, espaco=22)
        topo.setStretch(0, 5)
        topo.setStretch(1, 4)
        corpo = coluna(topo, linha(None, botao("Cancelar", self.reject), self.ok), margem=20, espaco=16)
        corpo.setStretch(0, 1)
        self.setLayout(corpo)
        self.tempo = QTimer(self, singleShot=True, interval=180)
        self.tempo.timeout.connect(self._calcular)
        for w in (self.bases, self.versoes):
            w.valueChanged.connect(self._recalcular)
        for w in self.marcas.values():
            w.toggled.connect(self._recalcular)
        self._trocou_modelo()
        self._trocou_produto()

    def _trocou_produto(self):
        p = self.n.banco.um("SELECT * FROM produtos WHERE id=?", self.produto.currentData() or 0)
        self.mover.setVisible(bool(p))
        audios = [x.name for x in self.n.config.arquivos_de_audio()]
        ligados = json.loads(p["audios"]) if p else []
        encher(self.audio, [("", "O do modelo")] + [(a, a + ("  ·  deste produto" if a in ligados else "")) for a in
                                                    sorted(audios, key=lambda a: (a not in ligados, a))],
               next((a for a in ligados if a in audios), ""))
        preferidos = json.loads(p["modelos"]) if p else []
        if preferidos and marcar(self.cmodelo, preferidos[0]):
            return
        self._recalcular()

    def _trocou_modelo(self):
        self.modelo = next((m for m in self.lista if m["id"] == self.cmodelo.currentData()), self.lista[0] if self.lista else None)
        if not self.modelo:
            return
        c = self.modelo["config"]
        for w in (self.bases, self.versoes, *self.marcas.values()):
            w.blockSignals(True)
        self.bases.setValue(c["bases"])
        self.versoes.setValue(c["versoes"])
        for k, w in self.marcas.items():
            w.setChecked(c[k])
        for w in (self.bases, self.versoes, *self.marcas.values()):
            w.blockSignals(False)
        self._recalcular()

    def _recalcular(self, *_):
        for w in self.marcas.values():
            w.setEnabled(self.versoes.valor() > 1)
        self.ok.setEnabled(False)
        self.tempo.start()

    def _calcular(self):
        if not self.modelo:
            self.resumo.setText("Crie um modelo de edição primeiro, na tela Modelos.")
            return
        c = dict(self.modelo["config"], bases=self.bases.valor(), versoes=self.versoes.valor(),
                 **{k: w.isChecked() for k, w in self.marcas.items()})
        try:
            pl = self.n.producao.planejar(self.ids, c, self.pessoa.currentData(), self.audio.currentData(),
                                          self.produto.currentData() or None)
        except (ValueError, OSError, RuntimeError) as e:
            self.plano = None
            self.total.setText("–")
            self.resumo.setText(str(e))
            return
        self.plano = pl
        self.total.setText(f"{tema.numero(pl['videos'])} vídeo{'s' if pl['videos'] != 1 else ''}")
        por = {}
        for i in pl["itens"]:
            b, v = por.get(i["pessoa"], (0, 0))
            por[i["pessoa"]] = (b + 1, v + len(i["versoes"]))
        linhas = [f"{tema.qtd(len(pl['itens']), 'vídeo-base', 'vídeos-base')} de {tema.qtd(len({i['original']['id'] for i in pl['itens']}), 'original', 'originais')}"]
        linhas += [f"{p or 'Sem pessoa'}: {tema.qtd(b, 'base')}, {tema.qtd(v, 'vídeo')}" for p, (b, v) in por.items()]
        media = self.n.banco.valor("""SELECT AVG((julianday(fim)-julianday(inicio))*86400) FROM (SELECT inicio,fim FROM tarefas
                                      WHERE status='concluido' AND tipo='montagem' ORDER BY id DESC LIMIT 30)""") or 42
        minutos = pl["videos"] * media / self.n.fila.limite() / 60
        linhas += [f"Espaço: até {tema.tamanho(pl['bytes'])} (livre: {tema.tamanho(pl['livre'])})",
                   f"Tempo estimado: {max(1, round(minutos))} min"]
        falta = pl["livre"] - pl["bytes"] < self.n.config["espaco_minimo_gb"] * 1e9
        if falta:
            linhas.append("Não há espaço suficiente no disco para tudo isso.")
        self.resumo.setText("\n".join(linhas))
        self.avisos.setPlainText("\n".join(pl["avisos"]))
        self.ok.setEnabled(pl["videos"] > 0 and not falta)

    def _confirmar(self):
        if not self.plano:
            return
        pid = self.produto.currentData() or None
        if pid:
            ok, erros = tentar(self, self.n.biblioteca.definir_produto, "originais", self.ids, pid, self.mover.isChecked())
            if not ok:
                return
            mostrar_erros(self, erros)
            self._calcular()                     # os caminhos podem ter mudado
            if not self.plano or not self.plano["videos"]:
                return
        ok, _ = tentar(self, self.n.producao.enfileirar, self.plano, self.modelo["nome"])
        if ok:
            self.accept()


class DialogoVersao(QDialog):
    """Refaz um vídeo já editado com outro texto, áudio, filtro ou ordem."""

    def __init__(self, nucleo, editado, pai=None):
        super().__init__(pai)
        self.n, self.e = nucleo, editado
        self.setWindowTitle("Nova versão de " + editado["nome"])
        self.resize(980, 760)
        self.editor = Editor(nucleo, ("Texto", "Áudio", "Imagem", "Exportação"))
        config = json.loads(editado["config"])
        config.setdefault("_versao", {"zoom": 0, "espelhar": False})
        self.editor.escrever(config)
        self.previa = Previa(nucleo, self.editor.ler)
        self.previa.fonte = nucleo.banco.valor("SELECT caminho FROM originais WHERE id=?", editado["original_id"] or 0) or ""
        self.editor.mudou.connect(self.previa.pedir)
        self.ordem = QCheckBox("Embaralhar a ordem dos trechos")
        topo = linha(self.editor, self.previa, espaco=18)
        topo.setStretch(0, 3)
        topo.setStretch(1, 2)
        v = coluna(rotulo("O vídeo é refeito a partir do original, sem perder qualidade. O vídeo atual continua como está.", "subtitulo", True),
                   topo, linha(self.ordem, None, botao("Cancelar", self.reject),
                               botao("Colocar na fila", self._ok, "raio", "principal")), margem=18, espaco=12)
        v.setStretch(1, 1)
        self.setLayout(v)
        self.previa.pedir()

    def _ok(self):
        if tentar(self, self.n.producao.nova_versao, self.e["id"], self.editor.ler(), self.ordem.isChecked())[0]:
            self.n.fila.iniciar()
            self.accept()


def _linhas_info(pares):
    v = coluna(espaco=7)
    for k, x in pares:
        if x not in (None, ""):
            a = rotulo(k, "campo")
            a.setFixedWidth(130)
            b = rotulo(str(x), "", True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            h = linha(a, b)
            h.setStretch(1, 1)
            h.setAlignment(a, Qt.AlignmentFlag.AlignTop)
            v.addLayout(h)
    return v


def receita(config):
    """Resumo legível das configurações usadas num vídeo."""
    if not config:
        return ""
    c = modelos.completar(json.loads(config))
    textos = " / ".join(b["texto"] for b in c["blocos"] if b["texto"].strip())
    sob = {"texto": f"texto “{textos}”", "imagem": f"imagem {c['imagem']}", "nenhuma": "nada"}[c["sobreposicao"]]
    filtro = f"brilho {c['brilho']:g}, contraste {c['contraste']:g}, saturação {c['saturacao']:g}" if c["filtro"] else "sem filtro"
    return f"{c['largura']}×{c['altura']}, {c['fps']} fps, qualidade {c['crf']}\nPor cima: {sob}\nImagem: {filtro}"


class DialogoDetalhes(QDialog):
    """Rastreabilidade: de onde veio, com que configuração e o que mais saiu do mesmo original."""

    def __init__(self, janela, tabela, r):
        super().__init__(janela)
        self.janela, n, b = janela, janela.n, janela.n.banco
        self.setWindowTitle(r["nome"])
        self.resize(940, 840)
        img = QLabel()
        img.setPixmap(miniatura(r["miniatura"], 180, 320, self.devicePixelRatioF()))
        img.setAlignment(Qt.AlignmentFlag.AlignTop)
        comuns = [("Arquivo", r["caminho"]), ("Produto", r["produto"] or "Sem produto"), ("Duração", tema.duracao(r["duracao"])),
                  ("Resolução", f"{r['largura']} × {r['altura']}" if r["largura"] else ""), ("Tamanho", tema.tamanho(r["tamanho"]))]
        if tabela == "editados":
            oid = r["original_id"] or 0
            trechos = json.loads(r["trechos"])["inicios"] if r["trechos"] else []
            info = comuns + [("Pessoa", r["pessoa"] or "Sem pessoa"), ("Original", r["original"] or "Não identificado"),
                             ("Versão", f"{r['versao']}" + (f" · {r['versao_nome']}" if r["versao_nome"] else "")),
                             ("Criado", tema.quando(r["criado_em"])), ("Modelo", r["modelo_nome"]), ("Áudio", r["audio"]),
                             ("Configuração", receita(r["config"]) or "Feito fora do aplicativo: sem registro"),
                             ("Trechos (s)", "  ".join(f"{x:.1f}" for x in trechos))]
        else:
            oid = r["id"]
            info = comuns + [("Entrou no catálogo", tema.quando(r["adicionado_em"])), ("Situação", tema.ESTADOS[r["situacao"]][0]),
                             ("Problema", r["erro"])]
        self.t = Tabela([Coluna("", "", 46, "mini"), Coluna("Vídeo", "nome", estica=True), Coluna("Pessoa", "pessoa", 110, "pessoa"),
                         Coluna("Versão", "versao", 60), Coluna("Criado", "criado_em", 130, "data")],
                        lambda: n.config["pessoas"], 54)
        self.t.trocar(consultas.editados(b, original=oid, ordem="antigos") if oid else [r])
        self.t.ativado.connect(lambda v: janela.reproduzir([v]))
        ev = QListWidget()
        ids = [oid, r["id"] if tabela == "editados" else 0]
        for x in b.todos("SELECT * FROM eventos WHERE (original_id=? AND ?<>0) OR editado_id=? ORDER BY id DESC LIMIT 80", oid, oid, ids[1]):
            it = QListWidgetItem(f"{tema.quando(x['quando'])}   {x['mensagem']}")
            it.setToolTip(x["detalhe"])
            ev.addItem(it)
        ev.setMaximumHeight(130)
        self.t.setMinimumHeight(190)
        cima = linha(img, _linhas_info(info), espaco=20)
        cima.setStretch(1, 1)
        v = coluna(cima, rotulo("Tudo o que saiu deste original", "secao"), self.t, rotulo("Histórico", "secao"), ev,
                   linha(botao("Mostrar na pasta", lambda: mostrar_na_pasta(r["caminho"]), "pasta"), None,
                         botao("Fechar", self.accept)), margem=18, espaco=10)
        v.setStretch(2, 1)
        self.setLayout(v)


class DialogoProduto(QDialog):
    def __init__(self, nucleo, produto=None, pai=None):
        super().__init__(pai)
        self.n, self.p = nucleo, produto or {}
        self.setWindowTitle("Editar produto" if produto else "Novo produto")
        self.setMinimumWidth(560)
        g = self.p.get
        self.nome, self.codigo, self.pasta = QLineEdit(g("nome", "")), QLineEdit(g("codigo", "")), QLineEdit(g("pasta", ""))
        self.codigo.setPlaceholderText("Usado no nome dos vídeos")
        self.pasta.setPlaceholderText("Igual ao nome")
        self.desc, self.obs = QPlainTextEdit(g("descricao", "")), QPlainTextEdit(g("observacoes", ""))
        for x in (self.desc, self.obs):
            x.setFixedHeight(64)
        self.audios = self._lista([(a.name, a.name) for a in nucleo.config.arquivos_de_audio()], json.loads(g("audios", "[]")))
        self.modelos = self._lista([(m["id"], m["nome"]) for m in modelos.listar(nucleo.banco)], json.loads(g("modelos", "[]")))
        self.setLayout(coluna(
            campo("Nome", self.nome), linha(campo("Código", self.codigo), campo("Pasta dos originais", self.pasta), espaco=12),
            campo("Descrição", self.desc), linha(campo("Áudios deste produto", self.audios), campo("Modelos deste produto", self.modelos), espaco=12),
            rotulo("O primeiro marcado já vem escolhido na hora de editar.", "dica"), campo("Observações", self.obs),
            linha(None, botao("Cancelar", self.reject), botao("Salvar", self._salvar, nome="principal")), margem=18, espaco=12))

    @staticmethod
    def _lista(opcoes, marcados):
        l = QListWidget()
        l.setFixedHeight(110)
        for v, t in sorted(opcoes, key=lambda o: o[0] not in marcados):
            i = QListWidgetItem(t)
            i.setData(Qt.ItemDataRole.UserRole, v)
            i.setFlags(i.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            i.setCheckState(Qt.CheckState.Checked if v in marcados else Qt.CheckState.Unchecked)
            l.addItem(i)
        return l

    def _salvar(self):
        marc = lambda l: [l.item(i).data(Qt.ItemDataRole.UserRole) for i in range(l.count())      # noqa: E731
                          if l.item(i).checkState() == Qt.CheckState.Checked]
        ok, self.id = tentar(self, self.n.biblioteca.salvar_produto, self.p.get("id"), nome=self.nome.text(),
                             codigo=self.codigo.text().strip() or caminhos.slug(self.nome.text()), pasta=self.pasta.text(),
                             descricao=self.desc.toPlainText(), observacoes=self.obs.toPlainText(), audios=marc(self.audios),
                             modelos=marc(self.modelos))
        if ok:
            self.accept()


class DialogoImportar(QDialog):
    """Copia ou move vídeos para a pasta de originais."""

    def __init__(self, janela, arquivos):
        super().__init__(janela)
        self.janela, self.n, self.arquivos = janela, janela.n, arquivos
        self.setWindowTitle("Importar vídeos")
        self.setMinimumWidth(480)
        total = sum(Path(a).stat().st_size for a in arquivos)
        self.produto = caixa(opcoes_produto(self.n, (None, "Sem Categoria (escolher depois)")))
        self.modo = caixa([(False, "Copiar e manter o arquivo onde está"), (True, "Mover (não ocupa espaço a mais)")])
        self.setLayout(coluna(rotulo(f"{tema.qtd(len(arquivos), 'vídeo')}, {tema.tamanho(total)}", "secao"), campo("Produto", self.produto),
                              campo("Como importar", self.modo),
                              linha(botao("Novo produto", self._novo, "mais"), None, botao("Cancelar", self.reject),
                                    botao("Importar", self._ir, "importar", "principal")), margem=18, espaco=14))

    def _novo(self):
        d = DialogoProduto(self.n, None, self)
        if d.exec():
            encher(self.produto, opcoes_produto(self.n, (None, "Sem Categoria (escolher depois)")), d.id)

    def _ir(self):
        self.pd = QProgressDialog("Importando…", "", 0, len(self.arquivos), self)
        self.pd.setCancelButton(None)
        self.pd.setWindowModality(Qt.WindowModality.WindowModal)
        self.pd.setMinimumDuration(0)
        self.pd.setValue(0)
        arq, pid, mover = self.arquivos, self.produto.currentData(), self.modo.currentData()
        em_fundo(lambda passo: self.n.biblioteca.importar(arq, pid, mover, passo), self._fim, self._falhou, self._passo)

    def _passo(self, i, n, nome):
        self.pd.setValue(i)
        self.pd.setLabelText(f"{i + 1} de {n}: {nome}")

    def _fim(self, r):
        self.pd.close()
        mostrar_erros(self, r[1])
        self.janela.avisar(tema.qtd(r[0], "vídeo importado", "vídeos importados"), "ok" if r[0] else "erro")
        self.accept()

    def _falhou(self, m):
        self.pd.close()
        erro(self, m)


def importar_videos(janela, arquivos=None):
    if arquivos is None:
        ext = " ".join("*" + e for e in sorted(VIDEOS))
        arquivos, _ = QFileDialog.getOpenFileNames(janela, "Importar vídeos originais", "", f"Vídeos ({ext})")
    arquivos = [a for a in arquivos if Path(a).is_file() and Path(a).suffix.lower() in VIDEOS]
    if arquivos:
        DialogoImportar(janela, arquivos).exec()


class DialogoBoasVindas(QDialog):
    """Primeira abertura: escolher a pasta do projeto."""

    def __init__(self, nucleo):
        super().__init__()
        self.n = nucleo
        self.setWindowTitle("Lari & Gab Editor")
        self.setMinimumWidth(560)
        casa = Path.home()
        achada = next((p for p in (casa / "OneDrive/Documentos/Creator SA", casa / "Documents/Creator SA",
                                   casa / "Documentos/Creator SA") if p.is_dir()), casa / "Videos" / "Lari e Gab")
        self.pasta = QLineEdit(str(achada))
        self.info = rotulo("", "subtitulo", True)
        self.pasta.textChanged.connect(self._ver)
        i = QLabel()
        i.setPixmap(tema.icone_app().pixmap(56, 56))
        self.setLayout(coluna(i, rotulo("Onde ficam os seus vídeos?", "titulo"),
                              rotulo("Escolha a pasta principal. Se ela já tiver Bruto, Editados e Meus áudios, o aplicativo usa "
                                     "essas pastas. Nada é movido nem apagado.", "subtitulo", True),
                              linha(self.pasta, botao("Escolher…", self._escolher, "pasta")), self.info,
                              linha(None, botao("Começar", self._ok, nome="principal")), margem=26, espaco=14))
        self._ver()

    def _escolher(self):
        p = QFileDialog.getExistingDirectory(self, "Pasta principal", self.pasta.text())
        if p:
            self.pasta.setText(str(Path(p)))

    def _ver(self):
        p = Path(self.pasta.text())
        achou = [s for s in ("Bruto", "Editados", "Meus áudios") if (p / s).is_dir()]
        self.info.setText("Encontrei: " + ", ".join(achou) if achou else "As pastas serão criadas aqui.")

    def _ok(self):
        if not self.pasta.text().strip():
            return
        if tentar(self, self.n.config.usar_pasta, self.pasta.text())[0]:
            self.accept()

