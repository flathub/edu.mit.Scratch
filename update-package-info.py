#!/usr/bin/env python3

from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import time
import urllib.request

def download_package_files(repo, at, target_dir):
    target_dir.mkdir(parents=True, exist_ok=True)

    for filename in 'package-lock.json', 'package.json':
        print(f'Downloading {repo}/{filename}...')
        url = f'https://github.com/scratchfoundation/{repo}/raw/{at}/{filename}'

        with urllib.request.urlopen(url) as src:
            with open(target_dir / filename, 'wb') as dst:
                shutil.copyfileobj(src, dst)

def collect_assets(output, library):
    for item in library:
        md5 = item.get('md5') or item.get('baseLayerMD5') or item.get('md5ext')
        assert md5, item
        output.add(md5)

def fix_generated_sources(path):
    with open(path) as fp:
        sources = json.load(fp)

    ssh_prefix = 'git+ssh://git@github.com/'
    fixed = 0
    for source in sources:
        # Flathub's builders have no SSH keys, so fetch GitHub git sources over HTTPS.
        if source.get('type') == 'git' and source['url'].startswith(ssh_prefix):
            url = 'https://github.com/' + source['url'][len(ssh_prefix):]
            print(f'Rewriting {source["url"]} -> {url}')
            source['url'] = url
            fixed += 1

        # The generated patch scripts point npm at git+file:/run/build/..., which
        # git treats as an SSH host named "file"; use git+file:///run/build/...
        elif source.get('type') == 'script':
            commands = [c.replace('git+file:\\(', 'git+file://\\(') for c in source['commands']]
            if commands != source['commands']:
                print(f'Rewriting git+file: URLs in {source["dest-filename"]}')
                source['commands'] = commands
                fixed += 1

    if fixed:
        with open(path, 'w') as fp:
            json.dump(sources, fp, indent=4)

    print(f'Fixed {fixed} source(s) in {path}.')

if '--fix-sources' in sys.argv[1:]:
    fix_generated_sources('generated-sources.json')
    sys.exit(0)

LIBRARY_NAMES = [
    'backdrops',
    'costumes',
    'sounds',
    'sprites',
]

# XXX: Don't necessarily want to depend on a yaml parser
with open('edu.mit.Scratch.yaml') as fp:
    for line in fp:
        if 'https://github.com/scratchfoundation/scratch-desktop.git' in line:
            for line2 in fp:
                if 'tag' in line2:
                    desktop_tag = line2.split(':')[1].strip()
            break

print('scratch-desktop:', desktop_tag)

desktop_dir = Path('scratch-desktop')
download_package_files('scratch-desktop', desktop_tag, desktop_dir)

with open(desktop_dir / 'package-lock.json') as fp:
    package_lock = json.load(fp)

# scratch-gui is a prebuilt npm package; its media libraries are JSON files inside the tarball.
gui_url = package_lock['packages']['node_modules/@scratch/scratch-gui']['resolved']
print(f'Downloading {gui_url}...')
with urllib.request.urlopen(gui_url) as fp:
    gui_tarball = tarfile.open(fileobj=io.BytesIO(fp.read()), mode='r:gz')

print('Reading assets...')

assets = set()

for name in LIBRARY_NAMES:
    print(f'Library {name}')
    library = json.load(gui_tarball.extractfile(f'package/src/lib/libraries/{name}.json'))

    if name == 'sprites':
        for item in library:
            for nested in 'costumes', 'sounds':
                if nested in item:
                    collect_assets(assets, item[nested])
    else:
        collect_assets(assets, library)

ASSET_URL = 'https://cdn.assets.scratch.mit.edu/internalapi/asset/{}/get/'

# Reuse the checksums already computed for assets that did not change.
known_sha256 = {}
if os.path.exists('asset-sources.json'):
    with open('asset-sources.json') as fp:
        for source in json.load(fp):
            if 'sha256' in source:
                known_sha256[source['dest-filename']] = source['sha256']

def asset_sha256(asset):
    if asset in known_sha256:
        return known_sha256[asset]

    for attempt in range(5):
        try:
            with urllib.request.urlopen(ASSET_URL.format(asset)) as fp:
                data = fp.read()
            break
        except urllib.error.URLError:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)

    # The CDN names assets by their MD5, which is all it provides to check them.
    md5 = os.path.splitext(asset)[0]
    if hashlib.md5(data).hexdigest() != md5:
        raise ValueError(f'{asset}: MD5 mismatch')

    return hashlib.sha256(data).hexdigest()

assets = sorted(assets)
print(f'Computing SHA-256 of {len(assets)} assets...')
with ThreadPoolExecutor(max_workers=4) as executor:
    checksums = list(executor.map(asset_sha256, assets))

sources = []
for asset, sha256 in zip(assets, checksums):
    sources.append({
        'type': 'file',
        'url': ASSET_URL.format(asset),
        'sha256': sha256,
        'dest': 'static/fetched',
        'dest-filename': asset,
    })

with open('asset-sources.json', 'w') as fp:
    json.dump(sources, fp, indent=4)

print('Wrote asset-sources.json.')
