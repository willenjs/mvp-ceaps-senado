"""Gera a cópia congelada dos dados da CEAPS usada pelo notebook.

A CEAPS (Cota para o Exercício da Atividade Parlamentar dos Senadores) é publicada
pelo Senado em um CSV por ano. Este script documenta como a cópia em `dados/` foi
feita a partir dos arquivos baixados em `dados_brutos/`:

1. lê os quatro CSVs anuais (Latin-1, separador `;`, primeira linha com a data de
   atualização) e os dois JSONs de senadores (legislaturas 56 e 57);
2. pseudonimiza as pessoas físicas: quando `CNPJ_CPF` tem exatamente 11 dígitos, o
   documento e o nome do fornecedor viram um identificador `PF_0001`, `PF_0002`...,
   igual em todos os anos; CPFs que apareçam em texto livre viram `[CPF]`;
3. monta `senadores.csv` (partido, UF e região de cada senador) cruzando os nomes da
   CEAPS com as listas do Senado; quatro nomes não cruzam e são preenchidos à mão;
4. grava os CSVs em UTF-8, `senadores.csv` e `metadados.json` (data de obtenção,
   contagens e SHA-256 dos arquivos de origem).

Uso, a partir da raiz do repositório:

    python scripts/obter_dados.py            # usa dados_brutos/ e grava dados/
    python scripts/obter_dados.py --baixar   # baixa dados_brutos/ antes
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
import urllib.request
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
BRUTOS = RAIZ / "dados_brutos"
DADOS = RAIZ / "dados"

DATA_OBTENCAO = "2026-11-22"
ANOS = [2023, 2024, 2025, 2026]
COLUNAS = ["ANO", "MES", "SENADOR", "TIPO_DESPESA", "CNPJ_CPF", "FORNECEDOR", "DOCUMENTO",
           "DATA", "DETALHAMENTO", "VALOR_REEMBOLSADO", "COD_DOCUMENTO"]

URL_CSV = "https://www.senado.leg.br/transparencia/LAI/verba/despesa_ceaps_{ano}.csv"
URL_SENADORES = "https://legis.senado.leg.br/dadosabertos/senador/lista/legislatura/{leg}"
LEGISLATURAS = [56, 57]

# Os quatro senadores que não casam com as listas por nome, ou casam sem partido.
# Valores conferidos na API de dados abertos do Senado em 2026-11-22:
#   partido: https://legis.senado.leg.br/dadosabertos/senador/<código>/filiacoes
#   UF:      https://legis.senado.leg.br/dadosabertos/senador/<código>/mandatos
# As páginas de perfil são www25.senado.leg.br/web/senadores/senador/-/perfil/<código>.
MANUAIS = {
    # código 5627: filiação PT desde 2015-02-01; mandato pelo RN
    "JEAN PAUL PRATES": {"partido": "PT", "uf": "RN"},
    # código 6021: filiação PSD desde 2022-12-22; mandato por RO
    "SAMUEL ARAUJO": {"partido": "PSD", "uf": "RO"},
    # código 5411: filiação PDT desde 2011-10-04; mandato pelo MA
    "WEVERTON ROCHA": {"partido": "PDT", "uf": "MA"},
    # código 5732: a API não informa partido atual (desfiliou-se do PSB em 2026-09-29).
    # Filiações: PSD de 2021-10-27 a 2026-03-31 e PSB de 2026-04-01 a 2026-09-29. Foi
    # usado o PSD, a filiação de quase todo o período 2023-2026. Mandato por MG.
    "RODRIGO PACHECO": {"partido": "PSD", "uf": "MG"},
}

REGIAO_POR_UF = {
    **dict.fromkeys(["AC", "AM", "AP", "PA", "RO", "RR", "TO"], "Norte"),
    **dict.fromkeys(["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"], "Nordeste"),
    **dict.fromkeys(["DF", "GO", "MS", "MT"], "Centro-Oeste"),
    **dict.fromkeys(["ES", "MG", "RJ", "SP"], "Sudeste"),
    **dict.fromkeys(["PR", "RS", "SC"], "Sul"),
}

PADRAO_CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
PADRAO_CPF_FORMATADO = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


def ler_bruto(caminho: Path) -> tuple[str, pd.DataFrame]:
    """Lê um CSV anual: devolve a data da última atualização e o quadro, só de texto."""
    with open(caminho, encoding="latin-1", newline="") as f:
        primeira = next(csv.reader(f, delimiter=";"))
    atualizacao = primeira[1].strip()
    df = pd.read_csv(caminho, sep=";", encoding="latin-1", skiprows=1, dtype=str,
                     keep_default_na=False, na_values=[""])
    return atualizacao, df


def apenas_digitos(doc: str) -> str:
    return re.sub(r"\D", "", doc)


def pseudonimizar(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Troca documentos e nomes de pessoas físicas por identificadores. Não altera `df`."""
    out = df.copy()
    digitos = out["CNPJ_CPF"].fillna("").map(apenas_digitos)
    eh_pf = digitos.str.len() == 11

    # identificador pela ordem da primeira aparição do documento
    ids = {doc: f"PF_{n:04d}" for n, doc in enumerate(digitos[eh_pf].drop_duplicates(), start=1)}
    out.loc[eh_pf, "CNPJ_CPF"] = digitos[eh_pf].map(ids)
    out.loc[eh_pf, "FORNECEDOR"] = digitos[eh_pf].map(ids)

    contagens = {"linhas_pf": int(eh_pf.sum()), "pessoas_pf": len(ids)}
    for coluna, padrao in [("FORNECEDOR", PADRAO_CPF), ("DETALHAMENTO", PADRAO_CPF),
                           ("DOCUMENTO", PADRAO_CPF_FORMATADO)]:
        contagens[f"texto_{coluna.lower()}"] = int(out[coluna].str.contains(padrao).sum())
        out[coluna] = out[coluna].str.replace(padrao, "[CPF]", regex=True)
    return out, contagens


def normalizar_nome(nome: str) -> str:
    """Sem acentos, em maiúsculas e com espaços únicos."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.upper().split())


def _como_lista(valor):
    return valor if isinstance(valor, list) else [valor]


def _partido_e_uf_das_listas(listas_api: list[dict]) -> dict[str, dict[str, str | None]]:
    """Partido e UF por nome normalizado; a lista mais recente prevalece quando informa valor."""
    achados: dict[str, dict[str, str | None]] = {}
    for lista in listas_api:
        parlamentares = lista["ListaParlamentarLegislatura"]["Parlamentares"]["Parlamentar"]
        for p in parlamentares:
            ident = p["IdentificacaoParlamentar"]
            mandatos = _como_lista(p.get("Mandatos", {}).get("Mandato", []))
            uf = ident.get("UfParlamentar") or next(
                (m["UfParlamentar"] for m in mandatos if m.get("UfParlamentar")), None)
            atual = achados.setdefault(normalizar_nome(ident["NomeParlamentar"]),
                                       {"partido": None, "uf": None})
            atual["partido"] = ident.get("SiglaPartidoParlamentar") or atual["partido"]
            atual["uf"] = uf or atual["uf"]
    return achados


def montar_senadores(nomes_ceaps: Iterable[str], listas_api: list[dict],
                     manuais: dict[str, dict[str, str]]) -> pd.DataFrame:
    """Tabela SENADOR, partido, uf, regiao, origem; falha se algum nome ficar incompleto."""
    da_api = _partido_e_uf_das_listas(listas_api)
    linhas, incompletos = [], []
    for nome in sorted(set(nomes_ceaps)):
        chave = normalizar_nome(nome)
        if chave in manuais:
            dados, origem = manuais[chave], "manual"
        else:
            dados, origem = da_api.get(chave, {}), "api"
        partido, uf = dados.get("partido"), dados.get("uf")
        if not partido or not uf:
            incompletos.append(nome)
            continue
        linhas.append({"SENADOR": nome, "partido": partido, "uf": uf,
                       "regiao": REGIAO_POR_UF[uf], "origem": origem})
    if incompletos:
        raise ValueError(f"Sem partido ou UF: {', '.join(incompletos)}")
    return pd.DataFrame(linhas, columns=["SENADOR", "partido", "uf", "regiao", "origem"])


def _baixar(url: str, destino: Path, cabecalhos: dict[str, str] | None = None) -> None:
    pedido = urllib.request.Request(url, headers=cabecalhos or {})
    with urllib.request.urlopen(pedido, timeout=120) as resposta:
        destino.write_bytes(resposta.read())


def baixar_brutos() -> None:
    BRUTOS.mkdir(exist_ok=True)
    for ano in ANOS:
        _baixar(URL_CSV.format(ano=ano), BRUTOS / f"despesa_ceaps_{ano}.csv")
    for leg in LEGISLATURAS:
        _baixar(URL_SENADORES.format(leg=leg), BRUTOS / f"senadores_leg{leg}.json",
                {"Accept": "application/json"})


def _gravar_csv(df: pd.DataFrame, caminho: Path) -> None:
    df.to_csv(caminho, sep=";", encoding="utf-8", quoting=csv.QUOTE_ALL, lineterminator="\n",
              index=False, na_rep="")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Gera a cópia congelada dos dados da CEAPS.")
    parser.add_argument("--baixar", action="store_true", help="baixa os arquivos de origem antes")
    args = parser.parse_args(argv)
    if args.baixar:
        baixar_brutos()

    atualizacoes, quadros, hashes = {}, [], {}
    for ano in ANOS:
        caminho = BRUTOS / f"despesa_ceaps_{ano}.csv"
        atualizacoes[str(ano)], df = ler_bruto(caminho)
        quadros.append(df)
        hashes[caminho.name] = hashlib.sha256(caminho.read_bytes()).hexdigest()

    # todos os anos juntos, para o identificador PF ser o mesmo em cada ano
    tudo, contagens = pseudonimizar(pd.concat(quadros, ignore_index=True))

    listas = [json.loads((BRUTOS / f"senadores_leg{leg}.json").read_text(encoding="utf-8"))
              for leg in LEGISLATURAS]
    senadores = montar_senadores(tudo["SENADOR"].dropna().unique(), listas, MANUAIS)

    DADOS.mkdir(exist_ok=True)
    linhas = {}
    for ano in ANOS:
        do_ano = tudo[tudo["ANO"] == str(ano)]
        linhas[str(ano)] = len(do_ano)
        _gravar_csv(do_ano[COLUNAS], DADOS / f"despesa_ceaps_{ano}.csv")
    _gravar_csv(senadores, DADOS / "senadores.csv")

    metadados = {
        "data_obtencao": DATA_OBTENCAO,
        "fontes": {"despesas": URL_CSV, "senadores": URL_SENADORES},
        "ultima_atualizacao_fonte": atualizacoes,
        "linhas": linhas,
        "pseudonimizacao": contagens,
        "sha256_fonte": hashes,
    }
    (DADOS / "metadados.json").write_text(
        json.dumps(metadados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for ano, n in linhas.items():
        print(f"{ano}: {n} linhas")
    print("pseudonimização:", contagens)
    por_origem = senadores["origem"].value_counts()
    print(f"{len(senadores)} senadores ({por_origem.get('api', 0)} api, "
          f"{por_origem.get('manual', 0)} manual)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
