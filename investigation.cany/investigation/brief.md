# Brief

**Question:** Can the hard-coded background colour of the xen_hue plugin panel be removed (so it follows Krita's own theme or becomes transparent)?

**Purpose:** Person's own plugin; they asked to check if the background colour can be removed and, if so, to do it.

**Targets:**
- xen_hue.py
- app.py
- color_manager.py
- hud_insert.py
- widgets
- ui

**Constraints:**
- Work in place on the person's own files; change only what the request needs
- Never start dev servers or long-running processes
- Keep the rest of the plugin working; run the project's own tests

**Done when:** The panel no longer paints its own hard-coded dark background colour where the person means, and the plugin's tests still pass (or any remaining limits are stated).
