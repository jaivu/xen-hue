from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import Optional, Dict, Any, List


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

    Design philosophy:
    - Serializable to/from dict (for JSON)
    - No methods except to_dict/from_dict
    - Default values match App class defaults
    - Future-proof: from_dict() ignores unknown keys
    """

    roughness: float = 0.5
    metallic: float = 0.0
    subsurface_scattering: float = 0.0
    ao_factor: float = 1.0
    hue_shift_amount: float = 0.35
    hue_shift_warmth: float = -0.2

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
            'ao_factor': 1.0,
            'hue_shift_amount': 0.35,
            'hue_shift_warmth': -0.2,
        }

        for key in defaults:
            if key in data:
                try:
                    defaults[key] = float(data[key])
                except (ValueError, TypeError):
                    pass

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

    __slots__ = ('color', 'material', 'role', 'name', '_raw_rgba')

    def __init__(
        self,
        color,
        material: Optional[MaterialProfile] = None,
        role: ColorRole = ColorRole.PRIMARY,
        name: str = "",
        raw_rgba: Optional[tuple] = None,
    ):
        """
        Args:
            color: ManagedColor from Krita
            material: Optional MaterialProfile for this local
            role: Semantic role for palette organization
            name: Optional display name
            raw_rgba: Fallback (r,g,b,a) floats in case color is invalid
        """
        self.color = color
        self.material = material
        self.role = role
        self.name = name
        self._raw_rgba = raw_rgba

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
