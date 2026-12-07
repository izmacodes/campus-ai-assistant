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
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Usage & Workflow](#usage--workflow)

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
- **One-Command Orchestration (`run_local.sh`):** Cleanly manages and health-checks all local microservices (`:8000`, `:8001`, `:5678`).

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

## Indexed Policy & Circular Documents
- `docs/attendance_and_leave_policy.md`
- `docs/examination_regulations.md`
- `docs/library_access_rules.md`
- `docs/scholarship_and_fees_2026.md`
- `docs/fee_circular_2024.md`
- `docs/fee_circular_2026.md`
- `docs/hostel_and_mess_rules.md`
- `docs/lab_and_internship_policy.md`
