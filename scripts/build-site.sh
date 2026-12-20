#!/usr/bin/env bash
# Vercel build: the site plus each app's published files. Review texts and labels stay in the repo only.
set -euo pipefail
rm -rf dist && mkdir -p dist
cp -r site/. dist/
URL="${SITE_URL:-}"
if [ -z "$URL" ] && [ -n "${VERCEL_PROJECT_PRODUCTION_URL:-}" ]; then URL="https://${VERCEL_PROJECT_PRODUCTION_URL}"; fi
sed -i "s#__SITE_URL__#${URL}#g" dist/index.html
for dir in data/*/; do
  app=$(basename "$dir")
  mkdir -p "dist/data/$app"
  for f in latest.json status.json brief.pdf; do
    if [ -f "$dir$f" ]; then cp "$dir$f" "dist/data/$app/"; fi
  done
done
cp data/compare.json dist/data/ 2>/dev/null || echo "No comparison yet"
echo "Built site for: $(ls dist/data)"
