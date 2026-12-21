import os
import pytest
from datetime import date

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def app(tmp_path):
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path}/t.db"
    import importlib, app as appmod
    importlib.reload(appmod)
    a = appmod.create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db", "TESTING": True})
    from importar import importar_tudo
    with a.app_context():
        importar_tudo(os.path.join(BASE, "data/controle.xlsx"), os.path.join(BASE, "data/vendas.xlsx"))
    return a


@pytest.fixture
def client(app):
    c = app.test_client()
    c.post("/login", data={"usuario": "admin", "senha": "admin123"})
    return c


def test_balanco_igual_planilha(app):
    import services as S
    with app.app_context():
        b = S.balanco()
        assert (b["total"], b["recebido"], b["a_receber"]) == (605, 285, 285)
        assert b["sem_situacao"] == 1


def test_estoque_igual_planilha(app):
    import services as S
    from models import Perfume, Local
    with app.app_context():
        s = S.estoque()
        p = Perfume.query.filter_by(nome="212 Vip Black").one()
        pr = Local.query.filter_by(principal=True).one()
        assert s[(p.id, "30mL", pr.id)] == 98 and s[(p.id, "50mL", pr.id)] == 48


def test_custo_igual_planilha(app):
    import services as S
    with app.app_context():
        _, linhas = S.custos("30mL")
        c = {l["perfume"].nome: round(l["final"], 4) for l in linhas}
        assert c["212 Vip Black"] == 8.4393
        assert c["AMBER ROUGE"] == 6.7833
        assert c["Creed Aventus"] == 9.7365


def test_comissao_faixas(app):
    import services as S
    with app.app_context():
        assert S.percentual_comissao(50) == 0.20
        assert S.percentual_comissao(51) == 0.225
        assert S.percentual_comissao(150) == 0.25
        assert S.percentual_comissao(151) == 0.30


def test_login_obrigatorio(app):
    assert app.test_client().get("/").status_code == 302


def test_paginas(client):
    for u in ["/", "/vendas", "/estoque", "/estoque/entradas", "/rankings", "/financeiro",
              "/custos", "/custos?vol=50mL", "/perfumes", "/canais", "/importar", "/vendas/nova",
              "/vendas.csv"]:
        assert client.get(u).status_code == 200, u


def test_venda_baixa_estoque_caxias(client, app):
    from models import Perfume, Canal, Local
    import services as S
    with app.app_context():
        p = Perfume.query.filter_by(nome="Asad").one()
        cx = Canal.query.filter_by(nome="MÃE - CAXIAS").one()
        loc = Local.query.filter_by(nome="Caxias").one()
        antes = S.estoque()[(p.id, "30mL", loc.id)]
        pid, cid, lid = p.id, cx.id, loc.id
    r = client.post("/vendas/nova", data={"perfume_id": pid, "canal_id": cid, "volume": "30mL",
                                          "valor": "35", "status": "Pago",
                                          "data_venda": date.today().isoformat()})
    assert r.status_code == 302
    with app.app_context():
        assert S.estoque()[(pid, "30mL", lid)] == antes - 1


FRASES = [
    ("Vendi um salvage de 30 ml para Maria, no laboratório, R$ 35, pago no PIX.",
     "Maria", "HMDM - LABORATÓRIO", "Pago", [("SAUVAGE", "30mL", 35)]),
    ("Joana comprou um lei de milhão de 50 na compras, 60 reais, vai pagar depois.",
     "Joana", "HMDM - COMPRAS", "Pagamento Pendente", [("Lady Million", "50mL", 60)]),
    ("venda para a mãe caxias, la vie est belle cinquenta ml, sessenta reais pendente",
     None, "MÃE - CAXIAS", "Pagamento Pendente", [("La vie est belle", "50mL", 60)]),
]


@pytest.mark.parametrize("frase,cli,canal,status,itens", FRASES)
def test_interpretar_voz(app, frase, cli, canal, status, itens):
    import voz
    from models import Perfume, Canal
    with app.app_context():
        d = voz.interpretar(frase, Perfume.query.all(), Canal.query.all(), {"30mL": 35, "50mL": 60})
        assert d["cliente"] == cli and d["canal"].nome == canal and d["status"] == status
        assert [(i["perfume"].nome, i["volume"], i["valor"]) for i in d["itens"]] == itens


def test_voz_registra_venda_e_baixa_estoque(client, app):
    import services as S
    from models import Perfume, Local, Venda
    with app.app_context():
        p = Perfume.query.filter_by(nome="SAUVAGE").one()
        pr = Local.query.filter_by(principal=True).one()
        antes, n = S.estoque()[(p.id, "30mL", pr.id)], Venda.query.count()
        pid, lid = p.id, pr.id
    r = client.post("/vendas/voz", data={"texto": FRASES[0][0], "auto": "1"})
    assert "registrada" in r.get_data(as_text=True)
    with app.app_context():
        assert Venda.query.count() == n + 1
        assert S.estoque()[(pid, "30mL", lid)] == antes - 1
        v = Venda.query.order_by(Venda.id.desc()).first()
        assert v.status == "Pago" and v.valor == 35 and v.cliente == "Maria"


def test_voz_sem_canal_pede_confirmacao(client, app):
    from models import Venda
    with app.app_context():
        n = Venda.query.count()
    r = client.post("/vendas/voz", data={"texto": "vendi um invictus", "auto": "1"})
    assert "Confira antes de salvar" in r.get_data(as_text=True)
    with app.app_context():
        assert Venda.query.count() == n
