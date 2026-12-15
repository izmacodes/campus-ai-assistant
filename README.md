# Campus AI Assistant

> Agentic Campus Policy Helpdesk powered by **FastAPI**, **ChromaDB RAG**, **CrewAI**, an **A2A Policy Conflict Specialist**, **Human-in-the-Loop (HITL) Staff Review**, and **n8n Gmail Automation**.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![ChromaDB](https://img.shields.io/badge/ChromaDB-RAG-FF6F00)
![CrewAI](https://img.shields.io/badge/CrewAI-Multi--Agent-111827)
![n8n](https://img.shields.io/badge/n8n-Workflow%20Automation-EA4B71?logo=n8n&logoColor=white)

---

## Table of Contents
- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Indexed Policy & Circular Documents](#indexed-policy--circular-documents)
- [Getting Started](#getting-started)
- [Connecting Gmail](#connecting-gmail)
- [Troubleshooting](#troubleshooting)

---

## Overview

**Campus AI Assistant** is a multi-agent student policy helpdesk and advisory system that resolves institutional enquiries accurately while keeping administrative staff in control of sensitive or ambiguous decisions.

Incoming student questions are grounded against indexed institutional policy documents via **ChromaDB RAG**, synthesized using **CrewAI**, audited by an independent **Agent-to-Agent (A2A) Policy Conflict Specialist** microservice, and automatically escalated to a **Staff Review Queue** whenever evidence is missing or policies conflict. Real-time email updates are dispatched via **n8n** and **Gmail OAuth2** at both submission and final resolution.

---

## Features

- **Grounded Policy RAG (`ChromaDB`):** Semantic retrieval over academic, examination, hostel, mess, scholarship, and lab policy documents with source-level citations.
- **Multi-Agent Orchestration (`CrewAI`):** Collaborative agents retrieve policy context, verify compliance, and draft clear student-facing responses.
- **A2A Policy Conflict Specialist (`:8001`):** Dedicated microservice that inspects draft answers for contradictions, missing evidence, or edge cases before release.
- **Human-in-the-Loop (`HITL`) Staff Queue:** Escalates unverified or conflicting tickets (`awaiting_human_approval`) so administrators can edit, approve, or reject answers with audit notes.
- **Automated Gmail Notifications (`n8n`):** Webhook-triggered workflow sending formatted status emails on enquiry escalation and final staff decision.
- **One-Command Orchestration (`start.sh`):** Cleanly manages and health-checks all local microservices (`:8000`, `:8001`, `:5678`).

---

## Architecture

```text
┌─────────────────────────────────────────────────────────────────┐
│             Student & Staff Web Portal (:8000)                  │
└───────────────────────────────┬─────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│          FastAPI Orchestrator & CrewAI Pipeline (:8000)         │
└───┬───────────────────────────┼─────────────────────────────┬───┘
    │                           │                             │
    ▼                           ▼                             ▼
┌───────────────────┐ ┌───────────────────────┐ ┌─────────────────┐
│   ChromaDB RAG    │ │ A2A Policy Specialist │ │  n8n Webhook    │
│  (Policy Index)   │ │        (:8001)        │ │     (:5678)     │
└───────────────────┘ └───────────────────────┘ └────────┬────────┘
                                                         │
                                                         ▼
                                                ┌─────────────────┐
                                                │  Gmail OAuth2   │
                                                │  Notifications  │
                                                └─────────────────┘
```

## Indexed Policy & Circular Documents
- `docs/attendance_and_leave_policy.md`
- `docs/examination_regulations.md`
- `docs/library_access_rules.md`
- `docs/scholarship_and_fees_2026.md`
- `docs/fee_circular_2024.md`
- `docs/fee_circular_2026.md`
- `docs/hostel_and_mess_rules.md`
- `docs/lab_and_internship_policy.md`

## Getting Started

You need macOS with [Ollama](https://ollama.com/download), Node.js 24 or newer, and Python 3.11:

```bash
brew install node python@3.11
```

Then:

```bash
git clone https://github.com/izmacodes/campus-ai-assistant.git
cd campus-ai-assistant
bash start.sh
```

`start.sh` installs the Python packages, downloads the Ollama models, imports and activates the n8n workflow, and starts everything. The first run on a new computer can take 15 minutes or more because n8n has to be built. Later runs are quick.

| Service | Address |
| --- | --- |
| Student and staff portal | http://127.0.0.1:8000 |
| A2A policy specialist | http://127.0.0.1:8001/docs |
| n8n | http://localhost:5678 |

Stop everything with `bash start.sh stop`. After a `git pull`, run `bash start.sh` again.

`.env` is created from `.env.example` on the first run. `NOTIFY_EMAIL` is the inbox that hears about every enquiry; change it to your own address, or leave it empty to turn this off.

## Connecting Gmail

n8n keeps the Gmail login in `~/.n8n` on your computer, not in this repository. On a computer where it is already connected, a fresh clone sends email straight away.

On a new computer, connect it once:

1. Open http://localhost:5678 and create the local n8n account if asked.
2. Go to **Credentials** and open **Gmail account**.
3. Enter the Client ID and Client Secret of a Google OAuth client (Google Cloud Console, with the Gmail API enabled and the redirect URL shown by n8n added to the client).
4. Click **Sign in with Google**.

The workflow already uses this credential, so nothing else needs changing.

## Troubleshooting

- **Emails stopped arriving:** look for `EMAIL NOT SENT` in `.run/api.log`. The usual cause is an expired Google login: open **Gmail account** in n8n and sign in again. Google expires logins after 7 days while the OAuth app's publishing status is *Testing*. Setting it to *In production* (Google Cloud Console > Google Auth Platform > Audience) removes that limit; reconnect once afterwards.
- **A service did not start:** its log is in `.run/`.
- **A port is in use:** `start.sh` names the app that is using it. Close that app and try again.
