# Perfumaria — vendas, estoque e custos

Sistema web que substitui as planilhas de **vendas mensais** e de **controle** (estoque, inventário, rankings, balanço e custo de produção).

## Funcionalidades
- **Vendas**: cliente, canal (realização da venda), contato, datas, perfume, volume, embalagem, valor e situação. Filtros, marcar como pago com 1 clique e exportar CSV.
- **Estoque atual**: inventário menos vendas, por local (Principal, Caxias, Gabi) e volume. Vendas de canais vinculados a um local (ex.: MÃE - CAXIAS) dão baixa naquele local.
- **Inventário**: entradas, baixas e ajustes de estoque.
- **Rankings**: perfumes e canais, por mês.
- **Financeiro**: total vendido, recebido, a receber, lucro estimado e comissões por faixa (20% até 50 vendas, 22,5% até 100, 25% até 150, 30% acima; as faixas são editáveis).
- **Custo de produção**: insumos do lote, essência de cada perfume, provisão, custo final, lucro e margem para 30 mL e 50 mL.
- **Importar .xlsx** da planilha de vendas (cada aba "Mês AAAA" vira uma competência).

## Instalação
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # ajuste usuário/senha
.venv/bin/python importar.py data/controle.xlsx data/vendas.xlsx   # carga inicial (opcional)
.venv/bin/waitress-serve --port=8090 app:app
```
Para rodar como serviço systemd, veja `deploy/perfumaria.service`.

## Testes
`.venv/bin/python -m pytest -q`: conferem balanço, estoque e custos contra os valores da planilha original.
