"""Venda por voz: transcreve o áudio (faster-whisper, local) e interpreta a fala."""
import os
import re
import threading
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher

_model = None
_lock = threading.Lock()


FFMPEG = os.environ.get("FFMPEG") or next(
    (c for c in ("/root/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin/ffmpeg", "/usr/bin/ffmpeg")
     if os.path.exists(c)), "ffmpeg")


def _wav(path):
    """Converte qualquer áudio (webm, ogg/opus do WhatsApp, m4a, mp3) em float32 16 kHz mono."""
    import subprocess
    import numpy as np
    raw = subprocess.run([FFMPEG, "-nostdin", "-i", path, "-f", "f32le", "-ac", "1", "-ar", "16000",
                          "-loglevel", "error", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def _transcrever_api(path):
    """Groq (grátis) ou OpenAI Whisper via API — usado na Vercel (sem modelo local)."""
    import requests
    if os.environ.get("GROQ_API_KEY"):
        url, key, model = ("https://api.groq.com/openai/v1/audio/transcriptions",
                           os.environ["GROQ_API_KEY"], "whisper-large-v3")
    else:
        url, key, model = ("https://api.openai.com/v1/audio/transcriptions",
                           os.environ["OPENAI_API_KEY"], "whisper-1")
    with open(path, "rb") as f:
        r = requests.post(url, headers={"Authorization": f"Bearer {key}"},
                          files={"file": (os.path.basename(path), f)},
                          data={"model": model, "language": "pt", "prompt": _prompt()[:800]},
                          timeout=60)
    r.raise_for_status()
    return r.json()["text"].strip()


def transcrever(path):
    if os.environ.get("GROQ_API_KEY") or os.environ.get("OPENAI_API_KEY"):
        return _transcrever_api(path)
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu",
                                  compute_type="int8")
        segs, _ = _model.transcribe(_wav(path), language="pt", beam_size=5, vad_filter=True,
                                    initial_prompt=_prompt())
        return " ".join(s.text.strip() for s in segs).strip()


_PROMPT = ""


def _prompt():
    return _PROMPT


def set_vocabulario(perfumes, canais):
    """Dica de vocabulário pro Whisper acertar os nomes."""
    global _PROMPT
    _PROMPT = ("Venda de perfume. " + ", ".join(perfumes) + ". Canais: " + ", ".join(canais) +
               ". 30 ml, 50 ml, 100 ml, reais, pago, pendente.")


# ---------------- normalização ----------------
def sem_acento(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower())


UNID = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
        "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12,
        "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
        "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30,
        "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80,
        "noventa": 90, "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
        "trezentos": 300, "quatrocentos": 400, "quinhentos": 500}


def numeros_por_extenso(t):
    """'trinta e cinco reais' -> '35 reais'."""
    toks, out, acc, ativo = t.split(), [], 0, False
    for i, w in enumerate(toks):
        if w in UNID:
            acc += UNID[w]
            ativo = True
        elif w == "e" and ativo and i + 1 < len(toks) and toks[i + 1] in UNID:
            continue
        else:
            if ativo:
                out.append(str(acc))
                acc, ativo = 0, False
            out.append(w)
    if ativo:
        out.append(str(acc))
    return " ".join(out)


def normalizar(texto):
    t = sem_acento(texto)
    t = numeros_por_extenso(t)
    t = re.sub(r"(\d+)\s*(ml|mls|mililitros?)\b", r"\1ml", t)
    t = re.sub(r"\b(\d+)\s+(ml)\b", r"\1ml", t)
    return re.sub(r"\s+", " ", t).strip()


# apelidos falados → nome do catálogo
APELIDOS = {
    "212": "212 Vip Black", "duzentos e doze": "212 Vip Black", "vip black": "212 Vip Black",
    "carolina herrera": "CH Carolina Herrera", "ch": "CH Carolina Herrera",
    "chanel": "Chanel N° 5", "chanel numero 5": "Chanel N° 5", "chanel n 5": "Chanel N° 5",
    "aventus": "Creed Aventus", "creed": "Creed Aventus", "baccarat": "Baccarat Rouge",
    "bacara": "Baccarat Rouge", "black xs": "BLACK XS", "black x s": "BLACK XS",
    "la vie est belle": "La vie est belle", "lavie": "La vie est belle", "la vie": "La vie est belle",
    "lady million": "Lady Million", "olimpea": "OLYMPÉA", "olympea": "OLYMPÉA",
    "sauvage": "SAUVAGE", "savage": "SAUVAGE", "bleu": "BLEU", "blue chanel": "BLEU",
    "light blue": "Light Blue", "lait blue": "Light Blue", "jean paul": "Jean Paul",
    "coco": "Coco Mademoiselle", "mademoiselle": "Coco Mademoiselle", "libre": "Libry",
    "asad": "Asad", "assad": "Asad", "amber rouge": "AMBER ROUGE", "royal amber": "Royal Amber",
    "polo": "Polo Sport", "ferrari": "Ferrari Black", "invictus": "Invictus", "chloe": "Chloé",
    "scandal": "Scandal", "salvage": "SAUVAGE", "sovage": "SAUVAGE", "milhao": "Lady Million",
    "lei de milhao": "Lady Million", "lady milhao": "Lady Million", "lei million": "Lady Million",
    "million": "Lady Million", "olimpia": "OLYMPÉA", "bacara rouge": "Baccarat Rouge",
    "invictos": "Invictus", "la vie e bela": "La vie est belle", "lavi": "La vie est belle", "escandal": "Scandal",
}


def _sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


def achar_perfumes(t, perfumes):
    """Retorna [(pos, Perfume)] encontrados no texto, em ordem."""
    alvos = []  # (frase normalizada, perfume)
    por_nome = {p.nome: p for p in perfumes}
    for p in perfumes:
        alvos.append((sem_acento(p.nome).strip(), p))
    for k, v in APELIDOS.items():
        if v in por_nome:
            alvos.append((k, por_nome[v]))
    toks = t.split()
    achados, usados = [], set()
    # janelas de 1..4 palavras; prioriza frases maiores
    for n in (4, 3, 2, 1):
        for i in range(len(toks) - n + 1):
            if any(j in usados for j in range(i, i + n)):
                continue
            frase = " ".join(toks[i:i + n])
            if n == 1 and (len(frase) < 3 or frase.isdigit() and frase != "212"):
                continue
            melhor = max(alvos, key=lambda a: _sim(frase, a[0]) if len(a[0].split()) == n else 0)
            if len(melhor[0].split()) == n and _sim(frase, melhor[0]) >= (0.85 if n == 1 else 0.8):
                achados.append((i, melhor[1]))
                usados.update(range(i, i + n))
    return sorted(achados, key=lambda x: x[0]), toks


def achar_canal(t, canais):
    melhor, nota = None, 0
    for c in canais:
        nomes = [sem_acento(c.nome).strip()]
        if "-" in c.nome:  # "HMDM - LABORATÓRIO" → "laboratorio"
            nomes.append(sem_acento(c.nome.split("-", 1)[1]).strip())
            nomes.append(sem_acento(c.nome.split("-", 1)[0]).strip())
        for nm in nomes:
            if len(nm) < 2:
                continue
            k = len(nm.split())
            toks = t.split()
            for i in range(len(toks) - k + 1):
                s = _sim(" ".join(toks[i:i + k]), nm)
                peso = s + (0.05 if nm == nomes[0] else 0)
                if s >= 0.82 and peso > nota:
                    melhor, nota = c, peso
    return melhor


def _volume(seg):
    m = re.search(r"\b(30|50|100)ml\b", seg) or re.search(r"\b(30|50|100)\b(?! reais)", seg)
    return f"{m.group(1)}mL" if m else None


def _valor(seg):
    m = (re.search(r"\br (\d+(?:[ ,.]\d{2})?)\b", seg)
         or re.search(r"(?:r )?(\d+(?:[ ,.]\d{1,2})?)\s*(?:reais|real|conto|pila)", seg)
         or re.search(r"\bpor (\d+(?:[,.]\d{1,2})?)\b(?!ml)", seg)
         or re.search(r"\bvalor (?:de )?(\d+(?:[,.]\d{1,2})?)\b", seg))
    if not m:
        return None
    return float(m.group(1).replace(" ", ".").replace(",", "."))


def _qtd(seg):
    m = re.search(r"\b(\d{1,2})\s+(?:perfumes?|frascos?|unidades?|vidros?)\b", seg)
    return int(m.group(1)) if m else 1


def interpretar(texto, perfumes, canais, precos=None, hoje=None):
    """Converte a fala em dados de venda. Retorna dict com itens e campos comuns."""
    hoje = hoje or date.today()
    precos = precos or {}
    t = normalizar(texto)
    res = {"texto": texto, "normalizado": t, "itens": [], "faltando": []}

    # ---- campos comuns ----
    if re.search(r"\b(nao pagou|nao pago|pendente|fiado|vai pagar|depois|a receber|nao foi pago|ainda nao)\b", t):
        res["status"] = "Pagamento Pendente"
    elif re.search(r"\b(pago|pagou|paga|pix|dinheiro|cartao|recebi|quitado)\b", t):
        res["status"] = "Pago"
    else:
        res["status"] = "Pagamento Pendente"

    if re.search(r"\brefil\b", t):
        res["embalagem"] = "Refil de 100mL"
    elif re.search(r"\bdescartave", t):
        res["embalagem"] = "frasco descartável"
    elif re.search(r"\bfrasco de 100", t):
        res["embalagem"] = "frasco de 100mL"
    else:
        res["embalagem"] = None

    res["data_venda"] = hoje - timedelta(days=1) if re.search(r"\b(ontem)\b.*\b(vend|compr)", t) else hoje
    if re.search(r"\b(ja entreg|entregue|entreguei)", t):
        res["data_entrega"] = hoje
    elif re.search(r"\bentreg\w* amanha", t):
        res["data_entrega"] = hoje + timedelta(days=1)
    else:
        res["data_entrega"] = None

    canal = achar_canal(t, canais)
    res["canal"] = canal

    m = re.search(r"\b(?:cliente|para a|para o|pra|para|pro|comprador[a]?)\s+([a-z]+(?:\s+(?!do\b|da\b|de\b|no\b|na\b|um\b|uma\b|o\b|a\b|e\b|30|50|100)[a-z]+)?)", t)
    cliente = None
    if m:
        cand = m.group(1)
        palavras_ruins = {"hmdm", "laboratorio", "setor", "o", "a", "um", "uma"}
        if canal is None or _sim(cand, sem_acento(canal.nome)) < 0.6:
            if cand.split()[0] not in palavras_ruins and not achar_perfumes(cand, perfumes)[0]:
                cliente = cand.title()
    if not cliente:
        m2 = re.match(r"(?:a |o )?([a-z]{3,})(?: ([a-z]{3,}))? (?:comprou|pegou|levou|quer)\b", t)
        if m2 and m2.group(1) not in ("vendi", "venda", "cliente", "ela", "ele", "hoje", "ontem"):
            cliente = " ".join(x for x in m2.groups() if x).title()
    res["cliente"] = cliente

    m = re.search(r"\b(?:contato|telefone|whats\w*|zap)\s*(?:e|eh)?\s*([\d ]{8,})", t)
    res["contato"] = re.sub(r"\D", "", m.group(1)) if m else None

    # ---- itens: um por perfume citado ----
    achados, toks = achar_perfumes(t, perfumes)
    if not achados:
        res["faltando"].append("perfume")
        return res
    vol_global, val_global = _volume(t), _valor(t)
    for k, (pos, p) in enumerate(achados):
        ini = achados[k - 1][0] + 1 if k else 0
        fim = achados[k + 1][0] if k + 1 < len(achados) else len(toks)
        seg_antes = " ".join(toks[ini:pos])
        seg = " ".join(toks[pos:fim])
        vol = _volume(seg) or (vol_global if len(achados) == 1 else None) or _volume(seg_antes)
        if p.nome == "212 Vip Black" and vol is None:
            vol = vol_global
        valor = _valor(seg) or (val_global if len(achados) == 1 else None)
        ant = toks[pos - 1] if pos else ""
        qtd = int(ant) if ant.isdigit() and 1 < int(ant) < 20 and not (p.nome == "212 Vip Black") else 1
        if len(achados) == 1 and qtd == 1:
            qtd = _qtd(t)
        item = {"perfume": p, "volume": vol or "30mL", "volume_assumido": vol is None,
                "quantidade": qtd}
        if valor is None:
            valor = precos.get(item["volume"])
            item["valor_assumido"] = True
        elif qtd > 1 and re.search(r"\b(total|tudo)\b", seg):
            valor = valor / qtd
        item["valor"] = valor or 0
        res["itens"].append(item)
    if res["canal"] is None:
        res["faltando"].append("canal")
    return res
