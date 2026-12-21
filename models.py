"""Modelo de dados — derivado das planilhas de vendas/controle de perfumes."""
from datetime import date, datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

VOLUMES = ["30mL", "50mL", "100mL"]
EMBALAGENS = ["frasco de 100mL", "frasco descartável", "Refil de 100mL"]
STATUS_PAGAMENTO = ["Pago", "Pagamento Pendente"]


class Perfume(db.Model):
    __tablename__ = "perfumes"
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), unique=True, nullable=False)
    catalogo = db.Column(db.String(1))  # F = feminino, M = masculino
    sku_30 = db.Column(db.String(20))
    sku_50 = db.Column(db.String(20))
    # Essência (matéria-prima) — aba CUSTO DE PRODUÇÃO
    essencia_ref = db.Column(db.String(120))
    essencia_qtd_ml = db.Column(db.Float, default=60)
    essencia_preco = db.Column(db.Float, default=0)
    ativo = db.Column(db.Boolean, default=True)

    @property
    def essencia_preco_ml(self):
        return (self.essencia_preco or 0) / self.essencia_qtd_ml if self.essencia_qtd_ml else 0


class Local(db.Model):
    """Local de estoque: Principal, Caxias, Gabi…"""
    __tablename__ = "locais"
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(60), unique=True, nullable=False)
    principal = db.Column(db.Boolean, default=False)


class Canal(db.Model):
    """'REALIZAÇÃO DA VENDA' — setor/ponto/revendedor. Pode baixar estoque de um local próprio."""
    __tablename__ = "canais"
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), unique=True, nullable=False)
    local_id = db.Column(db.Integer, db.ForeignKey("locais.id"))
    local = db.relationship("Local")
    ativo = db.Column(db.Boolean, default=True)


class EntradaEstoque(db.Model):
    """Aba INVENTÁRIO — entradas de frascos produzidos por local/volume."""
    __tablename__ = "entradas_estoque"
    id = db.Column(db.Integer, primary_key=True)
    data = db.Column(db.Date, default=date.today)
    perfume_id = db.Column(db.Integer, db.ForeignKey("perfumes.id"), nullable=False)
    perfume = db.relationship("Perfume")
    volume = db.Column(db.String(10), nullable=False)
    local_id = db.Column(db.Integer, db.ForeignKey("locais.id"), nullable=False)
    local = db.relationship("Local")
    quantidade = db.Column(db.Integer, nullable=False)
    obs = db.Column(db.String(200))


class Venda(db.Model):
    """Aba mensal de vendas (ex.: 'Janeiro 2027')."""
    __tablename__ = "vendas"
    id = db.Column(db.Integer, primary_key=True)
    cliente = db.Column(db.String(120))
    canal_id = db.Column(db.Integer, db.ForeignKey("canais.id"))
    canal = db.relationship("Canal")
    contato = db.Column(db.String(60))
    data_venda = db.Column(db.Date)
    data_entrega = db.Column(db.Date)
    perfume_id = db.Column(db.Integer, db.ForeignKey("perfumes.id"), nullable=False)
    perfume = db.relationship("Perfume")
    volume = db.Column(db.String(10), nullable=False)
    embalagem = db.Column(db.String(40))
    valor = db.Column(db.Float, nullable=False, default=0)
    status = db.Column(db.String(30))  # vazio = sem situação (igual à planilha)
    competencia = db.Column(db.String(7), index=True)  # AAAA-MM (equivale à aba do mês)
    criado_em = db.Column(db.DateTime, default=datetime.now)


class FaixaComissao(db.Model):
    """20% até 50 vendas, 22,5% até 100, 25% até 150, 30% acima."""
    __tablename__ = "faixas_comissao"
    id = db.Column(db.Integer, primary_key=True)
    ate_qtd = db.Column(db.Integer)  # None = sem limite
    percentual = db.Column(db.Float, nullable=False)


class ConfigCusto(db.Model):
    """Parâmetros do cálculo de custo por volume de frasco."""
    __tablename__ = "config_custo"
    id = db.Column(db.Integer, primary_key=True)
    volume = db.Column(db.String(10), unique=True, nullable=False)
    lote_ml = db.Column(db.Float, default=900)
    frascos_por_lote = db.Column(db.Float, nullable=False)
    essencia_ml_lote = db.Column(db.Float, default=180)
    provisao = db.Column(db.Float, default=0.20)
    preco_venda = db.Column(db.Float, default=0)


class Insumo(db.Model):
    """Insumos do lote (álcool, PEG, frasco, adesivo, caixinha…) por volume."""
    __tablename__ = "insumos"
    id = db.Column(db.Integer, primary_key=True)
    volume = db.Column(db.String(10), nullable=False)
    nome = db.Column(db.String(120), nullable=False)
    unidade = db.Column(db.String(20))
    qtd_compra = db.Column(db.Float, default=1)
    preco_total = db.Column(db.Float, default=0)
    qtd_por_lote = db.Column(db.Float, default=0)

    @property
    def preco_unitario(self):
        return (self.preco_total or 0) / self.qtd_compra if self.qtd_compra else 0

    @property
    def custo_lote(self):
        return self.preco_unitario * (self.qtd_por_lote or 0)
