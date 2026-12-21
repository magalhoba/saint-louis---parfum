import csv
import io
import os
from datetime import date
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for, flash,
                   session, Response, abort)
from werkzeug.security import check_password_hash, generate_password_hash
from models import (db, Perfume, Local, Canal, EntradaEstoque, Venda, FaixaComissao,
                    ConfigCusto, Insumo, VOLUMES, EMBALAGENS, STATUS_PAGAMENTO)
import services as S

BASE = os.path.dirname(os.path.abspath(__file__))


def brl(v):
    s = f"{(v or 0):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "troque-esta-chave"),
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "DATABASE_URL", "sqlite:///" + os.path.join(BASE, "data", "perfumaria.db")),
        APP_USER=os.environ.get("APP_USER", "admin"),
        APP_PASSWORD_HASH=os.environ.get("APP_PASSWORD_HASH") or generate_password_hash(
            os.environ.get("APP_PASSWORD", "admin123")),
        LOGIN_DISABLED=False,
    )
    if test_config:
        app.config.update(test_config)
    db.init_app(app)
    app.jinja_env.filters["brl"] = brl
    app.jinja_env.filters["pct"] = lambda v: f"{(v or 0) * 100:.1f}%".replace(".", ",")
    app.jinja_env.filters["data"] = lambda d: d.strftime("%d/%m/%Y") if d else ""

    with app.app_context():
        db.create_all()
        from importar import seed_basico
        seed_basico()
        db.session.commit()

    def login_required(f):
        @wraps(f)
        def w(*a, **k):
            if not app.config["LOGIN_DISABLED"] and not session.get("user"):
                return redirect(url_for("login", next=request.path))
            return f(*a, **k)
        return w

    @app.context_processor
    def ctx():
        return {"competencias": S.competencias(), "comp_atual": request.args.get("comp", ""),
                "VOLUMES": VOLUMES, "EMBALAGENS": EMBALAGENS, "STATUS": STATUS_PAGAMENTO}

    def comp_arg():
        return request.args.get("comp") or None

    # ---------------- auth ----------------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if (request.form.get("usuario") == app.config["APP_USER"] and
                    check_password_hash(app.config["APP_PASSWORD_HASH"], request.form.get("senha", ""))):
                session["user"] = app.config["APP_USER"]
                nxt = request.args.get("next", "/")
                return redirect(nxt if nxt.startswith("/") else "/")
            flash("Usuário ou senha inválidos", "danger")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---------------- dashboard ----------------
    @app.route("/")
    @login_required
    def dashboard():
        c = comp_arg()
        colunas, linhas = S.tabela_estoque()
        baixo = []
        for l in linhas:
            for (loc, vol), s in zip(colunas, l["saldos"]):
                if s <= (10 if loc.principal else 2):
                    baixo.append((l["perfume"].nome, loc.nome, vol, s))
        return render_template("dashboard.html", b=S.balanco(c), lucro=S.lucro_estimado(c),
                               top=S.ranking_perfumes(c)[:5], canais=S.ranking_canais(c)[:5],
                               baixo=sorted(baixo, key=lambda x: x[3])[:10],
                               pendentes=S.vendas_query(c).filter(Venda.status == "Pagamento Pendente").count())

    # ---------------- vendas ----------------
    @app.route("/vendas")
    @login_required
    def vendas():
        q = S.vendas_query(comp_arg())
        if request.args.get("status"):
            q = q.filter(Venda.status == request.args["status"])
        if request.args.get("canal"):
            q = q.filter(Venda.canal_id == int(request.args["canal"]))
        if request.args.get("q"):
            t = f"%{request.args['q']}%"
            q = q.join(Perfume).filter(db.or_(Venda.cliente.ilike(t), Perfume.nome.ilike(t)))
        itens = q.order_by(Venda.id.desc()).all()
        return render_template("vendas.html", itens=itens, total=sum(v.valor for v in itens),
                               canais=Canal.query.order_by(Canal.nome).all())

    def form_venda(v):
        f = request.form
        v.cliente = f.get("cliente", "").strip() or None
        v.canal_id = int(f["canal_id"]) if f.get("canal_id") else None
        v.contato = f.get("contato", "").strip() or None
        v.data_venda = date.fromisoformat(f["data_venda"]) if f.get("data_venda") else None
        v.data_entrega = date.fromisoformat(f["data_entrega"]) if f.get("data_entrega") else None
        v.perfume_id = int(f["perfume_id"])
        v.volume = f["volume"]
        v.embalagem = f.get("embalagem") or None
        v.valor = float(f.get("valor", "0").replace(",", ".") or 0)
        v.status = f.get("status") or "Pagamento Pendente"
        v.competencia = f.get("competencia") or (v.data_venda or date.today()).strftime("%Y-%m")

    def precos_padrao():
        return {c.volume: c.preco_venda for c in ConfigCusto.query.all()}

    @app.route("/vendas/nova", methods=["GET", "POST"])
    @app.route("/vendas/<int:id>", methods=["GET", "POST"])
    @login_required
    def venda_form(id=None):
        v = db.session.get(Venda, id) if id else Venda(data_venda=date.today())
        if id and not v:
            abort(404)
        if request.method == "POST":
            form_venda(v)
            db.session.add(v)
            db.session.commit()
            saldo = S.estoque()
            principal = Local.query.filter_by(principal=True).first()
            loc = S.local_da_venda(v, principal)
            s = saldo.get((v.perfume_id, v.volume, loc), 0)
            flash("Venda salva." + (f" ⚠️ Estoque de {v.perfume.nome} {v.volume} ficou em {s}."
                                    if s < 0 or s <= 2 else ""), "warning" if s <= 2 else "success")
            return redirect(url_for("vendas", comp=v.competencia))
        return render_template("venda_form.html", v=v, precos=precos_padrao(),
                               perfumes=Perfume.query.filter_by(ativo=True).order_by(Perfume.nome).all(),
                               canais=Canal.query.filter_by(ativo=True).order_by(Canal.nome).all())

    @app.post("/vendas/<int:id>/pagar")
    @login_required
    def venda_pagar(id):
        v = db.get_or_404(Venda, id)
        v.status = "Pagamento Pendente" if v.status == "Pago" else "Pago"
        db.session.commit()
        return redirect(request.referrer or url_for("vendas"))

    @app.post("/vendas/<int:id>/excluir")
    @login_required
    def venda_excluir(id):
        db.session.delete(db.get_or_404(Venda, id))
        db.session.commit()
        flash("Venda excluída.", "success")
        return redirect(request.referrer or url_for("vendas"))

    @app.route("/vendas.csv")
    @login_required
    def vendas_csv():
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["ID", "Cliente", "Realização da venda", "Contato", "Data venda", "Data entrega",
                    "Perfume", "Volume", "Embalagem", "Valor", "Situação", "Competência"])
        for v in S.vendas_query(comp_arg()).order_by(Venda.id):
            w.writerow([v.id, v.cliente, v.canal.nome if v.canal else "", v.contato,
                        v.data_venda or "", v.data_entrega or "", v.perfume.nome, v.volume,
                        v.embalagem, f"{v.valor:.2f}".replace(".", ","), v.status, v.competencia])
        return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=vendas.csv"})

    # ---------------- estoque ----------------
    @app.route("/estoque")
    @login_required
    def estoque():
        colunas, linhas = S.tabela_estoque()
        return render_template("estoque.html", colunas=colunas, linhas=linhas)

    @app.route("/estoque/entradas", methods=["GET", "POST"])
    @login_required
    def entradas():
        if request.method == "POST":
            f = request.form
            e = EntradaEstoque(perfume_id=int(f["perfume_id"]), volume=f["volume"],
                               local_id=int(f["local_id"]), quantidade=int(f["quantidade"]),
                               data=date.fromisoformat(f["data"]) if f.get("data") else date.today(),
                               obs=f.get("obs") or None)
            db.session.add(e)
            db.session.commit()
            flash("Movimentação registrada.", "success")
            return redirect(url_for("entradas"))
        return render_template("entradas.html",
                               itens=EntradaEstoque.query.order_by(EntradaEstoque.id.desc()).limit(300).all(),
                               perfumes=Perfume.query.filter_by(ativo=True).order_by(Perfume.nome).all(),
                               locais=Local.query.order_by(Local.nome).all(), hoje=date.today())

    @app.post("/estoque/entradas/<int:id>/excluir")
    @login_required
    def entrada_excluir(id):
        db.session.delete(db.get_or_404(EntradaEstoque, id))
        db.session.commit()
        return redirect(url_for("entradas"))

    # ---------------- relatórios ----------------
    @app.route("/rankings")
    @login_required
    def rankings():
        c = comp_arg()
        return render_template("rankings.html", perfumes=S.ranking_perfumes(c), canais=S.ranking_canais(c))

    @app.route("/financeiro")
    @login_required
    def financeiro():
        c = comp_arg()
        meses = [(m, S.balanco(m)) for m in S.competencias()]
        return render_template("financeiro.html", b=S.balanco(c), lucro=S.lucro_estimado(c),
                               comissoes=S.comissoes(c), meses=meses,
                               faixas=FaixaComissao.query.order_by(FaixaComissao.ate_qtd.is_(None),
                                                                   FaixaComissao.ate_qtd).all())

    @app.route("/custos", methods=["GET", "POST"])
    @login_required
    def custos():
        vol = request.args.get("vol", "30mL")
        if request.method == "POST":
            cfg = ConfigCusto.query.filter_by(volume=vol).first()
            f = request.form
            if cfg:
                cfg.frascos_por_lote = float(f["frascos_por_lote"])
                cfg.essencia_ml_lote = float(f["essencia_ml_lote"])
                cfg.provisao = float(f["provisao"].replace(",", ".")) / 100
                cfg.preco_venda = float(f["preco_venda"].replace(",", "."))
            for i in Insumo.query.filter_by(volume=vol):
                for campo in ("qtd_compra", "preco_total", "qtd_por_lote"):
                    k = f"{campo}_{i.id}"
                    if k in f:
                        setattr(i, campo, float(f[k].replace(",", ".") or 0))
            if f.get("novo_nome"):
                db.session.add(Insumo(volume=vol, nome=f["novo_nome"], unidade=f.get("novo_unidade"),
                                      qtd_compra=float(f.get("novo_qtd") or 1),
                                      preco_total=float((f.get("novo_preco") or "0").replace(",", ".")),
                                      qtd_por_lote=float(f.get("novo_lote") or 0)))
            db.session.commit()
            flash("Custos atualizados.", "success")
            return redirect(url_for("custos", vol=vol))
        cfg, linhas = S.custos(vol)
        _, base = S.custo_insumos_por_frasco(vol)
        return render_template("custos.html", vol=vol, cfg=cfg, linhas=linhas, base=base,
                               insumos=Insumo.query.filter_by(volume=vol).all(),
                               vols=[c.volume for c in ConfigCusto.query.all()])

    @app.post("/custos/insumo/<int:id>/excluir")
    @login_required
    def insumo_excluir(id):
        i = db.get_or_404(Insumo, id)
        vol = i.volume
        db.session.delete(i)
        db.session.commit()
        return redirect(url_for("custos", vol=vol))

    # ---------------- cadastros ----------------
    @app.route("/perfumes", methods=["GET", "POST"])
    @login_required
    def perfumes():
        if request.method == "POST":
            f = request.form
            p = db.session.get(Perfume, int(f["id"])) if f.get("id") else Perfume()
            p.nome = f["nome"].strip()
            p.catalogo = f.get("catalogo") or None
            p.sku_30, p.sku_50 = f.get("sku_30") or None, f.get("sku_50") or None
            p.essencia_ref = f.get("essencia_ref") or None
            p.essencia_qtd_ml = float(f.get("essencia_qtd_ml") or 60)
            p.essencia_preco = float((f.get("essencia_preco") or "0").replace(",", "."))
            p.ativo = bool(f.get("ativo"))
            db.session.add(p)
            db.session.commit()
            flash("Perfume salvo.", "success")
            return redirect(url_for("perfumes"))
        return render_template("perfumes.html", itens=Perfume.query.order_by(Perfume.nome).all())

    @app.route("/canais", methods=["GET", "POST"])
    @login_required
    def canais():
        if request.method == "POST":
            f = request.form
            c = db.session.get(Canal, int(f["id"])) if f.get("id") else Canal()
            c.nome = f["nome"].strip()
            c.local_id = int(f["local_id"]) if f.get("local_id") else None
            c.ativo = bool(f.get("ativo"))
            db.session.add(c)
            db.session.commit()
            flash("Canal salvo.", "success")
            return redirect(url_for("canais"))
        return render_template("canais.html", itens=Canal.query.order_by(Canal.nome).all(),
                               locais=Local.query.order_by(Local.nome).all())

    @app.route("/locais", methods=["POST"])
    @login_required
    def locais():
        nome = request.form.get("nome", "").strip()
        if nome and not Local.query.filter_by(nome=nome).first():
            db.session.add(Local(nome=nome))
            db.session.commit()
        return redirect(url_for("canais"))

    @app.route("/comissoes/faixas", methods=["POST"])
    @login_required
    def faixas():
        for fx in FaixaComissao.query.all():
            k = f"pct_{fx.id}"
            if k in request.form:
                fx.percentual = float(request.form[k].replace(",", ".")) / 100
            k = f"ate_{fx.id}"
            if k in request.form:
                fx.ate_qtd = int(request.form[k]) if request.form[k] else None
        db.session.commit()
        return redirect(url_for("financeiro"))

    @app.route("/importar", methods=["GET", "POST"])
    @login_required
    def importar():
        if request.method == "POST":
            from importar import importar_vendas
            arq = request.files.get("arquivo")
            if not arq:
                flash("Envie o arquivo .xlsx de vendas.", "danger")
            else:
                path = os.path.join(BASE, "data", "upload_vendas.xlsx")
                arq.save(path)
                if request.form.get("substituir"):
                    Venda.query.delete()
                n = importar_vendas(path)
                db.session.commit()
                flash(f"{n} vendas importadas.", "success")
            return redirect(url_for("vendas"))
        return render_template("importar.html")

    @app.route("/health")
    def health():
        return {"ok": True}

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8090)))
