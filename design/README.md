# Design Reference

> **Important:** These images are **visual reference only** — the **approved implementation plan wins** whenever there is any conflict between a mockup and actual backend/product requirements.

## Core Design Rules

- **Dark theme, lime accent:** Deep Olive Charcoal background (`#0C130E` / `#101912`), Tactile Dark Moss cards (`#141F17`), Muted Green-Grey borders (`#243328`), and Bright Muted Lime (`#B5E853`) for primary CTAs and active states.
- **Touch of neomorphism & glassmorphism:** Subtle soft inner/outer shadows on cards and controls (`shadow-[inset_0_1px_0_rgba(255,255,255,0.04),0_8px_24px_rgba(0,0,0,0.35)]`) paired with translucent dark-glass panels (`backdrop-blur-md bg-[#141F17]/80`) for overlays, drawers, and sticky headers.
- **One consistent sidebar:** Single fixed left sidebar across all main dashboard routes (`Dashboard`, `Jobs Feed`, `Application Tracker`, `Pipeline Runs`, `Profile & Resume`, `Settings`) with live system status indicators at the bottom.
- **Where screens differ, follow `DESIGNREF.png`:** `DESIGNREF.png` is the source of truth for colour swatches, typography scale, buttons, score badges, requirement labels, and card styling.
- **Label statuses with text, not colour alone:** Every score badge, eligibility tag, and requirement state (`MET`, `PARTIAL`, `MISSING`, `UNKNOWN`, `High Fit`, `Mid Fit`, `Low Fit`) must include explicit text labels alongside colour.
- **Keep text contrast readable:** Use high-contrast off-white text (`#F8FAFC`, `#E2E8F0`, `#CBD5E1`) on dark surfaces and muted slate (`#94A3B8`) only for secondary metadata.
- **Ignore garbled text and made-up data:** Mockups contain AI-generated placeholder text, fictional candidate names/resumes, and invented metrics — never copy literal placeholder data into code.

## Screen Inventory

- `DESIGNREF.png` — Colour swatches, typography, buttons, badges, controls, standalone job card
- `01-dashboard.png` — Dashboard overview & funnel metrics
- `02-jobs.png` — Jobs feed & requirement-by-requirement evidence matrix
- `03-application-kit.png` — Job detail & tailored application kit view
- `04-tracker.png` — Application tracker (Kanban)
- `05-runs.png` — Pipeline runner & streaming logs
- `06-profile.png` — Candidate profile & resume parser
- `07-settings.png` — Filters, company boards & provider status
- `08-setup-ai.png` — First-time setup step 1: AI provider
- `09-setup-resume.png` — First-time setup step 2: Resume upload
- `10-setup-preferences.png` — First-time setup step 3: Target preferences
- `light/` — Light-mode reference variants (`01-dashboard-light.png` through `10-setup-preferences-light.png`); primary theme remains Dark mode per `DESIGNREF.png`
- *(Missing from initial batch: `11-setup-email.png`, `12-setup-first-run.png`)*
