# Handoff

WHERE: Person asked to remove the panel's hard-coded dark background. They chose (earlier turn): panel follows Krita's background; HUD popup and dialogs keep their fill. Change is DONE in the working tree: ui/components/color_widgets.py (CollapsibleSection content area -> transparent; header paintEvent no longer fills #1E2326), ui/color_atlas.py (both page setStyleSheet -> transparent; _BG constant kept, still used for text-on-accent), ldt_cube_widget.py (header strip -> transparent, border-bottom kept).

NEXT: Ask the person to reload the plugin in Krita and eyeball it (unk_bb96a2430e1ee3a6), especially on a light theme (unk_35dd69b00a016059). If they want MORE removed (scrollbar tracks #2D353B in xen_hue.py ~line 661, material pager fill, balance strip backing) that is a deliberate next step; controls were intentionally kept filled.

TRAPS:
- hud_insert.py is a superseded paste-in snippet; it used to fail compileall (class-level indent at module level). It is now wrapped in class _HudSnippet so it compiles; never import it — the live HUD code is in xen_hue.py ZenDocker (newer, ToolTip-based).
- The chroma audit needs numpy; it was missing in this env and was pip-installed. If checks fail with ModuleNotFoundError, install numpy again.
- Craft's evidence ledger has no records for this source project (no target can be opened by the builder; the plugin runs only inside the Krita GUI). Findings cannot cite ev_ ids here; the journal and git diff are the record.
- pytest is not installed in this env; rebuild_check 'own-tests' shows 'No tests ran' — the authoritative suite is python3 scripts/run_checks.py (just test), which passes.
- Person's repo: changes are uncommitted on branch ldt-cube; do not commit unless asked.
