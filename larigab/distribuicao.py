"""Divisão entre as pessoas. A unidade é sempre o vídeo-base, nunca a variação."""
from .banco import agora

# Base que vale na conta: tem vídeo pronto que ainda existe, ou tarefa que ainda vai rodar.
BASE_ATIVA = """(EXISTS(SELECT 1 FROM editados e WHERE e.base_id=b.id AND e.existe=1)
  OR EXISTS(SELECT 1 FROM tarefas t WHERE t.base_id=b.id AND t.status IN ('pendente','processando','erro')))"""


def dividir(produtos, ja_tem, pessoas):
    """produtos: chave do produto de cada base nova, na ordem. ja_tem: {pessoa: {produto: n}} de hoje.
    Devolve a pessoa de cada base. Mesma regra do script: partes iguais em cada produto e a sobra
    vai para quem está com menos no total do dia."""
    pessoas = list(pessoas)
    if not pessoas:
        return [""] * len(produtos)
    ja = {p: dict(ja_tem.get(p, {})) for p in pessoas}
    novos = {}
    for k in produtos:
        novos[k] = novos.get(k, 0) + 1
    meta, total, sobras = {}, {p: 0 for p in pessoas}, []
    for k in set(novos) | {k for p in pessoas for k in ja[p]}:
        t = novos.get(k, 0) + sum(ja[p].get(k, 0) for p in pessoas)
        meta[k] = {p: t // len(pessoas) for p in pessoas}
        for p in pessoas:
            total[p] += t // len(pessoas)
        if t % len(pessoas):
            sobras.append((t, k))
    for t, k in sorted(sobras, key=lambda z: (-z[0], str(z[1]))):
        for _ in range(t % len(pessoas)):
            p = min(pessoas, key=lambda x: (meta[k][x], total[x], pessoas.index(x)))
            meta[k][p] += 1
            total[p] += 1
    falta = {k: {p: max(0, meta[k][p] - ja[p].get(k, 0)) for p in pessoas} for k in novos}
    saida = []
    for k in produtos:
        p = max(pessoas, key=lambda x: (falta[k][x], -pessoas.index(x)))
        falta[k][p] -= 1
        saida.append(p)
    return saida


def de_hoje(banco, pessoas):
    ja = {p: {} for p in pessoas}
    for r in banco.todos(f"""SELECT b.pessoa, COALESCE(b.produto_id,0) k, COUNT(*) n FROM bases b
                             WHERE substr(b.criado_em,1,10)=? AND {BASE_ATIVA} GROUP BY 1,2""", agora()[:10]):
        if r["pessoa"] in ja:
            ja[r["pessoa"]][r["k"]] = r["n"]
    return ja


def resumo(banco):
    """Por pessoa: bases, vídeos, hoje e últimos 7 dias."""
    return banco.todos(f"""
      SELECT b.pessoa, COUNT(*) bases,
        SUM((SELECT COUNT(*) FROM editados e WHERE e.base_id=b.id AND e.existe=1)) videos,
        SUM(substr(b.criado_em,1,10)=date('now','localtime')) hoje,
        SUM(substr(b.criado_em,1,10)>date('now','localtime','-7 days')) semana
      FROM bases b WHERE {BASE_ATIVA} GROUP BY b.pessoa""")


def historico(banco, pessoa="", produto_id=0, limite=3000):
    return banco.todos(f"""
      SELECT b.*, p.nome produto, o.nome original,
        (SELECT COUNT(*) FROM editados e WHERE e.base_id=b.id AND e.existe=1) videos,
        (SELECT e.miniatura FROM editados e WHERE e.base_id=b.id AND e.existe=1 ORDER BY e.versao LIMIT 1) miniatura,
        (SELECT e.nome FROM editados e WHERE e.base_id=b.id AND e.existe=1 ORDER BY e.versao LIMIT 1) primeiro
      FROM bases b LEFT JOIN produtos p ON p.id=b.produto_id LEFT JOIN originais o ON o.id=b.original_id
      WHERE (?='' OR b.pessoa=?) AND (?=0 OR b.produto_id=?) AND {BASE_ATIVA}
      ORDER BY b.criado_em DESC, b.id DESC LIMIT ?""", pessoa, pessoa, produto_id, produto_id, limite)
