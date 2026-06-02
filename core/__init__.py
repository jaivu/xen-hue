"""Core layer - data models and base state management."""

from .models import (
    ColorRole,
    MaterialProfile,
    LocalColorSlot,
    PaletteDescription,
    MATERIAL_LIBRARY,
    MATERIAL_FLAT,
    CATEGORY_LABELS,
    get_material_profile,
    get_category_materials,
    blend_materials,
    get_material_name,
)

# Import utilities - many modules depend on these
from .utils import (
    UnimplementedError,
    Light,
    debounce,
    parse_color,
    q_to_managed_color,
    managed_to_q_color,
    copy_managed_color,
    get_managed_color_comps,
    set_managed_color_comps,
    delete_layout,
    get_color_idx,
    get_mixed_colors,
)

# Import application state
from .state import ApplicationState

__all__ = [
    'ColorRole',
    'MaterialProfile',
    'LocalColorSlot',
    'PaletteDescription',
    'MATERIAL_LIBRARY',
    'MATERIAL_FLAT',
    'CATEGORY_LABELS',
    'get_material_profile',
    'get_category_materials',
    'blend_materials',
    'get_material_name',
    'UnimplementedError',
    'Light',
    'debounce',
    'parse_color',
    'q_to_managed_color',
    'managed_to_q_color',
    'copy_managed_color',
    'get_managed_color_comps',
    'set_managed_color_comps',
    'delete_layout',
    'get_color_idx',
    'get_mixed_colors',
    'ApplicationState',
]
