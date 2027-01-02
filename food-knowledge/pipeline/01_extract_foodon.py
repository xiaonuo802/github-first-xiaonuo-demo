"""Step 1: Extract FOODON classes from foodon-base.owl (RDF/XML) into JSONL.

Only named rdfs:subClassOf parents and English labels / synonyms / definitions
are kept. OWL restrictions and anonymous nodes are intentionally skipped:
this is the standard *classification skeleton*, not a reasoner.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(os.environ.get('FOODON_OWL', ROOT / 'data' / 'raw' / 'foodon' / 'foodon-base.owl'))
OUT = ROOT / 'ontology' / 'foodon_classes.jsonl'

RDF = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'
RDFS = 'http://www.w3.org/2000/01/rdf-schema#'
OWL = 'http://www.w3.org/2002/07/owl#'
OBO = 'http://purl.obolibrary.org/obo/'
OBOINOWL = 'http://www.geneontology.org/formats/oboInOwl#'
IAO_DEF = OBO + 'IAO_0000115'

SYN_TAGS = {
    f'{{{OBOINOWL}}}hasExactSynonym',
    f'{{{OBOINOWL}}}hasSynonym',
    f'{{{OBOINOWL}}}hasBroadSynonym',
    f'{{{OBOINOWL}}}hasNarrowSynonym',
    f'{{{OBOINOWL}}}hasRelatedSynonym',
}


def local_id(uri: str) -> str:
    return uri.rsplit('/', 1)[-1]


def parse() -> list[dict]:
    records: list[dict] = []
    count_all = 0
    for event, elem in etree.iterparse(str(SRC), events=('end',), tag=f'{{{OWL}}}Class'):
        count_all += 1
        about = elem.get(f'{{{RDF}}}about', '')
        if '/FOODON_' not in about:
            elem.clear()
            continue
        fid = local_id(about)
        label = ''
        definition = ''
        parents: list[str] = []
        synonyms: list[str] = []
        for child in elem:
            tag = child.tag
            if tag == f'{{{RDFS}}}label' and (child.get('{http://www.w3.org/XML/1998/namespace}lang') in (None, 'en')):
                label = (child.text or '').strip()
            elif tag == IAO_DEF:
                definition = (child.text or '').strip()
            elif tag == f'{{{RDFS}}}subClassOf':
                res = child.get(f'{{{RDF}}}resource', '')
                if res:
                    parents.append(local_id(res))
            elif tag in SYN_TAGS:
                syn = (child.text or '').strip()
                if syn and syn not in synonyms:
                    synonyms.append(syn)
        if label:
            records.append({
                'foodon_id': fid,
                'label': label,
                'definition': definition[:1000],
                'parents': parents,
                'synonyms': synonyms,
                'iri': about,
            })
        elem.clear()
    print(f'PARSED_CLASSES={count_all} FOODON_WITH_LABEL={len(records)}')
    return records


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    recs = parse()
    with OUT.open('w', encoding='utf-8') as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'WROTE={OUT} BYTES={OUT.stat().st_size}')


if __name__ == '__main__':
    main()
