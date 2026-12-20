#!/usr/bin/env python3
"""Build the public site from the files in this repository.

    python3 tools/build.py _site

Pages CMS edits content/works/*.json (one file per work) and uploads images to assets/works.
This script copies the site to the output folder and regenerates everything that comes from
that content: assets/works-data.js, assets/works-content.js, the work colours, a square cover for
works that have no CD cover yet, one page per work at /<slug>/, and sitemap.xml.
GitHub Actions runs it on every push (.github/workflows/deploy.yml). Needs Python 3 and Pillow.
"""
import os, sys, json, re, html, shutil, datetime, glob
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_TOP = {'.git', '.github', 'content', 'tools', '_site', '.pages.yml', 'README.md', '.gitignore', '要刪除的檔案.txt'}
JUNK = {'.DS_Store', 'Thumbs.db'}


def rel(p):
    return (p or '').lstrip('/')


def load_works():
    works = []
    for f in glob.glob(os.path.join(ROOT, 'content', 'works', '*.json')):
        e = json.load(open(f, encoding='utf-8'))
        e['slug'] = (e.get('slug') or os.path.splitext(os.path.basename(f))[0]).strip()
        if e.get('hidden'):
            continue
        works.append(e)
    works.sort(key=lambda e: (e.get('order') if isinstance(e.get('order'), (int, float)) else 999, e.get('title', '')))
    return works


def size_of(out, p):
    try:
        with Image.open(os.path.join(out, rel(p))) as im:
            return im.size
    except Exception:
        return None


def shrink_images(out, edge=2000):
    """Uploads straight from a camera or Photoshop can be 5 MB; the published copy is cut to 2000 px on the long side.
    Only the published copy changes, the original in the repository stays as uploaded."""
    for root, _, names in os.walk(os.path.join(out, 'assets', 'works')):
        for n in names:
            if not n.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                continue
            p = os.path.join(root, n)
            try:
                with Image.open(p) as im:
                    if max(im.size) <= edge:
                        continue
                    im.thumbnail((edge, edge), Image.LANCZOS)
                    fmt = {'.png': 'PNG', '.webp': 'WEBP'}.get(os.path.splitext(n)[1].lower(), 'JPEG')
                    if fmt == 'JPEG':
                        im = im.convert('RGB')
                    im.save(p, fmt, **({'quality': 85, 'optimize': True} if fmt == 'JPEG' else {}))
                    print('resized', os.path.relpath(p, out))
            except Exception as e:
                print('could not resize', n, e)


def to_site(out, works):
    data, content = [], {}
    for e in works:
        blocks = []
        for b in e.get('blocks') or []:
            b = {k: v for k, v in b.items() if v not in (None, '') or k == 't'}
            for k in ('src', 'poster'):
                if isinstance(b.get(k), str):
                    b[k] = rel(b[k])
            if b.get('t') in ('img', 'video', 'kv') and not (b.get('w') and b.get('h')):
                wh = size_of(out, b.get('poster') if b.get('t') == 'video' else b.get('src'))
                if wh:
                    b['w'], b['h'] = wh
            for q in b.get('pages') or []:
                if isinstance(q, dict) and isinstance(q.get('src'), str):
                    q['src'] = rel(q['src'])
                    if not (q.get('w') and q.get('h')):
                        wh = size_of(out, q['src'])
                        if wh:
                            q['w'], q['h'] = wh
            blocks.append(b)
        content[e['slug']] = blocks
        w = {'slug': e['slug'], 'title': e.get('title', e['slug']), 'context': e.get('context', ''),
             'tags': e.get('tags') or [], 'summary': e.get('summary', ''), 'source': e.get('source', ''),
             'vimeo': e.get('vimeo') or [], 'links': e.get('links') or [],
             'nimg': e.get('nimg') or sum(1 for b in blocks if b.get('t') == 'img')}
        if e.get('year'):
            w['year'] = str(e['year'])
        if e.get('gallery'):
            w['gallery'] = [{'src': rel(g.get('src')), 'cap': g.get('cap', '')} for g in e['gallery']]
        if e.get('credits'):
            w['credits'] = [[c.get('role', ''), c.get('name', '')] for c in e['credits']]
        data.append(w)
    js = lambda name, v: 'window.%s=%s;\n' % (name, json.dumps(v, ensure_ascii=False))
    open(os.path.join(out, 'assets/works-data.js'), 'w', encoding='utf-8').write(js('WORKS_DATA', data))
    open(os.path.join(out, 'assets/works-content.js'), 'w', encoding='utf-8').write(js('WORKS_CONTENT', content))
    # colour of the side strip / page transition
    p = os.path.join(out, 'assets/obi-colors.json')
    obi = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    for e in works:
        c = (e.get('color') or '').strip()
        if re.fullmatch(r'#[0-9a-fA-F]{6}', c):
            obi.setdefault(e['slug'], {})['bg'] = c
        elif e['slug'] not in obi:
            obi[e['slug']] = {'bg': '#111111'}
    json.dump(obi, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    # square cover for a work that has no CD cover yet (the CD case version is made by hand later)
    for e in works:
        dst = os.path.join(out, 'assets/cd5', e['slug'] + '.webp')
        if os.path.exists(dst):
            continue
        srcs = [e.get('cover')] + [b.get('src') for b in content[e['slug']] if b.get('t') == 'img']
        src = next((rel(s) for s in srcs if s and os.path.exists(os.path.join(out, rel(s)))), None)
        if not src:
            print('no cover image for', e['slug'])
            continue
        with Image.open(os.path.join(out, src)) as im:
            im = im.convert('RGB'); sq = min(im.size); x, y = (im.width - sq) // 2, (im.height - sq) // 2
            im = im.crop((x, y, x + sq, y + sq))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            im.resize((1000, 1000), Image.LANCZOS).save(dst, 'WEBP', quality=86)
            im.resize((400, 400), Image.LANCZOS).save(dst.replace('.webp', '-sm.webp'), 'WEBP', quality=84)
        print('square cover made for', e['slug'])
    # plain list of works for visitors without JavaScript, on the home page
    p = os.path.join(out, 'index.html')
    s = open(p, encoding='utf-8').read()
    li = ''.join('<li><a href="%s/">%s</a></li>' % (html.escape(e['slug'], quote=True), html.escape(e.get('title', ''))) for e in works)
    s = re.sub(r'(<noscript>.*?<ul>).*?(</ul>)', lambda m: m.group(1) + li + m.group(2), s, count=1, flags=re.S)
    open(p, 'w', encoding='utf-8').write(s)
    return data, content


# ---- one indexable URL per page (SEO, v75) ----
# The site runs inside the index.html shell, and its pages used to live behind #/work.html#Slug, which search
# engines read as one page. Here every work (and play / about) gets a copy of the built shell at its own path,
# /<Slug>/index.html, with that page's title, description, Open Graph, canonical and JSON-LD, plus a plain
# <noscript> version of the content. Slugs are the old Cargo paths, so ryanhsieh.xyz/KlassiC keeps working.
SITE = 'https://ryanhsieh.xyz/'
PERSON = {'@type': 'Person', 'name': 'Ryan Hsieh', 'alternateName': '謝東霖', 'url': SITE}


def _meta(page, name):
    m = re.search(r'<meta (?:name|property)="%s" content="([^"]*)"' % re.escape(name), page)
    return html.unescape(m.group(1)) if m else ''


def _shell_for(shell, title, desc, path, image, ld, body, og_type='website'):
    e = lambda v: html.escape(v, quote=True)
    url = SITE + path
    s = shell
    s, n = re.subn(r'(<meta charset="[^"]*">)', r'\1\n<base href="../">', s, count=1)
    if not n:
        sys.exit('shell has no charset meta')
    s = re.sub(r'<title>.*?</title>', lambda m: '<title>%s</title>' % e(title), s, count=1, flags=re.S)
    reps = {'description': desc, 'og:title': title, 'og:description': desc, 'og:url': url, 'og:image': image,
            'og:type': og_type}
    for k, v in reps.items():
        s, n = re.subn(r'(<meta (?:name|property)="%s" content=")[^"]*(")' % re.escape(k),
                       lambda m: m.group(1) + e(v) + m.group(2), s, count=1)
        if not n:
            sys.exit(f'shell has no {k} meta')
    s = re.sub(r'<meta property="og:image:(?:width|height)" content="[^"]*">', '', s)
    s = re.sub(r'(<link rel="canonical" href=")[^"]*(")', lambda m: m.group(1) + url + m.group(2), s, count=1)
    s = re.sub(r'<script type="application/ld\+json">.*?</script>',
               lambda m: '<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False),
               s, count=1, flags=re.S)
    s = re.sub(r'<noscript>.*?</noscript>', lambda m: '<noscript>%s</noscript>' % body, s, count=1, flags=re.S)
    return s


def _work_body(w, blocks, prev, nxt):
    e = html.escape
    out = ['<main style="padding:24px;max-width:760px;font:16px/1.6 system-ui,sans-serif">',
           '<p><a href="./">Ryan Hsieh 謝東霖</a></p>', '<h1>%s</h1>' % e(w['title'])]
    if w.get('context'):
        out.append('<p>%s · %s</p>' % (e(w['context']), e(' / '.join(w.get('tags', [])))))
    if w.get('summary'):
        out.append('<p>%s</p>' % e(w['summary']))
    n, sec, vids = 0, '', set()
    for b in blocks:
        t = b.get('t')
        if t == 'sec' and b.get('text'):
            sec = b['text']
            out.append('<h2>%s</h2>' % e(sec))
        elif t == 'h' and b.get('text'):
            out.append('<h3>%s</h3>' % e(b['text'].lstrip('→')))
        elif t == 'p' and b.get('text'):
            out.append('<p>%s</p>' % e(b['text']).replace('\n', '<br>'))
        elif t == 'img' and b.get('src'):
            n += 1
            alt = b.get('alt') or '%s — %s%d' % (w['title'], sec + ' ' if sec else '', n)
            out.append('<img src="%s" alt="%s" width="%s" height="%s" loading="lazy" style="max-width:100%%;height:auto">'
                       % (e(b['src']), e(alt, quote=True), b.get('w', ''), b.get('h', '')))
        elif t == 'vimeo' and b.get('id'):
            vids.add(b['id'])
            out.append('<p><a href="https://vimeo.com/%s">%s</a></p>' % (e(b['id']), e(b.get('title') or 'Video')))
        elif t == 'link' and b.get('href'):
            out.append('<p><a href="%s">%s</a></p>' % (e(b['href']), e(b.get('text', '').lstrip('→'))))
    for v in w.get('vimeo', []):
        if v.rstrip('/').split('/')[-1] not in vids:
            out.append('<p><a href="%s">Video: %s</a></p>' % (e(v), e(w['title'])))
    for c in w.get('credits', []):
        out.append('<p>%s: %s</p>' % (e(c[0]), e(c[1])))
    out.append('<p><a href="%s/">← %s</a> · <a href="%s/">%s →</a></p>' % (prev['slug'], e(prev['title']), nxt['slug'], e(nxt['title'])))
    out.append('</main>')
    return ''.join(out)


def _cover(w, out):
    for rel in ('assets/works/%s/01.jpg' % w['slug'], 'assets/cd5/%s.webp' % w['slug']):
        if os.path.exists(os.path.join(out, rel)):
            return SITE + rel
    return SITE + 'assets/og.jpg'


def make_paths(out, works, content):
    shell = open(os.path.join(out, 'index.html'), encoding='utf-8').read()
    paths = ['']
    for i, w in enumerate(works):
        slug = w['slug']
        desc = (w.get('summary') or w['title'])[:160]
        title = '%s — Ryan Hsieh' % w['title']
        img = _cover(w, out)
        ld = {'@context': 'https://schema.org', '@type': 'CreativeWork', 'name': w['title'], 'description': desc,
              'url': SITE + slug + '/', 'image': img, 'creator': PERSON, 'keywords': ', '.join(w.get('tags', []))}
        body = _work_body(w, content.get(slug, []), works[i - 1], works[(i + 1) % len(works)])
        page = _shell_for(shell, title, desc, slug + '/', img, ld, body, 'article')
        os.makedirs(os.path.join(out, slug), exist_ok=True)
        open(os.path.join(out, slug, 'index.html'), 'w', encoding='utf-8').write(page)
        paths.append(slug + '/')
    for name in ('play', 'about'):
        src = open(os.path.join(out, name + '.html'), encoding='utf-8').read()
        title = html.unescape(re.search(r'<title>(.*?)</title>', src, re.S).group(1))
        desc = _meta(src, 'description')
        m = re.search(r'<main\b.*?</main>', src, re.S)
        body = '<p><a href="./">Ryan Hsieh 謝東霖</a></p>' + (re.sub(r'<script\b.*?</script>', '', m.group(0), flags=re.S) if m else '<h1>%s</h1><p>%s</p>' % (html.escape(title), html.escape(desc)))
        ld = {'@context': 'https://schema.org', '@type': 'ProfilePage' if name == 'about' else 'CollectionPage',
              'name': title, 'description': desc, 'url': SITE + name + '/', 'mainEntity' if name == 'about' else 'author': PERSON}
        page = _shell_for(shell, title, desc, name + '/', _meta(src, 'og:image') or SITE + 'assets/og.jpg', ld, body)
        os.makedirs(os.path.join(out, name), exist_ok=True)
        open(os.path.join(out, name, 'index.html'), 'w', encoding='utf-8').write(page)
        paths.append(name + '/')
    today = datetime.date.today().isoformat()
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += ['  <url><loc>%s%s</loc><lastmod>%s</lastmod></url>' % (SITE, p, today) for p in paths]
    sm.append('</urlset>')
    open(os.path.join(out, 'sitemap.xml'), 'w', encoding='utf-8').write('\n'.join(sm) + '\n')
    print('pages with their own URL:', len(paths))


def main(out):
    out = os.path.abspath(out)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    for n in os.listdir(ROOT):
        if n in SKIP_TOP:
            continue
        s, d = os.path.join(ROOT, n), os.path.join(out, n)
        if n in JUNK:
            continue
        if os.path.isdir(s):
            shutil.copytree(s, d, ignore=shutil.ignore_patterns(*JUNK))
        else:
            shutil.copy2(s, d)
    works = load_works()
    if not works:
        sys.exit('no works in content/works')
    shrink_images(out)
    data, content = to_site(out, works)
    make_paths(out, data, content)
    print('built', out, 'with', len(works), 'works')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
