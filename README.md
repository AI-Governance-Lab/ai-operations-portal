# AI Operations Portal

**Open-core governance middleware for LLM traffic: masks sensitive data before it reaches a model, checks answers with a panel of judge models, records every step in a hash-chained audit log, and exports Prometheus metrics.**

[![Python](https://img.shields.io/badge/Python-3.10--3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-OpenAI_compatible-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React 18](https://img.shields.io/badge/UI-React_18-61DAFB?style=flat-square&logo=react&logoColor=black)](frontend)
[![Prometheus](https://img.shields.io/badge/Metrics-Prometheus_%2B_Grafana-E6522C?style=flat-square&logo=prometheus&logoColor=white)](deploy/docker-compose.yml)
[![CI](https://github.com/AI-Governance-Lab/ai-operations-portal/actions/workflows/ci.yml/badge.svg)](https://github.com/AI-Governance-Lab/ai-operations-portal/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-22C55E?style=flat-square)](LICENSE)

Applications send OpenAI-compatible requests to the portal instead of directly to a model. The portal sits in the request path and adds the governance steps that most LLM integrations lack: what was sent, what came back, what was masked, and whether the answer passed policy checks. Upstream models are reached through any LiteLLM proxy. The portal doesn't manage GPUs or infrastructure; it works at the application layer.

**Useful for:** putting a single, auditable entry point in front of several LLM providers; masking PII and secrets before prompts leave your network; per-tenant token budgets; giving operations teams latency and error metrics for LLM calls.

---

## Contents

- [How it works](#how-it-works)
- [Open-core design](#open-core-design)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Deployment](#deployment)
- [Tests and recorded runs](#tests-and-recorded-runs)
- [Repository layout](#repository-layout)

---

## How it works

```mermaid
flowchart LR
    subgraph Clients["Applications"]
        App["Services and AI agents"]
    end

    subgraph Portal["AI Operations Portal"]
        direction TB
        Ingress["FastAPI gateway<br/>OpenAI-compatible"]
        Scrubber["Privacy scrubber<br/>mask PII and secrets"]
        Proxy["LiteLLM bridge<br/>routing and budgets"]
        Judges["Judge council<br/>async policy checks"]
        Ledger["Audit ledger<br/>SHA-256 hash chain"]
        Metrics["Metrics exporter<br/>/metrics"]

        Ingress -->|"1. prompt"| Scrubber
        Scrubber -->|"2. masked prompt"| Proxy
        Proxy -->|"4. completion"| Judges
        Judges -->|"5. verdicts"| Ledger
        Ingress -.-> Metrics
        Proxy -.-> Metrics
        Judges -.-> Metrics
    end

    subgraph Models["Model endpoints"]
        Local["vLLM, TGI, Ollama"]
        Cloud["Cloud APIs via LiteLLM"]
    end

    subgraph Ops["Observability"]
        Prom["Prometheus"]
        Grafana["Grafana"]
        UI["React portal"]
    end

    App <-->|"REST"| Ingress
    Proxy <-->|"3. inference"| Local
    Proxy <-->|"3. inference"| Cloud
    Metrics --> Prom
    Prom --> Grafana
    Ingress --> UI
```

| Stage | What it does |
|---|---|
| **Privacy scrubber** | Replaces sensitive values (names, record numbers, card numbers, IBANs, API keys) with reversible markers before the prompt leaves the portal, and restores them in the response. |
| **LiteLLM bridge** | Routes to any OpenAI-compatible LiteLLM proxy, counts prompt and completion tokens, and enforces per-tenant soft and hard budgets with fallback models. |
| **Judge council** | Several judge models score each completion in parallel (prompt injection, data leakage, policy), off the critical path, and vote on a verdict. |
| **Audit ledger** | Each request, masking action and verdict becomes a record chained by `SHA-256(prev_hash + payload_digest + timestamp)`, so any later edit breaks the chain. |
| **Metrics** | Time to first token, latency histograms, token throughput, concurrency, upstream error ratio, and process CPU/memory/file descriptors (`psutil`). Grafana dashboards are provisioned by the compose stack. |
| **AEGIS assistant** | Explains each governance decision in two modes: plain language, or detailed for security reviewers. |
| **Access guard** | Three access tiers, HKDF key separation per purpose, session and rate limiting, invite-based access. |

These stages are modeled on the record-keeping ideas in frameworks such as the EU AI Act, ISO/IEC 42001 and HIPAA. The software itself isn't certified against any of them.

## Open-core design

The public repository is a complete, runnable core with clear interfaces. More advanced implementations live in a separate private repository, `ai-operations-portal-enterprise`, and plug in without code changes.

At startup, [`plugin_loader.py`](backend/src/plugin_loader.py) looks for Python entry points in the group `ai_portal.plugins`, and for packages in `AI_PORTAL_PLUGINS_DIR` (default `/app/plugins`).

| Interface | Built into this repo | Private extension |
|---|---|---|
| `BasePrivacyScrubber` | `OpenCorePassthroughScrubber`: the masking contract, without production rules | Regex and NER rules per domain, HMAC token vault |
| `BaseComplianceJudgeCouncil` | `MockAsyncJudgeCouncil`: the async voting flow with deterministic mock judges | Live LiteLLM judge quorum |
| `BaseAuditLedger` | `EphemeralSHA256Ledger`: full hash chaining, kept in memory | Persistent SQLite (WAL) ledger |
| `AbstractAnomalyPredictor` | Pass-through with rolling metrics | Token-cost spike detection |
| `BaseAccessPolicyGuard` | `EnvStaticAccessGuard`: tiers, HKDF keys, rate limits | Admin console and stored policies |

`GET /api/v1/edition` reports which implementations are active (`"edition": "open-core"` when running standalone). Anyone can write their own implementation of these interfaces and load it the same way.

## Quick start

```bash
git clone https://github.com/AI-Governance-Lab/ai-operations-portal.git
cd ai-operations-portal
./run_local.sh            # portal + Prometheus + Grafana with Docker or Podman Compose
```

Try the governed pipeline:

```bash
curl -s http://localhost:8000/health | jq .
curl -s http://localhost:8000/api/v1/edition | jq .

curl -s -X POST http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-3.8-flash",
    "tenant_id": "hospital-eu-01",
    "selected_judges": ["gemini-3.8-flash", "ministral-14b-latest"],
    "messages": [{"role": "user", "content": "Patient Elena Rostova (MRN-994821) paid with card 4532-8910-2234-7788. Draft discharge instructions."}]
  }' | jq .

curl -s http://localhost:8000/api/v1/ledger | jq .
curl -s http://localhost:8000/metrics | grep ai_portal_
```

The patient and card details above are synthetic test data.

## Configuration

Point the portal at any LiteLLM proxy with environment variables:

```bash
LITELLM_PROXY_MODE=auto              # auto | live | local-mock-fallback
LITELLM_PROXY_URL=http://127.0.0.1:4001/v1
LITELLM_API_KEY=sk-your-litellm-key
LITELLM_DEFAULT_MODEL=gemini-3.8-flash
LITELLM_DEFAULT_JUDGES=gemini-3.8-flash,ministral-14b-latest,nvidia/nemotron-3.5-lightning-30b-a3b
```

With `auto`, the portal uses the proxy when it is reachable and falls back to local mocks otherwise, so the UI and tests work offline. Routing, budgets and metric settings are in [`backend/config.yaml`](backend/config.yaml).

## Deployment

| Target | How |
|---|---|
| **Docker / Podman Compose** | `./run_local.sh` (portal, Prometheus, Grafana) |
| **Kubernetes** (K3s, GKE, EKS, OpenShift) | `kubectl apply -f deploy/k8s/deployment.yaml`: non-root (UID 1001, group 0), all capabilities dropped, `/health` probes, Prometheus annotations |
| **Google Cloud Run** | [`deploy/deploy_cloudrun.sh`](deploy/deploy_cloudrun.sh), with instance caps |

The [`Dockerfile`](Dockerfile) is a two-stage build. A Node 20 stage compiles the React app, so the runtime loads nothing from CDNs and works in networks without internet access. A `python:3.11-slim` stage then runs as a non-root user and honors `$PORT`.

## Tests and recorded runs

```bash
cd backend
../venv/bin/python -m unittest discover -s tests -v    # 10 tests, offline
```

The tests cover plugin loading in standalone mode, the health, edition, metrics and UI endpoints, both AEGIS modes, SHA-256 chaining, HKDF key separation, and master-key handling. GitHub Actions runs them on Python 3.10, 3.11 and 3.12.

[`prtscr&logs/`](prtscr%26logs/) contains recorded runs, each with the exact commands and real output:

1. [Health and edition discovery](prtscr%26logs/01_health_and_edition.md)
2. [Model catalog and access tiers](prtscr%26logs/02_models_and_auth_tier.md)
3. [Governed chat completion](prtscr%26logs/03_governed_chat_completion.md)
4. [AEGIS assistant, both modes](prtscr%26logs/04_aegis_assistant_normal_and_sme.md)
5. [Audit ledger and Prometheus metrics](prtscr%26logs/05_audit_ledger_and_prometheus_metrics.md)
6. [Unit test run](prtscr%26logs/06_unit_test_suite_verification.md)

<details open>
<summary><b>Screenshots</b></summary>
<br>

<div align="center">
  <img src="prtscr%26logs/pictures/01_ui_overview_interactive_flow.png" width="48%" alt="Overview: request flow and capabilities">
  <img src="prtscr%26logs/pictures/02_ui_finops_cost_control.png" width="48%" alt="Token budgets and fallback routing">
  <img src="prtscr%26logs/pictures/03_ui_privacy_pii_shield.png" width="48%" alt="Masking of PII and secrets">
  <img src="prtscr%26logs/pictures/04_ui_ai_jury_audit_ledger.png" width="48%" alt="Judge council and audit ledger">
  <img src="prtscr%26logs/pictures/05_ui_scale_burst_stress_lab.png" width="48%" alt="Load test and Prometheus metrics">
  <img src="prtscr%26logs/pictures/06_ui_aegis_dual_mode_copilot.png" width="48%" alt="AEGIS assistant in both modes">
</div>

</details>

## Repository layout

```text
ai-operations-portal/
├── backend/
│   ├── src/
│   │   ├── main.py                # FastAPI gateway and UI server
│   │   ├── plugin_loader.py       # Loads private extensions via entry points
│   │   ├── privacy_scrubber.py    # Scrubber interface + built-in implementation
│   │   ├── compliance_judges.py   # Judge council interface + built-in implementation
│   │   ├── audit_ledger.py        # Hash-chained ledger interface + in-memory ledger
│   │   ├── aiops_metrics.py       # Prometheus metrics and process saturation
│   │   ├── litellm_bridge.py      # LiteLLM catalog, routing and budgets
│   │   ├── portal_assistant.py    # AEGIS assistant
│   │   └── security_guard.py      # Access tiers, HKDF keys, rate limits
│   ├── tests/                     # 10 offline unit tests
│   └── config.yaml
├── frontend/                      # React 18 + Tailwind portal
├── deploy/                        # Compose, Kubernetes, Cloud Run
├── prtscr&logs/                   # Recorded runs and screenshots
├── Dockerfile
└── run_local.sh
```

## Contributing

This is a solo-maintained portfolio project, so pull requests are closed automatically ([`portfolio-readonly.yml`](.github/workflows/portfolio-readonly.yml)). Issues and forks are welcome under the Apache 2.0 license.

---

## Author

**Marian Ropota**, Author · [LinkedIn](https://www.linkedin.com/in/marian-rop) · [Credly](https://www.credly.com/users/marian-ropota/badges/credly) · Part of [AI Governance Lab](https://github.com/AI-Governance-Lab), a personal engineering portfolio.

*Personal open-source projects. Views and code are my own and don't represent any employer.*
