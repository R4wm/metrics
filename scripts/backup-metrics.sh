#!/usr/bin/env bash
# Age and size of the newest nightly backup per service on prsm-be, as node_exporter textfile metrics.
# Runs as prsm every 10 minutes (systemd/prsm-backup-metrics.timer). A folder without a backup reports time 0.
set -euo pipefail
src=${BACKUP_ROOT:-/home/prsm/backups}
out=${BACKUP_METRICS_FILE:-/home/prsm/metrics/kaneo-textfile/backups.prom}
tmp=$(mktemp "$(dirname "$out")/.backups.XXXXXX"); trap 'rm -f "$tmp"' EXIT
times='' sizes=''
for dir in "$src"/*/; do
  svc=$(basename "$dir")
  # predeploy-* files are one-off copies, and .partial files are unfinished.
  newest=$(find "$dir" -maxdepth 1 -type f ! -name 'predeploy-*' ! -name '*.partial' -printf '%T@ %s\n' | sort -rn | head -1)
  read -r t s <<<"${newest:-0 0}"
  times+="prsm_backup_last_timestamp_seconds{service=\"$svc\"} ${t%.*}"$'\n'
  sizes+="prsm_backup_last_size_bytes{service=\"$svc\"} $s"$'\n'
done
{ printf '# TYPE prsm_backup_last_timestamp_seconds gauge\n%s# TYPE prsm_backup_last_size_bytes gauge\n%s' "$times" "$sizes"; } > "$tmp"
chmod 644 "$tmp"; mv "$tmp" "$out"
