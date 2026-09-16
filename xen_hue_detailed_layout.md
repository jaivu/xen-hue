# Xen-Hue Detailed UI Layout Specification

This document provides a 1:1 exact layout specification of the Xen-Hue UI as seen in the screenshot, suitable for rebuilding in PyQt6.

## Overall Structure

- **Window**: Xen-Hue Docker (720px wide, expandable to 650px when collapsed, 350px when expanded)
- **Layout Type**: Vertical split with toolbar at top
- **Toolbar**: Always visible, contains settings, toggle, and collapsible sections
- **Main Content**: Horizontal splitter (60% left, 40% right)
- **Styling**: Everforest Dark Medium theme throughout

## Layout Breakdown

### Toolbar (Top - Always Visible)
```
+----------------------------------------------------------------------------------+
| [Settings] [◀]                    [LOCAL PALETTE] [COLOR SWATCHES] [HUE SHIFT GRID]                                                                                                                                                                                               |
+----------------------------------------------------------------------------------+
```
- **Settings Button**: 20x20px, settings icon
- **Right Toggle Button**: 24x22px, shows ◀ when panel expanded, ▶ when collapsed
- **LOCAL PALETTE Section**: Collapsible, contains local color chips and binding controls
- **COLOR SWATCHES Section**: Collapsible, contains color swatches, value range, physical shading, shading ramp, atmospheric indicator, value scale
- **HUE SHIFT GRID Section**: Collapsible, Marco Bucci style 3x7 grid with sun/neutral/moon labels

### Main Content Area (Horizontal Splitter)
```
+----------------------------------------------------------------------------------+
| LEFT (60%)                           | RIGHT (40%)                            |
|                                      |                                      |
|  +------------------+               |  +------------------+            |
|  | COLOR ATLAS      |               |  | LIGHTING           |            |
|  | (Fixed 350px)    |               |  |                    |            |
|  +------------------+               |  | • Key Light      |            |
|  | MATERIAL         |               |  | • Ambient Light    |            |
|  | PROPERTIES       |               |  | • Ground/Bounce    |            |
|  |                  |               |  | • Presets (natural)|            |
|  | • Roughness      |               |  | • Presets (studio) |            |
|  | • Metallic       |               |  | • Key Intensity    |            |
|  | • SSS            |               |  | • Ambient Intensity|            |
|  | • AO + K/L→AO    |               |  | • Bounce Intensity |            |
|  | • IOR            |               |  | • Temperature      |            |
|  +------------------+               |  | • Tint           |            |
|                                      |  | • Exposure         |            |
|                                      |  | • Depth (Atmospheric)|            |
|                                      |  | • Tonemap          |            |
|                                      |  +------------------+            |
|                                      |  | HUE SHIFT          |            |
|                                      |  | (sliders only)     |            |
|                                      |  | • Hue Shift Strength|           |
|                                      |  | • Warm/Cool        |            |
|                                      |  +------------------+            |
|                                      |  | COLOR HEALTH       |            |
|                                      |  | (visualizer)       |            |
|                                      |  +------------------+            |
+----------------------------------------------------------------------------------+
```

## Detailed Measurements

| Widget | X | Y | Width | Height | BG | Radius | Font | Notes |
|--------|---|---|-------|--------|----|--------|------|-------|
| **Window** | 0 | 0 | 720 | 900 | #1E2326 | - | - | Min width 350px, Max width 650px |
| **Toolbar** | 0 | 0 | 720 | 26 | #1E2326 | - | - | Fixed height |
| Settings Button | 4 | 4 | 20 | 20 | #2D353B | 3px | - | Settings icon |
| Right Toggle | 28 | 2 | 24 | 22 | #2D353B | 3px | 10px | ◀/▶ text |
| LOCAL PALETTE Section | 60 | 0 | 180 | varies | #1E2326 | - | - | Collapsible |
| COLOR SWATCHES Section | 248 | 0 | 200 | varies | #1E2326 | - | - | Collapsible |
| HUE SHIFT GRID Section | 456 | 0 | 160 | varies | #1E2326 | - | - | Collapsible |
| **Left Panel (60%)** | 0 | 26 | 432 | 874 | #1E2326 | - | - | 60% width |
| COLOR ATLAS | 4 | 30 | 424 | 350 | #1E2326 | - | - | Fixed height |
| MATERIAL PROPERTIES | 4 | 390 | 424 | 440 | #1E2326 | - | - | Collapsible |
| **Right Panel (40%)** | 436 | 26 | 284 | 874 | #1E2326 | - | - | 40% width |
| LIGHTING | 4 | 30 | 276 | 200 | #1E2326 | - | - | Collapsible |
| HUE SHIFT | 4 | 240 | 276 | 80 | #1E2326 | - | - | Collapsible (hidden by default) |
| COLOR HEALTH | 4 | 330 | 276 | 500 | #1E2326 | - | - | Visualizer |

## Component Specifications

### Color Button (ColorBtn)
- Size: 20x20px (swatches), 28x28px (light colors)
- Shape: Sharp corners (drawRect, no border-radius)
- Active Indicator: Diagonal stripe pattern (29°, 1.5px stripe/3.5px gap) + 8px corner brackets
- Stripe Color: Dynamic based on chip lightness (white if dark, black if light)
- Hover Effect: Corner brackets animate to full opacity

### ParameterSlider
- Track: 12px tall, #232A2E color
- Thumb: 1.5px vertical line, animates to 5px green (#A7C080) on hover
- Value Label: Fixed 42px width on right
- No floating tooltip

### CollapsibleSection
- Header: Plain text, 10px, #859289 color, uppercase
- Content Area: Appears with smooth animation
- Border: None on header, subtle dividers between sections

### Color Swatches (Main Section)
- Layout: 4 columns (Local, Key, Shadow, Bounce) × 1 row
- Each: Label (9px, #9DA9A0, bold) above ColorBtn (20x20)
- Local: White [1.0, 1.0, 1.0]
- Key: Daylight [1.000, 0.953, 0.881]  
- Shadow: Blue [0.149, 0.471, 1.0]
- Bounce: Warm [1.0, 0.92, 0.82]

### Value Range (7 Steps)
- OFF/AUTO toggle buttons
- Steps: 0.0 → 0.6 in 0.1 increments
- Colors: Black → Dark Gray

### Physical Shading (7 Steps)
- Steps: 0.0 → 0.6 in 0.1 increments
- Colors: Black → Dark Gray

### Shading Ramp (12 Steps - R1-R12)
- R1: #3A2A4A (chromatic dark purple, NOT black)
- R2-R4: Intermediate purples
- R5: #B99FB2 (realistic purple-gray shadow)
- R6: #F68C50 (local color)
- R7-R12: Progress toward white
- Controls: P3 (Display P3 gamut), RIM (edge light)

### Atmospheric Depth Indicator
- Height: 14px (hidden by default)
- Label: Text description of current depth zone
- Bar: 4px tall × 120px wide, gradient showing depth progression
- Zones: 
  - 0-15%: Close Character (gray)
  - 15-40%: Mid-Ground Recommended (orange)  
  - 40-70%: Far Hills (orange-red)
  - 70-100%: Horizon/Sky (red)

### Value Scale (9 Steps)
- V1: White [1.0, 1.0, 1.0]
- V9: Black [0.0, 0.0, 0.0]
- Linear progression in between

### HUE SHIFT GRID (Marco Bucci Style)
- Layout: 3 rows (☀️, ●, 🌙) × 7 columns
- Cell Size: 18x18px, 3px radius
- Row Labels:
  - ☀️: Warm Light → Shadows shift COOL
  - ●: Neutral → Pure value gradient  
  - 🌙: Cool Light → Shadows shift WARM
- Cell Colors: Dynamic based on hue shift settings

## Lighting Controls

### Key Light
- Color Button: [1.000, 0.953, 0.881] (Daylight)
- Intensity Slider: 0-100%, default 70%
- Temperature: 2000-10000K, default 5500K
- Tint: -100 to +100%, default 0%

### Ambient Light
- Color Button: [0.149, 0.471, 1.0] (Blue)
- Intensity Slider: 0-100%, default 20%

### Ground/Bounce
- Color Button: [1.0, 0.92, 0.82] (Warm)
- Intensity Slider: 0-100%, default 20%

### Exposure
- Slider: 0-6.0 EV, default 2.32 EV
- Each +1 EV doubles key light

### Atmospheric Perspective (Depth)
- Slider: 0-100%, default 0%
- Chroma reduced to 45% at far distance
- Hue shifted 15% toward ambient
- Lightness lifted toward 0.70
- R1 haze capped at 85%

### Tonemapping
- Options: Reinhard (default), Reinhard Luminance, ACES
- Button-style toggles, exclusive selection

## Material Properties

- Category Dropdown: Material library selector
- Material Cycler: Previous/Next material navigation
- Roughness: 0-100%, default 15%
- Metallic: 0-100%, default 0%
- SSS: 0-100%, default 60%
- AO: 0-100%, default 100% + K/L→AO toggle
- IOR: 1.0-2.5, default 1.50

## Local Palette System
- Maximum 24 local color chips
- Chip rows: 8 chips per row in QVBoxLayout wrapping
- Optional 60-30-10 bar below chips (shown when beneficial)
- Operations:
  - Ctrl+Click: Set foreground color
  - Right-click: Material picker/context menu
  - Ctrl+P: Add current foreground
  - Ctrl+L: Lock/unlock swatches
  - Ctrl+B: Capture material binding
  - Ctrl+Shift+B: Clear binding

## Special Notes

1. **Shadow Color**: R5 in shading ramp is #B99FB2 (purple-gray) NOT black or neutral gray - follows Jeremy Vickery's physical shading principles
2. **Atmospheric Perspective**: Applied to shadow/bounce colors and shading ramp, stronger in shadows (t→0)
3. **Active Indicator System**: Diagonal stripes (29°, 1.5px/3.5px) + corner brackets used consistently across UI
4. **Right Panel Toggle**: Animated resize between 350px (compact) and 650px (expanded) width using QPropertyAnimation (OutCubic, 220ms)
5. **No Sphere Preview**: Feature was removed in favor of enhanced shading ramp and material system
6. **Font**: Inter or system sans-serif, 10-11px for most text, 9px for labels
7. **Spacing**: Consistent 4px internal spacing, 8px section spacing, 2px toolbar item spacing
8. **Dividers**: Thin 1px lines (#2A2A2E) between major sections

## PyQt6 Implementation Notes

- Use dual import pattern: `try: from PyQt6 ... except: from PyQt5 ...`
- All panel headings: Plain text, no emoji/icons
- ColorBtn: Implement drawRect for sharp corners, custom paintEvent for active indicator
- ParameterSlider: Custom QSlider with 12px groove, 1.5px→5px animated thumb
- CollapsibleSection: QWidget with QVBoxLayout, animated show/hide
- ColorAtlasWidget: Custom widget for color selection grid
- ColorHealthVisual: Custom widget for material health visualization