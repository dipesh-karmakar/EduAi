#!/bin/bash
set -eu

patch_marker=/app/build/.pablo-custom-start-patch
patch_fingerprint=$(sha256sum "$0" | cut -d ' ' -f 1)

if [ -f "$patch_marker" ] && [ "$(cat "$patch_marker")" = "$patch_fingerprint" ]; then
    exec bash start.sh
fi

env_file=/app/backend/open_webui/env.py

if grep -Fq "    WEBUI_NAME += ' (Open WebUI)'" "$env_file"; then
    sed -i "/^if WEBUI_NAME != 'Open WebUI':$/,+1d" "$env_file"
elif grep -Fq "WEBUI_NAME += ' (Open WebUI)'" "$env_file"; then
    echo "Unexpected WEBUI_NAME suffix implementation in $env_file" >&2
    exit 1
fi

nodes_dir=/app/build/_app/immutable/nodes
logo_bundle=$(
    {
        grep -rl --include='*.js' -F 'id="logo" crossorigin="anonymous" src="/static/favicon.png"' "$nodes_dir" || true
        grep -rl --include='*.js' -F 'id="logo" crossorigin="anonymous" src="/static/pablo-logo.png"' "$nodes_dir" || true
    } | sort -u
)

if [ -z "$logo_bundle" ] || [ "$(printf '%s\n' "$logo_bundle" | wc -l)" -ne 1 ]; then
    echo "Could not find the expected auth logo element in $nodes_dir" >&2
    exit 1
fi

python3 - "$logo_bundle" <<'PY'
import re
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
content = bundle.read_text()
pattern = re.compile(
    r'<img id="logo" crossorigin="anonymous"(?: src="/static/(?:favicon|pablo-logo)\.png")? class="[^"]*" alt=""'
)
matches = list(pattern.finditer(content))

if len(matches) != 1:
    raise SystemExit("Could not find the expected login logo source")

tag = matches[0].group()
tag = re.sub(r' src="/static/(?:favicon|pablo-logo)\.png"', '', tag)
tag = tag.replace(
    '<img id="logo" crossorigin="anonymous"',
    '<img id="logo" crossorigin="anonymous" src="/static/pablo-logo.png"',
)
tag = re.sub(r'class="[^"]*"', 'class="w-32 h-auto"', tag)
content = content[:matches[0].start()] + tag + content[matches[0].end():]

favicon_binding = 'G(Z,"src",`${ie}/static/favicon.png`)'
wordmark_binding = 'G(Z,"src",`${ie}/static/pablo-logo.png`)'
if content.count(favicon_binding) == 1:
    content = content.replace(favicon_binding, wordmark_binding, 1)
elif content.count(wordmark_binding) != 1:
    raise SystemExit("Could not find the expected sign-in logo source binding")

bundle.write_text(content)
PY

if ! grep -R -q -F '.w-72{width:' /app/build/_app/immutable/assets; then
    echo "Could not find the 288px width utility in the frontend CSS" >&2
    exit 1
fi

chunks_dir=/app/build/_app/immutable/chunks
title_bundle=$(grep -rl --include='*.js' -F 'text-2xl @sm:text-2xl line-clamp-1 flex items-center' "$chunks_dir" || true)

if [ -z "$title_bundle" ] || [ "$(printf '%s\n' "$title_bundle" | wc -l)" -ne 1 ]; then
    echo "Could not find the expected chat placeholder bundle in $chunks_dir" >&2
    exit 1
fi

python3 - "$title_bundle" <<'PY'
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
content = bundle.read_text()
model_name_binding = 'T(yr,e(Qe))'
product_name = 'T(yr,"Project Assistant")'
previous_product_name = 'T(yr,"Automotive Project Assistant")'

if content.count(model_name_binding) == 1:
    bundle.write_text(content.replace(model_name_binding, product_name, 1))
elif content.count(previous_product_name) == 1:
    bundle.write_text(content.replace(previous_product_name, product_name, 1))
elif product_name not in content:
    raise SystemExit("Could not find the expected model heading text binding")
PY

response_name_binding='v(X,e(Te)?ia(e(Te),r().language):e(n).modelName||e(n).model)'
response_product_binding='v(X,"Project Assistant")'
previous_response_product_binding='v(X,"Automotive Project Assistant")'
response_bundle=$(
    {
        grep -rl --include='*.js' -F "$response_name_binding" "$chunks_dir" || true
        grep -rl --include='*.js' -F "$response_product_binding" "$chunks_dir" || true
        grep -rl --include='*.js' -F "$previous_response_product_binding" "$chunks_dir" || true
    } | sort -u
)

if [ -z "$response_bundle" ] || [ "$(printf '%s\n' "$response_bundle" | wc -l)" -ne 1 ]; then
    echo "Could not find the expected response model-name binding in $chunks_dir" >&2
    exit 1
fi

python3 - "$response_bundle" <<'PY'
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
content = bundle.read_text()
model_name_binding = 'v(X,e(Te)?ia(e(Te),r().language):e(n).modelName||e(n).model)'
product_name = 'v(X,"Project Assistant")'
previous_product_name = 'v(X,"Automotive Project Assistant")'

if content.count(model_name_binding) == 1:
    bundle.write_text(content.replace(model_name_binding, product_name, 1))
elif content.count(previous_product_name) == 1:
    bundle.write_text(content.replace(previous_product_name, product_name, 1))
elif product_name not in content:
    raise SystemExit("Could not find the expected response model-name binding")
PY

python3 - "$chunks_dir" "$patch_fingerprint" <<'PY'
import json
import os
import re
import sys
from pathlib import Path

chunks_dir = Path(sys.argv[1])
patch_fingerprint = sys.argv[2]
model_name = 'e?.name??t?.name??e?.id'
name_call = f'c({model_name},n?.i18n,i,"name")'
old = 'return ' + name_call
labels = {
    'tutor-class-1-3': 'Stage-1-3',
    'tutor-class-4-5': 'Stage-4-5',
    'tutor-class-6-8': 'Stage-6-8',
    'tutor-class-9-12': 'Stage-9-12',
    'tutor-undergraduate': 'Stage-13-15',
    'tutor-postgraduate': 'Stage-15-20',
}
previous_labels = {
    'tutor-class-1-3': 'Stage-1-3',
    'tutor-class-4-5': 'Stage-4-5',
    'tutor-class-6-8': 'Stage-6-8',
    'tutor-class-9-12': 'Stage-9-12',
    'tutor-undergraduate': 'Undergraduate - Stage-13-15',
    'tutor-postgraduate': 'Postgraduate - Stage-15-20',
}
replacement = (
    'return c((' + json.dumps(labels) + '[' + model_name + ']??' + model_name
    + '),n?.i18n,i,"name")'
)
previous_replacement = (
    'return c((' + json.dumps(previous_labels) + '[' + model_name + ']??' + model_name
    + '),n?.i18n,i,"name")'
)
legacy_pattern = re.compile(
    r'return e\?\.id\?\.startsWith\("tutor-"\)\?\(.*?\):' + re.escape(name_call)
)
original_matches = []
legacy_matches = []
previous_matches = []
current_matches = []

for bundle in chunks_dir.glob('*.js'):
    content = bundle.read_text()
    if old in content:
        original_matches.append((bundle, content))
    elif legacy_pattern.search(content):
        legacy_matches.append((bundle, content))
    elif previous_replacement in content:
        previous_matches.append((bundle, content))
    elif replacement in content:
        current_matches.append(bundle)

if (
    len(original_matches) == 1
    and original_matches[0][1].count(old) == 1
    and not legacy_matches
    and not current_matches
):
    bundle, content = original_matches[0]
    bundle.write_text(content.replace(old, replacement, 1))
elif not original_matches and len(legacy_matches) == 1 and not current_matches:
    bundle, content = legacy_matches[0]
    content, match_count = legacy_pattern.subn(replacement, content, count=1)
    if match_count != 1:
        raise SystemExit('Could not update the existing model display-name formatter')
    bundle.write_text(content)
elif (
    not original_matches
    and not legacy_matches
    and len(previous_matches) == 1
    and not current_matches
):
    bundle, content = previous_matches[0]
    bundle.write_text(content.replace(previous_replacement, replacement, 1))
elif (
    original_matches
    or legacy_matches
    or previous_matches
    or len(current_matches) != 1
):
    raise SystemExit('Could not uniquely find the model display-name formatter')

selector_marker = 'model-option-${we()??""}'
selector_candidates = []
for bundle in chunks_dir.glob('*.js'):
    content = bundle.read_text()
    if selector_marker in content:
        selector_candidates.append((bundle, content))

if len(selector_candidates) != 1:
    raise SystemExit('Could not uniquely find the model selector component')

selector_bundle, selector_content = selector_candidates[0]
labels_json = json.dumps(labels)
previous_labels_json = json.dumps(previous_labels)
old_selector_label = 's().label'
new_selector_label = f'({labels_json}[s().label]??s().label)'
previous_selector_label = f'({previous_labels_json}[s().label]??s().label)'
old_selected_label = 'modelName:e(fe)'
new_selected_label = f'modelName:({labels_json}[e(fe)]??e(fe))'
previous_selected_label = f'modelName:({previous_labels_json}[e(fe)]??e(fe))'
old_visible_selected_label = 'U(Aa,e(fe))'
new_visible_selected_label = f'U(Aa,({labels_json}[e(fe)]??e(fe)))'
previous_visible_selected_label = f'U(Aa,({previous_labels_json}[e(fe)]??e(fe)))'

if (
    selector_content.count(new_selector_label) == 4
    and selector_content.count(new_selected_label) == 1
):
    if (
        selector_content.count(new_visible_selected_label) == 1
        and old_visible_selected_label not in selector_content
    ):
        pass
    elif (
        selector_content.count(old_visible_selected_label) == 1
        and new_visible_selected_label not in selector_content
    ):
        selector_content = selector_content.replace(
            old_visible_selected_label, new_visible_selected_label, 1
        )
        selector_bundle.write_text(selector_content)
    else:
        raise SystemExit('Could not uniquely update the selected model display label')
elif (
    selector_content.count(previous_selector_label) == 4
    and selector_content.count(previous_selected_label) == 1
    and selector_content.count(previous_visible_selected_label) == 1
    and new_selector_label not in selector_content
    and new_selected_label not in selector_content
):
    selector_content = selector_content.replace(previous_selector_label, new_selector_label)
    selector_content = selector_content.replace(
        previous_selected_label, new_selected_label, 1
    )
    selector_content = selector_content.replace(
        previous_visible_selected_label, new_visible_selected_label, 1
    )
    selector_bundle.write_text(selector_content)
elif (
    selector_content.count(old_selector_label) == 4
    and selector_content.count(old_selected_label) == 1
    and new_selector_label not in selector_content
    and new_selected_label not in selector_content
    and selector_content.count(old_visible_selected_label) == 1
):
    selector_content = selector_content.replace(old_selector_label, new_selector_label)
    selector_content = selector_content.replace(old_selected_label, new_selected_label, 1)
    selector_content = selector_content.replace(
        old_visible_selected_label, new_visible_selected_label, 1
    )
    selector_bundle.write_text(selector_content)
else:
    raise SystemExit('Could not uniquely update the model selector display labels')

query = f'?project-assistant-ui={patch_fingerprint}'

def version_reference(content, reference):
    pattern = re.compile(
        r'(["\'])' + re.escape(reference) + r'(?:\?[^"\']*)?\1'
    )
    return pattern.subn(
        lambda match: match.group(1) + reference + query + match.group(1),
        content,
    )

immutable_dir = chunks_dir.parent
entry_dir = immutable_dir / 'entry'
entry_bundles = list(entry_dir.glob('app.*.js'))
if len(entry_bundles) != 1:
    raise SystemExit('Could not uniquely find the frontend app entry bundle')

entry_bundle = entry_bundles[0]
entry_content = entry_bundle.read_text()
importing_bundles = []

for bundle in immutable_dir.rglob('*.js'):
    if bundle == selector_bundle:
        continue
    reference = Path(os.path.relpath(selector_bundle, bundle.parent)).as_posix()
    references = [reference]
    if not reference.startswith('.'):
        references.append('./' + reference)
    content = bundle.read_text()
    for reference in references:
        reference_pattern = re.compile(
            r'(["\'])' + re.escape(reference) + r'(?:\?[^"\']*)?\1'
        )
        if reference_pattern.search(content):
            importing_bundles.append((bundle, reference))

if not importing_bundles:
    raise SystemExit('Could not find frontend imports for the model selector')

for bundle, reference in importing_bundles:
    content = bundle.read_text()
    content, reference_count = version_reference(content, reference)
    if reference_count == 0:
        raise SystemExit(f'Could not version the model selector import in {bundle.name}')

    if bundle != entry_bundle:
        bundle.write_text(content)
        entry_reference = Path(os.path.relpath(bundle, entry_dir)).as_posix()
        entry_content, entry_reference_count = version_reference(
            entry_content, entry_reference
        )
        if entry_reference_count == 0:
            raise SystemExit(f'Could not version the app dependency for {bundle.name}')
    else:
        entry_content = content

index_html = Path('/app/build/index.html')
html = index_html.read_text()
entry_reference = f'/_app/immutable/entry/{entry_bundle.name}'
html, entry_reference_count = version_reference(html, entry_reference)
if entry_reference_count == 0:
    raise SystemExit('Could not version the frontend app entry URL')
index_html.write_text(html)
entry_bundle.write_text(entry_content)

PY

python3 - "$nodes_dir" <<'PY'
import sys
from pathlib import Path

nodes_dir = Path(sys.argv[1])
old = 'opacity-35">Open WebUI</div> <h1'
new = 'opacity-35">Project Assistant</div> <h1'
previous = 'opacity-35">Automotive Project Assistant</div> <h1'
matches = []
patched_matches = []
previous_matches = []

for bundle in nodes_dir.glob('*.js'):
    content = bundle.read_text()
    if old in content:
        matches.append((bundle, content))
    elif new in content:
        patched_matches.append(bundle)
    elif previous in content:
        previous_matches.append((bundle, content))

if len(matches) == 1 and matches[0][1].count(old) == 1:
    bundle, content = matches[0]
    bundle.write_text(content.replace(old, new, 1))
elif not matches and len(previous_matches) == 1:
    bundle, content = previous_matches[0]
    bundle.write_text(content.replace(previous, new, 1))
elif matches or len(patched_matches) != 1:
    raise SystemExit('Could not uniquely find the welcome-page product label')

PY

python3 - "$nodes_dir" <<'PY'
import sys
from pathlib import Path

nodes_dir = Path(sys.argv[1])
old = (
    'Run AI on your own terms. Connect any model, extend with code, and protect what matters '
    'without compromise. Your models, your data, your machine, wherever you open it.'
)
new = (
    'Run AI on your own terms and protect what matters without compromise. Local models, your '
    'data, your machine, wherever you open it.'
)
old_matches = []
new_matches = []

for bundle in nodes_dir.glob('*.js'):
    content = bundle.read_text()
    if old in content:
        old_matches.append((bundle, content))
    elif new in content:
        new_matches.append(bundle)

if len(old_matches) == 1 and old_matches[0][1].count(old) == 1:
    bundle, content = old_matches[0]
    bundle.write_text(content.replace(old, new, 1))
elif old_matches or len(new_matches) != 1:
    raise SystemExit('Could not uniquely find the welcome-page description')

PY

python3 - "$nodes_dir" <<'PY'
import sys
from pathlib import Path

nodes_dir = Path(sys.argv[1])
old = (
    '<a class="inline-flex items-center text-sm text-white/60 transition hover:text-white" '
    'href="https://docs.openwebui.com/" target="_blank" rel="noopener noreferrer">'
)
new = (
    '<a class="hidden" href="https://docs.openwebui.com/" target="_blank" '
    'rel="noopener noreferrer">'
)
old_matches = []
new_matches = []

for bundle in nodes_dir.glob('*.js'):
    content = bundle.read_text()
    if old in content:
        old_matches.append((bundle, content))
    elif new in content:
        new_matches.append(bundle)

if len(old_matches) == 1 and old_matches[0][1].count(old) == 1:
    bundle, content = old_matches[0]
    bundle.write_text(content.replace(old, new, 1))
elif old_matches or len(new_matches) != 1:
    raise SystemExit('Could not uniquely find the welcome-page documentation link')

PY

assets_dir=/app/build/_app/immutable/assets
python3 - "$assets_dir" "$patch_fingerprint" <<'PY'
import re
import sys
from pathlib import Path

assets_dir = Path(sys.argv[1])
patch_fingerprint = sys.argv[2]
marker = '/* project-assistant-theme */'
theme_css = '''
/* project-assistant-theme */
html.dark,
html.dark body {
  background-color: #0f172a !important;
}

:root {
  --color-gray-50: #f8fafc;
  --color-gray-100: #f1f5f9;
  --color-gray-200: #e2e8f0;
  --color-gray-300: #cbd5e1;
  --color-gray-400: #94a3b8;
  --color-gray-500: #64748b;
  --color-gray-600: #475569;
  --color-gray-700: #334155;
  --color-gray-800: #1e293b;
  --color-gray-850: #172033;
  --color-gray-900: #0f172a;
  --color-gray-950: #020617;
  --color-blue-50: #eff6ff;
  --color-blue-100: #dbeafe;
  --color-blue-200: #bfdbfe;
  --color-blue-300: #93c5fd;
  --color-blue-400: #60a5fa;
  --color-blue-500: #3b6ea5;
  --color-blue-600: #315d8a;
  --color-blue-700: #284b70;
  --color-blue-800: #1e3a5f;
  --color-blue-900: #172f4a;
  --color-blue-950: #0d1b2a;
  --color-slate-300: #cbd5e1;
  --color-slate-500: #64748b;
  --radius-xs: 0.125rem;
  --radius-sm: 0.25rem;
  --radius-md: 0.375rem;
  --radius-lg: 0.5rem;
  --radius-xl: 0.625rem;
  --radius-2xl: 0.75rem;
  --radius-3xl: 1rem;
  --radius-4xl: 1.25rem;
}

div.relative.h-screen:has(> video.absolute.inset-0.object-cover) {
  background-color: #0f172a !important;
  color: #f8fafc !important;
}

div.relative.h-screen:has(> video.absolute.inset-0.object-cover) > video,
div.relative.h-screen:has(> video.absolute.inset-0.object-cover) > div.absolute.inset-0 {
  display: none !important;
}

div.relative.h-screen:has(> video.absolute.inset-0.object-cover) h1 {
  color: #f8fafc !important;
}

div.relative.h-screen:has(> video.absolute.inset-0.object-cover) p {
  color: #cbd5e1 !important;
}

div.relative.h-screen:has(> video.absolute.inset-0.object-cover) button {
  border: 1px solid #284b70 !important;
  border-radius: 0.5rem !important;
  background-color: #315d8a !important;
  color: #ffffff !important;
}

div.w-full.h-dvh.text-white.relative {
  background-color: #0f172a !important;
  color: #f8fafc !important;
}

html.dark div.w-full.h-dvh.text-white.relative > div.w-full.h-full.absolute.top-0.left-0 {
  background-color: #0f172a !important;
}

div.w-full.h-dvh.text-white.relative form button[type="submit"] {
  border: 1px solid #284b70 !important;
  border-radius: 0.5rem !important;
  background-color: #315d8a !important;
  color: #ffffff !important;
}

div.w-full.h-dvh.text-white.relative input::placeholder {
  color: #94a3b8 !important;
  opacity: 1;
}
'''
root_selector = '@layer theme{:root,:host{'
bundles = []

for bundle in assets_dir.glob('*.css'):
    content = bundle.read_text()
    if root_selector in content:
        bundles.append((bundle, content))

if len(bundles) != 1:
    raise SystemExit('Could not uniquely find the global theme stylesheet')

bundle, content = bundles[0]
if content.count(marker) > 1:
    raise SystemExit('Found multiple project-assistant theme blocks')
if marker in content:
    content = content[:content.index(marker)]
bundle.write_text(content + theme_css)

index_html = Path('/app/build/index.html')
html = index_html.read_text()
stylesheet_reference = re.compile(
    r'href="/_app/immutable/assets/' + re.escape(bundle.name) + r'(?:\?[^"]*)?"'
)
versioned_reference = (
    f'href="/_app/immutable/assets/{bundle.name}?project-assistant-theme={patch_fingerprint}"'
)
html, reference_count = stylesheet_reference.subn(versioned_reference, html)

if reference_count != 1:
    raise SystemExit('Could not uniquely version the global theme stylesheet URL')

index_html.write_text(html)

PY

printf '%s\n' "$patch_fingerprint" > "$patch_marker"

exec bash start.sh
