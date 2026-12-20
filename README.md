# Gastos atípicos na cota parlamentar dos senadores (CEAPS), 2023–2026

MVP da disciplina Análise de Dados e Boas Práticas (PUC-Rio), de Willen Jorge da Silva.

O trabalho é uma análise exploratória, com pré-processamento, dos reembolsos da Cota para o Exercício da Atividade Parlamentar dos Senadores (CEAPS). São 81.358 reembolsos de janeiro de 2023 a novembro de 2026. A ideia é comparar cada senador com os pares e mostrar quem gasta muito acima deles em uma categoria, em um tipo de despesa ou com um fornecedor. São só comparações: gasto atípico não quer dizer gasto indevido.

## Como abrir e executar

O notebook abre direto no Google Colab:

https://colab.research.google.com/github/willenjs/mvp-ceaps-senado/blob/main/mvp_ceaps_senado.ipynb

No Colab, basta reiniciar a sessão e executar tudo. Não precisa de credencial nem de upload de arquivo, porque o notebook lê os dados deste repositório pela URL.

Para rodar fora do Colab é preciso Python 3 com pandas, numpy, matplotlib e seaborn, e acesso à internet para ler os dados. A primeira célula de código da seção 3 mostra as versões usadas na execução.

## Dados

A fonte é o Senado Federal, que publica as despesas da CEAPS em um CSV por ano (`https://www.senado.leg.br/transparencia/LAI/verba/despesa_ceaps_AAAA.csv`). Partido e UF de cada senador vêm da API de dados abertos do Senado. Tudo foi obtido em 22/11/2026.

A fonte é atualizada todos os dias, então o notebook não lê o Senado direto. Ele lê a cópia da pasta `dados/`, na versão marcada com a etiqueta `dados-2026-11-22`, e por isso os números não mudam de uma execução para outra.

Na cópia, os arquivos estão em UTF-8 e os fornecedores pessoa física (documento de 11 dígitos) aparecem como `PF_nnnn` no lugar do nome e do documento. A seção 2.1 do notebook lista todas as diferenças entre a cópia e a fonte.

## O que tem no repositório

- `mvp_ceaps_senado.ipynb`: o notebook com a análise.
- `dados/`: a cópia usada pelo notebook, com os quatro CSVs anuais, `senadores.csv` e `metadados.json`.
- `dados_brutos/`: os arquivos como foram baixados da fonte, antes de qualquer tratamento.
- `scripts/obter_dados.py`: o script que gera `dados/` a partir de `dados_brutos/`.

## Como refazer a cópia dos dados

A partir da raiz do repositório, com Python 3 e pandas:

```
python scripts/obter_dados.py            # usa dados_brutos/ e grava dados/
python scripts/obter_dados.py --baixar   # baixa dados_brutos/ de novo antes
```

Com `--baixar` os arquivos vêm com os dados do dia, que podem ser diferentes dos de 22/11/2026. O `metadados.json` guarda o SHA-256 dos arquivos originais desta cópia.
