"""Configurações do aplicativo, guardadas no banco."""
from pathlib import Path

PADROES = {
    "pasta_projeto": "",
    "pasta_originais": "",          # vazio = <projeto>\Videos Originais
    "pasta_editados": "",
    "pasta_audios": "",
    "pasta_sobreposicoes": "",
    "ffmpeg": "",                   # vazio = o que estiver no PATH
    "audio_padrao": "",
    "modelo_padrao": 0,
    "pessoas": ["Larissa", "Gabriel"],
    "pastas_pessoas": {},           # nome -> nome da pasta (vazio = o próprio nome)
    "organizacao": "pessoa_produto",
    "separar_variacoes": True,      # versões 2 em diante numa subpasta "Variações"
    "juntos": 0,                    # 0 = automático
    "espaco_minimo_gb": 3.0,
    "ignorar_pastas": "TESTE*",
    "produto_pelo_nome": True,
    "avisos_windows": True,
    "volume": 70,
}

PASTA_VARIACOES = "Variações"

ORGANIZACOES = {
    "pessoa_produto": ("Pessoa › Produto", "{pessoa}/{produto}"),
    "data_pessoa": ("Data › Pessoa (igual ao script antigo)", "{data}/{pessoa}"),
    "data_pessoa_produto": ("Data › Pessoa › Produto", "{data}/{pessoa}/{produto}"),
    "pessoa_data": ("Pessoa › Data", "{pessoa}/{data}"),
}


class Config:
    def __init__(self, banco):
        self.banco = banco

    def __getitem__(self, chave):
        return self.banco.ler_config(chave, PADROES[chave])

    def __setitem__(self, chave, valor):
        if chave not in PADROES:
            raise KeyError(chave)
        self.banco.gravar_config(chave, valor)

    @property
    def configurado(self):
        return bool(self["pasta_projeto"])

    def _pasta(self, chave, sub):
        return Path(self[chave]) if self[chave] else Path(self["pasta_projeto"]) / sub

    @property
    def originais(self): return self._pasta("pasta_originais", "Videos Originais")
    @property
    def editados(self): return self._pasta("pasta_editados", "Videos Editados")
    @property
    def audios(self): return self._pasta("pasta_audios", "Audios")
    @property
    def sobreposicoes(self): return self._pasta("pasta_sobreposicoes", "Sobreposicoes")
    @property
    def copia_banco(self): return Path(self["pasta_projeto"]) / "Banco de Dados" / "copia-de-seguranca.db"

    def pasta_da_pessoa(self, pessoa):
        return self["pastas_pessoas"].get(pessoa) or pessoa

    def usar_pasta(self, pasta):
        """Define a pasta principal. Reconhece a 'Creator SA' e aproveita as pastas que já existem."""
        pasta = Path(pasta)
        self["pasta_projeto"] = str(pasta)
        for chave, antigo in (("pasta_originais", "Bruto"), ("pasta_editados", "Editados"),
                              ("pasta_audios", "Meus áudios")):
            self[chave] = str(pasta / antigo) if (pasta / antigo).is_dir() else ""
        self["pasta_sobreposicoes"] = ""
        self.criar_pastas()

    def criar_pastas(self):
        for p in (self.originais, self.editados, self.audios, self.sobreposicoes):
            p.mkdir(parents=True, exist_ok=True)
        for pessoa in self["pessoas"]:
            if self["organizacao"].startswith("pessoa"):
                (self.editados / self.pasta_da_pessoa(pessoa)).mkdir(exist_ok=True)

    def arquivos_de_audio(self):
        return sorted(p for p in self.audios.glob("*")
                      if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")) \
            if self.configurado and self.audios.is_dir() else []
