"""Daily flyer deals for the gym app.

Downloads the real flyer pages of Lidl and Biedronka, asks Gemini to read
the printed prices of the products on our shopping list from the page
images, and writes deals.json. Every deal points to the flyer page it was
read from, so the app can show that page as proof.

Lidl pages also come with the flyer's own text layer; a Lidl price that
does not appear in that text is dropped.

Without GEMINI_API_KEY (or if Gemini refuses) it runs in free mode: deals.json
lists only the flyer pages that show products from our list. Standard library only.
"""
import base64, datetime as dt, html, json, os, re, sys, time, urllib.parse, urllib.request

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'
KEY = os.environ.get('GEMINI_API_KEY', '')
MODEL = os.environ.get('GEMINI_MODEL') or 'gemini-3.5-flash-lite'
TODAY = dt.date.today()

# What we buy (Polish words as printed in flyers) -> Russian label in the app.
ITEMS = {
    'filet z piersi kurczaka': 'курица (филе)', 'filet z udka': 'бёдра', 'udka': 'бёдра',
    'indyk': 'индейка', 'mięso mielone': 'фарш', 'wołow': 'говядина', 'łosoś': 'лосось',
    'tuńczyk': 'тунец', 'jaja': 'яйца', 'twaróg': 'творог', 'skyr': 'скир',
    'serek wiejski': 'зернёный творог', 'jogurt grecki': 'греческий йогурт', 'gouda': 'сыр',
    'banany': 'бананы', 'jabłka': 'яблоки', 'ziemniaki': 'картофель', 'ryż': 'рис',
    'makaron': 'паста', 'tortill': 'тортильи', 'passata': 'пассата', 'warzywa mrożone': 'мороженые овощи',
    'owoce mrożone': 'мороженые ягоды', 'białko': 'протеин', 'kreatyn': 'креатин',
}
KW_RU = {'kurczak': 'курица', 'filet': 'филе', 'udk': 'бёдра', 'indyk': 'индейка', 'mielon': 'фарш', 'wołow': 'говядина',
         'łoso': 'лосось', 'tuńczyk': 'тунец', 'jaj': 'яйца', 'twaróg': 'творог', 'twarog': 'творог', 'skyr': 'скир',
         'wiejski': 'serek wiejski', 'grecki': 'греч. йогурт', 'gouda': 'сыр', 'banan': 'бананы', 'jabłk': 'яблоки',
         'ziemniak': 'картофель', 'ryż': 'рис', 'makaron': 'паста', 'tortill': 'тортильи', 'passat': 'пассата',
         'mrożon': 'заморозка', 'białk': 'белок', 'kreatyn': 'креатин'}
KW = ['kurczak', 'filet', 'udk', 'indyk', 'mielon', 'wołow', 'łoso', 'tuńczyk', 'jaj', 'twaróg', 'twarog',
      'skyr', 'wiejski', 'grecki', 'gouda', 'banan', 'jabłk', 'ziemniak', 'ryż', 'makaron', 'tortill',
      'passat', 'mrożon', 'białk', 'kreatyn']
# Целые слова (с начала слова), чтобы «łoso» не ловилось в «włosom», а «jaj» — в «zajazd»
KW_RE = {k: re.compile(r'(?<![a-ząćęłńóśźż])' + re.escape(k), re.I) for k in KW}
KW_RE['jaj'] = re.compile(r'(?<![a-ząćęłńóśźż])jaj(a|ka|ko|ek|kami)?\b(?! ?\w*\s?(gotowan))', re.I)
NONFOOD = re.compile(r'(obr\./min|akumulator|ładowark|przewod|wyświetlacz|zasilacz|prostownica|suszark|odkurzacz|termorobot|frytkownic|blender|ekspres|czajnik|toster|patelni|garnk|naczyni|garnek)', re.I)
WATT = re.compile(r'\b\d+\s?W\b')


def food_hits(text):
    low = text.lower()
    if NONFOOD.search(low) or WATT.search(text):
        return []
    return sorted({KW_RU[k] for k in KW if KW_RE[k].search(low)})


def get(url, binary=False, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'pl-PL,pl;q=0.9'})
            with urllib.request.urlopen(req, timeout=40) as r:
                b = r.read()
                return b if binary else b.decode('utf-8', 'ignore')
        except Exception as e:  # noqa: BLE001
            print('  retry', i + 1, url[:90], e, file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None


# ---------------- Lidl ----------------
def lidl_pages():
    s = get('https://www.lidl.pl/c/nasze-gazetki/s10008614') or ''
    ids = sorted(set(re.findall(r'/l/pl/gazetki/([a-z0-9\-]+)/ar/0', s)))
    print('Lidl flyers:', ids)
    out = []
    for fid in ids:
        if any(x in fid for x in ('zabawek', 'alkohol', 'wina', 'moda', 'parkside', 'katalog')):
            continue
        j = get(f'https://endpoints.leaflets.schwarz/v4/flyer?flyer_identifier={fid}&region_id=0&region_code=0')
        if not j:
            continue
        try:
            f = json.loads(j)['flyer']
        except Exception:  # noqa: BLE001
            continue
        start = f.get('offerStartDate') or f.get('startDate')
        end = f.get('offerEndDate') or f.get('endDate')
        try:
            if end and dt.date.fromisoformat(end) < TODAY:
                continue
            if start and dt.date.fromisoformat(start) > TODAY + dt.timedelta(days=4):
                continue
        except ValueError:
            pass
        base = f.get('flyerUrlAbsolute') or f'https://www.lidl.pl/l/pl/gazetki/{fid}/ar/0'
        for p in f.get('pages', []):
            text = (p.get('keyWords') or '') + ' ' + (p.get('altText') or '')
            hits = food_hits(text)
            if not hits:
                continue
            out.append({'store': 'Lidl', 'flyer': f"Lidl {f.get('title', '')}".strip(), 'page': p['number'], 'hits': hits,
                        'img': p.get('image'), 'zoom': p.get('zoom') or p.get('image'),
                        'link': base.split('?')[0].replace('/ar/0', f"/ar/{p['number']}"),
                        'text': text, 'valid': f'{fmt(start)}–{fmt(end)}'})
    return out


# ---------------- Biedronka ----------------
BIEDRONKA_SKIP = ('dania-gotowe', 'home', 'zabaw', 'hity-i-inspiracje', 'good-to-go', 'upominki', 'kosmetyk', 'przemysl', 'dada', 'alko')


def biedronka_pages():
    seeds = ['https://www.biedronka.pl/pl/gazetki', 'https://www.biedronka.pl/pl/w-tym-tygodniu']
    links = set()
    for u in seeds:
        s = get(u) or ''
        links |= set(re.findall(r'(?:https://www\.biedronka\.pl)?/pl/press,id,[a-z0-9]+,title,[a-z0-9\-]+', s))
    for u in ['https://www.biedronka.pl/pl/mieso-ryby', 'https://www.biedronka.pl/pl/owoce-warzywa']:
        try:
            req = urllib.request.Request(u, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                links.add(r.geturl())
        except Exception:  # noqa: BLE001
            pass
    urls = {(l if l.startswith('http') else 'https://www.biedronka.pl' + l).split('#')[0] for l in links}
    # keep only the newest flyer of each family ("...-od-07-12" is replaced by "...-od-10-12")
    newest = {}
    for u in urls:
        slug = u.rsplit('title,', 1)[-1]
        m = re.match(r'(.*?)-?(?:od-)?(\d{1,2})-(\d{2})$', slug)
        fam, key = (m.group(1), (int(m.group(3)), int(m.group(2)))) if m else (slug, (0, 0))
        if fam not in newest or key > newest[fam][0]:
            newest[fam] = (key, u)
    out = []
    for url in sorted(u for _, u in newest.values()):
        slug = url.rsplit('title,', 1)[-1]
        if any(x in slug for x in BIEDRONKA_SKIP):
            continue
        s = get(url) or ''
        title = html.unescape(re.search(r'<title>(.*?)</title>', s, re.S).group(1)).split(' - ')[0].strip() if '<title>' in s else slug
        gal = re.search(r'galleryLeaflet\.init\("([0-9a-f\-]{36})"\)', s)
        if gal:  # new viewer: JSON API with one image per page
            j = get(f'https://leaflet-api.prod.biedronka.cloud/api/leaflets/{gal.group(1)}?ctx=web')
            try:
                imgs = [(int(x['page']) + 1, x['image']) for x in json.loads(j)['images_mobile'] if x.get('image')]
            except Exception:  # noqa: BLE001
                imgs = []
            print('Biedronka flyer:', slug, len(imgs), 'pages')
            big = 'codziennie' in slug
            if big and '-l-' in slug:
                continue  # regional twin of the "-p-" flyer
            hits = ['мясо'] if 'mieso' in slug else ['молочка'] if 'nabia' in slug else ['овощи/фрукты'] if 'owoce' in slug else []
            for n, img in imgs[:14 if big else 70]:
                out.append({'store': 'Biedronka', 'flyer': title, 'page': n, 'img': img, 'zoom': img, 'hits': hits,
                            'link': f'{url}#page={n}', 'text': None, 'valid': ''})
            continue
        doc = re.search(r'startDocument\s*=\s*"([^"]+)"', s)
        sub = re.search(r'subfolder\s*=\s*"([^"]+)"', s)
        if not doc or not sub:
            continue
        doc, sub = doc.group(1), sub.group(1)
        meta = get(f'https://www.biedronka.pl/flexpaper/view?format=json&subfolder={sub}&page=1&doc={doc}')
        try:
            n = int(json.loads(meta)[0]['pages'])
        except Exception:  # noqa: BLE001
            n = 0
        print('Biedronka flyer:', slug, n, 'pages')
        for i in range(1, min(n, 40) + 1):
            img = f'https://www.biedronka.pl/flexpaper/view?format=jpg&subfolder={sub}&doc={doc}&page={i}'
            out.append({'store': 'Biedronka', 'flyer': title, 'page': i, 'img': img, 'zoom': img, 'hits': [],
                        'link': f'{url}#page={i}', 'text': None, 'valid': ''})
    return out


def fmt(d):
    try:
        return dt.date.fromisoformat(d).strftime('%d.%m')
    except Exception:  # noqa: BLE001
        return d or ''


# ---------------- Gemini ----------------
PROMPT = f"""Ты читаешь страницы польской газетки супермаркета (изображения). Сегодня {TODAY.isoformat()}.
Найди на этих страницах ТОЛЬКО продукты из списка: {', '.join(ITEMS)}.
Для каждого найденного продукта перепиши то, что НАПЕЧАТАНО на странице, ничего не додумывая:
- page: номер изображения по порядку (1 = первое изображение в этом запросе)
- product: название как в газетке
- item: что это по-русски из списка: {', '.join(sorted(set(ITEMS.values())))}
- price: акционная цена числом (12.99). Если цена «за 1 szt. przy zakupie 2» и т.п. — пиши цену за штуку и укажи условие.
- unit: за что цена, как напечатано ("kg", "1 kg", "500 g", "szt.", "opak. 400 g")
- regular: старая/зачёркнутая цена, если напечатана, иначе null
- condition: условия как напечатаны по-русски (купон в приложении Lidl Plus / Moja Biedronka, «при покупке 2 шт», «с картой»), иначе ""
- valid: даты действия, если напечатаны на странице рядом с ценой или в шапке, иначе ""
Если цифры плохо видно — НЕ включай этот продукт. Не включай похожие продукты не из списка (колбасы, наггетсы, готовые блюда, сладкое).
Ответ: JSON {{"deals":[...]}}."""


class GeminiUnavailable(Exception):
    pass


def gemini(images):
    parts = [{'text': PROMPT}]
    for b in images:
        parts.append({'inline_data': {'mime_type': 'image/jpeg', 'data': base64.b64encode(b).decode()}})
    body = {'contents': [{'role': 'user', 'parts': parts}],
            'generationConfig': {'temperature': 0, 'responseMimeType': 'application/json'}}
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent'
    for i in range(4):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', 'x-goog-api-key': KEY})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                j = json.loads(r.read())
            txt = ''.join(p.get('text', '') for p in j['candidates'][0]['content']['parts'])
            return json.loads(txt).get('deals', [])
        except urllib.error.HTTPError as e:
            msg = e.read()[:400]
            print('  gemini HTTP', e.code, msg, file=sys.stderr)
            if e.code in (400, 401, 403, 404):  # key/model/billing problem: retrying won't help
                raise GeminiUnavailable(f'{e.code}: {msg!r}')
            if e.code in (429, 500, 503):
                time.sleep(30 * (i + 1))
                continue
            return []
        except Exception as e:  # noqa: BLE001
            print('  gemini error', e, file=sys.stderr)
            time.sleep(10)
    return []


def price_in_text(price, text):
    """Lidl flyer text writes 12.99 as '1299' (sometimes '12,99')."""
    cents = f'{round(price * 100):d}'
    t = re.sub(r'\s', '', text)
    return cents in t or f'{price:.2f}'.replace('.', ',') in t


def read_with_ai(pages):
    deals, checked = [], 0
    for i in range(0, len(pages), 8):
        batch = pages[i:i + 8]
        imgs, ok = [], []
        for p in batch:
            b = get(p['img'], binary=True)
            if b:
                imgs.append(b)
                ok.append(p)
        if not imgs:
            continue
        checked += len(ok)
        for d in gemini(imgs):
            try:
                pg = ok[int(d.get('page', 0)) - 1]
                price = float(str(d.get('price')).replace(',', '.'))
            except Exception:  # noqa: BLE001
                continue
            if price <= 0:
                continue
            verified = None
            if pg['text']:
                verified = price_in_text(price, pg['text'])
                if not verified:
                    print('  drop (not in flyer text):', pg['store'], d.get('product'), price)
                    continue
            reg = d.get('regular')
            try:
                reg = float(str(reg).replace(',', '.')) if reg not in (None, '', 'null') else None
            except ValueError:
                reg = None
            deals.append({'store': pg['store'], 'product': str(d.get('product', ''))[:80], 'item': str(d.get('item', ''))[:30],
                          'price': price, 'unit': str(d.get('unit', ''))[:30], 'regular': reg,
                          'off': round((1 - price / reg) * 100) if reg and reg > price else 0,
                          'condition': str(d.get('condition', ''))[:120], 'valid': str(d.get('valid') or pg['valid'])[:40],
                          'flyer': pg['flyer'], 'page': pg['page'], 'img': pg['img'], 'zoom': pg['zoom'], 'url': pg['link'],
                          'verified': verified})
        time.sleep(7)  # stay under the rate limit
    seen, uniq = set(), []
    for d in sorted(deals, key=lambda d: (-d['off'], d['price'])):
        k = (d['store'], d['product'].lower(), d['price'])
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq, checked


def main():
    pages = lidl_pages() + biedronka_pages()
    print('Flyer pages with our products:', len(pages))
    deals, checked, mode = [], 0, 'pages'
    if KEY:
        try:
            deals, checked = read_with_ai(pages)
            mode = 'ai'
        except GeminiUnavailable as e:
            print('Gemini unavailable, free mode only:', e)
    out = {'date': TODAY.isoformat(), 'generated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'),
           'mode': mode, 'pages_checked': checked or len(pages),
           'pages': [{k: p[k] for k in ('store', 'flyer', 'page', 'img', 'zoom', 'link', 'valid', 'hits')} for p in pages],
           'deals': deals}
    with open('deals.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('Mode:', mode, '| pages:', len(pages), '| deals:', len(deals))


if __name__ == '__main__':
    main()
