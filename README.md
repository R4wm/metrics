# Metrics platform

Docker-managed observability for prsmusa.com's two servers: **prsm-be** (10.0.0.5, every app and this stack) and
**prsm-fe** (10.0.0.6, nginx). Deployment notes below that mention `10.0.0.68`/baser4wm describe the retired home server.

## Components

- **VictoriaMetrics** stores Prometheus-compatible metrics for 90 days.
- **Grafana** provides the private dashboard and alert UI.
- **Alloy** discovers opted-in Docker containers and scrapes their Prometheus metrics.
- **node_exporter** and **cAdvisor** provide host and Docker-container health metrics.
- **OpenTelemetry Collector** accepts OTLP metrics from services connected to the
  shared `metrics_internal` Docker network.
- **vmalert** evaluates alert rules and sends them to Alertmanager. The initial
  receiver intentionally discards notifications until Slack, email, or a webhook
  is configured.

## The home dashboard: PRISM overview

`https://metrics.prsmusa.com/internal/` opens **PRISM overview**, one page for day-to-day use:

| Section | Where it comes from |
| --- | --- |
| Right now: services up or down, alerts, backups | Alloy checks each public address every minute (`central/alloy/config.alloy`, "services"); `scripts/backup-metrics.sh` reports the newest backup per service |
| Visitors and requests: per site, people/bots/scripts, **user agents**, top pages, errors, slow requests | nginx's JSON request log on prsm-fe, stored in **VictoriaLogs** for 30 days (at most 10 GB) |
| Servers | node_exporter on prsm-be; Alloy's built-in exporter on prsm-fe |
| What each service uses | cAdvisor on prsm-be |

- **Change it** in `scripts/build-dashboard.py`, run that, and commit it with the JSON it writes. Edits made in Grafana are lost.
- **Add a service check:** add a `target` block under `prometheus.exporter.blackbox "services"`.
- **The request log** never contains query strings, and share, invitation and reset links are masked. It does contain
  visitors' IP addresses and user agents, so it stays in VictoriaLogs and never becomes a metric label.
- **"People" is a guess.** `kind` comes only from the user agent, and scanners often claim to be browsers.
- **cAdvisor** must be new enough for the installed Docker, or containers lose their names (v0.51 with Docker 29).

### prsm-fe (`edge/prsm-fe/`)

prsm-fe pushes to Alloy on prsm-be over the private network: metrics to `10.0.0.5:9009`, requests to `10.0.0.5:3101`.
Both ports only accept writes. To install or update:

| File | Goes to |
| --- | --- |
| `prsm-request-log.conf` | `/etc/nginx/conf.d/`, then `nginx -t && systemctl reload nginx` |
| `config.alloy` | `/etc/prsm-alloy/config.alloy` |
| `prsm-alloy.service` | `/etc/systemd/system/` |
| Alloy v1.18.0 release binary (check it against `SHA256SUMS`) | `/usr/local/bin/alloy` |

The service runs as `prsm-alloy`, a system user in the `adm` group so it can read the nginx log. The stock logrotate rule
already covers `/var/log/nginx/*.log`.

### Deploy on prsm-be

In `/home/prsm/github/metrics` as `prsm`: check out the commit, run `/home/prsm/metrics/mc up -d`, then
`mc restart vmalert grafana alloy` (rules, dashboards and Alloy's config aren't hot-reloaded). Copy
`systemd/prsm-backup-metrics.*` to `~/.config/systemd/user/` and enable the timer.

## Security model

- Grafana and VictoriaMetrics bind only to `127.0.0.1` on `10.0.0.68`.
- VictoriaMetrics, Alertmanager, exporters, and the Collector have no public
  host ports. Expose Grafana only through the existing reverse-SSH/Nginx route.
- Alloy and cAdvisor mount the Docker socket/read host files to observe the host.
  Treat access to this repository and the Docker host as privileged.

## Deploy on 10.0.0.68

```bash
git clone ssh://git@github.com/R4wm/metrics.git ~/github/metrics
cd ~/github/metrics
cp .env.example .env
# Set GRAFANA_ADMIN_PASSWORD to a strong, unique value.
./scripts/deploy.sh
```

The deploy user must be in the `docker` group or run the script with `sudo`.
After startup, Grafana listens on `127.0.0.1:3000`; VictoriaMetrics listens on
`127.0.0.1:8428`. Configure the existing reverse SSH tunnel/Nginx proxy to
forward only Grafana's loopback port. The reusable systemd template is in
`tunnel/observability-reverse-tunnel.service`; set its destination and remote
port in `/etc/observability/tunnel.env`.

### Dashboard route (metrics.prsmusa.com/internal/)

The deployed dashboard URL is `https://metrics.prsmusa.com/internal/` (moved from
`https://prsmusa.com/metrics/`, which now redirects there keeping the path). Grafana is configured with that URL as
its root and serves the `/internal/` subpath directly. The front door is prsm-fe's `metrics.prsmusa.com` vhost
(infra-docs `deployments/prsm-fe/`); change Grafana's root URL and that vhost together, because Grafana redirects to
its root URL. `metrics.prsmusa.com/network/` is netwatch's page (R4wm/prsm-netwatch), not Grafana. The internal host forwards only `127.0.0.1:3000` to VPS loopback
`127.0.0.1:13000`; VictoriaMetrics remains private.

- Internal tunnel loop: `tunnel/prsmusa-metrics-tunnel`
- Nginx locations: `tunnel/nginx-prsmusa-metrics.conf`
- Tunnel startup follows the existing host convention:
  `@reboot /usr/bin/flock -n /home/baser4wm/.cache/prsmusa-metrics-tunnel.lock /home/baser4wm/bin/prsmusa-metrics-tunnel`

Use a dedicated SSH key constrained on the VPS to
`permitlisten="127.0.0.1:13000"`. Validate Nginx with `nginx -t` before reload.

## Add a Docker service

Expose a Prometheus endpoint and opt the service into scraping:

```yaml
services:
  example-api:
    labels:
      metrics.scrape: "true"
      metrics.port: "8080"
      metrics.path: "/metrics"
      metrics.job: "example_api"
      metrics.service: "example-api"
```

Alloy discovers the container every 30 seconds and adds stable `job`, `service`,
`host`, and Compose-project labels. Never put user IDs, IP addresses, raw URLs,
query strings, email addresses, or secrets in metric labels.

For OTLP metrics, add the service to the external `metrics_internal` network and
send to `http://otel-collector:4318`. Prometheus scraping is the default for
local Docker services.

## Validate

```bash
docker compose ps
curl -fsS http://127.0.0.1:8428/health
curl -fsS 'http://127.0.0.1:8428/api/v1/query?query=up'
```

Grafana provisions **PRISM overview** and **Bible API** dashboards. Alertmanager's `discard` receiver
remains enabled; no external notifications are sent.

Run the checks (rule tests need Docker):

```bash
python3 tests/test-nas-export.py
python3 tests/test-textfile-exporter.py
docker run --rm --entrypoint /bin/promtool -v "$PWD:/work:ro" -w /work \
  prom/prometheus:v3.7.3 test rules tests/nas-rules.yaml tests/services-rules.yaml
```

### NAS storage (LAN `10.0.0.240`)

Two user timers on baser4wm write textfiles in `~/metrics/nas-textfile/`, scraped
by node-exporter. Each script is the **sole writer** of its file and replaces it
atomically (temp name `.<file>.tmp.<pid>`, which the collector ignores).

| File | Script / timer | Cadence | What it measures |
| --- | --- | --- | --- |
| `nas.prom` | `scripts/nas-export-metrics.sh` / `nas-metrics-export` | 1 min | Ping, NFS mount up/writable, mount `df` (client view), and over SSH: RAID state and `df` of the NAS array (`NAS_STORAGE_PATH`) |
| `nas-backup-usage.prom` | `scripts/nas-backup-usage-export.sh` / `nas-backup-usage-export` | 15 min | `du -s -B1` **on the NAS over SSH** for `BACKUP_USAGE_PATHS` |

**Semantics**

- **df vs du:** `prsm_nas_storage_*_bytes` and `prsm_nas_mount_*_bytes` are
  filesystem blocks from the `df` **Used/Avail** columns (the whole filesystem,
  not just backups; the NFS mount may report the same pool as the NAS array).
  `prsm_nas_backup_usage_bytes` is **allocated** disk usage of the backup trees
  (`du -B1`, not apparent size).
- **Failures are gaps, never zeros:** a failed measurement sets that family's
  `*_valid` gauge to 0 and omits its byte lines. Dashboard panels gate on
  `*_valid == 1` and on freshness of `prsm_nas_check_timestamp_seconds` (< 180 s)
  or `prsm_nas_backup_usage_timestamp_seconds` (< 2700 s).
- **Crashes show as staleness:** a killed or timed-out run leaves the previous
  file unchanged; its timestamp stops advancing. The backup script carries the
  last *successful* scan time forward on failure. `NasMetricsStale` and
  `NasBackupUsageStale` alert on age.
- **Bounded runtime:** every NFS call runs under `timeout` (`NAS_NFS_TIMEOUT`,
  default 10 s) and SSH under `NAS_SSH_TIMEOUT` (30 s); the remote `du` is capped
  at 540 s. Units set `TimeoutStartSec` (90 s fast, 660 s backup).
- **RAID:** from `/proc/mdstat`, plus `mdadm --detail` when the monitor user is
  permitted. `3` means the SSH check failed.

**Config** (`~/.config/prsm/nas-alert.env`, shared with
[PRSM nas-alert](https://github.com/R4wm/prsm/blob/main/docs/ops-nas-storage-alerts.md)):
`NAS_HOST`, `NAS_SSH` (e.g. `r4wm@10.0.0.240`; unset disables SSH checks),
`NAS_SSH_IDENTITY` (default `~/.ssh/prsm_nas_monitor`), `LOCAL_MOUNT`,
`NAS_STORAGE_PATH` (default `/mnt/storage`), `BACKUP_USAGE_PATHS`
(whitespace-separated NAS paths), `NAS_DU_SUDO_USER` (optional; run `du` as this
user via `sudo -n -u`), `NAS_METRICS_DIR`.

**NAS account (least privilege).** The monitor key logs in as a dedicated
`prsm-monitor` user on the NAS: no sudo, password locked, key marked `restrict`
(no forwarding or terminal). The backup tree is private to `osticket-backup`
(mode 700), so a single sudoers rule lets the monitor run **only** that exact
`du`, which reports sizes without granting access to backup contents:

```bash
# On the NAS
sudo useradd --system --create-home --shell /bin/sh prsm-monitor && sudo passwd -l prsm-monitor
sudo install -d -m 700 -o prsm-monitor -g prsm-monitor /home/prsm-monitor/.ssh
echo "restrict $(cat prsm_nas_monitor.pub)" | sudo tee /home/prsm-monitor/.ssh/authorized_keys
sudo chown prsm-monitor: /home/prsm-monitor/.ssh/authorized_keys && sudo chmod 600 /home/prsm-monitor/.ssh/authorized_keys
echo 'prsm-monitor ALL=(osticket-backup) NOPASSWD: /usr/bin/du -s -B1 -- /mnt/storage/production-backups/baser4wm' \
  | sudo tee /etc/sudoers.d/prsm-monitor && sudo chmod 440 /etc/sudoers.d/prsm-monitor && sudo visudo -c
```

Matching `nas-alert.env` on baser4wm: `NAS_SSH=prsm-monitor@10.0.0.240`,
`BACKUP_USAGE_PATHS=/mnt/storage/production-backups/baser4wm`,
`NAS_DU_SUDO_USER=osticket-backup`. The sudoers rule must match the exact
`du` arguments, so update both when `BACKUP_USAGE_PATHS` changes.

**Install / update on baser4wm**

```bash
cd ~/github/metrics && git pull
chmod +x scripts/nas-export-metrics.sh scripts/nas-backup-usage-export.sh
mkdir -p ~/metrics/nas-textfile
cp systemd/nas-metrics-export.* systemd/nas-backup-usage-export.* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now nas-metrics-export.timer nas-backup-usage-export.timer
loginctl enable-linger baser4wm   # timers run without a login session
scripts/nas-export-metrics.sh && scripts/nas-backup-usage-export.sh
cat ~/metrics/nas-textfile/*.prom
docker compose up -d node-exporter
docker compose restart vmalert grafana   # rules and dashboards are not hot-reloaded
```

vmalert rules: `central/vmalert/nas.yaml`.
