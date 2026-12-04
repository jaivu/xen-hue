from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import Optional, Dict, Any, List
import math


# ═════════════════════════════════════════════════════════════════════════════
# ENUMS
# ═════════════════════════════════════════════════════════════════════════════

class ColorRole(Enum):
    """Semantic color roles for palette organization."""
    PRIMARY = "primary"
    SECONDARY = "secondary"
    ACCENT = "accent"
    RIM = "rim"
    BOUNCE = "bounce"
    SPECULAR = "specular"
    SHADOW = "shadow"
    NEUTRAL = "neutral"
    CUSTOM = "custom"


# ═════════════════════════════════════════════════════════════════════════════
# MATERIAL PROFILE
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class MaterialProfile:
    """Material properties for a local color binding.

    Canonical field names (use these everywhere):
        roughness, metallic, subsurface_scattering, ao_factor,
        hue_shift_amount, hue_shift_warmth,
        shadow_chroma_compression, highlight_expansion

    Design philosophy:
    - Serializable to/from dict (for JSON)
    - No methods except to_dict/from_dict
    - Default values match App class defaults
    - Future-proof: from_dict() ignores unknown keys
    """

    roughness: float = 0.5
    metallic: float = 0.0
    subsurface_scattering: float = 0.0
    ao_factor: float = 0.40
    hue_shift_amount: float = 0.35
    hue_shift_warmth: float = -0.2
    shadow_chroma_compression: float = 1.0
    highlight_expansion: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict for JSON serialization."""
        return asdict(self)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> 'MaterialProfile':
        """Create from dict with graceful defaults for missing keys.

        This allows loading old saves that don't have all fields.
        Unknown keys are silently ignored.
        """
        if not isinstance(data, dict):
            return MaterialProfile()

        defaults = {
            'roughness': 0.5,
            'metallic': 0.0,
            'subsurface_scattering': 0.0,
            'ao_factor': 0.40,
            'hue_shift_amount': 0.35,
            'hue_shift_warmth': -0.2,
            'shadow_chroma_compression': 1.0,
            'highlight_expansion': 1.0,
        }

        _ranges = {
            'roughness': (0.0, 1.0),
            'metallic': (0.0, 1.0),
            'subsurface_scattering': (0.0, 1.0),
            'ao_factor': (0.0, 1.0),
            'hue_shift_amount': (-1.0, 1.0),
            'hue_shift_warmth': (-1.0, 1.0),
            'shadow_chroma_compression': (0.0, 2.0),
            'highlight_expansion': (0.0, 2.0),
        }

        for key in defaults:
            if key in data:
                try:
                    val = float(data[key])
                except (ValueError, TypeError, OverflowError):
                    continue
                if not math.isfinite(val):
                    continue
                lo, hi = _ranges.get(key, (-1e6, 1e6))
                if val < lo:
                    val = lo
                if val > hi:
                    val = hi
                defaults[key] = val

        return MaterialProfile(**defaults)

    @staticmethod
    def default() -> 'MaterialProfile':
        """Explicit default profile (same as __init__ defaults)."""
        return MaterialProfile()


# ═════════════════════════════════════════════════════════════════════════════
# LOCAL COLOR SLOT
# ═════════════════════════════════════════════════════════════════════════════

class LocalColorSlot:
    """Wrapper: local color + optional material binding + semantic role.

    Why a class instead of tuple?
    - Explicit about what we're storing
    - Easy to extend later (e.g., add tags, history)
    - Clearer code: slot.color, slot.material (vs tuple[0], tuple[1])
    """

    __slots__ = ('color', 'material', 'role', 'name', '_raw_rgba', 'oklch', 
                 'warm_variant', 'cool_variant')

    def __init__(
        self,
        color,
        material: Optional[MaterialProfile] = None,
        role: ColorRole = ColorRole.PRIMARY,
        name: str = "",
        raw_rgba: Optional[tuple] = None,
        oklch: Optional[tuple] = None,
        warm_variant: Optional[tuple] = None,
        cool_variant: Optional[tuple] = None,
    ):
        """
        Args:
            color: ManagedColor from Krita
            material: Optional MaterialProfile for this local
            role: Semantic role for palette organization
            name: Optional display name
            raw_rgba: Fallback (r,g,b,a) floats in case color is invalid
            oklch: Canonical (L, hue, C) from the Wada Sanzo atlas, when the
                   color was sourced from the atlas (preserves the atlas
                   identity through canvas-space drift)
            warm_variant: Optional warm variant (r,g,b,a) - hue shifted toward orange
            cool_variant: Optional cool variant (r,g,b,a) - hue shifted toward blue/violet
        """
        self.color = color
        self.material = material
        self.role = role
        self.name = name
        self._raw_rgba = raw_rgba
        self.oklch = oklch
        self.warm_variant = warm_variant
        self.cool_variant = cool_variant

    def has_binding(self) -> bool:
        """True if this local has a material binding attached."""
        return self.material is not None

    def clear_binding(self):
        """Remove binding (reverts to using global on selection)."""
        self.material = None

    def set_binding(self, material: MaterialProfile):
        """Attach material binding to this local."""
        self.material = material

    def get_display_name(self) -> str:
        """Get display name for this slot."""
        if self.name:
            return self.name
        return self.role.value.capitalize()


# ═════════════════════════════════════════════════════════════════════════════
# PALETTE DESCRIPTION
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class PaletteDescription:
    """Output of palette interpretation. Pure data."""
    mood: str = ""
    harmony: str = ""
    temperature: str = ""
    value_structure: str = ""
    focal_note: str = ""
    observations: List[str] = field(default_factory=list)


# ═════════════════════════════════════════════════════════════════════════════
# MATERIAL LIBRARY
# ═════════════════════════════════════════════════════════════════════════════

MATERIAL_LIBRARY = {
    "metals": [
        ("gold",    "Gold",     MaterialProfile(roughness=0.10, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.35, hue_shift_warmth=0.45, highlight_expansion=1.4)),
        ("silver",  "Silver",   MaterialProfile(roughness=0.10, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.18, hue_shift_warmth=-0.40, shadow_chroma_compression=0.6, highlight_expansion=1.4)),
        ("copper",  "Copper",   MaterialProfile(roughness=0.12, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.42, hue_shift_warmth=0.55, shadow_chroma_compression=0.8, highlight_expansion=1.3)),
        ("brass",   "Brass",    MaterialProfile(roughness=0.15, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=0.50, shadow_chroma_compression=0.8, highlight_expansion=1.3)),
        ("bronze",  "Bronze",   MaterialProfile(roughness=0.20, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.35, hue_shift_warmth=0.30, shadow_chroma_compression=0.9, highlight_expansion=1.2)),
        ("steel",   "Steel",    MaterialProfile(roughness=0.20, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.15, hue_shift_warmth=-0.30, shadow_chroma_compression=0.7, highlight_expansion=1.2)),
        ("aluminum","Aluminum", MaterialProfile(roughness=0.15, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.10, hue_shift_warmth=-0.10, shadow_chroma_compression=0.7, highlight_expansion=1.1)),
        ("titanium","Titanium", MaterialProfile(roughness=0.12, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.10, shadow_chroma_compression=0.8, highlight_expansion=1.3)),
        ("chrome",  "Chrome",   MaterialProfile(roughness=0.05, metallic=1.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.25, hue_shift_warmth=0.00, shadow_chroma_compression=0.5, highlight_expansion=1.6)),
    ],
    "skin": [
        ("skin_light",  "Light",  MaterialProfile(roughness=0.45, metallic=0.0, subsurface_scattering=0.55, ao_factor=1.0, hue_shift_amount=0.45, hue_shift_warmth=-0.30, shadow_chroma_compression=0.4, highlight_expansion=1.3)),
        ("skin_medium", "Medium", MaterialProfile(roughness=0.58, metallic=0.0, subsurface_scattering=0.30, ao_factor=1.0, hue_shift_amount=0.33, hue_shift_warmth=-0.20, shadow_chroma_compression=1.0, highlight_expansion=1.0)),
        ("skin_dark",   "Dark",   MaterialProfile(roughness=0.70, metallic=0.0, subsurface_scattering=0.10, ao_factor=0.85, hue_shift_amount=0.25, hue_shift_warmth=-0.35, shadow_chroma_compression=0.3, highlight_expansion=0.6)),
    ],
    "cloth": [
        ("silk",   "Silk",    MaterialProfile(roughness=0.20, metallic=0.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.25, hue_shift_warmth=-0.15, highlight_expansion=1.5)),
        ("velvet", "Velvet",  MaterialProfile(roughness=0.75, metallic=0.0, subsurface_scattering=0.20, ao_factor=0.95, hue_shift_amount=0.50, hue_shift_warmth=-0.45, shadow_chroma_compression=0.5)),
        ("leather","Leather", MaterialProfile(roughness=0.40, metallic=0.0, subsurface_scattering=0.05, ao_factor=1.0, hue_shift_amount=0.35, hue_shift_warmth=0.20, shadow_chroma_compression=0.8, highlight_expansion=1.2)),
        ("cotton", "Cotton",  MaterialProfile(roughness=0.85, metallic=0.0, subsurface_scattering=0.05, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.00, shadow_chroma_compression=1.2, highlight_expansion=1.0)),
        ("wool",   "Wool",    MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.10, ao_factor=0.95, hue_shift_amount=0.25, hue_shift_warmth=-0.10, shadow_chroma_compression=1.3, highlight_expansion=0.8)),
        ("denim",  "Denim",   MaterialProfile(roughness=0.80, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.95, hue_shift_amount=0.30, hue_shift_warmth=-0.20, shadow_chroma_compression=1.1, highlight_expansion=1.0)),
        ("satin",  "Satin",   MaterialProfile(roughness=0.15, metallic=0.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=0.10, shadow_chroma_compression=0.9, highlight_expansion=1.6)),
    ],
    "wood": [
        ("oak",      "Oak",      MaterialProfile(roughness=0.65, metallic=0.0, subsurface_scattering=0.05, ao_factor=1.0, hue_shift_amount=0.30, hue_shift_warmth=-0.20)),
        ("mahogany", "Mahogany", MaterialProfile(roughness=0.30, metallic=0.0, subsurface_scattering=0.10, ao_factor=1.0, hue_shift_amount=0.55, hue_shift_warmth=0.30, shadow_chroma_compression=0.5, highlight_expansion=1.3)),
        ("walnut",   "Walnut",   MaterialProfile(roughness=0.50, metallic=0.0, subsurface_scattering=0.05, ao_factor=1.0, hue_shift_amount=0.45, hue_shift_warmth=0.25, shadow_chroma_compression=0.8, highlight_expansion=1.2)),
        ("cherry",   "Cherry",   MaterialProfile(roughness=0.40, metallic=0.0, subsurface_scattering=0.08, ao_factor=1.0, hue_shift_amount=0.50, hue_shift_warmth=0.40, shadow_chroma_compression=0.7, highlight_expansion=1.3)),
        ("teak",     "Teak",     MaterialProfile(roughness=0.35, metallic=0.0, subsurface_scattering=0.10, ao_factor=1.0, hue_shift_amount=0.45, hue_shift_warmth=0.30, shadow_chroma_compression=0.7, highlight_expansion=1.4)),
        ("ebony",    "Ebony",    MaterialProfile(roughness=0.55, metallic=0.0, subsurface_scattering=0.02, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.10, shadow_chroma_compression=0.6, highlight_expansion=1.0)),
    ],
    "hard": [
        ("concrete", "Concrete", MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.90, hue_shift_amount=0.10, hue_shift_warmth=0.00)),
        ("marble",   "Marble",   MaterialProfile(roughness=0.15, metallic=0.0, subsurface_scattering=0.30, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=-0.30, highlight_expansion=1.6)),
        ("granite",  "Granite",  MaterialProfile(roughness=0.55, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.90, hue_shift_amount=0.15, hue_shift_warmth=0.00, shadow_chroma_compression=1.1, highlight_expansion=1.1)),
        ("brick",    "Brick",    MaterialProfile(roughness=0.85, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.85, hue_shift_amount=0.35, hue_shift_warmth=0.30, shadow_chroma_compression=1.2, highlight_expansion=0.9)),
        ("ceramic",  "Ceramic",  MaterialProfile(roughness=0.20, metallic=0.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.30, hue_shift_warmth=0.00, shadow_chroma_compression=0.9, highlight_expansion=1.4)),
        ("rubber",   "Rubber",   MaterialProfile(roughness=0.95, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.95, hue_shift_amount=0.10, hue_shift_warmth=0.00, shadow_chroma_compression=1.2, highlight_expansion=0.9)),
    ],
    "glass": [
        ("glass",    "Glass",    MaterialProfile(roughness=0.05, metallic=0.0, subsurface_scattering=0.70, ao_factor=1.0, hue_shift_amount=0.30, hue_shift_warmth=0.00, shadow_chroma_compression=0.4, highlight_expansion=1.8)),
        ("frosted",  "Frosted",  MaterialProfile(roughness=0.40, metallic=0.0, subsurface_scattering=0.60, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.00, shadow_chroma_compression=0.6, highlight_expansion=1.3)),
        ("crystal",  "Crystal",  MaterialProfile(roughness=0.05, metallic=0.0, subsurface_scattering=0.80, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=0.20, shadow_chroma_compression=0.3, highlight_expansion=2.0)),
    ],
    "plastic": [
        ("plastic",      "Plastic",      MaterialProfile(roughness=0.25, metallic=0.0, subsurface_scattering=0.05, ao_factor=1.0, hue_shift_amount=0.35, hue_shift_warmth=0.00, shadow_chroma_compression=1.0, highlight_expansion=1.3)),
        ("matte_plastic","Matte Plastic",MaterialProfile(roughness=0.80, metallic=0.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.00, shadow_chroma_compression=1.1, highlight_expansion=0.9)),
    ],
    "organic": [
        ("leaf",     "Leaf",     MaterialProfile(roughness=0.70, metallic=0.0, subsurface_scattering=0.55, ao_factor=1.0, hue_shift_amount=0.50, hue_shift_warmth=-0.50, shadow_chroma_compression=0.6)),
        ("wax",      "Wax",      MaterialProfile(roughness=0.35, metallic=0.0, subsurface_scattering=0.75, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.30, highlight_expansion=1.4)),
        ("moss",     "Moss",     MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.30, ao_factor=0.85, hue_shift_amount=0.45, hue_shift_warmth=-0.40, shadow_chroma_compression=0.8, highlight_expansion=0.8)),
        ("bark",     "Bark",     MaterialProfile(roughness=0.85, metallic=0.0, subsurface_scattering=0.05, ao_factor=0.90, hue_shift_amount=0.30, hue_shift_warmth=-0.10, shadow_chroma_compression=1.2, highlight_expansion=0.8)),
        ("petal",    "Petal",    MaterialProfile(roughness=0.35, metallic=0.0, subsurface_scattering=0.65, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=-0.20, shadow_chroma_compression=0.5, highlight_expansion=1.4)),
        ("mushroom", "Mushroom", MaterialProfile(roughness=0.55, metallic=0.0, subsurface_scattering=0.45, ao_factor=0.95, hue_shift_amount=0.35, hue_shift_warmth=-0.30, shadow_chroma_compression=0.6, highlight_expansion=1.1)),
    ],
    "env": [
        ("snow",  "Snow",  MaterialProfile(roughness=0.80, metallic=0.0, subsurface_scattering=0.50, ao_factor=1.0, hue_shift_amount=0.15, hue_shift_warmth=0.30)),
        ("sand",  "Sand",  MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.0, ao_factor=1.0, hue_shift_amount=0.40, hue_shift_warmth=-0.30, shadow_chroma_compression=0.7)),
        ("water", "Water", MaterialProfile(roughness=0.05, metallic=0.0, subsurface_scattering=0.10, ao_factor=1.0, hue_shift_amount=0.30, hue_shift_warmth=-0.10, shadow_chroma_compression=0.5, highlight_expansion=1.8)),
        ("ice",   "Ice",   MaterialProfile(roughness=0.15, metallic=0.0, subsurface_scattering=0.60, ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.00, shadow_chroma_compression=0.5, highlight_expansion=1.5)),
        ("rock",  "Rock",  MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.85, hue_shift_amount=0.15, hue_shift_warmth=0.00, shadow_chroma_compression=1.2, highlight_expansion=0.9)),
        ("soil",  "Soil",  MaterialProfile(roughness=0.90, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.85, hue_shift_amount=0.30, hue_shift_warmth=0.30, shadow_chroma_compression=1.2, highlight_expansion=0.8)),
        ("rust",  "Rust",  MaterialProfile(roughness=0.60, metallic=0.0, subsurface_scattering=0.0, ao_factor=0.95, hue_shift_amount=0.45, hue_shift_warmth=0.50, shadow_chroma_compression=0.9, highlight_expansion=1.0)),
    ],
}

MATERIAL_FLAT = {}
for _cat, _materials in MATERIAL_LIBRARY.items():
    for _key, _name, _profile in _materials:
        MATERIAL_FLAT[_key] = _profile

CATEGORY_LABELS = {
    "metals": "Metal",
    "skin": "Skin",
    "cloth": "Cloth",
    "wood": "Wood",
    "hard": "Hard",
    "glass": "Glass",
    "plastic": "Plastic",
    "organic": "Leaf",
    "env": "Env",
}


def get_material_profile(key: str) -> MaterialProfile:
    return MATERIAL_FLAT.get(key, MaterialProfile.default())


def get_category_materials(category: str) -> list:
    return [(k, n) for k, n, _ in MATERIAL_LIBRARY.get(category, [])]


def blend_materials(a: MaterialProfile, b: MaterialProfile, t: float) -> MaterialProfile:
    """Linearly interpolate two material profiles (t in 0..1)."""
    t = max(0.0, min(1.0, t))
    u = 1.0 - t
    return MaterialProfile(
        roughness=u * a.roughness + t * b.roughness,
        metallic=u * a.metallic + t * b.metallic,
        subsurface_scattering=u * a.subsurface_scattering + t * b.subsurface_scattering,
        ao_factor=u * a.ao_factor + t * b.ao_factor,
        hue_shift_amount=u * a.hue_shift_amount + t * b.hue_shift_amount,
        hue_shift_warmth=u * a.hue_shift_warmth + t * b.hue_shift_warmth,
        shadow_chroma_compression=u * a.shadow_chroma_compression + t * b.shadow_chroma_compression,
        highlight_expansion=u * a.highlight_expansion + t * b.highlight_expansion,
    )


def get_material_name(key: str) -> str:
    """Look up display name for a material key."""
    profile = MATERIAL_FLAT.get(key)
    if profile is None:
        return key
    for cat_materials in MATERIAL_LIBRARY.values():
        for k, name, _ in cat_materials:
            if k == key:
                return name
    return key


# ═════════════════════════════════════════════════════════════════════════════
# WARM/COOL VARIANT GENERATION
# ═════════════════════════════════════════════════════════════════════════════

def generate_warm_cool_variants(base_rgba: tuple) -> tuple:
    """
    Generate warm and cool variants of a base color.
    
    Video theory: Temperature is relative - warm variant shifts toward orange/red,
    cool variant shifts toward blue/violet. Preserves relative idea from video.
    
    Args:
        base_rgba: (r, g, b, a) tuple in [0, 1]
    
    Returns:
        (warm_rgba, cool_rgba) - each is (r, g, b, a) tuple
    """
    try:
        from ..compute.color_kernel import rgb_to_oklch, oklch_to_rgb
    except ImportError:
        # Fallback if imports fail
        return base_rgba, base_rgba
    
    r, g, b, a = base_rgba
    L, h, C = rgb_to_oklch(r, g, b)
    
    # Warm: shift hue toward orange (+10°), increase saturation slightly
    warm_h = (h + math.radians(10.0)) % (2.0 * math.pi)
    warm_C = min(C * 1.05, 0.4)  # slight saturation boost, capped
    warm_r, warm_g, warm_b = oklch_to_rgb(L, warm_C, warm_h)
    warm_rgba = (max(0.0, min(1.0, warm_r)), max(0.0, min(1.0, warm_g)), 
                 max(0.0, min(1.0, warm_b)), a)
    
    # Cool: shift hue toward blue/violet (-10°), decrease saturation slightly
    cool_h = (h - math.radians(10.0)) % (2.0 * math.pi)
    cool_C = C * 0.95  # slight saturation reduction
    cool_r, cool_g, cool_b = oklch_to_rgb(L, cool_C, cool_h)
    cool_rgba = (max(0.0, min(1.0, cool_r)), max(0.0, min(1.0, cool_g)), 
                 max(0.0, min(1.0, cool_b)), a)
    
    return warm_rgba, cool_rgba


def apply_temp_variant_to_slot(slot: 'LocalColorSlot', temp_k: float, 
                                hue_shift_amount: float, grid_mode: int = 0) -> tuple:
    """
    Determine which variant to use based on temperature and grid mode.
    
    Returns:
        (r, g, b, a) tuple for the appropriate variant
    """
    if grid_mode == 1:  # ☀️ Warm light → use cool variant for shadows
        if slot.cool_variant:
            return slot.cool_variant
    elif grid_mode == 3:  # 🌙 Cool light → use warm variant for shadows
        if slot.warm_variant:
            return slot.warm_variant
    elif grid_mode == 0:  # Auto from temperature
        if temp_k < 4500:  # Warm light → cool shadows
            if slot.cool_variant:
                return slot.cool_variant
        elif temp_k > 6500:  # Cool light → warm shadows
            if slot.warm_variant:
                return slot.warm_variant
    # Neutral or no variant available - return base
    return slot._raw_rgba if slot._raw_rgba else (0.5, 0.5, 0.5, 1.0)
