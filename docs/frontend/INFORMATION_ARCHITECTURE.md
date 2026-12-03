# Frontend information architecture

## Current audit

| Existing route | Classification | Decision |
|---|---|---|
| `/assistant` | Primary workspace | Canonical AI Assistant and Mother Agent entry |
| `/assistant/:agentId` | Contextual | Direct specialist mode under Assistant |
| `/knowledge` | Primary workspace | Canonical Knowledge Hub |
| `/analytics` | Duplicate/primary | Canonical Analytics & Reports |
| `/connected-reports` | Duplicate analytics | Compatibility redirect to `/analytics` after parity work |
| `/weather` | Primary workspace | Canonical Weather & Climate |
| `/connections` | Primary workspace | Canonical Data Connections |
| `/agents` | Administration | Canonical Agent Control Center |
| `/team` | Organization administration | Move under Organization Settings context |
| `/settings` | Personal/organization mixed | Split by responsibility; preserve route as compatibility landing |
| `/profile` | Personal account plus user admin | Personal account only; remove user administration from this page |
| `/history` | Duplicate contextual feature | Redirect to `/assistant` with history panel state |
| `/intelligence` | Experimental/operations | Keep only while backend-backed; do not elevate to global primary navigation |
| `/operations` | Incomplete integration surface | Hide from primary navigation until its APIs are complete |
| `/agent-builder` | Disabled experimental | Keep redirect/feature-flagged and non-operational |
| `/upload` and `/dashboard` | Compatibility aliases | Redirect to Knowledge Hub |

## Proposed sitemap

```text
Workspace
├── Overview
├── AI Assistant
│   ├── Conversations
│   └── Direct specialist mode
├── Knowledge Hub
├── Data Connections
├── Analytics & Reports
└── Weather & Climate

Administration
├── Agent Control Center
└── Organization Settings
    ├── General
    ├── Team & Permissions
    ├── Integrations
    ├── AI Providers
    ├── Notifications
    ├── Usage & Billing
    ├── Audit Logs
    └── Security / Data Governance

Personal (avatar menu)
├── Profile
├── Account & Security
├── Preferences / Appearance
└── Sign out
```

## Current frontend problem matrix

| Problem | Evidence | Impact | Remediation |
|---|---|---|---|
| Profile and sign-out are in sidebar | `AppShell.tsx` | Personal actions compete with product navigation | Move to top-bar account menu |
| Team and connected analytics are global peers | `AppShell.tsx` | Organization settings and analytics are fragmented | Contextual organization settings; consolidate analytics |
| Profile contains user administration | `ProfilePage.tsx` | Personal/org boundaries are unclear | Split responsibilities |
| Agent list is a table with inline actions | `AgentsPage.tsx` | Weak hierarchy and no detail workflow | Control Center cards/table plus detail route |
| Search/notifications are absent | Current shell | No invented controls; add only with APIs | Keep hidden until functional |
| Some pages expose raw JSON | `IntelligencePage.tsx` | Poor ordinary-user UX | Replace with typed forms or mark advanced |
| Weather is a single-page prototype | `WeatherPage.tsx` | No saved locations/history/alerts | Add only backed capabilities incrementally |

## Backend dependency matrix

| Frontend capability | API dependency | Current state |
|---|---|---|
| Agent list/lifecycle | `GET/PATCH /agents` | Existing, live |
| Agent detail/configuration | Versioned config APIs | Incomplete |
| AI Assistant | `/agents/:id/chat/stream` | Existing, live |
| Knowledge Hub | `/upload`, `/documents`, `/knowledge/query` | Dependency-sensitive |
| Connections | `/connections/*` | Existing, SQLite plus network adapters |
| Analytics | `/analytics/*`, connected reports | Split implementations |
| Weather | `/weather/forecast` | Existing Open-Meteo slice |
| Apify settings/testing | Integration config/run APIs | Not yet complete |
| Organization settings | Team/integration/audit APIs | Partially available |
| Global search | Authorized search endpoint | Not implemented; hide UI |
| Notifications | Notification preferences/delivery APIs | Not implemented; hide UI |
