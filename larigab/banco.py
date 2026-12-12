"""Banco SQLite. Uma conexão protegida por trava; cada alteração é gravada na hora."""
import datetime
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS produtos (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, codigo TEXT DEFAULT '',
  descricao TEXT DEFAULT '', pasta TEXT DEFAULT '', observacoes TEXT DEFAULT '',
  audios TEXT DEFAULT '[]', modelos TEXT DEFAULT '[]', criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS originais (
  id INTEGER PRIMARY KEY, caminho TEXT NOT NULL, chave TEXT NOT NULL UNIQUE, nome TEXT NOT NULL,
  tamanho INTEGER DEFAULT 0, mtime REAL DEFAULT 0, duracao REAL, largura INTEGER, altura INTEGER,
  fps REAL, tem_audio INTEGER DEFAULT 0, miniatura TEXT DEFAULT '', adicionado_em TEXT NOT NULL,
  produto_id INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
  ja_editado INTEGER DEFAULT 0, existe INTEGER DEFAULT 1, lido INTEGER DEFAULT 0, erro TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS bases (
  id INTEGER PRIMARY KEY, original_id INTEGER REFERENCES originais(id) ON DELETE SET NULL,
  produto_id INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
  numero INTEGER DEFAULT 1, pessoa TEXT DEFAULT '', modo TEXT DEFAULT 'auto', criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS editados (
  id INTEGER PRIMARY KEY, caminho TEXT NOT NULL, chave TEXT NOT NULL UNIQUE, nome TEXT NOT NULL,
  tamanho INTEGER DEFAULT 0, mtime REAL DEFAULT 0, duracao REAL, largura INTEGER, altura INTEGER,
  miniatura TEXT DEFAULT '', criado_em TEXT NOT NULL, pessoa TEXT DEFAULT '',
  produto_id INTEGER REFERENCES produtos(id) ON DELETE SET NULL,
  original_id INTEGER REFERENCES originais(id) ON DELETE SET NULL,
  base_id INTEGER REFERENCES bases(id) ON DELETE SET NULL,
  pai_id INTEGER REFERENCES editados(id) ON DELETE SET NULL,
  versao INTEGER DEFAULT 1, versao_nome TEXT DEFAULT '', status TEXT DEFAULT 'pronto',
  config TEXT DEFAULT '', trechos TEXT DEFAULT '', audio TEXT DEFAULT '', modelo_nome TEXT DEFAULT '',
  origem TEXT DEFAULT 'app', existe INTEGER DEFAULT 1, lido INTEGER DEFAULT 0, erro TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS tarefas (
  id INTEGER PRIMARY KEY, lote TEXT NOT NULL, tipo TEXT NOT NULL, titulo TEXT NOT NULL,
  original_id INTEGER REFERENCES originais(id) ON DELETE SET NULL,
  base_id INTEGER REFERENCES bases(id) ON DELETE SET NULL,
  destino TEXT NOT NULL, params TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pendente',
  progresso REAL DEFAULT 0, erro TEXT DEFAULT '', tentativas INTEGER DEFAULT 0,
  criado_em TEXT NOT NULL, inicio TEXT, fim TEXT, oculto INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS modelos (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, config TEXT NOT NULL,
  fabrica INTEGER DEFAULT 0, criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY, quando TEXT NOT NULL, tipo TEXT NOT NULL, mensagem TEXT NOT NULL,
  detalhe TEXT DEFAULT '', original_id INTEGER, editado_id INTEGER);
CREATE INDEX IF NOT EXISTS ix_ed_orig ON editados(original_id);
CREATE INDEX IF NOT EXISTS ix_ed_base ON editados(base_id);
CREATE INDEX IF NOT EXISTS ix_ed_prod ON editados(produto_id);
CREATE INDEX IF NOT EXISTS ix_ta_status ON tarefas(status);
CREATE INDEX IF NOT EXISTS ix_ta_orig ON tarefas(original_id);
CREATE INDEX IF NOT EXISTS ix_ta_base ON tarefas(base_id);
"""
VERSAO_ESQUEMA = 1


def agora() -> str:
    return datetime.datetime.now().isoformat(sep=" ", timespec="seconds")


def qtd(n, um, varios=None):
    return f"{n} {um if n == 1 else varios or um + 's'}"


class Banco:
    def __init__(self, arquivo):
        self.arquivo = Path(arquivo)
        self.trava = threading.RLock()
        self._nivel = 0
        self.con = sqlite3.connect(str(arquivo), check_same_thread=False, isolation_level=None, timeout=15)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=FULL")     # aguenta queda de energia
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(ESQUEMA)
        self.con.execute(f"PRAGMA user_version={VERSAO_ESQUEMA}")

    @contextmanager
    def transacao(self):
        """Tudo ou nada. Pode ser aninhada."""
        with self.trava:
            externa = self._nivel == 0
            if externa:
                self.con.execute("BEGIN IMMEDIATE")
            self._nivel += 1
            try:
                yield self
            except BaseException:
                self._nivel -= 1
                if externa:
                    self.con.execute("ROLLBACK")
                raise
            self._nivel -= 1
            if externa:
                self.con.execute("COMMIT")

    def todos(self, sql, *args):
        with self.trava:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def um(self, sql, *args):
        with self.trava:
            r = self.con.execute(sql, args).fetchone()
        return dict(r) if r else None

    def valor(self, sql, *args):
        with self.trava:
            r = self.con.execute(sql, args).fetchone()
        return r[0] if r else None

    def executar(self, sql, *args):
        with self.trava:
            return self.con.execute(sql, args)

    def inserir(self, tabela, **campos):
        cols = ",".join(campos)
        marcas = ",".join("?" * len(campos))
        return self.executar(f"INSERT INTO {tabela} ({cols}) VALUES ({marcas})", *campos.values()).lastrowid

    def atualizar(self, tabela, id_, **campos):
        sets = ",".join(f"{c}=?" for c in campos)
        self.executar(f"UPDATE {tabela} SET {sets} WHERE id=?", *campos.values(), id_)

    def evento(self, tipo, mensagem, detalhe="", original_id=None, editado_id=None):
        self.inserir("eventos", quando=agora(), tipo=tipo, mensagem=mensagem, detalhe=detalhe,
                     original_id=original_id, editado_id=editado_id)

    # ---- configurações ----
    def ler_config(self, chave, padrao=None):
        v = self.valor("SELECT valor FROM config WHERE chave=?", chave)
        return padrao if v is None else json.loads(v)

    def gravar_config(self, chave, valor):
        self.executar("INSERT INTO config VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                      chave, json.dumps(valor, ensure_ascii=False))

    # ---- cópia de segurança ----
    def copiar_para(self, destino):
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with self.trava:
            alvo = sqlite3.connect(str(tmp))
            try:
                self.con.backup(alvo)
            finally:
                alvo.close()
        tmp.replace(destino)

    def fechar(self):
        with self.trava:
            self.con.close()
