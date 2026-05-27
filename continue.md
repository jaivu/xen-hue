# Code review guidelines

**Session ID:** ses_1a80220b2ffe2RHTP4TvQ6hU8M
**Created:** 5/24/2026, 11:18:36 AM
**Updated:** 5/26/2026, 1:30:00 PM

---

## Goal
Professional Krita docker plugin with Everforest-themed dark UI, Lucide icons, Marmoset Toolbag–style inline sliders, real-time OKLCH color picking, PBR material binding, and Material ripple + motion.dev hover effects

## Constraints & Preferences
- Qt Widgets only (PyQt5/PyQt6), no QML
- Compact dock-friendly layout
- Everforest Dark Medium palette everywhere (bg dim `#1E2326`, bg0 `#2D353B`, bg1 `#343F44`, fg `#D3C6AA`, green `#A7C080`, purple `#D699B6`, etc.)
- Lucide SVG icons only, stroke-width 1.5, thin style matching lucide.dev
- All panel headings plain text (no emoji/icons)
- OKLCHBox out-of-gamut fill: `#1E2326` (RGB 30,35,38)
- Slider thumb: 1.5px vertical line, no border, animates to 5px green on hover
- Slider track: 12px tall, `#232A2E` color
- No floating tooltip — value label fixed on right (42px wide)
- Reusable `ParameterSlider` widget
- PyQt5/PyQt6 dual import pattern in all widget files

## Progress
### Done
- Modified ColorBtn active indicator: diagonal stripe pattern (29°, 1.5px stripe/3.5px gap, #3C4841@140α) + 8px corner brackets (same color/thickness)
- Made stripe color dynamic based on chip lightness (black if lightness>0.65 else white) to match hover caps
- Extended border system to ColorChipWidget (set_border/clear_border) with identical active indicator styling
- Removed rounded corners from all chips (sharp corners via drawRect instead of drawRoundedRect)
- Reduced header height: 50px → 30px → 16px
- Changed header to solid #1E2326 background with active indicator stripe pattern overlay
- Made MATERIAL PROPERTIES icon backgrounds transparent with dim inactive color #859289 and active/hover color #A7C080
- Made LIGHTING preset buttons checkable with exclusive selection (only one active)
- Made bind_capture_btn show active state (green corner brackets) when binding is active
- Added toolbar toggle button (◀/▶) for manual right panel collapse/expand
- Implemented auto-collapse when widget width exceeds viewport width with hysteresis to prevent thrashing
- Made inactive icons dimmer (#859289) for better visual hierarchy
- Ensured active icon color matches hover color (green #A7C080) when checked
- Applied corner bracket active indicator to LIGHTING section preset buttons
- Unified active indicator appearance across chips, headers, and preset buttons
- Removed borders from icons in normal state
- Made HoverIconBtn use same corner bracket styling as ColorBtn (cl=8, bw=1, ins=2)
- Removed auto-collapse timer/logic to fix plugin loading (empty eventFilter block)
- Added Everforest-themed scrollbar styling (5px thin width)
- Implemented animated dock resize on right panel toggle: compact 350px / expanded 650px with QPropertyAnimation (OutCubic, 220ms)
- Fixed PyQt5 fallback imports missing after refactor
- Added layout dimension constants for panel widths

### In Progress
(none)

### Blocked
(none)

## Key Decisions
- Changed active indicator from pure corner brackets to diagonal stripe pattern + corner brackets (per user request)
- Made stripe color dynamic based on chip lightness for visual consistency with hover effect
- Implemented hysteresis-based auto-collapse to prevent lag during resize operations
- Made LIGHTING preset buttons checkable with exclusive selection for clear active state indication
- Unified active indicator styling (stripe + corner brackets) across all UI elements per user feedback
- Made inactive icons dimmer to improve visual hierarchy and focus on active elements
- Implemented toolbar toggle for user-controlled right panel visibility alongside auto-collapse
- Ensured HoverIconBtn uses identical corner bracket styling as ColorBtn for consistency
- Removed all borders from icons in normal state across the application
- Replaced auto-collapse (hysteresis-based) with manual toggle + animated dock resize (compact 350px / expanded 650px)
- Right panel toggle now triggers smooth QPropertyAnimation on dock width (OutCubic, 220ms)
- Scrollbar styled to 5px thin to match Everforest compact aesthetic

## Next Steps
- User testing in Krita to verify layout, colors, ripples, hover effects, and overall polish
- Check for any regressions in existing functionality (OKLCH picker, material binding, palette operations)
- Validate performance is acceptable (no lag from event filters/timers during interaction)
- Confirm visual consistency across all UI elements (chips, headers, preset buttons, slider thumbs)

## Critical Context
- Active indicator system: diagonal stripes at 29° (1.5px stripe / 3.5px gap, 5px repeat) in #3C4841@140α + 8px corner brackets (same color/thickness, 1px)
- Header: solid #1E2326 background with identical active indicator stripe pattern overlay
- All chips (ColorBtn, ColorChipWidget): sharp corners via drawRect (no border-radius)
- MATERIAL PROPERTIES icons: transparent background, dim inactive #859289, active/hover #A7C080 green
- LIGHTING preset buttons: checkable with exclusive selection (only one active at a time)
- bind_capture_btn: shows green corner brackets when binding is active (set via _update_binding_status)
- Right panel collapse: toolbar toggle (◀/▶) triggers animated dock resize between compact (350px) and expanded (650px)
- Dock resize uses QPropertyAnimation on minimumWidth/maximumWidth (OutCubic easing, 220ms)
- Scrollbar: 5px thin width, Everforest colors (#2D353B track, #3C4841 handle)
- All changes maintain PyQt5/PyQt6 dual import compatibility and existing functionality

## Relevant Files
- color_manager.py: Main plugin widget - ColorBtn active indicator, header system, MATERIAL PROPERTIES section, layout, HoverIconBtn improvements
- ui/components/palette_observer.py: ColorChipWidget - border system, active indicator, stripe pattern, sharp corners
- xen_hue.py: Toolbar toggle button, animated dock resize (compact/expanded), scrollbar styling, event filter, removed auto-collapse logic
- ui/components/parameter_slider.py: Unchanged (slider styling preserved from prior session)
- ui/components/toggle_switch.py: Unchanged
- ui/components/slider_bubble.py: Unchanged
- ui/settings/app_settings.py: Unchanged