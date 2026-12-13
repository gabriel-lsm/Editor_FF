"""Testes de ponta a ponta, com FFmpeg de verdade e pastas temporárias. Rodar: python -m unittest discover testes"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QGuiApplication.instance() or QApplication([])

from larigab import caminhos, consultas, distribuicao, ffmpeg, modelos, motor, planejador  # noqa: E402
from larigab.nucleo import Nucleo  # noqa: E402

SCRIPT_ANTIGO = Path.home() / "OneDrive/Documentos/Creator SA/_trabalho/editar_rapido.py"


def ff(*a):
    subprocess.run([ffmpeg.achar("ffmpeg"), "-v", "error", "-y", *map(str, a)], check=True)


def md5(arq, faixa):
    """Impressão digital do conteúdo decodificado (v = imagem, a = som)."""
    return subprocess.run([ffmpeg.achar("ffmpeg"), "-v", "error", "-i", str(arq), "-map", f"0:{faixa}", "-f", "md5", "-"],
                          capture_output=True, text=True, check=True).stdout


def rapido(**t):
    """Modelo leve, para os testes não demorarem."""
    return modelos.novo(**{**dict(largura=270, altura=480, preset="ultrafast", crf=30, limpar_ruido=False), **t})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fontes = Path(tempfile.mkdtemp(prefix="larigab_fontes_"))
        cls.bruto = cls.fontes / "bruto.mp4"
        ff("-f", "lavfi", "-i", "testsrc2=s=540x960:r=30:d=40", "-f", "lavfi", "-i", "sine=f=300:d=40", "-c:v", "libx264",
           "-preset", "ultrafast", "-crf", "28", "-c:a", "aac", "-shortest", cls.bruto)
        cls.audio = cls.fontes / "irma_larissa_15s.mp3"
        ff("-f", "lavfi", "-i", "sine=f=600:d=15.386", cls.audio)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.fontes, ignore_errors=True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="larigab_"))
        os.environ["LARIGAB_DADOS"] = str(self.tmp / "dados")
        self.proj = self.tmp / "Minha Pasta ção & cia"
        for s in ("Bruto", "Editados", "Meus áudios", "_trabalho"):
            (self.proj / s).mkdir(parents=True)
        shutil.copy(self.audio, self.proj / "Meus áudios")
        (self.proj / "_trabalho/brutos_ignorar.txt").write_text("# lista\nVELHO.mp4", encoding="utf-8")
        self.abrir()
        self.n.config.usar_pasta(self.proj)

    def abrir(self):
        self.n = Nucleo()
        self.n.config["espaco_minimo_gb"] = 0.1

    def tearDown(self):
        self.n.encerrar()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def por(self, nome, sub="", pasta="Bruto"):
        alvo = self.proj / pasta / sub / nome
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.bruto, alvo)
        antigo = time.time() - 60 - len(nome) - sum(map(ord, nome))
        if pasta == "Editados":
            antigo = time.time() - 30
        os.utime(alvo, (antigo, antigo))
        return alvo

    def varrer(self):
        time.sleep(3.2)                        # a vigia ignora arquivos criados há menos de 3 s
        self.n.biblioteca.varrer()
        self.n.biblioteca.ler_pendentes()

    def esperar(self, limite=240):
        fim = time.time() + limite
        while time.time() < fim:
            if not self.n.fila.trabalhando and not self.n.fila.pendentes():
                return
            time.sleep(0.1)
        self.fail("a fila não terminou")

    def produzir(self, ids, **t):
        pl = self.n.producao.planejar(ids, rapido(**t))
        self.n.producao.enfileirar(pl, "Teste")
        self.n.fila.iniciar()
        return pl


class Contas(unittest.TestCase):
    audios = {1: ("irma_larissa_15s.mp3", 15.386)}

    def test_classico_igual_ao_script(self):
        """Mesmos trechos, na mesma ordem, do editar_rapido.py."""
        for dur in (16, 40, 93.9185, 200):
            NF = round(sum(round(b * 30) / 30 - round(a * 30) / 30 for a, b in ((0.0, 6.90), (7.05, 15.12))) * 30)
            L = NF // 7
            N = (int((dur - 0.3) * 30) // L) // 7
            p = planejador.planejar(modelos.novo(), dur, self.audios)
            self.assertEqual(len(p.bases), N)
            for v, (versao,) in enumerate(p.bases):
                self.assertEqual(versao.quadros, NF)
                self.assertEqual(versao.trechos, [round(i * L / 30, 4) for i in range(7 * N) if i % N == v])

    def test_filtro_igual_ao_script(self):
        if not SCRIPT_ANTIGO.exists():
            self.skipTest("sem o script antigo")
        fonte = SCRIPT_ANTIGO.read_text(encoding="utf-8")
        original = "".join(re.findall(r'"([^"]+)"', fonte.split("FILTRO = (")[1].split(")   #")[0]))
        self.assertEqual(motor.filtro_cor(modelos.novo()), original)

    def test_variacoes_diferentes(self):
        p = planejador.planejar(modelos.novo(bases=1, versoes=3), 90, self.audios)
        s = [v.trechos for v in p.bases[0]]
        for a in range(3):
            self.assertEqual(len(set(s[a])), 7)
            for b in range(a):
                self.assertNotEqual(s[a][0], s[b][0])
                self.assertLess(planejador.semelhanca(s[a], s[b]), 0.2)

    def test_variacoes_sem_material_sobrando(self):
        p = planejador.planejar(modelos.novo(versoes=4), 16, self.audios)
        s = [v.trechos for v in p.bases[0]]
        self.assertEqual({tuple(sorted(x)) for x in s}, {tuple(sorted(s[0]))})
        self.assertEqual(len({tuple(x) for x in s}), 4)

    def test_nao_repete_o_que_ja_foi_feito(self):
        c = modelos.novo(bases=1)
        hist, feitos = [], []
        for _ in range(6):
            v = planejador.planejar(c, 48, self.audios, hist).bases[0][0]
            for outro in feitos:
                self.assertLess(planejador.semelhanca(v.trechos, outro), 0.6)
            feitos.append(v.trechos)
            hist.append((v.trechos, 64 / 30))
        self.assertFalse(set(feitos[0]) & set(feitos[1]) & set(feitos[2]))

    def test_curto_e_invalido(self):
        with self.assertRaises(planejador.MaterialCurto):
            planejador.planejar(modelos.novo(), 10, self.audios)
        with self.assertRaises(ValueError):
            modelos.partes_audio("5-3")
        self.assertEqual(modelos.partes_audio("0-6,90; 7.05-15.12"), [(0, 6.9), (7.05, 15.12)])

    def test_divisao(self):
        P = ["Larissa", "Gabriel"]
        r = distribuicao.dividir(["a"] * 6, {}, P)
        self.assertEqual((r.count("Larissa"), r.count("Gabriel")), (3, 3))
        r = distribuicao.dividir(["a"] * 3 + ["b"] * 3 + ["c"], {}, P)
        self.assertLessEqual(abs(r.count("Larissa") - r.count("Gabriel")), 1)
        self.assertEqual(distribuicao.dividir(["a", "a"], {"Larissa": {"a": 2}, "Gabriel": {}}, P), ["Gabriel"] * 2)
        self.assertEqual(distribuicao.dividir(["x", "y"], {}, ["Só"]), ["Só", "Só"])
        r = distribuicao.dividir(["a"] * 9, {}, ["A", "B", "C"])
        self.assertEqual([r.count(x) for x in "ABC"], [3, 3, 3])

    def test_nomes_do_windows(self):
        self.assertEqual(caminhos.nome_seguro('a/b:c*?"<>|. '), "a-b-c------")
        self.assertEqual(caminhos.nome_seguro("CON"), "_CON")
        self.assertEqual(caminhos.slug("Óleo de Rícino (2)"), "OLEO-DE-RICINO-2")


class Fluxo(Base):
    def test_importar_produto_gerar_dividir_historico(self):
        b, bib = self.n.banco, self.n.biblioteca
        self.por("VELHO.mp4")
        self.por("KIT-HIDRABENE.mp4")
        self.por("KIT-HIDRABENE-2.mp4")
        self.por("VID_20261209_101010123.mp4")
        self.por("x.mp4", sub="Sérum Ação")
        self.por("KIT-HIDRABENE_V1_ultimas-unidades.mp4", "05-12-2026/Larissa", "Editados")
        self.por("z.mp4", "TESTE-SCRIPT/Larissa", "Editados")
        self.varrer()
        o = {r["nome"]: r for r in consultas.originais(b)}
        self.assertEqual(len(o), 5)
        self.assertEqual(o["VELHO.mp4"]["situacao"], "editado")
        self.assertEqual(o["KIT-HIDRABENE.mp4"]["produto_id"], o["KIT-HIDRABENE-2.mp4"]["produto_id"])
        self.assertIsNone(o["VID_20261209_101010123.mp4"]["produto_id"])
        self.assertEqual(o["x.mp4"]["produto"], "Sérum Ação")
        self.assertTrue(Path(o["x.mp4"]["miniatura"]).is_file())
        self.assertEqual((o["x.mp4"]["largura"], o["x.mp4"]["altura"]), (540, 960))
        e = consultas.editados(b)
        self.assertEqual([(x["nome"], x["pessoa"], x["original"]) for x in e],
                         [("KIT-HIDRABENE_V1_ultimas-unidades.mp4", "Larissa", "KIT-HIDRABENE.mp4")])
        # bruto com nome de câmera e sem produto é pulado com aviso
        cam = o["VID_20261209_101010123.mp4"]["id"]
        pl = self.n.producao.planejar([cam], rapido())
        self.assertEqual(pl["videos"], 0)
        self.assertIn("produto", pl["avisos"][0])
        pid = bib.salvar_produto(None, nome="Óleo: de/Rícino", codigo="", pasta="")
        self.assertEqual(bib.definir_produto("originais", [cam], pid), [])
        self.assertTrue((self.proj / "Bruto/Óleo- de-Rícino/VID_20261209_101010123.mp4").is_file())
        # três versões, duas bases, uma para cada pessoa, versões juntas
        ids = [cam, o["x.mp4"]["id"]]
        pl = self.produzir(ids, bases=1, versoes=3, sobreposicao="texto")
        self.assertEqual(pl["videos"], 6)
        self.esperar()
        feitos = [x for x in consultas.editados(b) if x["origem"] == "app"]
        self.assertEqual(len(feitos), 6, consultas.eventos(b, "erro"))
        for i in ids:
            meus = [x for x in feitos if x["original_id"] == i]
            self.assertEqual(len({x["base_id"] for x in meus}), 1)
            self.assertEqual(len({x["pessoa"] for x in meus}), 1)
            self.assertEqual(sorted(x["versao"] for x in meus), [1, 2, 3])
            self.assertEqual(len({x["trechos"] for x in meus}), 3)
            for x in meus:
                self.assertAlmostEqual(x["duracao"], 449 / 30, delta=0.05)
                pastas = Path(x["caminho"]).parts[:-1]
                self.assertEqual(pastas[-1] == "Variações", x["versao"] > 1)
                self.assertEqual(pastas[-3 if x["versao"] > 1 else -2], x["pessoa"])
                self.assertEqual(x["audio"], "irma_larissa_15s.mp3")
                self.assertTrue(json.loads(x["config"]))
        self.assertEqual({x["pessoa"] for x in feitos}, {"Larissa", "Gabriel"})
        self.assertIn("x.mp4", (self.proj / "_trabalho/brutos_ignorar.txt").read_text(encoding="utf-8").splitlines())
        # trocar de pessoa leva as três versões
        base = feitos[0]["base_id"]
        outra = "Gabriel" if feitos[0]["pessoa"] == "Larissa" else "Larissa"
        self.assertEqual(bib.trocar_pessoa([base], outra), [])
        for x in consultas.editados(b, base=base):
            self.assertEqual(x["pessoa"], outra)
            self.assertTrue(Path(x["caminho"]).is_file())
            self.assertIn(outra, x["caminho"])
            self.assertEqual(Path(x["caminho"]).parent.name == "Variações", x["versao"] > 1)
        self.assertEqual({r["pessoa"]: r["hoje"] for r in distribuicao.resumo(b)}[outra],
                         2 + (outra == "Larissa"))         # + o importado, que é da Larissa
        # nova versão a partir da receita
        self.n.producao.nova_versao(feitos[0]["id"], dict(json.loads(feitos[0]["config"]), filtro=False), True)
        self.n.fila.iniciar()
        self.esperar()
        self.assertEqual([x["versao"] for x in consultas.editados(b, base=base, ordem="antigos")][-1], 4)
        self.n.biblioteca.varrer()
        self.assertEqual(len([x for x in consultas.editados(b)]), 8)          # nada duplicado pela vigia

    def test_separar_variacoes(self):
        b, bib = self.n.banco, self.n.biblioteca
        self.n.config["separar_variacoes"] = False
        self.n.config["organizacao"] = "data_pessoa"
        self.por("KIT.mp4")
        self.por("OUTRO_V2_ultimas-unidades.mp4", "05-12-2026/Larissa", "Editados")      # do script: V2 é original
        self.por("SOLTO_B1-V2_x.mp4", "05-12-2026/Gabriel/Variações", "Editados")
        self.varrer()
        self.assertFalse(b.valor("SELECT COUNT(*) FROM produtos WHERE nome='Variações'"))
        self.assertEqual([x["pessoa"] for x in consultas.editados(b, busca="SOLTO")], ["Gabriel"])
        self.produzir([consultas.originais(b)[0]["id"]], bases=1, versoes=3, sobreposicao="nenhuma")
        self.esperar()
        self.assertFalse([x for x in consultas.editados(b, busca="KIT") if "Variações" in x["caminho"]])
        self.assertEqual({x["nome"][:9] for x in consultas.editados(b, versao="originais")}, {"KIT_B1-V1", "OUTRO_V2_"})
        self.assertEqual(len(consultas.editados(b, versao="variacoes")), 3)
        todos = [x["id"] for x in consultas.editados(b)]
        self.assertEqual(bib.separar_variacoes(todos), (2, []))
        self.assertEqual(bib.separar_variacoes(todos), (0, []))
        for x in consultas.editados(b):
            self.assertTrue(Path(x["caminho"]).is_file())
            self.assertEqual(Path(x["caminho"]).parent.name == "Variações", x["versao"] > 1)
        bib.varrer()
        self.assertEqual(len(consultas.editados(b)), 5)

    def test_nome_repetido_em_outra_leva(self):
        """PRODUTO (1).mp4 de uma leva nova não herda a situação nem as edições do antigo."""
        b = self.n.banco
        (self.proj / "_trabalho/brutos_ignorar.txt").write_text(
            "# Editados pelo script editar_rapido em 01/12/2020 (Editados\\01-12-2020)\nPRODUTO (1).mp4\n", encoding="utf-8")
        velho = self.por("PRODUTO (1).mp4")
        self.por("PRODUTO-1_V1_ultimas-unidades.mp4", "01-12-2026/Gabriel", "Editados")     # mais antigo que o bruto
        os.utime(self.proj / "Editados/01-12-2026/Gabriel/PRODUTO-1_V1_ultimas-unidades.mp4", (1e9, 1e9))
        self.varrer()
        a = consultas.originais(b)[0]
        self.assertEqual((a["situacao"], a["edicoes"]), ("pendente", 0))
        self.produzir([a["id"]], bases=1, sobreposicao="nenhuma")
        self.esperar()
        self.assertEqual(consultas.originais(b)[0]["situacao"], "editado")
        velho.unlink()
        ff("-i", self.bruto, "-t", "30", "-c", "copy", velho)
        self.varrer()
        (n,) = consultas.originais(b)
        self.assertNotEqual(n["id"], a["id"])
        self.assertEqual((n["situacao"], n["edicoes"]), ("pendente", 0))
        self.assertEqual(len(consultas.editados(b, original=a["id"])), 1)            # o histórico do antigo fica
        self.produzir([n["id"]], bases=1, sobreposicao="nenhuma")
        self.esperar()
        self.assertEqual(len(consultas.editados(b)), 3)                              # sem sobrescrever

    def test_retomada_pausa_cancelamento_e_erro(self):
        b = self.n.banco
        self.por("PROD.mp4")
        self.por("SOME.mp4")
        self.varrer()
        o = {r["nome"]: r for r in consultas.originais(b)}
        self.n.config["juntos"] = 1
        lento = dict(bases=2, sobreposicao="nenhuma", preset="veryslow", largura=720, altura=1280)
        pl = self.n.producao.planejar([o["PROD.mp4"]["id"]], rapido(**lento))
        self.n.producao.enfileirar(pl)
        self.n.fila.iniciar()
        while not self.n.fila.trabalhando:
            time.sleep(0.05)
        time.sleep(0.7)
        # pausa congela de verdade
        self.n.fila.pausar()
        vistos = []
        from PySide6.QtCore import Qt
        self.n.fila.progresso.connect(lambda i, x: vistos.append(x), Qt.ConnectionType.DirectConnection)
        time.sleep(0.5)
        antes = len(vistos)
        time.sleep(1.5)
        self.assertEqual(len(vistos), antes)
        self.assertTrue(self.n.fila.trabalhando)
        # "queda": fecha no meio e abre de novo
        self.n.encerrar()
        self.assertFalse(list((self.proj / "Editados").rglob("*.mp4")))
        self.abrir()
        b = self.n.banco
        self.assertEqual(self.n.fila.pendentes(), 2)
        self.assertTrue(self.n.fila.pausada)
        # cancelar uma antes de rodar
        t = consultas.tarefas(b)
        self.n.fila.cancelar([t[1]["id"]])
        self.n.fila.iniciar()
        self.esperar()
        self.assertEqual(consultas.contagem_fila(b), {"cancelado": 1, "concluido": 1})
        # erro e reprocessamento
        some = o["SOME.mp4"]
        pl = self.n.producao.planejar([some["id"]], rapido(bases=1, sobreposicao="nenhuma"))
        guardado = self.tmp / "guardado.mp4"
        shutil.move(some["caminho"], guardado)
        self.n.producao.enfileirar(pl)
        self.n.fila.iniciar()
        self.esperar()
        self.assertEqual(consultas.contagem_fila(b)["erro"], 1)
        self.assertIn("original", [x for x in consultas.tarefas(b) if x["status"] == "erro"][0]["erro"])
        shutil.move(guardado, some["caminho"])
        self.n.fila.repetir()
        self.esperar()
        self.assertEqual(consultas.contagem_fila(b), {"cancelado": 1, "concluido": 2})

    def test_arquivos_e_ferramentas(self):
        b, bib, pr = self.n.banco, self.n.biblioteca, self.n.producao
        self.por("A.mp4")
        self.por("B.mp4")
        self.varrer()
        o = {r["nome"]: r["id"] for r in consultas.originais(b)}
        with self.assertRaises(FileExistsError):
            bib.renomear("originais", o["A.mp4"], "B")
        bib.renomear("originais", o["A.mp4"], "Óleo & cia: 50%")
        # renomeado por fora do programa continua sendo o mesmo vídeo
        os.rename(self.proj / "Bruto/B.mp4", self.proj / "Bruto/B novo.mp4")
        bib.varrer()
        self.assertEqual({r["nome"]: r["id"] for r in consultas.originais(b)},
                         {"Óleo & cia- 50%.mp4": o["A.mp4"], "B novo.mp4": o["B.mp4"]})
        # importar copia, não sobrescreve e mantém o arquivo de origem
        fora = self.tmp / "B novo.mp4"
        shutil.copy(self.bruto, fora)
        ok, erros = bib.importar([fora, self.tmp / "nada.txt"])
        self.assertEqual((ok, len(erros), fora.exists()), (1, 1, True))
        base = rapido(sobreposicao="nenhuma", filtro=False, nitidez=0, limite_mb=0, sufixo="")
        casos = [
            ("corte", dict(inicio=2, fim=7, config=base), 5),
            ("rapido", dict(inicio=0, fim=12, velocidade=1.5, config=base), 8),
            ("lento", dict(inicio=0, fim=2, velocidade=0.4, config=base), 5),
            ("audio", dict(fim=6, modo_audio="trocar", novo_audio="irma_larissa_15s.mp3", config=base), 6),
            ("mistura", dict(fim=6, modo_audio="misturar", novo_audio="irma_larissa_15s.mp3", config=base), 6),
            ("mudo", dict(fim=4, modo_audio="mudo", config=base), 4),
            ("texto", dict(fim=4, config=dict(base, sobreposicao="texto")), 4),
            ("quadro", dict(fim=4, redimensionar=True, config=dict(base, largura=480, altura=480, encaixe="desfocar")), 4),
            ("barras", dict(fim=4, redimensionar=True, espelhar=True, config=dict(base, largura=480, altura=480, encaixe="barras")), 4),
            ("mkv", dict(fim=4, config=dict(base, formato="mkv")), 4),
            ("mov", dict(fim=4, config=dict(base, formato="mov")), 4),
        ]
        for rotulo, p, _ in casos:
            pr.ferramenta("originais", o["B.mp4"], p, rotulo)
        self.n.fila.iniciar()
        self.esperar()
        prontos = {r["nome"]: r for r in consultas.editados(b)}
        self.assertEqual(len(prontos), len(casos), [x["detalhe"] for x in consultas.eventos(b, "erro")])
        for rotulo, p, dur in casos:
            r = prontos[f"B novo_{rotulo}.{p['config']['formato']}"]
            self.assertAlmostEqual(r["duracao"], dur, delta=0.08, msg=rotulo)
            self.assertEqual((r["largura"], r["altura"]), (480, 480) if p.get("redimensionar") else (540, 960), rotulo)
        # Lixeira: some da lista, fica no histórico
        alvo = prontos["B novo_corte.mp4"]
        bib.excluir("editados", alvo["id"])
        self.assertFalse(Path(alvo["caminho"]).exists())
        self.assertEqual(len(consultas.editados(b)), len(casos) - 1)
        self.assertTrue(consultas.eventos(b, "arquivo", "Lixeira"))

    def test_configuracoes_e_modelos_persistem(self):
        n = self.n
        n.config["pessoas"] = ["Larissa", "Gabriel", "Ana"]
        n.config["juntos"] = 2
        i = modelos.salvar(n.banco, "Meu modelo", modelos.novo(brilho=0.2, versoes=5))
        with self.assertRaises(ValueError):
            modelos.salvar(n.banco, "meu MODELO", modelos.novo())
        n.encerrar()
        self.assertTrue((self.proj / "Banco de Dados/copia-de-seguranca.db").is_file())
        self.abrir()
        self.assertEqual(self.n.config["pessoas"][-1], "Ana")
        self.assertEqual(self.n.config.originais, self.proj / "Bruto")
        m = modelos.carregar(self.n.banco, i)
        self.assertEqual((m["nome"], m["config"]["brilho"], m["config"]["versoes"]), ("Meu modelo", 0.2, 5))

    def test_modos_de_montagem(self):
        self.por("PROD.mp4")
        self.varrer()
        oid = consultas.originais(self.n.banco)[0]["id"]
        for t in (dict(audio_modo="original", duracao=6.0, pedacos=3), dict(audio_modo="mudo", duracao=5.0, fps=24),
                  dict(audio_modo="misturar", dividir_por="duracao", dur_pedaco=3.0), dict(duracao=20.0, encaixe="desfocar"),
                  dict(ordem="aleatoria", texto_x=20, sobreposicao="texto"), dict(ordem="invertida", formato="mov")):
            with self.subTest(**t):
                self.produzir([oid], **{**dict(bases=1, sobreposicao="nenhuma"), **t})
                self.esperar()
                self.assertFalse(consultas.eventos(self.n.banco, "erro"))
                r = consultas.editados(self.n.banco)[0]
                self.assertAlmostEqual(r["duracao"], t.get("duracao") or 449 / 30, delta=0.06)


@unittest.skipUnless(SCRIPT_ANTIGO.exists(), "sem o script antigo neste computador")
class IgualAoScript(Base):
    def test_render_identico(self):
        """O modelo clássico produz exatamente a mesma imagem e o mesmo som que o editar_rapido.py.
        Os dois codificam com 1 thread aqui: com várias, o x264 varia até entre execuções do próprio script."""
        sys.path.insert(0, str(SCRIPT_ANTIGO.parent))
        import editar_rapido as velho
        fixo = ["-threads", "1", "-preset", "ultrafast"]
        cod = motor.codificador
        velho.CPU_X264 = velho.CPU_X264 + fixo
        motor.codificador = lambda c, teto: cod(c, teto) + fixo
        self.addCleanup(setattr, motor, "codificador", cod)
        raiz = SCRIPT_ANTIGO.parent.parent
        png, audio = SCRIPT_ANTIGO.parent / "texto_oferta_relampago.png", raiz / "Meus áudios/irma_larissa_15s.mp3"
        brutos = sorted((raiz / "Bruto").glob("*.mp4"), key=lambda p: p.stat().st_size)
        src = str(brutos[0] if brutos else self.bruto)
        dur = ffmpeg.medir(src)["duracao"]
        c = modelos.da_versao(modelos.novo(), 1)
        plano = planejador.planejar(c, dur, {1: (audio.name, ffmpeg.medir(audio)["duracao"])})
        v = plano.bases[0][0]
        L, N = 449 // 7, len(plano.bases)
        ok, msg = velho.montar(dict(src=src, ids=[i for i in range(7 * N) if i % N == 0], L=L, NF=449,
                                    destino=str(self.tmp / "velho.mp4")), str(audio), str(png))
        self.assertTrue(ok, msg)
        novo, _ = motor.montar(ffmpeg.Processo(), dict(config=c, src=src, tem_audio=True, trechos=v.trechos, quadros=v.quadros,
                                                       partes=v.partes, audio=str(audio), imagem=str(png)), self.tmp)
        self.assertEqual(md5(novo, "v"), md5(self.tmp / "velho.mp4", "v"))
        self.assertEqual(md5(novo, "a"), md5(self.tmp / "velho.mp4", "a"))
        self.assertAlmostEqual(ffmpeg.medir(novo)["duracao"], ffmpeg.medir(self.tmp / "velho.mp4")["duracao"], delta=0.03)


if __name__ == "__main__":
    unittest.main(verbosity=2)
