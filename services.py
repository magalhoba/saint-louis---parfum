"""Regras de negócio — reproduzem as fórmulas das planilhas."""
from collections import Counter, defaultdict
from sqlalchemy import func
from models import (db, Perfume, Local, Canal, EntradaEstoque, Venda,
                    FaixaComissao, ConfigCusto, Insumo)


def vendas_query(competencia=None):
    q = Venda.query
    if competencia:
        q = q.filter(Venda.competencia == competencia)
    return q


def competencias():
    rows = db.session.query(Venda.competencia).distinct().all()
    return sorted({r[0] for r in rows if r[0]}, reverse=True)


# ---------- Balanço financeiro (TOTAL VENDIDO / RECEBIDO / A RECEBER) ----------
def balanco(competencia=None):
    q = vendas_query(competencia)
    total = q.with_entities(func.coalesce(func.sum(Venda.valor), 0)).scalar()
    pago = q.filter(Venda.status == "Pago").with_entities(func.coalesce(func.sum(Venda.valor), 0)).scalar()
    pend = q.filter(Venda.status == "Pagamento Pendente").with_entities(func.coalesce(func.sum(Venda.valor), 0)).scalar()
    sem = q.filter(db.or_(Venda.status.is_(None), Venda.status == "")).count()
    return {"total": float(total), "recebido": float(pago), "a_receber": float(pend),
            "qtd": q.count(), "sem_situacao": sem}


# ---------- Estoque: INVENTÁRIO − vendas, por local/volume ----------
def local_da_venda(venda, principal):
    """Canal com local próprio (ex.: MÃE - CAXIAS → Caxias, GABI - PGE → Gabi) baixa
    daquele local; todos os demais (inclusive sem canal) baixam do estoque principal —
    igual aos COUNTIFS '<>MÃE - CAXIAS' da aba ESTOQUE ATUAL."""
    if venda.canal is not None and venda.canal.local_id:
        return venda.canal.local_id
    return principal.id if principal else None


def estoque():
    """Retorna {(perfume_id, volume, local_id): saldo}."""
    principal = Local.query.filter_by(principal=True).first()
    saldo = defaultdict(int)
    for e in EntradaEstoque.query.all():
        saldo[(e.perfume_id, e.volume, e.local_id)] += e.quantidade
    for v in Venda.query.all():
        loc = local_da_venda(v, principal)
        if loc is not None:
            saldo[(v.perfume_id, v.volume, loc)] -= 1
    return saldo


def tabela_estoque():
    saldo = estoque()
    locais = Local.query.order_by(Local.principal.desc(), Local.nome).all()
    colunas = [(l, vol) for l in locais for vol in ("30mL", "50mL")]
    linhas = []
    for p in Perfume.query.filter_by(ativo=True).order_by(func.lower(Perfume.nome)).all():
        linhas.append({"perfume": p,
                       "saldos": [saldo.get((p.id, vol, l.id), 0) for l, vol in colunas]})
    return colunas, linhas


# ---------- Rankings ----------
def ranking_perfumes(competencia=None):
    cont = Counter(v.perfume.nome for v in vendas_query(competencia).all())
    nomes = [p.nome for p in Perfume.query.filter_by(ativo=True)]
    return sorted(((n, cont.get(n, 0)) for n in nomes), key=lambda x: (-x[1], x[0].lower()))


def ranking_canais(competencia=None):
    vs = vendas_query(competencia).all()
    cont = Counter(v.canal.nome for v in vs if v.canal)
    soma = defaultdict(float)
    for v in vs:
        if v.canal:
            soma[v.canal.nome] += v.valor
    nomes = [c.nome for c in Canal.query.filter_by(ativo=True)]
    return sorted(((n, cont.get(n, 0), soma.get(n, 0.0)) for n in nomes),
                  key=lambda x: (-x[1], x[0].lower()))


# ---------- Comissões por faixa de quantidade ----------
def percentual_comissao(qtd):
    for f in FaixaComissao.query.order_by(FaixaComissao.ate_qtd.is_(None), FaixaComissao.ate_qtd).all():
        if f.ate_qtd is None or qtd <= f.ate_qtd:
            return f.percentual
    return 0.0


def comissoes(competencia=None):
    """Planilha: ROUND(SUMIF(valor do canal) * pct(COUNTIF(canal)), 2)."""
    out = []
    for nome, qtd, total in ranking_canais(competencia):
        if qtd == 0:
            continue
        pct = percentual_comissao(qtd)
        out.append({"canal": nome, "qtd": qtd, "total": total, "pct": pct,
                    "comissao": round(total * pct, 2)})
    return out


# ---------- Custo de produção ----------
def custo_insumos_por_frasco(volume):
    cfg = ConfigCusto.query.filter_by(volume=volume).first()
    if not cfg:
        return None, 0.0
    total_lote = sum(i.custo_lote for i in Insumo.query.filter_by(volume=volume))
    return cfg, total_lote / cfg.frascos_por_lote


def custos(volume):
    cfg, base = custo_insumos_por_frasco(volume)
    if not cfg:
        return None, []
    linhas = []
    for p in Perfume.query.filter_by(ativo=True).order_by(func.lower(Perfume.nome)).all():
        essencia = p.essencia_preco_ml * cfg.essencia_ml_lote / cfg.frascos_por_lote
        custo = base + essencia
        provisao = custo * cfg.provisao
        final = custo + provisao
        lucro = (cfg.preco_venda or 0) - final
        linhas.append({"perfume": p, "insumos": base, "essencia": essencia, "custo": custo,
                       "provisao": provisao, "final": final, "preco": cfg.preco_venda,
                       "lucro": lucro,
                       "margem": (lucro / cfg.preco_venda) if cfg.preco_venda else 0})
    return cfg, linhas


def lucro_estimado(competencia=None):
    """Receita − custo final estimado dos frascos vendidos."""
    cache = {}
    total_custo = 0.0
    for v in vendas_query(competencia).all():
        if v.volume not in cache:
            cfg, linhas = custos(v.volume)
            cache[v.volume] = {l["perfume"].id: l["final"] for l in linhas}
        total_custo += cache[v.volume].get(v.perfume_id, 0)
    b = balanco(competencia)
    return {"custo": total_custo, "lucro": b["total"] - total_custo}
