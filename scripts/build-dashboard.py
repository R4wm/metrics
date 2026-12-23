#!/usr/bin/env python3
"""Write central/grafana/dashboards/platform-overview.json, the home dashboard. Edit here, run, commit both."""
import json
from pathlib import Path

VM = {"type": "prometheus", "uid": "victoriametrics"}
VL = {"type": "victoriametrics-logs-datasource", "uid": "requests"}
OUT = Path(__file__).resolve().parents[1] / "central/grafana/dashboards/platform-overview.json"
# Requests, honouring the pickers at the top. Uptime checks and Grafana's own refreshes are left out.
REQ = '{job="nginx"} kind:!in(monitor,dashboard) site:~"$site" kind:~"$kind"'
panels, y = [], 0


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in steps]}


def add(kind, title, targets, x, w, h, ds=VM, unit=None, desc=None, thr=None, options=None, defaults=None,
        transformations=None, overrides=None):
    d = dict(defaults or {})
    if unit:
        d["unit"] = unit
    if thr:
        d["thresholds"] = thr
    p = {"id": len(panels) + 1, "type": kind, "title": title, "datasource": ds,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "fieldConfig": {"defaults": d, "overrides": overrides or []},
         "options": options or {}, "targets": targets}
    if desc:
        p["description"] = desc
    if transformations:
        p["transformations"] = transformations
    if defaults is BARS:
        p["maxDataPoints"] = 60
    panels.append(p)


def row(title):
    global y
    panels.append({"id": len(panels) + 1, "type": "row", "title": title, "collapsed": False, "panels": [],
                   "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}})
    y += 1


def prom(expr, legend="", ref="A", table=False):
    t = {"refId": ref, "expr": expr, "legendFormat": legend or "__auto", "datasource": VM}
    if table:
        t.update(instant=True, range=False, format="table")
    return t


def logs(expr, legend="", ref="A", kind="stats"):
    return {"refId": ref, "expr": expr, "legendFormat": legend, "queryType": kind, "datasource": VL}


def names(mapping, hide=()):
    return {"id": "organize", "options": {"renameByName": mapping, "excludeByName": {k: True for k in ("Time", "__name__", *hide)},
                                          "indexByName": {k: i for i, k in enumerate(mapping)}}}


def cell(name, **props):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": k, "value": v} for k, v in props.items()]}


LINES = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi", "sort": "desc"}}
AREA = {"custom": {"fillOpacity": 12, "lineWidth": 2, "showPoints": "never", "spanNulls": False}, "min": 0}
BARS = {"custom": {"drawStyle": "bars", "fillOpacity": 70, "lineWidth": 0, "stacking": {"mode": "normal"}}, "min": 0}
BIG = {"colorMode": "background", "graphMode": "none", "reduceOptions": {"calcs": ["lastNotNull"]}, "textMode": "value"}
GAUGE = {"displayMode": "basic", "orientation": "horizontal", "reduceOptions": {"calcs": ["lastNotNull"]}, "valueMode": "text"}
LOAD = thresholds(("green", None), ("orange", 75), ("red", 90))

row("Right now")
add("stat", "Services down", [prom('count(probe_success{job="service_check"} == 0) or vector(0)')], 0, 4, 4,
    thr=thresholds(("green", None), ("red", 1)), options=BIG)
add("stat", "Alerts firing", [prom('count(ALERTS{alertstate="firing"}) or vector(0)')], 4, 4, 4,
    thr=thresholds(("green", None), ("orange", 1)), options=BIG)
add("stat", "Requests", [logs(REQ + " | stats count() requests")], 8, 4, 4, ds=VL, unit="short",
    options={**BIG, "colorMode": "none"}, desc="In the time range picked at the top right.")
add("stat", "Visitors in a browser", [logs(REQ + " kind:=browser | stats count_uniq(ip) visitors")], 12, 4, 4, ds=VL,
    unit="short", options={**BIG, "colorMode": "none"},
    desc="Different addresses whose user agent looks like a browser. Scanners that pretend to be browsers are counted too.")
add("stat", "Server errors (5xx)", [logs(REQ + " status:~\"^5\" | stats count() errors")], 16, 4, 4, ds=VL, unit="short",
    thr=thresholds(("green", None), ("orange", 1), ("red", 20)), options=BIG)
add("stat", "Oldest backup", [prom("max(time() - (prsm_backup_last_timestamp_seconds > 0))")], 20, 4, 4, unit="s",
    thr=thresholds(("green", None), ("red", 100000)), options=BIG, defaults={"noValue": "none"})
y += 4
UPDOWN = [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "Up", "color": "green"}}}]
add("table", "Services", [
    prom('max by(service) (probe_success{job="service_check"})', ref="A", table=True),
    prom('100 * avg by(service) (avg_over_time(probe_success{job="service_check"}[$__range]))', ref="B", table=True),
    prom('max by(service) (avg_over_time(probe_duration_seconds{job="service_check"}[15m]))', ref="C", table=True),
    prom('min by(service) (probe_ssl_earliest_cert_expiry{job="service_check"} - time()) / 86400', ref="D", table=True)],
    0, 14, 12, desc="Each address is checked every minute.",
    transformations=[{"id": "merge", "options": {}}, names({"service": "Service", "Value #A": "Status",
                     "Value #B": "Uptime", "Value #C": "Response time", "Value #D": "Certificate days left"})],
    overrides=[cell("Status", mappings=UPDOWN, **{"custom.cellOptions": {"type": "color-background"}, "custom.width": 90}),
               cell("Uptime", unit="percent", decimals=2), cell("Response time", unit="s", decimals=2),
               cell("Certificate days left", decimals=0)])
add("table", "Alerts firing", [prom('ALERTS{alertstate="firing"}', table=True)], 14, 10, 5,
    transformations=[names({"alertname": "Alert", "service": "Service", "host": "Server", "severity": "Severity"},
                           hide=("Value", "alertstate", "alertgroup", "job", "instance"))])
y += 5
add("table", "Backups", [prom("time() - (prsm_backup_last_timestamp_seconds > 0) or prsm_backup_last_timestamp_seconds == 0",
                              ref="A", table=True), prom("prsm_backup_last_size_bytes", ref="B", table=True)], 14, 10, 7,
    transformations=[names({}, hide=("host", "instance", "job")), {"id": "merge", "options": {}},
                     names({"service": "Backup of", "Value #A": "Age", "Value #B": "Size of newest file"})],
    overrides=[cell("Age", unit="s", mappings=[{"type": "value", "options": {"0": {"text": "NONE", "color": "red"}}}],
                    thresholds=thresholds(("green", None), ("red", 100000)),
                    **{"custom.cellOptions": {"type": "color-text"}}),
               cell("Size of newest file", unit="bytes")])
y += 7

row("Visitors and requests (pick a site or kind at the top)")
add("timeseries", "Requests by site", [logs(REQ + " | stats by (site) count() requests", "{{site}}", kind="statsRange")],
    0, 12, 8, ds=VL, options=LINES, defaults=BARS)
add("timeseries", "People, bots and scripts", [logs(REQ + " | stats by (kind) count() requests", "{{kind}}", kind="statsRange")],
    12, 12, 8, ds=VL, options=LINES, defaults=BARS,
    desc="Judged by the user agent each request claims. Scanners can pretend to be browsers.")
y += 8
STATS = lambda q: [logs(REQ + " " + q)]
LONG = {"id": "labelsToFields", "options": {"mode": "columns"}}


def top(title, by, x, w, h, labels, flt="", extra="", extra_names=None, desc=None, overrides=None):
    add("table", title, STATS(f"{flt} | stats by ({by}) count() requests{extra} | sort by (requests desc) | limit 50"),
        x, w, h, ds=VL, desc=desc, overrides=overrides,
        transformations=[LONG, {"id": "merge", "options": {}},
                         names({**labels, "requests": "Requests", "Value": "Requests", **(extra_names or {})})])


top("User agents", "ua_name, kind, ua", 0, 24, 10, {"ua_name": "Name", "kind": "Kind", "ua": "Full user agent"},
    desc="Exactly what each visitor's software calls itself.",
    overrides=[cell("Name", **{"custom.width": 200}), cell("Kind", **{"custom.width": 90}),
               cell("Requests", **{"custom.width": 100})])
y += 10
ASSET = '-path:~"^/(assets|media)/"'
top("Top pages", "site, path", 0, 12, 9, {"site": "Site", "path": "Page"}, flt=ASSET + " status:~\"^[23]\"")
top("Problem requests (4xx and 5xx)", "status, site, path", 12, 12, 9,
    {"status": "Status", "site": "Site", "path": "Page"}, flt="status:~\"^[45]\"",
    desc="Mostly scanners looking for files like /.env. A 5xx means one of your services failed.")
y += 9
top("Busiest addresses", "ip, country, ua_name", 0, 12, 9, {"ip": "Address", "country": "Country", "ua_name": "Name"})
add("timeseries", "Slowest 5% of requests start at", [logs(REQ + " | stats by (site) quantile(0.95, secs) p95", "{{site}}", kind="statsRange")],
    12, 12, 9, ds=VL, unit="s", options=LINES, defaults=AREA, desc="95th percentile response time, as nginx saw it.")
y += 9
add("logs", "Latest requests", [logs(REQ, kind="instant")], 0, 24, 9, ds=VL,
    options={"showTime": True, "wrapLogMessage": False, "enableLogDetails": True, "sortOrder": "Descending"},
    desc="Click a line to see everything recorded, including the user agent.")
y += 9

row("Servers")
FS = 'fstype!~"tmpfs|overlay|squashfs|efivarfs|vfat",mountpoint="/"'
CPU = '100 * (1 - avg by(host) (rate(node_cpu_seconds_total{mode="idle"}[5m])))'
MEM = "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"
for i, (t, e) in enumerate([("CPU used", CPU), ("Memory used", MEM),
                            ("Disk used", "100 * (1 - node_filesystem_avail_bytes{%s} / node_filesystem_size_bytes{%s})" % (FS, FS))]):
    add("bargauge", t, [prom(e, "{{host}}")], i * 8, 8, 4, unit="percent", thr=LOAD, options=GAUGE,
        defaults={"min": 0, "max": 100, "decimals": 0})
y += 4
add("timeseries", "CPU", [prom(CPU, "{{host}}")], 0, 8, 7, unit="percent", options=LINES, defaults={**AREA, "max": 100})
add("timeseries", "Memory", [prom(MEM, "{{host}}")], 8, 8, 7, unit="percent", options=LINES, defaults={**AREA, "max": 100})
NET = 'device!~"lo|veth.*|br-.*|docker.*"'
add("timeseries", "Network", [prom("sum by(host) (rate(node_network_receive_bytes_total{%s}[5m]))" % NET, "{{host}} in"),
                              prom("sum by(host) (rate(node_network_transmit_bytes_total{%s}[5m]))" % NET, "{{host}} out", "B")],
    16, 8, 7, unit="Bps", options=LINES, defaults=AREA)
y += 7

row("What each service uses (prsm-be containers)")
C = 'name!=""'
add("table", "Containers", [
    prom("sum by(name) (rate(container_cpu_usage_seconds_total{%s}[5m])) * 100" % C, ref="A", table=True),
    prom("sum by(name) (container_memory_working_set_bytes{%s})" % C, ref="B", table=True),
    prom("max by(name) (time() - container_start_time_seconds{%s})" % C, ref="C", table=True)], 0, 12, 10,
    desc="CPU is a share of one core. prsm-be has 8 cores and 16 GB of memory.",
    options={"sortBy": [{"displayName": "Memory", "desc": True}]},
    transformations=[{"id": "merge", "options": {}},
                     names({"name": "Container", "Value #A": "CPU", "Value #B": "Memory", "Value #C": "Running for"})],
    overrides=[cell("CPU", unit="percent", decimals=1), cell("Memory", unit="bytes"), cell("Running for", unit="s")])
add("timeseries", "Memory by container (largest 8)", [prom("topk(8, sum by(name) (container_memory_working_set_bytes{%s}))" % C, "{{name}}")],
    12, 12, 5, unit="bytes", options=LINES, defaults=AREA)
y += 5
add("timeseries", "CPU by container (busiest 8)", [prom("topk(8, sum by(name) (rate(container_cpu_usage_seconds_total{%s}[5m])) * 100)" % C, "{{name}}")],
    12, 12, 5, unit="percent", options=LINES, defaults=AREA)
y += 5


def picker(name, label, values):
    opts = [{"text": "All", "value": "$__all", "selected": True}] + [{"text": v, "value": v, "selected": False} for v in values]
    return {"name": name, "label": label, "type": "custom", "query": ",".join(values), "options": opts, "includeAll": True,
            "allValue": ".*", "multi": False, "current": opts[0]}


sites = ["prsmusa.com", "work.prsmusa.com", "dashboard.prsmusa.com", "voice.prsmusa.com", "metrics.prsmusa.com",
         "work-files.prsmusa.com", "base.prsmusa.com"]
OUT.write_text(json.dumps({
    "uid": "platform-overview", "title": "PRISM overview", "schemaVersion": 41, "editable": True, "timezone": "browser",
    "refresh": "1m", "time": {"from": "now-24h", "to": "now"}, "panels": panels,
    "links": [{"title": "Bible API details", "type": "link", "url": "/internal/d/bible-api", "icon": "dashboard"},
              {"title": "Network monitoring", "type": "link", "url": "https://metrics.prsmusa.com/network/", "icon": "external link"}],
    "templating": {"list": [picker("site", "Site", sites),
                            picker("kind", "Kind", ["browser", "bot", "script", "other", "none"])]}}, indent=1) + "\n")
print("wrote", OUT)
