# Competitive UX analysis

Date: 2026-12-03. Review was limited to publicly accessible official documentation/help pages and public product material. Authenticated product interfaces, private workspaces, and paid-only features were not inspected.

## Sources actually reviewed

| Product | Official source reviewed | Observations applied |
|---|---|---|
| Linear | [Display options](https://linear.app/docs/display-options) | Dense views, command-oriented navigation, contextual controls |
| Vercel | [Dashboard tour](https://vercel.com/academy/optimize-your-vercel-account/tour-the-dashboard), [project settings](https://vercel.com/docs/project-configuration/project-settings) | Team/project scope, settings hierarchy |
| Stripe | [Dashboard support](https://support.stripe.com/topics/dashboard) | Product-area navigation, team administration separation |
| Notion | [Sidebar navigation](https://www.notion.com/en-gb/help/category/sidebar-navigation), [account settings](https://www.notion.com/en-us/help/account-settings) | Workspace switcher, personal preferences separate from workspace settings |
| ChatGPT | Public product pages only; no authenticated workspace UI claimed | Conversation-first interaction and source/result presentation are relevant patterns, not verified internal implementation details |
| Claude | Public product pages only; no authenticated workspace UI claimed | Conversation-first interaction, not treated as a verified admin pattern |
| Perplexity | Public product pages only; no authenticated workspace UI claimed | Citation-first research output, not treated as a verified backend contract |
| GitHub | [Organization dashboard](https://docs.github.com/en/organizations/collaborating-with-groups-in-organizations/about-your-organization-dashboard) | Personal/org scope switching |
| GitLab | Public docs navigation only; authenticated project UI not inspected | Project/group hierarchy is relevant, exact UI not claimed |
| Slack | [Sidebar preferences](https://slack.com/help/articles/212596808-Adjust-your-sidebar-preferences), [admin dashboard](https://slack.com/help/articles/115005594006-Guide-to-the-Slack-admin-dashboard) | Customizable sidebar, workspace/org administration separation |
| Asana | Public help center pages; authenticated workspace UI not inspected | Work/project hierarchy, not claimed as direct UI verification |
| Supabase | Public dashboard/docs pages; authenticated UI not inspected | Project-scoped settings and data tooling, not claimed as direct UI verification |
| Grafana | [Manage dashboards](https://grafana.com/docs/grafana/latest/visualizations/dashboards/manage-dashboards/), [folder permissions](https://grafana.com/docs/grafana/latest/administration/roles-and-permissions/folder-access-control/) | Resource folders, permissions inherited from resource hierarchy |
| Datadog | Public docs pages; authenticated UI not inspected | Observability navigation and scoped dashboards, not claimed as direct UI verification |
| Sentry | Public docs pages; authenticated UI not inspected | Project/team settings separation, not claimed as direct UI verification |
| Retool | Public docs pages; authenticated editor not inspected | Admin/configuration surfaces should be distinct from end-user apps |
| Airtable | Public help pages; authenticated base UI not inspected | Data workspace and views, not claimed as direct UI verification |
| Figma | Public help pages; authenticated editor not inspected | File/team hierarchy, not claimed as direct UI verification |
| n8n | Public docs pages; authenticated editor not inspected | Workflow workspace and execution history, not claimed as direct UI verification |
| Apify Console | [Apify API docs](https://docs.apify.com/api/v2) | Integration lifecycle, run state, dataset provenance, usage boundaries |

## Comparison matrix

| Pattern | Seen in reviewed material | Recommendation | Rejected approach |
|---|---|---|---|
| Workspace/org scope is explicit | Vercel, Notion, Slack, GitHub | Put organization context in the top bar and validate it server-side | Hiding tenant scope in a page-specific form |
| Primary navigation is grouped | Slack, Grafana, Notion | Use concise Workspace, Intelligence, Administration groups | Listing every page as a top-level item |
| Personal and org settings are separate | Notion, Slack, Stripe | Avatar menu for personal account; Organization Settings for team/integrations | User Profile containing user administration |
| Resource detail has contextual navigation | Vercel, Grafana, Apify | Use tabs for agent, connection, report, and integration details | Duplicating every subpage in the global sidebar |
| Search/command access reduces navigation depth | Linear, Slack, Notion | Add command/search only when backed by authorized data | Static fake global search |
| Data permissions follow resource hierarchy | Grafana, GitHub | Preserve tenant → connection/document/agent permission boundaries | Client-side-only visibility rules |
| Long-running work exposes state | Apify, Grafana | Show queued/running/succeeded/failed plus trace IDs | Treating HTTP 200 as completed work |
| Dense data views remain scannable | Linear, Stripe, Grafana | Compact tables with filters and overflow actions | Large decorative KPI cards with fake metrics |
| AI output is evidence-oriented | Public ChatGPT/Claude/Perplexity materials | Keep citations, provenance, and limitations visible | Unattributed synthesized claims |

## NGO platform design decisions

- Canonical global navigation: Overview, AI Assistant, Knowledge Hub, Data Connections, Analytics & Reports, Weather & Climate, Agent Management, Organization Settings.
- Conversation history is contextual to AI Assistant, with a compatibility redirect from `/history`.
- Team, integrations, providers, notifications, audit, and usage belong under Organization Settings.
- Custom Agent Builder remains hidden/disabled.
- Search and notifications remain hidden until real authorized APIs exist.
- The visual system favors readable density and explicit state over decorative dashboards.
