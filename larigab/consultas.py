"""Leituras usadas pelas telas."""
from .distribuicao import BASE_ATIVA

SITUACAO = """CASE
  WHEN EXISTS(SELECT 1 FROM tarefas t WHERE t.original_id=o.id AND t.status='processando') THEN 'processando'
  WHEN EXISTS(SELECT 1 FROM tarefas t WHERE t.original_id=o.id AND t.status='pendente') THEN 'fila'
  WHEN EXISTS(SELECT 1 FROM tarefas t WHERE t.original_id=o.id AND t.status='erro' AND t.oculto=0) THEN 'erro'
  WHEN o.ja_editado=1 OR EXISTS(SELECT 1 FROM editados e WHERE e.original_id=o.id AND e.existe=1 AND e.origem<>'ferramenta')
    THEN 'editado'
  ELSE 'pendente' END"""

ORDENS_O = {"recentes": "o.adicionado_em DESC, o.mtime DESC, o.id DESC", "nome": "o.nome COLLATE NOCASE",
            "duracao": "o.duracao DESC", "tamanho": "o.tamanho DESC", "edicoes": "edicoes DESC"}
ORDENS_E = {"recentes": "e.criado_em DESC, e.id DESC", "antigos": "e.criado_em, e.id", "nome": "e.nome COLLATE NOCASE",
            "tamanho": "e.tamanho DESC"}


def _busca(texto):
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def originais(b, busca="", produto=0, situacao="", ordem="recentes"):
    """produto: 0 = todos, -1 = sem produto."""
    return b.todos(f"""SELECT * FROM (SELECT o.*, p.nome produto, {SITUACAO} situacao,
        (SELECT COUNT(*) FROM editados e WHERE e.original_id=o.id AND e.existe=1) edicoes
      FROM originais o LEFT JOIN produtos p ON p.id=o.produto_id
      WHERE o.existe=1 AND (o.nome LIKE ?1 ESCAPE '\\' OR p.nome LIKE ?1 ESCAPE '\\')
        AND (?2=0 OR (?2=-1 AND o.produto_id IS NULL) OR o.produto_id=?2)
      ORDER BY {ORDENS_O[ordem]}) WHERE ?3='' OR situacao=?3""", _busca(busca), produto, situacao)


def editados(b, busca="", produto=0, pessoa="", status="", original=0, base=0, ordem="recentes", desde="", versao=""):
    """pessoa: '-' = sem pessoa. versao: 'originais' (V1 e vídeos do script) ou 'variacoes'."""
    return b.todos(f"""SELECT e.*, p.nome produto, o.nome original, ba.numero base_numero
      FROM editados e LEFT JOIN produtos p ON p.id=e.produto_id LEFT JOIN originais o ON o.id=e.original_id
      LEFT JOIN bases ba ON ba.id=e.base_id
      WHERE e.existe=1 AND (e.nome LIKE ?1 ESCAPE '\\' OR p.nome LIKE ?1 ESCAPE '\\')
        AND (?2=0 OR (?2=-1 AND e.produto_id IS NULL) OR e.produto_id=?2)
        AND (?3='' OR e.pessoa=?3 OR (?3='-' AND e.pessoa='')) AND (?4='' OR e.status=?4)
        AND (?5=0 OR e.original_id=?5) AND (?6=0 OR e.base_id=?6) AND (?7='' OR substr(e.criado_em,1,10)>=?7)
        AND (?8='' OR (?8='originais')=(e.versao=1))
      ORDER BY {ORDENS_E[ordem]}""", _busca(busca), produto, pessoa, status, original, base, desde, versao)


def produtos(b, busca=""):
    return b.todos("""SELECT p.*, (SELECT COUNT(*) FROM originais o WHERE o.produto_id=p.id AND o.existe=1) originais,
        (SELECT COUNT(*) FROM editados e WHERE e.produto_id=p.id AND e.existe=1) editados
      FROM produtos p WHERE p.nome LIKE ?1 ESCAPE '\\' OR p.codigo LIKE ?1 ESCAPE '\\'
      ORDER BY p.nome COLLATE NOCASE""", _busca(busca))


def painel(b):
    sit = {r["s"]: r["n"] for r in b.todos(
        f"SELECT {SITUACAO} s, COUNT(*) n FROM originais o WHERE o.existe=1 GROUP BY 1")}
    return {
        "originais": sum(sit.values()), "situacao": sit,
        "editados": b.valor("SELECT COUNT(*) FROM editados WHERE existe=1"),
        "hoje": b.valor("SELECT COUNT(*) FROM editados WHERE existe=1 AND substr(criado_em,1,10)=date('now','localtime')"),
        "bases": b.valor(f"SELECT COUNT(*) FROM bases b WHERE {BASE_ATIVA}"),
        "variacoes": b.valor("SELECT COUNT(*) FROM editados WHERE existe=1 AND versao>1"),
        "produtos": b.valor("""SELECT COUNT(*) FROM produtos p WHERE
              EXISTS(SELECT 1 FROM editados e WHERE e.produto_id=p.id AND e.existe=1)
              OR EXISTS(SELECT 1 FROM originais o WHERE o.produto_id=p.id AND o.existe=1)"""),
        "pessoas": {r["pessoa"]: r["n"] for r in b.todos(
            "SELECT pessoa, COUNT(*) n FROM editados WHERE existe=1 GROUP BY 1")},
        "erros": b.valor("SELECT COUNT(*) FROM tarefas WHERE status='erro' AND oculto=0"),
        "fila": b.valor("SELECT COUNT(*) FROM tarefas WHERE status IN ('pendente','processando')"),
        "bytes": b.valor("SELECT COALESCE(SUM(tamanho),0) FROM editados WHERE existe=1"),
        "por_dia": b.todos("""SELECT substr(criado_em,1,10) dia, pessoa, COUNT(*) n FROM editados
              WHERE existe=1 AND substr(criado_em,1,10)>date('now','localtime','-14 days') GROUP BY 1,2"""),
    }


def tarefas(b):
    return b.todos("""SELECT t.*, o.nome original, ba.pessoa FROM tarefas t LEFT JOIN originais o ON o.id=t.original_id
      LEFT JOIN bases ba ON ba.id=t.base_id WHERE t.oculto=0
      ORDER BY CASE t.status WHEN 'processando' THEN 0 WHEN 'erro' THEN 1 WHEN 'pendente' THEN 2 ELSE 3 END,
        CASE WHEN t.status IN ('concluido','cancelado') THEN -t.id ELSE t.id END LIMIT 1500""")


def contagem_fila(b):
    return {r["status"]: r["n"] for r in b.todos("SELECT status, COUNT(*) n FROM tarefas WHERE oculto=0 GROUP BY 1")}


def eventos(b, tipo="", busca="", original=0, limite=800):
    return b.todos("""SELECT * FROM eventos WHERE (?1='' OR tipo=?1)
      AND (mensagem LIKE ?2 ESCAPE '\\' OR detalhe LIKE ?2 ESCAPE '\\')
      AND (?3=0 OR original_id=?3) ORDER BY id DESC LIMIT ?4""", tipo, _busca(busca), original, limite)
