"""Camada fina sobre FFmpeg/FFprobe: localizar, medir, executar com progresso, pausar e cancelar."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

WIN = os.name == "nt"
SEM_JANELA = 0x08000000 if WIN else 0
PRIORIDADE_BAIXA = 0x00004000 if WIN else 0      # a interface continua leve durante a edição

_dir_configurado = ""


class ErroFFmpeg(RuntimeError):
    pass


class Cancelado(Exception):
    pass


def configurar(caminho):
    """Aceita o ffmpeg.exe ou a pasta onde ele está. Vazio = procurar no PATH."""
    global _dir_configurado
    p = Path(caminho) if caminho else None
    _dir_configurado = str(p.parent if p and p.suffix.lower() == ".exe" else p) if p else ""


def achar(prog):
    if _dir_configurado:
        for nome in (prog + ".exe", prog):
            p = Path(_dir_configurado) / nome
            if p.is_file():
                return str(p)
        return None
    junto = Path(sys.executable).parent / (prog + ".exe")     # ffmpeg ao lado do executável
    return str(junto) if getattr(sys, "frozen", False) and junto.is_file() else shutil.which(prog)


def verificar():
    """(ok, texto) sobre as dependências."""
    falta = [p for p in ("ffmpeg", "ffprobe") if not achar(p)]
    if falta:
        return False, "Não encontrei: " + " e ".join(falta)
    try:
        s = subprocess.run([achar("ffmpeg"), "-version"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=SEM_JANELA, timeout=20).stdout
        return True, "FFmpeg " + s.split("version ", 1)[-1].split(" ")[0]
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"O FFmpeg não respondeu: {e}"


def _exigir(prog):
    c = achar(prog)
    if not c:
        raise ErroFFmpeg(f"Não encontrei o {prog}. Veja Configurações › FFmpeg.")
    return c


def medir(arquivo):
    """Duração, resolução (já considerando rotação), fps e se tem áudio."""
    r = subprocess.run([_exigir("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(arquivo)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=SEM_JANELA, timeout=120)
    if r.returncode:
        raise ErroFFmpeg("Não consegui ler o vídeo: " + r.stderr.strip()[-300:])
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    info = {"duracao": float(d.get("format", {}).get("duration") or 0), "largura": 0, "altura": 0, "fps": 0.0,
            "tem_audio": bool(a), "tem_video": bool(v),
            "dur_video": float((v or {}).get("duration") or 0), "dur_audio": float((a or {}).get("duration") or 0)}
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = next((s.get("rotation") for s in v.get("side_data_list", []) if "rotation" in s), 0) or 0
        if abs(int(float(rot))) % 180 == 90:
            w, h = h, w
        n, _, m = (v.get("avg_frame_rate") or "0/1").partition("/")
        info.update(largura=w, altura=h, fps=round(float(n) / float(m or 1), 2) if float(m or 1) else 0.0)
    return info


def miniatura(arquivo, destino, segundo=1.0, altura=480):
    destino = Path(destino)
    tmp = destino.with_name(destino.stem + ".parcial.jpg")
    for s in (segundo, 0):
        subprocess.run([_exigir("ffmpeg"), "-nostdin", "-v", "error", "-y", "-ss", f"{s:.2f}", "-i", str(arquivo),
                        "-frames:v", "1", "-vf", f"scale=-2:{altura}", "-q:v", "4", str(tmp)],
                       capture_output=True, creationflags=SEM_JANELA | PRIORIDADE_BAIXA, timeout=120)
        if tmp.exists() and tmp.stat().st_size:
            tmp.replace(destino)
            return str(destino)
    raise ErroFFmpeg("Não consegui gerar a miniatura.")


# ---------- garantia de que nenhum ffmpeg fica órfão se o aplicativo cair ----------
_grupo = None


def _grupo_windows():
    """Job Object do Windows com 'encerrar tudo ao fechar'."""
    global _grupo
    if _grupo is not None or not WIN:
        return _grupo
    from ctypes import wintypes as w

    class Basico(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD), ("c", ctypes.c_size_t),
                    ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Estendido(ctypes.Structure):
        _fields_ = [("Basico", Basico), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    h = k.CreateJobObjectW(None, None)
    e = Estendido()
    e.Basico.LimitFlags = 0x2000
    k.SetInformationJobObject(h, 9, ctypes.byref(e), ctypes.sizeof(e))
    _grupo = (k, h)
    return _grupo


class Processo:
    """Um ffmpeg em execução que pode ser pausado, retomado ou cancelado por outra thread."""

    def __init__(self):
        self.cancelado = False
        self.pausado = False
        self._p = None
        self._trava = threading.Lock()

    def _nt(self, funcao):
        if WIN and self._p and self._p.poll() is None:
            getattr(ctypes.WinDLL("ntdll"), funcao)(ctypes.c_void_p(int(self._p._handle)))

    def pausar(self):
        with self._trava:
            if not self.pausado:
                self.pausado = True
                self._nt("NtSuspendProcess")

    def continuar(self):
        with self._trava:
            if self.pausado:
                self.pausado = False
                self._nt("NtResumeProcess")

    def cancelar(self):
        with self._trava:
            self.cancelado = True
            if self._p and self._p.poll() is None:
                self._p.kill()

    def rodar(self, args, duracao=0, progresso=None):
        """Executa 'ffmpeg args...'. progresso recebe de 0 a 1."""
        cmd = [_exigir("ffmpeg"), "-nostdin", "-hide_banner", "-v", "error", "-nostats",
               "-progress", "pipe:1", "-y", *map(str, args)]
        with tempfile.TemporaryFile() as erros:
            with self._trava:
                if self.cancelado:
                    raise Cancelado()
                self._p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=erros, stdin=subprocess.DEVNULL,
                                           creationflags=SEM_JANELA | PRIORIDADE_BAIXA)
                g = _grupo_windows()
                if g:
                    g[0].AssignProcessToJobObject(g[1], int(self._p._handle))
                if self.pausado:
                    self._nt("NtSuspendProcess")
            for linha in self._p.stdout:
                if progresso and duracao and linha.startswith(b"out_time_us="):
                    try:
                        progresso(max(0.0, min(1.0, int(linha[12:]) / 1e6 / duracao)))
                    except ValueError:
                        pass                                # "N/A" no começo
            self._p.wait()
            self._p.stdout.close()
            if self.cancelado:
                raise Cancelado()
            if self._p.returncode:
                erros.seek(0)
                raise ErroFFmpeg(erros.read().decode("utf-8", "replace").strip()[-2500:]
                                 or f"O FFmpeg parou com o código {self._p.returncode}.")
