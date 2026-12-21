"""Importa as planilhas originais (XLSX exportado do Google Sheets) para o banco."""
import re
import sys
from datetime import datetime, date
import openpyxl
from models import (db, Perfume, Local, Canal, EntradaEstoque, Venda,
                    FaixaComissao, ConfigCusto, Insumo)

MESES = {m: i for i, m in enumerate(
    ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
     "agosto", "setembro", "outubro", "novembro", "dezembro"], 1)}

FEMININOS = {"AMBER ROUGE", "Baccarat Rouge", "CH Carolina Herrera", "Chanel N° 5", "Chloé",
             "Coco Mademoiselle", "La vie est belle", "Lady Million", "Light Blue", "OLYMPÉA",
             "Royal Amber", "Scandal"}

# Nome no catálogo → prefixo da essência na aba de custo
ESSENCIA_ALIAS = {"Chanel N° 5": "Nº 5 Chanel", "Jean Paul": "Jean Paul Gaultier",
                  "Asad": "Asad Lattafa", "Baccarat Rouge": "Baccarat", "Scandal": "Scandal Pour Homme"}

# Colunas da aba INVENTÁRIO: (local, volume, col_nome, col_qtd, col_sku)
INVENTARIO_COLS = [("Principal", "30mL", "E", "F", "D"), ("Principal", "50mL", "I", "J", "H"),
                   ("Caxias", "30mL", "L", "M", None), ("Caxias", "50mL", "O", "P", None),
                   ("Gabi", "30mL", "R", "S", None), ("Gabi", "50mL", "U", "V", None)]
CANAL_LOCAL = {"MÃE - CAXIAS": "Caxias", "GABI - PGE": "Gabi"}


def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def competencia_da_aba(titulo):
    m = re.match(r"(\w+)\s+(\d{4})", titulo.strip().lower())
    if m and m.group(1) in MESES:
        return f"{m.group(2)}-{MESES[m.group(1)]:02d}"
    return None


def as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str) and v.strip():
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


def get_or_create(model, **kw):
    obj = model.query.filter_by(**kw).first()
    if not obj:
        obj = model(**kw)
        db.session.add(obj)
        db.session.flush()
    return obj


def perfume(nome):
    nome = norm(nome)
    alvo = nome.casefold()
    p = next((x for x in Perfume.query.all() if x.nome.casefold() == alvo), None)
    if not p:
        p = Perfume(nome=nome, catalogo="F" if nome in FEMININOS else "M")
        db.session.add(p)
        db.session.flush()
    return p


def canal(nome):
    nome = norm(nome)
    if not nome:
        return None
    nome = {"SALÃO DO CIRIO": "SALÃO DO CIRO"}.get(nome, nome)
    c = Canal.query.filter_by(nome=nome).first()
    if not c:
        c = Canal(nome=nome)
        if nome in CANAL_LOCAL:
            c.local = get_or_create(Local, nome=CANAL_LOCAL[nome])
        db.session.add(c)
        db.session.flush()
    return c


def seed_basico():
    get_or_create(Local, nome="Principal").principal = True
    get_or_create(Local, nome="Caxias")
    get_or_create(Local, nome="Gabi")
    if not FaixaComissao.query.count():
        db.session.add_all([FaixaComissao(ate_qtd=50, percentual=0.20),
                            FaixaComissao(ate_qtd=100, percentual=0.225),
                            FaixaComissao(ate_qtd=150, percentual=0.25),
                            FaixaComissao(ate_qtd=None, percentual=0.30)])


def importar_controle(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    # Catálogo + inventário
    ws = wb["INVENTÁRIO"]
    for r in range(3, ws.max_row + 1):
        for loc, vol, cn, cq, csku in INVENTARIO_COLS:
            nome, qtd = ws[f"{cn}{r}"].value, ws[f"{cq}{r}"].value
            if not norm(nome):
                continue
            p = perfume(nome)
            if csku and ws[f"{csku}{r}"].value:
                setattr(p, "sku_30" if vol == "30mL" else "sku_50", norm(ws[f"{csku}{r}"].value))
            if qtd:
                db.session.add(EntradaEstoque(perfume=p, volume=vol, quantidade=int(qtd),
                                              local=Local.query.filter_by(nome=loc).first(),
                                              obs="Saldo inicial importado da planilha"))
    # Custos
    for aba, vol, frascos, preco in (("CUSTO DE PRODUÇÃO DO PERFUME DE", "30mL", 30, 35.0),
                                     ("Página4", "50mL", 17, 60.0)):
        if aba not in wb.sheetnames:
            continue
        ws = wb[aba]
        cfg = get_or_create(ConfigCusto, volume=vol, frascos_por_lote=frascos)
        cfg.lote_ml, cfg.essencia_ml_lote, cfg.preco_venda = 900, 180, preco
        prov = ws["O11"].value
        cfg.provisao = float(prov) if isinstance(prov, (int, float)) else 0.2
        essencias = False
        for r in range(11, ws.max_row + 1):
            item = norm(ws[f"A{r}"].value)
            if not item:
                if r > 11:
                    essencias = True
                continue
            und, qtd, tot, lote = (ws[f"{c}{r}"].value for c in "BCDF")
            if not essencias:
                db.session.add(Insumo(volume=vol, nome=item, unidade=und, qtd_compra=qtd or 1,
                                      preco_total=tot or 0, qtd_por_lote=lote or 0))
            elif vol == "30mL":
                ref = re.sub(r"\s+\d+$", "", item)
                for p in Perfume.query.all():
                    alvo = ESSENCIA_ALIAS.get(p.nome, p.nome).lower()
                    if ref.lower() == alvo or (ref.lower().startswith(alvo) and not p.essencia_ref):
                        if ref.lower() == "aventus" and p.nome != "Creed Aventus":
                            continue
                        p.essencia_ref, p.essencia_qtd_ml, p.essencia_preco = item, qtd or 60, tot or 0
                        cfg.essencia_ml_lote = ws[f"F{r}"].value or 180


def importar_vendas(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    n = 0
    for ws in wb.worksheets:
        comp = competencia_da_aba(ws.title)
        if not comp:
            continue
        # canais conhecidos (validação de dados) — garante que todos existam
        for dv in ws.data_validations.dataValidation:
            if "C3" in str(dv.sqref) and dv.formula1:
                for nome in dv.formula1.replace('"&"', "").strip('"').split(","):
                    canal(nome)
        for r in range(3, ws.max_row + 1):
            pnome = ws[f"G{r}"].value
            if not norm(pnome):
                continue
            valor = ws[f"J{r}"].value
            db.session.add(Venda(
                cliente=norm(ws[f"B{r}"].value) or None, canal=canal(ws[f"C{r}"].value),
                contato=norm(ws[f"D{r}"].value) or None,
                data_venda=as_date(ws[f"E{r}"].value), data_entrega=as_date(ws[f"F{r}"].value),
                perfume=perfume(pnome), volume=norm(ws[f"H{r}"].value) or "30mL",
                embalagem=norm(ws[f"I{r}"].value) or None,
                valor=float(valor) if isinstance(valor, (int, float)) else 0.0,
                status=norm(ws[f"K{r}"].value) or None, competencia=comp))
            n += 1
    return n


def importar_tudo(controle, vendas):
    seed_basico()
    db.session.flush()
    importar_controle(controle)
    n = importar_vendas(vendas)
    db.session.commit()
    return n


if __name__ == "__main__":
    from app import create_app
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()
        n = importar_tudo(sys.argv[1] if len(sys.argv) > 1 else "data/controle.xlsx",
                          sys.argv[2] if len(sys.argv) > 2 else "data/vendas.xlsx")
        print(f"Importado: {Perfume.query.count()} perfumes, {Canal.query.count()} canais, "
              f"{EntradaEstoque.query.count()} entradas de estoque, {n} vendas, "
              f"{Insumo.query.count()} insumos")
        sem = [p.nome for p in Perfume.query if not p.essencia_ref]
        if sem:
            print("Perfumes sem essência vinculada:", sem)
