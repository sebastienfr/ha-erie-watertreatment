# Backlog

Possible evolutions, not scheduled. Each one is scoped before any work starts.

## Preconfigured dashboard card

**Today.** The dashboard is a YAML view in the README, which users copy into
their own dashboard and edit by hand to replace the `erie_home` prefix. That
copy never updates: when the example is fixed (2.0.10, untranslated warning
title), every user has to copy it again.

**Idea.** Ship the dashboard with the integration instead:

- a custom card (`custom:erie-softener-card`), listed in the *Add card* dialog
  with a visual editor: pick the water softener, and the card finds the
  device's entities itself and shows their translated states;
- later, a view strategy (`strategy: type: custom:erie-softener`) that builds
  the whole view from a single line, reusing the card.

The integration would serve and register the card's JavaScript itself, with no
separate HACS repository and no Lovelace resource to add by hand. A fix to the
card would then reach every user through a regular update.

**Cost.**

- Frontend code (Lit/TypeScript) with a build step.
- Upkeep as the Home Assistant frontend changes.
- Its own translations for titles and labels.

**Open questions.**

- Can the integration register the card on its minimum Home Assistant version
  (2024.12)?
- Which sections the card covers, and how it handles several water softeners.
