# Frontend design system specification

## Principles

Calm, evidence-oriented, operational, compact, accessible, and explicit about state. Use one surface hierarchy rather than decorative gradients or fake dashboard decoration.

## Tokens

- Surface: page `#f7f8fa`, card `#ffffff`, elevated `#ffffff`, dark page `#101419`, dark card `#171c23`.
- Text: primary `#17202a`, secondary `#52606d`, muted `#73808c`, dark primary `#f3f5f7`, dark secondary `#b6c0ca`.
- Semantic: success `#16794c`, warning `#a45a00`, error `#b42318`, info `#2458b8`.
- Accent: NGO teal `#087f8c`; focus ring `#2d8cff`.
- Spacing: 4, 8, 12, 16, 24, 32, 40, 48px.
- Radius: 6px controls, 10px cards, 12px dialogs.
- Layout: 56–64px top bar, 240px expanded sidebar, 68px collapsed sidebar, 24–32px page padding.
- Motion: 120–180ms transitions; respect `prefers-reduced-motion`.

## Component rules

- Buttons have one primary action per surface; destructive actions require confirmation.
- Tables use overflow menus for secondary row actions and provide empty/loading/error states.
- Forms use labels, helper text, field errors, disabled/loading states, and unsaved-change protection for complex edits.
- Status indicators always separate administrative state from runtime health and configuration readiness.
- Charts require a table or textual alternative and visible source/period metadata.
