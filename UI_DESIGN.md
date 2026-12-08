# Chatterbox — UI Design System v1.0

## Status and authority

This specification governs visual design and interaction. [ADR-009](docs/DECISIONS.md#adr-009-product-and-ui-specifications) records the recovered visual baseline, including the Balanced Hybrid direction and Midnight Violet palette selected on November 22, 2026. The original design artifact was unavailable when the baseline was documented. [ADR-010](docs/DECISIONS.md#adr-010-roadmap-and-ui-refinements) records the approved navigation refinements and initial responsive guidelines. Screen details and component proposals below remain implementation guidance. The consumer frontend and design system are scheduled for Phase 6 in the [roadmap](docs/ROADMAP.md).

## Visual direction (agreed)

Balanced Hybrid: an immersive AI companionship, dating simulation and interactive storytelling experience. Premium, intimate, cinematic and modern; avoid making the product look like a generic AI utility. Dark-first, responsive, component-driven.

## Design tokens (approved)

| Token | Value | Usage |
|---|---|---|
| background | #111018 | Application canvas |
| surface | #1C1A25 | Cards, panels, navigation |
| primary | #A78BFA | Primary actions, selection, focus |
| text | #F4F1FA | Primary readable text |
| muted | #AAA5BA | Secondary text |
| user-message | #57418A | Outgoing message bubble |

Typography: Geist Sans. Spacing: 4px base scale. Corner radii: 8, 12, 16, 24px. Motion: 150–250ms. Use dark text on light violet primary buttons and verify contrast in all states. Detailed semantic UI tokens will be finalized before or during Phase 6.

## Responsive shell and navigation (approved)

- **Desktop** uses a persistent sidebar, central workspace and optional contextual companion information panel. Primary navigation is Home, Chats, Experiences, Memories and Settings.
- **Home** provides access to existing companions and a dedicated character discovery subpage.
- **Mobile** uses a single-column workspace with Home, Chats, Experiences and Memories in the bottom navigation. Settings is available through the profile/avatar menu.

### Initial responsive breakpoints

| Viewport width | Layout behavior |
|---|---|
| Below 768px | Mobile layout with bottom navigation |
| 768–1023px | Tablet layout with collapsible sidebar |
| 1024–1279px | Desktop layout with persistent sidebar |
| 1280px and above | Optional contextual companion panel in the desktop layout |
| 1536px and above | Expanded workspace in the desktop layout |

The desktop sidebar persists at wider widths, and the companion panel remains optional in the expanded workspace. These initial implementation guidelines may be refined during Phase 6.

## Core screens

The four agreed core screens are Home, Character Chat, Experience Planner, and Memory Journal. Settings has the entry points defined above. The following screen details are proposed implementation guidance.

### Home / Companion
- Companion portrait, relationship context and resume-conversation action.
- Entry points to the dedicated character discovery subpage and character customization. Returning users can go directly to their companions.
- Upcoming or suggested experiences, recent saved memories.

### Character Chat
- Character identity header, chronological conversation, message composer.
- Outgoing messages use user-message token; incoming messages use surface token.
- Optional companion panel for profile, shared memories and experience actions.
- Streaming, retry, error and loading states; voice and image actions only when implemented.

### Experience Planner
- Browse activities, choose scenario, review and start an experience.
- Preserve continuity with the conversation and character identity.
- Avoid presenting scripted actions as completed without user participation.

### Memory Journal
- Photo gallery and chronological shared memories.
- Review, approve, edit or delete saved memories; preserve user agency.
- Distinguish generated media and fictional experiences from real-world events.

### Settings
- Account, privacy, data controls, accessibility and notification preferences when implemented.

## Component baseline (proposed)

Reusable component specifications will be finalized before or during Phase 6. The candidates below remain proposals.

React and TypeScript are proposed for the consumer frontend. Use reusable accessible primitives, centralized CSS design tokens, and feature-level components. Candidate primitives: Button, IconButton, Input, Textarea, Card, Dialog, Drawer, Tabs, Avatar, Badge, Skeleton, EmptyState, ErrorState. Candidate shared components: AppShell, Sidebar, BottomNavigation, CompanionPanel, CharacterCard, MessageBubble, MessageComposer, ExperienceCard, MemoryCard, PhotoGallery. Do not implement speculative components before a screen needs them.

Each component must account for focus, disabled, hover (where relevant), loading, error and selected states. Support keyboard navigation, visible focus, accessible labels, screen reader announcements for meaningful updates, reduced motion, and WCAG AA contrast. Keep mobile touch targets usable. Preserve message drafts and avoid unexpected scrolling. Verify responsive behavior with actual tests rather than claiming visual verification from code alone.

## Image direction (proposed)

Use consistent fictional adult character appearance and cinematic but readable photography. Character imagery should support the relationship experience, not overwhelm navigation or conversation. Do not hard-code a specific image provider into UI components. Provide fallbacks, loading states and accessible alternatives for media. Generated photos remain clearly identified as generated.

## Open decisions

Detailed semantic tokens, typography sizes, reusable component specifications, desktop column widths, icon library, final screen compositions and detailed animation behavior remain open. Validate and refine the initial breakpoints as needed in Phase 6. Record approved changes in this document and relevant decision records.

## Implementation governance

Read DESIGN.md and UI_DESIGN.md before frontend planning. Respect approved visual decisions. Flag contradictions, distinguish proposals from approved decisions, and update this document only when decisions are approved. Do not start frontend work during backend-only phases. During frontend implementation, verify mobile and desktop layouts, accessibility, component states and visual consistency. Keep internal model/image playground UI separate from consumer navigation unless explicitly approved.
