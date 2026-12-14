# Analyze a sample Java GC log from a SigNoz alert

## What this demonstrates

A SigNoz webhook triggers analysis of the bundled, synthetic G1 garbage collection log. The bridge sends the sample text to a local JVMind instance, then returns and prints the event count and total pause time. The numbers describe the sample. This example reads no live JVM memory.

## Run it

Use Python 3.11. In a fresh directory for JVMind's local data, install and start JVMind CE:

```sh
python3.11 -m venv .venv
.venv/bin/pip install jvmind-ce==0.1.31
HOST=127.0.0.1 PORT=8000 .venv/bin/jvmind
```

In another terminal, from this sample's directory, start the standard-library bridge:

```sh
python3.11 bridge.py
```

## Replay a notification

From this directory in a third terminal, run:

```sh
curl --fail-with-body -H 'Content-Type: application/json' \
  --data-binary @alert.json http://127.0.0.1:8099/webhook
```

The caller and the bridge terminal should both show:

```json
{"events_total": 1, "total_pause_ms": 8.5}
```

To trigger it from SigNoz, use a [webhook notification channel](https://signoz.io/docs/alerts-management/notification-channel/webhook/) with URL `http://127.0.0.1:8099/webhook`. Route a demo alert rule to that channel and add the custom label `service=gc-demo`. When the rule fires, read the summary in the bridge terminal. SigNoz uses the HTTP status to track notification delivery.

The SigNoz process sending the webhook must share the bridge's loopback network (for example, run the bridge and JVMind in the same Kubernetes pod as the sending process). For a remote SigNoz deployment, use the replay above for this local demo. Both listeners are intended for a trusted local environment.

## What crosses the boundary

The bridge uses the per-alert status and service label to select firing alerts. It makes one request per matching notification, even when the notification contains several matches. Each request to JVMind contains only `type: gc` and the bundled `sample-gc.txt` as `content`. The destination and filename are fixed. Incoming credentials, URLs, labels and annotations stay out of the request and the console summary.

Resolved or unrelated alerts return HTTP 204. An unavailable analyzer or an unexpected report returns HTTP 502. Repeated notifications can print the same sample summary again.

Run the bridge tests with `python3.11 -m unittest -v`. See the [JVMind integration API](https://github.com/jvmind/jvmind-ce/blob/df2cc0b5f5ae267a99bc177aafb0307f82d14812/docs/INTEGRATION_API.md) for the analyzer contract.
