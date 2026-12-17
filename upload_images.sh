#!/bin/bash
# Lädt die Web-Fassungen (make_image_derivatives.py) in den R2-Bucket.
#
# Einmalig einrichten (Schlüssel aus Cloudflare: R2 > Manage API tokens,
# Berechtigung "Object Read & Write" nur für den Bucket schnitzler-mikrofilme):
#   brew install rclone
#   rclone config create r2 s3 provider=Cloudflare \
#     access_key_id=<ACCESS_KEY_ID> secret_access_key=<SECRET_ACCESS_KEY> \
#     endpoint=https://<ACCOUNT_ID>.r2.cloudflarestorage.com acl=private
# Die Schlüssel landen in ~/.config/rclone/rclone.conf, nicht im Repo.
#
# Aufruf: ./upload_images.sh [--dry-run]
# Bereits hochgeladene, unveränderte Dateien werden übersprungen.

set -euo pipefail

REMOTE="${RCLONE_REMOTE:-r2}"
BUCKET="${R2_BUCKET:-schnitzler-mikrofilme}"
IMAGES_DIR="${IMAGES_DIR:-/Volumes/LaCie/schnitzler-mikrofilme-images_web}"
EXTRA_ARGS="${*}"

for sub in view thumb; do
  rclone copy "${IMAGES_DIR}/${sub}" "${REMOTE}:${BUCKET}/${sub}" \
    --exclude "._*" --exclude ".DS_Store" --exclude "*.tmp" \
    --transfers 32 --checkers 32 --s3-no-check-bucket \
    --header-upload "Cache-Control: public, max-age=2592000" \
    --header-upload "Content-Type: image/jpeg" \
    --progress ${EXTRA_ARGS}
done
