"""Collect current grocery prices for the menu's ingredients and write prices/prices.json.

Runs daily in GitHub Actions (see .github/workflows/prices.yml). Sources:
- Сільпо and Фора: the public catalog APIs behind silpo.ua and fora.ua;
- Ашан, Novus, METRO: the public zakaz.ua catalog API.
For each ingredient it keeps the cheapest matching products per kg and the cheapest packs,
so the app can pick the pack that fits the week's need best.
"""
import json, os, re, subprocess, sys, time, urllib.parse
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = json.load(open(os.path.join(HERE, 'rules.json'), encoding='utf-8'))
PIECE = {'egg': 55, 'kiwi': 75, 'orange': 150, 'mandarin': 70, 'banana': 100}
ZAKAZ = {'auchan': ('Ашан', '48246401'), 'novus': ('Novus', '482010105'), 'metro': ('METRO', '48215610')}
UA = 'Mozilla/5.0 (menu-app price check)'


def get_json(url, lang='uk'):
    for attempt in range(3):
        r = subprocess.run(['curl', '-sfL', '--max-time', '40', '-A', UA, '-H', 'Accept-Language: ' + lang, url],
                           capture_output=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        time.sleep(2 + attempt * 3)
    raise RuntimeError('fetch failed: ' + url)


def matches(key, title):
    t = ' ' + title.lower().replace('’', "'").replace('ʼ', "'") + ' '
    rule = RULES[key]
    if not all(re.search(p, t) for p in rule['need']):
        return False
    if rule.get('anyof') and not any(a in t for a in rule['anyof']):
        return False
    return not any(n in t for n in rule['no'])


SIZE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(кг|kg|г|g|гр|мл|ml|л|l|шт|pcs)\b', re.I)


def grams_from(text, key):
    """Pack size in grams from text such as '500г', '1кг', '0.9л', '10шт'."""
    best = None
    for num, unit in SIZE.findall(text or ''):
        v = float(num.replace(',', '.')); u = unit.lower()
        if u in ('кг', 'kg'): g = v * 1000
        elif u in ('г', 'g', 'гр'): g = v
        elif u in ('л', 'l'): g = v * 920 if key == 'oil' else v * 1000
        elif u in ('мл', 'ml'): g = v * 0.92 if key == 'oil' else v
        elif key in PIECE: g = v * PIECE[key]
        else: continue
        best = g
    return best


def offer(key, title, price, grams, per_kg, url):
    """Normalized offer: pack price p (грн) for g grams, or per-kg price when sold by weight."""
    if per_kg:
        return {'t': title, 'kg': round(price, 2), 'u': url}
    if not grams or grams < 5:
        return None
    return {'t': title, 'p': round(price, 2), 'g': round(grams), 'kg': round(price / grams * 1000, 2), 'u': url}


def queries(key):
    q = RULES[key]['q']
    return q if isinstance(q, list) else [q]


def silpo(key):
    return [o for q in queries(key) for o in silpo_q(key, q)]


def silpo_q(key, query):
    q = urllib.parse.quote(query)
    d = get_json(f'https://sf-ecom-api.silpo.ua/v1/uk/branches/00000000-0000-0000-0000-000000000000/products?search={q}&limit=60&inStock=true')
    out = []
    for it in d.get('items', []):
        t = it.get('title') or ''
        if not matches(key, t) or not it.get('stock', 1):
            continue
        price = it.get('displayPrice') or it.get('price')
        ratio = it.get('displayRatio') or ''
        weighted = bool(it.get('weighted')) or ratio.strip() == 'кг'
        if weighted:
            g = grams_from(ratio, key)
            per = price / g * 1000 if g and g != 1000 else price
            o = offer(key, t, per, None, True, 'https://silpo.ua/product/' + it.get('slug', ''))
        else:
            g = grams_from(ratio, key) if not ratio.strip().endswith('шт') or key in PIECE else None
            g = g or grams_from(t, key)
            o = offer(key, t, price, g, False, 'https://silpo.ua/product/' + it.get('slug', ''))
        if o: out.append(o)
    return out


def fora(key):
    return [o for q in queries(key) for o in fora_q(key, q)]


def fora_q(key, query):
    body = json.dumps({'method': 'GetSimpleCatalogItems', 'data': {'merchantId': 2, 'deliveryType': 2, 'filialId': 3805, 'From': 1,
        'slug': 'all', 'businessId': 1, 'To': 60, 'customFilter': query, 'RangeFilters': {}, 'MultiFilters': {},
        'UniversalFilters': [], 'CategoryFilter': [], 'Promos': []}}, ensure_ascii=False)
    r = subprocess.run(['curl', '-sfL', '--max-time', '40', '-A', UA, '-H', 'Content-Type: application/json', '--data-binary', '@-',
                        'https://api.catalog.ecom.fora.ua/api/2.0/exec/EcomCatalogGlobal'], input=body.encode(), capture_output=True)
    if r.returncode:
        raise RuntimeError('fora fetch failed')
    out = []
    for it in json.loads(r.stdout).get('items', []):
        t = it.get('name') or ''
        if not matches(key, t) or not it.get('price'):
            continue
        url = 'https://fora.ua/product/' + (it.get('slug') or '')
        if it.get('isWeightedProduct') or it.get('unit') == 'кг':
            o = offer(key, t, it['price'], None, True, url)
        else:
            o = offer(key, t, it['price'], grams_from(it.get('unit'), key) or grams_from(t, key), False, url)
        if o: out.append(o)
    return out


def zakaz(key, store):
    return [o for q in queries(key) for o in zakaz_q(key, store, q)]


def zakaz_q(key, store, query):
    q = urllib.parse.quote(query)
    d = get_json(f'https://stores-api.zakaz.ua/stores/{store}/products/search/?q={q}&per_page=60')
    out = []
    for it in d.get('results', []):
        t = it.get('title') or ''
        if not it.get('in_stock') or not matches(key, t):
            continue
        price = it['price'] / 100
        if it.get('unit') == 'kg':
            o = offer(key, t, price, None, True, it.get('web_url'))
        else:
            g = it.get('weight') or (it.get('volume') and it['volume'] * (0.92 if key == 'oil' else 1)) or grams_from(t, key)
            if key in PIECE and grams_from(t, key):
                g = grams_from(t, key)
            if key == 'egg' and 'мінімальн' in t.lower():
                g = PIECE['egg']  # price is per egg; the pack size is only a minimum order
            o = offer(key, t, price, g, False, it.get('web_url'))
        if o: out.append(o)
    return out


def main():
    kyiv = timezone(timedelta(hours=2))
    res = {'updated': datetime.now(kyiv).strftime('%Y-%m-%d %H:%M'), 'stores': {}}
    sources = {'silpo': ('Сільпо', lambda k: silpo(k)), 'fora': ('Фора', lambda k: fora(k))}
    for sid, (name, store) in ZAKAZ.items():
        sources[sid] = (name, lambda k, s=store: zakaz(k, s))
    for sid, (name, fn) in sources.items():
        items, missing = {}, []
        for key in RULES:
            try:
                found = list({(o['t'], o.get('p'), o['kg']): o for o in fn(key)}.values())
                by_kg = sorted(found, key=lambda o: o['kg'])[:4]
                by_pack = sorted((o for o in found if 'p' in o), key=lambda o: o['p'])[:3]
                offers = by_kg + [o for o in by_pack if o not in by_kg]
            except Exception as e:
                print(sid, key, 'ERROR', e, file=sys.stderr); offers = []
            if offers: items[key] = offers
            else: missing.append(key)
            time.sleep(0.3)
        res['stores'][sid] = {'name': name, 'items': items}
        print(f'{name}: {len(items)} of {len(RULES)} found; missing {missing}', file=sys.stderr)
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'prices.json')
    json.dump(res, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main()
