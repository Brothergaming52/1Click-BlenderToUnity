"""
1Click Unity Material Exporter — Blender Addon
===============================================
Install via Edit > Preferences > Add-ons > Install, then enable.
Access: 3D Viewport > Sidebar (N) > 1Click tab.

Features
--------
• Folder picker persisted per .blend file
• Export Modes:
  - Auto (Smart): Direct copy for simple PBR; automatic Cycles bake-down
    for complex, procedural, masked, or Mix Shader materials
  - Bake-Down (URP Lit): Evaluates & bakes Base Color, Metallic, Roughness,
    Normal, AO, Emission, Height, and Opacity/Alpha cleanly (is_data=True
    for linear data maps; temporary Emission wiring so metals don't bake black)
  - Mask-Preserving (Layered): Decomposes Mix Shader / Mix masks (up to 4
    layers) into Layer0..3 PBR maps + packed RGBA MaskMap for Unity layered Lit
  - Both: Exports baked URP Lit maps AND mask-preserving layer/mask maps
• Multi-resolution resampling & RGBA BaseMap alpha packing
• Channel-aware Separate Color (ORM/MRO) extraction
• Non-blocking modal export with ESC cancel & clean datablock teardown
"""

from __future__ import annotations

bl_info = {
    "name":        "1Click Unity Material Exporter",
    "author":      "1Click",
    "version":     (3, 0, 0),
    "blender":     (4, 0, 0),
    "location":    "View3D › Sidebar › 1Click",
    "description": "Export simple, complex, procedural & masked materials to Unity 6 URP in one click",
    "category":    "Material",
}

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass, field
import bpy
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel, PropertyGroup


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────
MAX_GROUP_DEPTH = 32
MAX_LAYERED_LAYERS = 4

_CHANNEL_PRIORITY: dict[str, int] = {
    "Albedo": 100, "Roughness": 100, "Metallic": 100,
    "Normal": 100, "Occlusion": 100, "Height": 100,
    "Emission": 100, "Specular": 100, "Opacity": 100,
    "Mask": 50, "Texture": 10,
}

# Socket keywords → Unity channel (order matters: specific multi-word first!)
_SOCKET_CHANNEL: list[tuple[tuple[str, ...], str]] = [
    (("emission color", "emission", "emit"),                     "Emission"),
    (("ambient occlusion", "ambient_occ", "occlusion"),          "Occlusion"),
    (("base color", "diffuse color", "albedo"),                  "Albedo"),
    (("roughness",),                                             "Roughness"),
    (("metallic",),                                              "Metallic"),
    (("normal",),                                                "Normal"),
    (("height", "displacement"),                                 "Height"),
    (("specular ior level", "specular tint", "specular"),        "Specular"),
    (("alpha", "opacity", "transmission weight"),                "Opacity"),
]

# Shader types where a bare "Color" socket means Albedo
_COLOR_ALBEDO_SHADERS = frozenset({
    "BSDF_DIFFUSE", "BSDF_GLOSSY", "BSDF_ANISOTROPIC", "BSDF_GLASS",
    "BSDF_TRANSLUCENT", "BSDF_REFRACTION", "BSDF_TOON", "BSDF_SHEEN",
    "SUBSURFACE_SCATTERING",
})

# Sockets on Principled/other shaders that should NOT map to Albedo/Specular
_IGNORED_SOCKETS = frozenset({
    "subsurface color", "subsurface radius", "coat tint", "sheen tint",
    "tangent", "anisotropic", "anisotropic rotation",
})

# Filename suffix/token rules → Unity channel (specific maps BEFORE generic Albedo)
_NAME_SUFFIXES: list[tuple[tuple[str, ...], str]] = [
    (("_metallicsmoothness", "_metallic_smoothness",
      "_metallicgloss", "_metallic_gloss"),                               "MetallicSmoothness"),
    (("_coatmap", "_clearcoat", "_clearcoatmap"),                         "CoatMap"),
    (("_detailnormal", "_detail_normal", "_detailnrm"),                   "DetailNormal"),
    (("_detailalbedo", "_detail_albedo"),                                 "DetailAlbedo"),
    (("_detailmask", "_detail_mask"),                                     "DetailMask"),
    (("_normal_map", "_normalmap", "_normal", "_norm", "_nrm",
      "_nml", "_nor", "_n"),                                              "Normal"),
    (("_roughness", "_rough", "_rgh", "_r"),                              "Roughness"),
    (("_metallic", "_metalness", "_metal", "_met"),                       "Metallic"),
    (("_ambient_occlusion", "_ambient_occ", "_occlusion", "_occ", "_ao"), "Occlusion"),
    (("_displacement", "_height", "_disp", "_bump", "_hgt"),              "Height"),
    (("_emission", "_emissive", "_emit"),                                 "Emission"),
    (("_specular", "_spec"),                                              "Specular"),
    (("_opacity", "_alpha", "_transparency"),                             "Opacity"),
    (("_maskmap", "_mask", "_blend", "_factor", "_fac"),                  "Mask"),
    (("_albedo", "_basecolor", "_base_color", "_diffuse", "_diff",
      "_basemap", "_color_map", "_colormap", "_color", "_col", "_base"),  "Albedo"),
]

# Principled BSDF socket aliases across Blender 3.x / 4.x / 5.x
_BSDF_ALIASES: dict[str, list[str]] = {
    "BaseColor":        ["Base Color", "Color"],
    "Metallic":         ["Metallic"],
    "Roughness":        ["Roughness"],
    "EmissionColor":    ["Emission Color", "Emission"],
    "EmissionStrength": ["Emission Strength"],
    "Alpha":            ["Alpha"],
    "IOR":              ["IOR"],
    "Specular":         ["Specular IOR Level", "Specular"],
    "CoatWeight":       ["Coat Weight", "Clearcoat"],
    "CoatRoughness":    ["Coat Roughness", "Clearcoat Roughness"],
    "SubsurfaceWeight": ["Subsurface Weight", "Subsurface"],
    "SheenWeight":      ["Sheen Weight", "Sheen"],
}

# Passthrough node types (follow outputs during graph traversal)
_PASSTHROUGH_TYPES = frozenset({
    "REROUTE", "VALTORGB", "CURVE_RGB", "CURVE_FLOAT", "FLOAT_CURVE",
    "VECTOR_CURVE", "HUE_SAT", "INVERT", "MIX_RGB", "MIX", "MATH",
    "RGBTOBW", "SEPRGB", "COMBRGB", "SEPARATE_COLOR", "COMBINE_COLOR",
    "SEPXYZ", "COMBXYZ", "VECTOR_MATH", "VECTOR_ROTATE", "CLAMP",
    "MAP_RANGE", "GAMMA", "BRIGHT_CONTRAST", "EXPOSURE", "TONEMAP",
    "AMBIENT_OCCLUSION", "SHADER_TO_RGB",
})

# Procedural / complex node types that require Cycles baking for full fidelity
_COMPLEX_NODE_TYPES = frozenset({
    "TEX_NOISE", "TEX_VORONOI", "TEX_WAVE", "TEX_MUSGRAVE", "TEX_MAGIC",
    "TEX_CHECKER", "TEX_BRICK", "TEX_GRADIENT", "TEX_WHITE_NOISE",
    "TEX_GABOR", "TEX_SKY", "TEX_POINTDENSITY", "TEX_ENVIRONMENT",
    "NEW_GEOMETRY", "OBJECT_INFO", "VERTEX_COLOR", "ATTRIBUTE",
    "AMBIENT_OCCLUSION", "BEVEL", "FRESNEL", "LAYER_WEIGHT",
    "WIREFRAME", "HAIR_INFO", "PARTICLE_INFO", "CURVE_INFO",
    "VALTORGB", "CURVE_RGB", "CURVE_FLOAT", "FLOAT_CURVE", "VECTOR_CURVE",
    "HUE_SAT", "INVERT", "MIX_RGB", "MIX", "MATH", "RGBTOBW",
    "SEPRGB", "COMBRGB", "SEPARATE_COLOR", "COMBINE_COLOR",
    "CLAMP", "MAP_RANGE", "GAMMA", "BRIGHT_CONTRAST", "EXPOSURE",
    "MIX_SHADER", "ADD_SHADER", "SHADER_TO_RGB",
})

_NON_PRINCIPLED_SHADERS = frozenset({
    "BSDF_DIFFUSE", "BSDF_GLOSSY", "BSDF_ANISOTROPIC", "BSDF_GLASS",
    "BSDF_TRANSPARENT", "BSDF_REFRACTION", "BSDF_TRANSLUCENT",
    "BSDF_TOON", "BSDF_HAIR", "BSDF_HAIR_PRINCIPLED", "BSDF_SHEEN",
    "EMISSION", "SUBSURFACE_SCATTERING",
})

_COLOR_COMP_INDEX: dict[str, int] = {
    "red": 0, "r": 0,
    "green": 1, "g": 1,
    "blue": 2, "b": 2,
    "alpha": 3, "a": 3,
}


@dataclass
class TextureRef:
    """Resolved image texture reference, including optional packed RGBA sub-channel."""
    image: bpy.types.Image
    channel: str
    component: int | None = None   # 0=R, 1=G, 2=B, 3=A, None=RGB/grayscale
    node_name: str = ""
    score: int = 100


@dataclass
class LayerDescriptor:
    """One extracted PBR layer (used by Mask-Preserving export)."""
    index: int
    name: str
    prefix: str
    bsdf_values: dict
    textures: dict[str, str] = field(default_factory=dict)  # channel → filename
    uv_scale: tuple[float, float] = (1.0, 1.0)
    uv_offset: tuple[float, float] = (0.0, 0.0)
    uv_pan_speed: tuple[float, float] = (0.0, 0.0)
    normal2_pan_speed: tuple[float, float] = (0.0, 0.0)
    normal2_uv_scale: tuple[float, float] = (1.0, 1.0)
    triplanar: bool = False
    height_map: str = ""


# ─────────────────────────────────────────────────────────────────────────────
# ADDON SETTINGS  (PropertyGroup stored on bpy.types.Scene)
# ─────────────────────────────────────────────────────────────────────────────

def _apply_unity_preset(settings, _context):
    preset = getattr(settings, "unity_preset", "UNITY_MINIMAL")
    if preset == "UNITY_MINIMAL":
        settings.exp_albedo = True
        settings.exp_normal = True
        settings.exp_metallic_smooth = True
        settings.exp_smooth_standalone = False
        settings.exp_height = True
        settings.exp_occlusion = True
        settings.exp_emission = True
        settings.exp_specular = False
        settings.exp_opacity = True
        settings.exp_clearcoat = True
        settings.exp_detail_maps = True
        settings.pack_base_alpha = True
        settings.exp_fbx = True
        settings.export_vertex_colors = True
        settings.generate_shader_graph = True
        settings.exp_flipbook = True
        settings.subfolder_per_object = True
        settings.exp_original_files = False
        settings.exp_unity_mat = False
        settings.exp_guide = False
    elif preset == "FULL":
        settings.exp_unity_mat = True
        settings.exp_guide = True


class ONECLK_Settings(PropertyGroup):
    package_name: StringProperty(
        name        = "Package Name",
        description = "Top-level folder name inside Output Folder holding all selected objects and optional C# setup script",
        default     = "",
    )

    output_dir: StringProperty(
        name        = "Output Folder",
        description = "Folder where exported package/textures will be written",
        subtype     = "DIR_PATH",
        default     = r"D:\1Click\textures_go_here",
    )

    unity_preset: EnumProperty(
        name        = "Preset",
        description = "Choose between exporting only Unity-essential files or all templates & guides",
        items       = [
            ("UNITY_MINIMAL", "Unity Only (Needed)",
             "Export ONLY meshes, needed Unity textures (.png), and manifests — skips .mat templates, guides, standalone opacity/masks, and duplicate composite bakes"),
            ("FULL", "Full (All Files & Templates)",
             "Export composite + layered textures, .mat YAML templates, individual masks, and markdown alignment guide"),
        ],
        default     = "UNITY_MINIMAL",
        update      = _apply_unity_preset,
    )

    export_mode: EnumProperty(
        name        = "Pipeline Mode",
        description = "How complex, layered, or masked Blender materials are exported to Unity",
        items       = [
            ("AUTO", "Auto (Smart)",
             "Direct copy for simple PBR; automatic Cycles bake-down for complex/procedural/masked graphs"),
            ("BAKE_DOWN", "Bake-Down (URP Lit)",
             "Evaluate & bake full shader graph (metals, masks, ramps, groups) into clean URP Lit maps"),
            ("MASK_PRESERVING", "Mask-Preserving (Layered)",
             "Export individual layer maps + packed RGBA MaskMap for Unity layered shaders"),
            ("BOTH", "Both (Baked + Layered)",
             "Export baked URP Lit maps AND mask-preserving layer/mask maps"),
        ],
        default     = "AUTO",
    )

    alpha_mode: EnumProperty(
        name        = "Alpha / Opacity",
        description = "How transparency/cutout opacity maps are flagged for Unity URP",
        items       = [
            ("AUTO", "Auto Detect", "Detect Cutout/Transparent when Opacity/Alpha varies below 1.0"),
            ("OPAQUE", "Opaque", "Treat material as opaque"),
            ("CUTOUT", "Alpha Clip (Cutout)", "Enable Alpha Clipping in Unity"),
            ("TRANSPARENT", "Transparent", "Enable Transparent surface blending in Unity"),
        ],
        default     = "AUTO",
    )

    udim_mode: EnumProperty(
        name        = "UDIM Tiles",
        description = "How UDIM multi-tile textures (image.source == 'TILED') are handled for Unity",
        items       = [
            ("REPACK_UV0", "Repack to UV0 (Bake)",
             "Pack UDIM UV tiles into [0,1] on exported mesh and bake single texture set"),
            ("PER_TILE", "Export Per-Tile",
             "Export each UDIM tile (1001..100N) individually"),
        ],
        default     = "REPACK_UV0",
    )

    # ── Export items (shown as checkboxes in the options box) ──
    exp_albedo: BoolProperty(name="Albedo / Base Color",   default=True)
    exp_normal: BoolProperty(name="Normal Map",            default=True)
    exp_metallic_smooth: BoolProperty(
        name="Metallic-Smoothness (packed)",
        description="Packs R=Metallic G=AO B=0 A=(1-Roughness) → Unity _MetallicGlossMap",
        default=True)
    exp_smooth_standalone: BoolProperty(
        name="Smoothness (standalone)",
        description="Grayscale (1-Roughness) .png",
        default=False)
    exp_height: BoolProperty(name="Height / Displacement", default=True)
    exp_occlusion: BoolProperty(name="Ambient Occlusion",  default=True)
    exp_emission: BoolProperty(name="Emission",             default=True)
    exp_specular: BoolProperty(name="Specular",             default=False)
    exp_opacity:  BoolProperty(name="Opacity / Alpha",      default=True)
    exp_clearcoat: BoolProperty(
        name="Clear Coat (ComplexLit)",
        description="Bake CoatMask + CoatSmoothness when Coat Weight > 0",
        default=True)
    exp_detail_maps: BoolProperty(
        name="Detail Maps (Bump Chains)",
        description="Extract chained micro Bump/high-tiling detail normals to URP _DetailNormalMap",
        default=True)
    pack_base_alpha: BoolProperty(
        name="Pack Alpha into Albedo",
        description="Embed Opacity/Alpha into Albedo PNG alpha channel for URP _BaseMap",
        default=True)
    export_vertex_colors: BoolProperty(
        name="Export Vertex Colors (.fbx)",
        description="Include mesh Color Attributes in FBX for vertex-color mask blending",
        default=True)
    generate_shader_graph: BoolProperty(
        name="Generate Shader Graph (Animated/Custom)",
        description="Flag Unity to generate an editable .shadergraph via Reflection when animations/custom math exist",
        default=True)
    exp_flipbook: BoolProperty(
        name="Animated Loops as Flipbook",
        description="Pack animated procedural loops (4D Noise/ColorRamp) or image sequences into a sprite-sheet atlas",
        default=True)
    use_bake_cache: BoolProperty(
        name="Cache Node Graph Bakes",
        description="Reuse cached Cycles bakes when node sub-graph hash matches",
        default=True)
    exp_original_files: BoolProperty(
        name="Original Source Files",
        description="Also copy the raw source texture files as-is (off by default to avoid duplicates in Unity)",
        default=False)
    exp_fbx: BoolProperty(
        name="Export Mesh (.fbx)",
        description="Export the target object as a Unity-ready .fbx alongside textures",
        default=True)
    subfolder_per_object: BoolProperty(
        name="Subfolder per Object",
        description="Store FBX, textures, and metadata inside <Output>/<ObjectName>/ so exports stay organized",
        default=True)
    exp_unity_mat: BoolProperty(
        name=".mat YAML (URP + Standard)",
        description="Generate Unity material YAML template files",
        default=False)
    exp_csharp: BoolProperty(
        name="Root C# Setup Script (.cs)",
        description="Generate one toggleable Unity C# package setup script inside the top-level package folder",
        default=True)
    exp_guide:  BoolProperty(
        name="Alignment Guide (.md)",
        description="Write a markdown cheat-sheet for Unity texture slots",
        default=False)

    # ── Quality ──
    bake_resolution: IntProperty(
        name="Bake Resolution",
        description="Pixel size for baked maps and procedural masks (power of 2 recommended)",
        default=2048, min=64, max=8192, subtype="PIXEL")
    pack_resolution: IntProperty(
        name="Pack Resolution",
        description="Force a fixed resolution for channel-packed maps (0 = auto from source)",
        default=0, min=0, max=8192, subtype="PIXEL")
    bake_samples: IntProperty(
        name="Bake AA Samples",
        description="Cycles samples for EMIT/Normal channel bakes (higher = smoother masks & bevels)",
        default=16, min=1, max=256)
    flipbook_frames: IntProperty(
        name="Flipbook Frames",
        description="Number of animation frames sampled into Flipbook sprite-sheet atlases",
        default=16, min=4, max=64)
    flipbook_fps: FloatProperty(
        name="Flipbook FPS",
        description="Playback speed (frames per second) exposed on Unity Flipbook Shader Graphs",
        default=12.0, min=1.0, max=60.0)
    auto_bake: BoolProperty(
        name="Auto-Bake Procedural Materials",
        description="When enabled in Auto mode, bake procedural/complex materials automatically",
        default=True)

    # ── UI state ──
    options_expanded: BoolProperty(name="Expand Options", default=True)
    quality_expanded: BoolProperty(name="Expand Quality",  default=False)
    is_exporting:  BoolProperty(name="Exporting", default=False, options={"SKIP_SAVE"})
    progress:      FloatProperty(name="Progress", default=0.0, min=0.0, max=100.0,
                                 subtype="PERCENTAGE", options={"SKIP_SAVE"})
    last_status:   StringProperty(default="")
    last_warnings: StringProperty(default="")
    last_errors:   StringProperty(default="")


# ─────────────────────────────────────────────────────────────────────────────
# UTILITY
# ─────────────────────────────────────────────────────────────────────────────

def _log(msg: str) -> None:
    print(f"[1Click Exporter] {msg}")


def sanitize(name: str) -> str:
    """Sanitize names identically to Unity C# OneClickUtils.Sanitize."""
    if not name:
        return ""
    chars = [c if (c.isalnum() or c in "_-") else "_" for c in name]
    out = "".join(chars)
    while "__" in out:
        out = out.replace("__", "_")
    return out.strip("_")


def _image_ext(image: bpy.types.Image) -> str:
    src = bpy.path.abspath(image.filepath) if getattr(image, "filepath", "") else ""
    if src:
        ext = os.path.splitext(src)[1].lower()
        if ext in (".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".exr", ".hdr"):
            return ext
    return {
        "PNG": ".png", "JPEG": ".jpg", "TARGA": ".tga", "TARGA_RAW": ".tga",
        "TIFF": ".tif", "OPEN_EXR": ".exr", "OPEN_EXR_MULTILAYER": ".exr",
        "HDR": ".hdr", "BMP": ".bmp",
    }.get(getattr(image, "file_format", "PNG"), ".png")


def _create_temp_image(name: str, w: int, h: int, is_data: bool,
                       alpha: bool = True, float_buffer: bool = False) -> bpy.types.Image:
    """Create an internal image with explicit Linear (Non-Color) or sRGB colorspace."""
    img = bpy.data.images.new(
        name, width=w, height=h, alpha=alpha,
        float_buffer=float_buffer, is_data=is_data,
    )
    try:
        img.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    except Exception:
        pass
    return img


def _safe_remove_image(img: bpy.types.Image | None) -> None:
    if img and img.name in bpy.data.images:
        try:
            bpy.data.images.remove(img)
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# OBJECT + MATERIAL RESOLUTION
# ─────────────────────────────────────────────────────────────────────────────

def _has_mats(o: bpy.types.Object) -> bool:
    return bool(getattr(o, "material_slots", None) and
                any(s.material for s in o.material_slots))


def get_target_object(context: bpy.types.Context) -> bpy.types.Object | None:
    ao = context.active_object
    if ao and ao.type == "MESH" and _has_mats(ao):
        return ao
    for o in context.selected_objects:
        if o.type == "MESH" and _has_mats(o):
            return o
    for o in context.scene.objects:
        if o.type == "MESH" and _has_mats(o):
            return o
    for o in context.scene.objects:
        if _has_mats(o):
            return o
    return None


def get_target_objects(context: bpy.types.Context) -> tuple[list[bpy.types.Object], list[str]]:
    """Return all selected mesh objects with materials (active first), plus names of skipped selected meshes."""
    targets: list[bpy.types.Object] = []
    skipped_no_mat: list[str] = []
    seen: set[int] = set()

    ao = context.active_object
    selected = list(getattr(context, "selected_objects", []) or [])
    if ao and ao in selected:
        ordered = [ao] + [o for o in selected if o != ao]
    else:
        ordered = selected

    for o in ordered:
        if o.type != "MESH" or id(o) in seen:
            continue
        seen.add(id(o))
        if _has_mats(o):
            targets.append(o)
        else:
            skipped_no_mat.append(o.name)

    if not targets and not skipped_no_mat:
        fallback = get_target_object(context)
        if fallback is not None:
            targets.append(fallback)
    return targets, skipped_no_mat


def _blender_to_unity_transform(obj: bpy.types.Object) -> dict:
    """Convert Blender world transform (Z-up, +Y fwd) to Unity coordinates matching FBX bake_space_transform."""
    loc, rot, scale = obj.matrix_world.decompose()
    pos = [-float(loc.x), float(loc.z), -float(loc.y)]
    # Basis M maps (x,y,z)_bl -> (-x, z, -y)_un (det=-1); axial vector maps by det(M)*M = (+x, -z, +y)
    from mathutils import Quaternion
    qu = Quaternion((rot.w, rot.x, -rot.z, rot.y))
    e = qu.to_euler('ZXY')
    return {
        "position": [round(v, 5) for v in pos],
        "rotation_euler": [round(math.degrees(e.x), 4), round(math.degrees(e.y), 4), round(math.degrees(e.z), 4)],
        "scale": [round(float(scale.x), 5), round(float(scale.z), 5), round(float(scale.y), 5)],
    }


def get_main_material(obj: bpy.types.Object | None) -> bpy.types.Material | None:
    if not obj:
        mats = [m for m in bpy.data.materials if m]
        return mats[0] if mats else None
    am = getattr(obj, "active_material", None)
    if am:
        return am
    if obj.type == "MESH" and obj.data.polygons and obj.material_slots:
        counts: dict[int, int] = {}
        for poly in obj.data.polygons:
            counts[poly.material_index] = counts.get(poly.material_index, 0) + 1
        for idx, _ in sorted(counts.items(), key=lambda kv: kv[1], reverse=True):
            if 0 <= idx < len(obj.material_slots):
                m = obj.material_slots[idx].material
                if m:
                    return m
    for slot in getattr(obj, "material_slots", []):
        if slot.material:
            return slot.material
    mats = [m for m in bpy.data.materials if m]
    return mats[0] if mats else None


def get_object_materials(obj: bpy.types.Object | None) -> list[bpy.types.Material]:
    """Return unique materials on obj, starting with the main material."""
    main = get_main_material(obj)
    mats: list[bpy.types.Material] = []
    seen: set[int] = set()
    if main:
        mats.append(main)
        seen.add(id(main))
    if obj and getattr(obj, "material_slots", None):
        for slot in obj.material_slots:
            m = slot.material
            if m and id(m) not in seen:
                mats.append(m)
                seen.add(id(m))
    return mats


# ─────────────────────────────────────────────────────────────────────────────
# NODE GRAPH TRAVERSAL & CLASSIFICATION
# ─────────────────────────────────────────────────────────────────────────────

def _sock_to_channel(socket_name: str, node_type: str = "") -> str | None:
    ln = socket_name.strip().lower()
    if ln in _IGNORED_SOCKETS:
        return None
    for keywords, ch in _SOCKET_CHANNEL:
        if any(k in ln for k in keywords):
            return ch
    if ln == "color" and node_type in _COLOR_ALBEDO_SHADERS:
        return "Albedo"
    return None


def _name_to_channel(name: str) -> str | None:
    stem = "_" + name.lower().replace(" ", "_").replace("-", "_")
    # Strip trailing resolution tags like _2k, _4k, _8k, _1k when matching suffix
    parts = stem.split("_")
    while len(parts) > 2 and parts[-1] in ("1k", "2k", "4k", "8k", "512", "1024", "2048", "4096", "8192"):
        parts.pop()
    trimmed = "_".join(parts)

    # 1) Suffix match first (prevents Rough_Concrete_Albedo matching _rough)
    for suffixes, ch in _NAME_SUFFIXES:
        for suf in suffixes:
            if trimmed.endswith(suf) or stem.endswith(suf):
                return ch

    # 2) Substring fallback with _ boundaries
    bounded = stem + "_"
    for suffixes, ch in _NAME_SUFFIXES:
        for suf in suffixes:
            if (suf + "_") in bounded:
                return ch
    return None


def _socket_matches_group(sock_name: str, candidates) -> list:
    low = sock_name.lower()
    exact = [s for s in candidates if s.name.lower() == low]
    return exact or [s for s in candidates if low in s.name.lower()]


def _traverse_graph(node: bpy.types.Node,
                    initial_gstack: tuple[bpy.types.Node, ...] = ()) -> tuple[str, int | None]:
    """BFS outward from an image node across passthroughs and Node Groups.

    Returns (UnityChannel, source_component_index_or_None).
    """
    # (link, depth, gstack, source_component)
    frontier: list[tuple[bpy.types.NodeLink, int, tuple[bpy.types.Node, ...], int | None]] = [
        (link, 0, initial_gstack, None)
        for out_sock in node.outputs
        for link in out_sock.links
    ]
    visited: set[tuple] = set()

    while frontier:
        link, depth, gstack, comp = frontier.pop(0)
        if depth > MAX_GROUP_DEPTH:
            continue

        try:
            key = (
                link.from_node.as_pointer(),
                link.from_socket.identifier,
                link.to_node.as_pointer(),
                link.to_socket.identifier,
                tuple(g.as_pointer() for g in gstack),
                comp,
            )
        except Exception:
            continue
        if key in visited:
            continue
        visited.add(key)

        to_node = link.to_node
        to_sock_name = link.to_socket.name
        to_sock_low = to_sock_name.strip().lower()
        from_sock_low = link.from_socket.name.strip().lower()

        # Detect Separate Color / SepRGB channel extraction
        if to_node.type in ("SEPARATE_COLOR", "SEPRGB"):
            for s in to_node.outputs:
                sub_comp = _COLOR_COMP_INDEX.get(s.name.strip().lower(), comp)
                for lnk in s.links:
                    frontier.append((lnk, depth + 1, gstack, sub_comp))
            continue

        # Direct shader socket
        if to_node.type in (
            "BSDF_PRINCIPLED", "OUTPUT_MATERIAL", *_NON_PRINCIPLED_SHADERS
        ):
            ch = _sock_to_channel(to_sock_name, to_node.type)
            if ch:
                return ch, comp
            continue

        # Normal Map node
        if to_node.type == "NORMAL_MAP":
            if to_sock_low in ("strength", "fac", "factor"):
                return "Mask", comp
            for s in to_node.outputs:
                for lnk in s.links:
                    ch = _sock_to_channel(lnk.to_socket.name, lnk.to_node.type)
                    if ch:
                        return ch, comp
            return "Normal", comp

        # Bump node
        if to_node.type == "BUMP":
            if to_sock_low == "height":
                return "Height", comp
            if to_sock_low == "normal":
                for s in to_node.outputs:
                    for lnk in s.links:
                        frontier.append((lnk, depth + 1, gstack, comp))
                return "Normal", comp
            return "Mask", comp

        # Displacement node
        if to_node.type == "DISPLACEMENT":
            if to_sock_low == "height":
                return "Height", comp
            continue

        # Ambient Occlusion node
        if to_node.type == "AMBIENT_OCCLUSION":
            if to_sock_low in ("color", "ao", "distance"):
                # Follow downstream just in case, but prefer Occlusion if filename/hint agrees
                return "Occlusion", comp

        # Mix / Mix Shader factor inputs represent masks!
        if to_node.type in ("MIX", "MIX_RGB", "MIX_SHADER"):
            if to_sock_low in ("factor", "fac"):
                return "Mask", comp
            for s in to_node.outputs:
                for lnk in s.links:
                    frontier.append((lnk, depth + 1, gstack, comp))
            continue

        # Add Shader
        if to_node.type == "ADD_SHADER":
            for s in to_node.outputs:
                for lnk in s.links:
                    frontier.append((lnk, depth + 1, gstack, comp))
            continue

        # Passthrough math/color nodes
        if to_node.type in _PASSTHROUGH_TYPES:
            # Propagate component if coming out of Combine Color? Usually reset on combine
            next_comp = None if to_node.type in ("COMBINE_COLOR", "COMBRGB", "COMBXYZ") else comp
            for s in to_node.outputs:
                for lnk in s.links:
                    frontier.append((lnk, depth + 1, gstack, next_comp))
            continue

        # Enter Node Group
        if to_node.type == "GROUP" and getattr(to_node, "node_tree", None):
            gt = to_node.node_tree
            new_stack = gstack + (to_node,)
            for inner in gt.nodes:
                if inner.type == "GROUP_INPUT":
                    for inner_out in _socket_matches_group(to_sock_name, inner.outputs):
                        for lnk in inner_out.links:
                            frontier.append((lnk, depth + 1, new_stack, comp))
            continue

        # Exit Node Group back to parent
        if to_node.type == "GROUP_OUTPUT" and gstack:
            parent_group = gstack[-1]
            parent_stack = gstack[:-1]
            for out_sock in _socket_matches_group(to_sock_name, parent_group.outputs):
                for lnk in out_sock.links:
                    frontier.append((lnk, depth + 1, parent_stack, comp))
            continue

    return "Texture", None


def classify_image_node(node: bpy.types.Node,
                        gstack: tuple[bpy.types.Node, ...] = ()) -> TextureRef:
    ch, comp = _traverse_graph(node, gstack)
    if ch == "Texture":
        img_name = ""
        if getattr(node, "image", None):
            fp = bpy.path.abspath(node.image.filepath) if node.image.filepath else ""
            img_name = os.path.splitext(os.path.basename(fp))[0] if fp else node.image.name
        if not img_name and node.label:
            img_name = node.label
        if img_name:
            fc = _name_to_channel(img_name)
            if fc and fc != "MetallicSmoothness":
                ch = fc
    return TextureRef(
        image=node.image,
        channel=ch,
        component=comp,
        node_name=node.name,
        score=_CHANNEL_PRIORITY.get(ch, 10),
    )


# ─────────────────────────────────────────────────────────────────────────────
# MATERIAL TEXTURE COLLECTION & COMPLEXITY ANALYSIS
# ─────────────────────────────────────────────────────────────────────────────

def collect_material_texture_refs(material: bpy.types.Material,
                                  warnings: list[str] | None = None) -> dict[str, TextureRef]:
    """Walk material & nested groups, returning channel → TextureRef."""
    if not material or not material.node_tree:
        return {}

    bucket: dict[str, list[TextureRef]] = {}
    seen_entries: set[tuple[int, str, int | None]] = set()
    visited_trees: set[tuple[int, int]] = set()

    def _walk(tree: bpy.types.NodeTree, depth: int, gstack: tuple[bpy.types.Node, ...]) -> None:
        tkey = (tree.as_pointer(), depth)
        if tkey in visited_trees or depth > MAX_GROUP_DEPTH:
            return
        visited_trees.add(tkey)

        for nd in tree.nodes:
            if nd.type in ("TEX_IMAGE", "TEX_ENVIRONMENT"):
                img = getattr(nd, "image", None)
                if img is None:
                    continue
                ref = classify_image_node(nd, gstack)
                entry_key = (img.as_pointer(), ref.channel, ref.component)
                if entry_key in seen_entries:
                    continue
                seen_entries.add(entry_key)
                bucket.setdefault(ref.channel, []).append(ref)
            elif nd.type == "GROUP" and getattr(nd, "node_tree", None):
                _walk(nd.node_tree, depth + 1, gstack + (nd,))

    _walk(material.node_tree, 0, ())

    result: dict[str, TextureRef] = {}
    for ch, entries in bucket.items():
        entries.sort(key=lambda e: e.score, reverse=True)
        result[ch] = entries[0]
        if len(entries) > 1 and warnings is not None and ch != "Mask":
            extras = [e.node_name for e in entries[1:]]
            warnings.append(
                f"Channel '{ch}': {len(entries)} candidates found; "
                f"using '{entries[0].node_name}', ignoring: {extras}"
            )
    return result


def collect_material_textures(material: bpy.types.Material,
                              warnings: list[str]) -> dict[str, bpy.types.Image]:
    """Backwards-compatible wrapper returning channel → bpy.types.Image."""
    refs = collect_material_texture_refs(material, warnings)
    return {ch: ref.image for ch, ref in refs.items()}


def _find_active_material_output(tree: bpy.types.NodeTree) -> bpy.types.Node | None:
    outs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"]
    for o in outs:
        if getattr(o, "is_active_output", False):
            return o
    return outs[0] if outs else None


def _iter_action_fcurves(ad: bpy.types.AnimData | None):
    """Yield FCurves from both legacy actions and Blender 5+ layered actions."""
    act = getattr(ad, "action", None) if ad else None
    if not act:
        return
    if getattr(act, "fcurves", None):
        for fc in act.fcurves:
            yield fc
    for layer in getattr(act, "layers", []) or []:
        for strip in getattr(layer, "strips", []) or []:
            for bag in getattr(strip, "channelbags", []) or []:
                for fc in getattr(bag, "fcurves", []) or []:
                    yield fc


def _parse_frame_rate(expr: str, fps: float = 24.0) -> float | None:
    """Extract linear velocity per second from driver expressions like 'frame * 0.05' or '-frame / 48'."""
    if not expr or "frame" not in expr:
        return None
    s = expr.replace(" ", "")
    sign = -1.0 if s.startswith("-") else 1.0
    m = re.search(r"([+-]?\d*\.?\d+)\*frame|frame\*([+-]?\d*\.?\d+)", s)
    if m:
        raw = m.group(1) or m.group(2)
        try:
            return sign * float(raw) * fps if s.startswith("-frame*") else float(raw) * fps
        except ValueError:
            pass
    m_div = re.search(r"frame/([+-]?\d*\.?\d+)", s)
    if m_div:
        try:
            d = float(m_div.group(1))
            if abs(d) > 1e-6:
                return (sign * fps) / d
        except ValueError:
            pass
    return None


def _collect_branch_nodes(root_item, tree: bpy.types.NodeTree, max_depth: int = MAX_GROUP_DEPTH) -> tuple[set[str], set[str], list[bpy.types.Node]]:
    """Collect (all_node_names, normal_branch_node_names, image_nodes) upstream of root_item (Socket/Node/None)."""
    all_names: set[str] = set()
    norm_names: set[str] = set()
    tex_nodes: list[bpy.types.Node] = []
    visited: set[tuple[int, bool]] = set()

    def _walk(nd: bpy.types.Node, in_normal: bool, depth: int):
        if not nd or depth > max_depth:
            return
        k = (nd.as_pointer(), in_normal)
        if k in visited:
            return
        visited.add(k)
        all_names.add(nd.name)
        if in_normal:
            norm_names.add(nd.name)
        if nd.type == "TEX_IMAGE":
            tex_nodes.append(nd)
        for inp in nd.inputs:
            nxt_nrm = in_normal or (inp.name.lower() in ("normal", "coat normal"))
            for lnk in inp.links:
                _walk(lnk.from_node, nxt_nrm, depth + 1)

    if root_item is None:
        out_n = _find_active_material_output(tree)
        if out_n:
            _walk(out_n, False, 0)
    elif hasattr(root_item, "node"):
        _walk(root_item.node, False, 0)
    else:
        _walk(root_item, False, 0)
    return all_names, norm_names, tex_nodes


def _extract_node_name_from_datapath(dp: str) -> str | None:
    m = re.search(r'nodes\["([^"]+)"\]', dp or "")
    return m.group(1) if m else None


def _analyze_branch_animations(tree: bpy.types.NodeTree,
                               root_socket: bpy.types.NodeSocket | None = None,
                               fps: float = 24.0) -> dict:
    """Analyze UV panning flows, dual normal ripples, and non-UV procedural loops on a tree or shader branch."""
    out = {
        "has_uv_animation": False,
        "uv_pan_speed": [0.0, 0.0],
        "uv_scale": [1.0, 1.0],
        "normal2_pan_speed": [0.0, 0.0],
        "normal2_uv_scale": [1.0, 1.0],
        "has_flipbook": False,
    }
    if not tree:
        return out

    branch_names, norm_names, tex_nodes = _collect_branch_nodes(root_socket, tree)
    if not branch_names:
        branch_names = {nd.name for nd in tree.nodes}

    for tn in tex_nodes:
        if getattr(tn, "image", None) and getattr(tn.image, "source", "") == "SEQUENCE":
            out["has_flipbook"] = True

    # Map upstream Value/CombineXYZ nodes that feed Mapping.Location directly
    mapping_upstream_src: dict[str, tuple[str, int]] = {}
    for nd in tree.nodes:
        if nd.name in branch_names and nd.type == "MAPPING":
            loc_in = nd.inputs.get("Location")
            if loc_in and loc_in.is_linked:
                src_nd = loc_in.links[0].from_node
                if src_nd.type == "COMBINE_COLOR" or src_nd.type == "COMBXYZ":
                    for ci, cin in enumerate(src_nd.inputs[:2]):
                        if cin.is_linked:
                            mapping_upstream_src[cin.links[0].from_node.name] = (nd.name, ci)
                        mapping_upstream_src[src_nd.name] = (nd.name, -1)
                elif src_nd.type == "VALUE":
                    mapping_upstream_src[src_nd.name] = (nd.name, 0)

    ad = getattr(tree, "animation_data", None)
    if not ad:
        return out

    uv_speeds_by_node: dict[str, list[float]] = {}
    non_uv_animated = False

    def _record_curve(dp: str, idx: int, vel: float | None, animated_flag: bool = True):
        nonlocal non_uv_animated
        if not animated_flag:
            return
        nname = _extract_node_name_from_datapath(dp)
        if nname and nname not in branch_names:
            return
        nd_obj = tree.nodes.get(nname) if nname else None

        target_map = None
        target_axis = idx
        if nd_obj and nd_obj.type == "MAPPING" and ("inputs[1]" in dp or "Location" in dp):
            target_map = nname
        elif nname and nname in mapping_upstream_src:
            target_map, mapped_axis = mapping_upstream_src[nname]
            if mapped_axis >= 0:
                target_axis = mapped_axis

        if target_map and target_axis in (0, 1):
            sp = uv_speeds_by_node.setdefault(target_map, [0.0, 0.0])
            sp[target_axis] = vel if vel is not None else 0.1
            out["has_uv_animation"] = True
        elif "Mapping" in dp or "Location" in dp:
            sp = uv_speeds_by_node.setdefault(nname or "__global__", [0.0, 0.0])
            if idx in (0, 1):
                sp[idx] = vel if vel is not None else 0.1
            out["has_uv_animation"] = True
        elif "nodes[" in dp:
            non_uv_animated = True

    for drv in getattr(ad, "drivers", []):
        dp = getattr(drv, "data_path", "")
        idx = int(getattr(drv, "array_index", 0))
        expr = getattr(getattr(drv, "driver", None), "expression", "")
        vel = _parse_frame_rate(expr, fps=fps)
        _record_curve(dp, idx, vel, True)

    for fc in _iter_action_fcurves(ad):
        kps = getattr(fc, "keyframe_points", None)
        if not kps or len(kps) < 2:
            continue
        dp = getattr(fc, "data_path", "")
        idx = int(getattr(fc, "array_index", 0))
        f0, y0 = kps[0].co[0], kps[0].co[1]
        f1, y1 = kps[-1].co[0], kps[-1].co[1]
        df = f1 - f0
        vel = ((y1 - y0) / df * fps) if abs(df) > 1e-4 else None
        _record_curve(dp, idx, vel, abs(y1 - y0) > 1e-4 or vel is not None)

    if uv_speeds_by_node:
        def _map_scale(mname: str) -> list[float]:
            mnd = tree.nodes.get(mname) if mname else None
            if mnd and mnd.type == "MAPPING":
                try:
                    sc = mnd.inputs["Scale"].default_value
                    sx = float(sc[0]) if abs(float(sc[0])) > 1e-4 else 1.0
                    sy = float(sc[1]) if abs(float(sc[1])) > 1e-4 else 1.0
                    return [sx, sy]
                except Exception:
                    pass
            return [1.0, 1.0]

        # Primary UV speed prefers non-normal base layer or first active mapping
        non_norm = [(k, v) for k, v in uv_speeds_by_node.items() if k not in norm_names]
        norm_only = [(k, v) for k, v in uv_speeds_by_node.items() if k in norm_names]
        prim_k, prim = non_norm[0] if non_norm else norm_only[0]
        out["uv_pan_speed"] = [float(prim[0]), float(prim[1])]
        out["uv_scale"] = _map_scale(prim_k)
        distinct_norms = [(k, v) for k, v in norm_only if abs(v[0] - prim[0]) > 1e-4 or abs(v[1] - prim[1]) > 1e-4]
        if len(norm_only) >= 2:
            # Two distinct normal-scroll mappings detected cleanly -> counter/dual ripple flow
            n2_k, n2 = norm_only[1]
            out["normal2_pan_speed"] = [float(n2[0]), float(n2[1])]
            out["normal2_uv_scale"] = _map_scale(n2_k)
        elif distinct_norms:
            n2_k, n2 = distinct_norms[0]
            out["normal2_pan_speed"] = [float(n2[0]), float(n2[1])]
            out["normal2_uv_scale"] = _map_scale(n2_k)

    if non_uv_animated:
        out["has_flipbook"] = True
    return out


def _tree_has_uv_animation(tree: bpy.types.NodeTree) -> tuple[bool, tuple[float, float]]:
    """Backwards-compatible helper returning (has_uv_animation, (pan_x, pan_y))."""
    res = _analyze_branch_animations(tree)
    sp = res["uv_pan_speed"]
    return res["has_uv_animation"], (sp[0], sp[1])


def _collect_proximity_attributes(obj: bpy.types.Object | None) -> tuple[set[str], float]:
    """Inspect Geometry Nodes modifiers for Proximity/Raycast -> StoreNamedAttribute pairs."""
    names: set[str] = set()
    max_dist = 0.0
    if obj is None or not hasattr(obj, "modifiers"):
        return names, max_dist
    for mod in obj.modifiers:
        if mod.type != "NODES":
            continue
        ng = getattr(mod, "node_group", None)
        if not ng or not hasattr(ng, "nodes"):
            continue
        for nd in ng.nodes:
            if nd.bl_idname != "GeometryNodeStoreNamedAttribute":
                continue
            name_in = nd.inputs.get("Name")
            val_in = nd.inputs.get("Value")
            attr_name = str(getattr(name_in, "default_value", "") or "").strip() if name_in else ""
            if not attr_name or not val_in or not val_in.is_linked:
                continue
            # Check upstream for GeometryNodeProximity or GeometryNodeRaycast
            found_prox = False
            found_dist = 0.0
            visited: set[int] = set()
            stack = [val_in.links[0].from_node]
            while stack:
                cur = stack.pop()
                ptr = cur.as_pointer()
                if ptr in visited:
                    continue
                visited.add(ptr)
                if cur.bl_idname in ("GeometryNodeProximity", "GeometryNodeRaycast"):
                    found_prox = True
                if cur.bl_idname == "ShaderNodeMapRange":
                    fmax = cur.inputs.get("From Max")
                    if fmax and not fmax.is_linked:
                        try:
                            found_dist = max(found_dist, float(fmax.default_value))
                        except Exception:
                            pass
                for inp in cur.inputs:
                    for lnk in inp.links:
                        stack.append(lnk.from_node)
            if found_prox:
                names.add(attr_name)
                if found_dist > 0.0:
                    max_dist = max(max_dist, found_dist)
    return names, max_dist


def analyze_material_complexity(material: bpy.types.Material,
                                obj: bpy.types.Object | None = None) -> dict:
    """Inspect active node graph upstream of Material Output to determine complexity & features."""
    info = {
        "is_complex": False,
        "has_masks": False,
        "has_mix_shaders": False,
        "has_procedural": False,
        "has_packed_channels": False,
        "has_alpha": False,
        "has_partial_alpha": False,
        "has_clearcoat": False,
        "has_triplanar": False,
        "triplanar_blend": 0.25,
        "has_slope_mask": False,
        "has_vertex_color": False,
        "has_detail_bump": False,
        "has_udim": False,
        "udim_images": [],
        "has_uv_animation": False,
        "uv_pan_speed": [0.0, 0.0],
        "normal2_pan_speed": [0.0, 0.0],
        "normal2_uv_scale": [1.0, 1.0],
        "has_depth_intersection": False,
        "intersection_distance": 0.5,
        "has_flipbook": False,
        "shader_count": 0,
        "reasons": [],
    }
    if not material or not material.node_tree:
        return info

    out_node = _find_active_material_output(material.node_tree)
    if not out_node:
        return info

    visited_nodes: set[tuple[int, tuple[int, ...]]] = set()
    prox_attrs, prox_dist = _collect_proximity_attributes(obj)
    img_count = 0
    bump_count = 0
    has_ao_node = False
    has_explicit_ao = False
    ao_distance = 0.5
    has_pointiness = False

    def _scan_upstream(node: bpy.types.Node, gstack: tuple[bpy.types.Node, ...], depth: int) -> None:
        nonlocal img_count, bump_count, has_ao_node, has_explicit_ao, ao_distance, has_pointiness
        if depth > MAX_GROUP_DEPTH:
            return
        key = (node.as_pointer(), tuple(g.as_pointer() for g in gstack))
        if key in visited_nodes:
            return
        visited_nodes.add(key)

        nt_type = node.type
        if nt_type == "TEX_IMAGE":
            img_count += 1
            if getattr(node, "projection", "FLAT") == "BOX":
                info["has_triplanar"] = True
                info["triplanar_blend"] = float(getattr(node, "projection_blend", 0.25))
                info["reasons"].append("Triplanar Box Projection")
            img = getattr(node, "image", None)
            if img and getattr(img, "source", "") == "TILED" and len(getattr(img, "tiles", [])) > 1:
                info["has_udim"] = True
                if img.name not in info["udim_images"]:
                    info["udim_images"].append(img.name)
                info["reasons"].append("UDIM tiled image")
        elif nt_type in ("BSDF_PRINCIPLED", *_NON_PRINCIPLED_SHADERS):
            info["shader_count"] += 1
            if nt_type in _NON_PRINCIPLED_SHADERS:
                info["is_complex"] = True
                info["reasons"].append(f"non-Principled shader ({nt_type})")
            if nt_type in ("BSDF_TRANSPARENT", "BSDF_GLASS"):
                info["has_alpha"] = True
                info["has_partial_alpha"] = True
            if nt_type == "BSDF_PRINCIPLED":
                alpha_in = node.inputs.get("Alpha")
                if alpha_in and (alpha_in.is_linked or float(alpha_in.default_value) < 0.999):
                    info["has_alpha"] = True
                    if not alpha_in.is_linked and 0.02 < float(alpha_in.default_value) < 0.99:
                        info["has_partial_alpha"] = True
                coat_in = _get_inp(node, ["Coat Weight", "Clearcoat"])
                if coat_in and (coat_in.is_linked or float(coat_in.default_value) > 0.001):
                    info["has_clearcoat"] = True
        elif nt_type == "BUMP":
            bump_count += 1
            n_in = node.inputs.get("Normal")
            if n_in and n_in.is_linked and n_in.links[0].from_node.type == "BUMP":
                info["has_detail_bump"] = True
                info["reasons"].append("Chained Bump Detail")
        elif nt_type in ("VERTEX_COLOR", "ATTRIBUTE"):
            attr_nm = str(getattr(node, "attribute_name", "") or "").strip() if nt_type == "ATTRIBUTE" else ""
            if nt_type == "ATTRIBUTE" and attr_nm in prox_attrs:
                has_ao_node = True
                if not has_explicit_ao and prox_dist > 0.0:
                    ao_distance = prox_dist
                info["has_procedural"] = True
                info["is_complex"] = True
                info["reasons"].append(f"Proximity Attribute ({attr_nm})")
            else:
                info["has_vertex_color"] = True
                info["has_procedural"] = True
                info["is_complex"] = True
                info["reasons"].append("Vertex Color Mask")
        elif nt_type == "AMBIENT_OCCLUSION":
            has_ao_node = True
            has_explicit_ao = True
            d_in = node.inputs.get("Distance")
            if d_in and not d_in.is_linked:
                try:
                    ao_distance = float(d_in.default_value)
                except Exception:
                    pass
            info["has_procedural"] = True
            info["is_complex"] = True
            info["reasons"].append("AMBIENT_OCCLUSION")
        elif nt_type == "NEW_GEOMETRY":
            nrm_out = node.outputs.get("Normal")
            if nrm_out and nrm_out.is_linked:
                info["has_slope_mask"] = True
            pt_out = node.outputs.get("Pointiness")
            if pt_out and pt_out.is_linked:
                has_pointiness = True
            info["has_procedural"] = True
            info["is_complex"] = True
            info["reasons"].append("Geometry Slope/Normal")
        elif nt_type in ("MIX_SHADER", "ADD_SHADER"):
            info["has_mix_shaders"] = True
            info["is_complex"] = True
            info["reasons"].append(nt_type)
            fac = node.inputs.get("Fac")
            if fac and fac.is_linked:
                info["has_masks"] = True
        elif nt_type in ("MIX", "MIX_RGB"):
            info["is_complex"] = True
            fac = node.inputs.get("Factor") or node.inputs.get("Fac")
            if fac and fac.is_linked:
                info["has_masks"] = True
                info["reasons"].append("masked Mix node")
        elif nt_type in ("SEPARATE_COLOR", "SEPRGB"):
            info["has_packed_channels"] = True
            info["is_complex"] = True
            info["reasons"].append("Separate Color channel packing")
        elif nt_type == "MAPPING":
            try:
                scale = tuple(node.inputs["Scale"].default_value)
                rot = tuple(node.inputs["Rotation"].default_value)
                loc = tuple(node.inputs["Location"].default_value)
                if any(abs(v - 1.0) > 1e-4 for v in scale) or any(abs(v) > 1e-4 for v in rot + loc):
                    info["is_complex"] = True
                    info["reasons"].append("non-unit UV Mapping")
            except Exception:
                pass
        elif nt_type in _COMPLEX_NODE_TYPES:
            info["has_procedural"] = True
            info["is_complex"] = True
            info["reasons"].append(nt_type)

        # Follow inputs upstream
        for inp in node.inputs:
            for lnk in inp.links:
                fn = lnk.from_node
                if fn.type == "GROUP" and getattr(fn, "node_tree", None):
                    gt = fn.node_tree
                    g_out = next((n for n in gt.nodes if n.type == "GROUP_OUTPUT"), None)
                    if g_out:
                        for match_in in _socket_matches_group(lnk.from_socket.name, g_out.inputs):
                            for ilnk in match_in.links:
                                _scan_upstream(ilnk.from_node, gstack + (fn,), depth + 1)
                elif fn.type == "GROUP_INPUT" and gstack:
                    parent_g = gstack[-1]
                    for match_in in _socket_matches_group(lnk.from_socket.name, parent_g.inputs):
                        for ilnk in match_in.links:
                            _scan_upstream(ilnk.from_node, gstack[:-1], depth + 1)
                else:
                    _scan_upstream(fn, gstack, depth + 1)

    _scan_upstream(out_node, (), 0)
    anim_res = _analyze_branch_animations(material.node_tree)
    if anim_res["has_uv_animation"]:
        info["has_uv_animation"] = True
        info["uv_pan_speed"] = list(anim_res["uv_pan_speed"])
        info["normal2_pan_speed"] = list(anim_res["normal2_pan_speed"])
        info["normal2_uv_scale"] = list(anim_res.get("normal2_uv_scale", [1.0, 1.0]))
        info["reasons"].append("Animated UV")
    if anim_res["has_flipbook"]:
        info["has_flipbook"] = True
        info["is_complex"] = True
        info["reasons"].append("Animated Loop / Flipbook")
    if info["has_alpha"] and (has_ao_node or has_pointiness):
        info["has_depth_intersection"] = True
        info["intersection_distance"] = max(0.05, min(10.0, float(ao_distance)))
        info["reasons"].append("Depth Intersection Mask")
    if bump_count >= 2:
        info["has_detail_bump"] = True
    if obj and obj.type == "MESH" and getattr(obj.data, "color_attributes", None) and len(obj.data.color_attributes) > 0:
        for nd in material.node_tree.nodes:
            if nd.type == "VERTEX_COLOR" or (nd.type == "ATTRIBUTE" and getattr(nd, "attribute_name", "") not in prox_attrs):
                info["has_vertex_color"] = True
                break
    if img_count == 0:
        info["is_complex"] = True
        info["has_procedural"] = True
        info["reasons"].append("no image textures")
    if info["shader_count"] > 1:
        info["is_complex"] = True
    info["reasons"] = list(dict.fromkeys(info["reasons"]))
    return info


def _hash_material_graph(material: bpy.types.Material,
                         surface_socket: bpy.types.NodeSocket | None = None) -> str:
    """Compute a deterministic SHA-256 fingerprint of the active node tree for bake caching."""
    h = hashlib.sha256()
    if not material or not material.node_tree:
        return h.hexdigest()[:16]

    visited: set[int] = set()

    def _hash_node(nd: bpy.types.Node, depth: int):
        if depth > MAX_GROUP_DEPTH or nd.as_pointer() in visited:
            return
        visited.add(nd.as_pointer())
        h.update(f"{nd.type}|{nd.name}".encode("utf-8"))
        if hasattr(nd, "operation"):
            h.update(str(nd.operation).encode("utf-8"))
        if hasattr(nd, "blend_type"):
            h.update(str(nd.blend_type).encode("utf-8"))
        if hasattr(nd, "data_type"):
            h.update(str(nd.data_type).encode("utf-8"))
        if nd.type == "TEX_IMAGE":
            img = getattr(nd, "image", None)
            if img:
                fp = bpy.path.abspath(img.filepath) if img.filepath else ""
                mtime = os.path.getmtime(fp) if fp and os.path.isfile(fp) else 0.0
                h.update(f"|IMG:{img.name}:{fp}:{tuple(img.size)}:{mtime}:{nd.projection}".encode("utf-8"))
        elif nd.type == "VALTORGB" and getattr(nd, "color_ramp", None):
            for el in nd.color_ramp.elements:
                h.update(f"|CR:{el.position:.5f}:{tuple(round(c, 5) for c in el.color)}".encode("utf-8"))
        elif nd.type == "GROUP" and getattr(nd, "node_tree", None):
            h.update(f"|GRP:{nd.node_tree.name}".encode("utf-8"))
            for inner in nd.node_tree.nodes:
                if inner.type == "GROUP_OUTPUT":
                    _hash_node(inner, depth + 1)

        for inp in nd.inputs:
            if not inp.is_linked and hasattr(inp, "default_value"):
                val = inp.default_value
                if hasattr(val, "__iter__"):
                    sval = ",".join(f"{float(v):.5f}" for v in val)
                else:
                    try:
                        sval = f"{float(val):.5f}"
                    except Exception:
                        sval = str(val)
                h.update(f"|I:{inp.name}={sval}".encode("utf-8"))
            for lnk in inp.links:
                h.update(f"|L:{lnk.from_node.name}.{lnk.from_socket.name}->{inp.name}".encode("utf-8"))
                _hash_node(lnk.from_node, depth + 1)

    if surface_socket is not None:
        _hash_node(surface_socket.node, 0)
    else:
        out_n = _find_active_material_output(material.node_tree)
        if out_n:
            _hash_node(out_n, 0)
    return h.hexdigest()[:16]


# ─────────────────────────────────────────────────────────────────────────────
# PRINCIPLED BSDF VALUES
# ─────────────────────────────────────────────────────────────────────────────

def _read_principled_values(bsdf: bpy.types.Node | None, defaults: dict) -> dict:
    if not bsdf:
        return dict(defaults)
    out = dict(defaults)
    for key, aliases in _BSDF_ALIASES.items():
        if key not in out:
            continue
        for alias in aliases:
            inp = bsdf.inputs.get(alias)
            if inp and not inp.is_linked:
                try:
                    val = inp.default_value
                    if hasattr(val, "__iter__"):
                        out[key] = tuple(float(v) for v in val)
                    else:
                        out[key] = float(val)
                except Exception:
                    pass
                break
    strength = float(out.get("EmissionStrength", 0.0))
    ec = out.get("EmissionColor", (0.0, 0.0, 0.0, 1.0))
    out["EmissionColor"] = (ec[0] * strength, ec[1] * strength, ec[2] * strength, 1.0)
    return out


def get_bsdf_values(material: bpy.types.Material,
                    surface_socket: bpy.types.NodeSocket | None = None) -> dict:
    defaults = {
        "BaseColor":        (1.0, 1.0, 1.0, 1.0),
        "Metallic":         0.0,
        "Roughness":        0.5,
        "EmissionColor":    (0.0, 0.0, 0.0, 1.0),
        "EmissionStrength": 0.0,
        "Alpha":            1.0,
        "IOR":              1.5,
        "CoatWeight":       0.0,
        "CoatRoughness":    0.03,
        "SubsurfaceWeight": 0.0,
        "SheenWeight":      0.0,
    }
    if not material or not material.node_tree:
        return defaults

    if surface_socket is not None:
        visited_s: set[int] = set()
        stack = [surface_socket.node]
        while stack:
            nd = stack.pop()
            if not nd or nd.as_pointer() in visited_s:
                continue
            visited_s.add(nd.as_pointer())
            if nd.type == "BSDF_PRINCIPLED":
                return _read_principled_values(nd, defaults)
            if nd.type == "BSDF_TRANSPARENT":
                out_tr = dict(defaults)
                out_tr["Alpha"] = 0.25
                return out_tr
            for inp in nd.inputs:
                for lnk in inp.links:
                    stack.append(lnk.from_node)

    visited: set[int] = set()

    def _find(tree: bpy.types.NodeTree, depth: int):
        tid = tree.as_pointer()
        if tid in visited or depth > MAX_GROUP_DEPTH:
            return None
        visited.add(tid)
        for nd in tree.nodes:
            if nd.type == "BSDF_PRINCIPLED":
                return nd
            if nd.type == "GROUP" and getattr(nd, "node_tree", None):
                res = _find(nd.node_tree, depth + 1)
                if res:
                    return res
        return None

    return _read_principled_values(_find(material.node_tree, 0), defaults)


# ─────────────────────────────────────────────────────────────────────────────
# PIXEL / RESOLUTION HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_resolution(images: list, forced: int, default_res: int = 2048) -> tuple[int, int]:
    if forced > 0:
        return forced, forced
    sizes: dict[tuple[int, int], int] = {}
    for img in images:
        if img and img.size[0] > 0 and img.size[1] > 0:
            s = (img.size[0], img.size[1])
            sizes[s] = sizes.get(s, 0) + 1
    if not sizes:
        return default_res, default_res
    return max(sizes, key=lambda s: (sizes[s], s[0] * s[1]))


def _load_pixels(image: bpy.types.Image, tw: int, th: int,
                 warnings: list[str], force_raw_data: bool = False) -> np.ndarray:
    """Load RGBA float32 buffer from image, optionally bypassing sRGB decode for data maps."""
    if not getattr(image, "has_data", True):
        try:
            image.reload()
        except Exception:
            pass
    w, h = image.size
    if w == 0 or h == 0 or len(image.pixels) != w * h * 4:
        warnings.append(f"Image '{image.name}' has no pixel data; substituting 0.5 grey.")
        return np.full(tw * th * 4, 0.5, dtype=np.float32)

    old_cs = None
    if force_raw_data:
        try:
            cs_name = image.colorspace_settings.name
            if cs_name != "Non-Color":
                old_cs = cs_name
                image.colorspace_settings.name = "Non-Color"
        except Exception:
            old_cs = None

    try:
        flat = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(flat)
    finally:
        if old_cs is not None:
            try:
                image.colorspace_settings.name = old_cs
            except Exception:
                pass

    if (w, h) == (tw, th):
        return flat
    warnings.append(f"Resampling '{image.name}' from {w}x{h} → {tw}x{th}.")
    rgba    = flat.reshape((h, w, 4))
    row_idx = np.round(np.linspace(0, h - 1, th)).astype(np.int32)
    col_idx = np.round(np.linspace(0, w - 1, tw)).astype(np.int32)
    return rgba[np.ix_(row_idx, col_idx)].reshape(-1).astype(np.float32)


def _extract_scalar_from_ref(ref: TextureRef, tw: int, th: int,
                             warnings: list[str], force_raw_data: bool = True) -> np.ndarray:
    """Extract a 1D float32 buffer (length tw*th) from a TextureRef respecting .component."""
    px = _load_pixels(ref.image, tw, th, warnings, force_raw_data=force_raw_data)
    if ref.component is not None and 0 <= ref.component <= 3:
        return np.clip(px[ref.component::4].copy(), 0.0, 1.0)
    r, g, b = px[0::4], px[1::4], px[2::4]
    return np.clip((r + g + b) / 3.0, 0.0, 1.0)


def _set_pixels(image: bpy.types.Image, arr: np.ndarray) -> None:
    try:
        image.pixels.foreach_set(arr)
    except TypeError:
        image.pixels.foreach_set(arr.tolist())


# ─────────────────────────────────────────────────────────────────────────────
# SAVE HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def save_image(image: bpy.types.Image, dest: str,
               warnings: list[str], errors: list[str],
               is_data: bool | None = None) -> bool:
    src = bpy.path.abspath(image.filepath) if getattr(image, "filepath", "") else ""
    if src and os.path.isfile(src) and is_data is None:
        if os.path.abspath(src) == os.path.abspath(dest):
            return True
        try:
            shutil.copy2(src, dest)
            return True
        except OSError as e:
            warnings.append(f"File copy failed for '{image.name}': {e}. Trying Blender save.")

    ext     = os.path.splitext(dest)[1].lower()
    fmt     = {
        ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
        ".tga": "TARGA", ".tif": "TIFF", ".tiff": "TIFF",
        ".exr": "OPEN_EXR", ".hdr": "HDR", ".bmp": "BMP",
    }.get(ext, "PNG")
    in_memory = (
        getattr(image, "source", "") == "GENERATED"
        or getattr(image, "packed_file", None) is not None
        or bool(getattr(image, "is_dirty", False))
        or not src
    )
    if in_memory:
        try:
            w, h = image.size
            if w > 0 and h > 0 and len(image.pixels) == w * h * 4:
                px = np.empty(w * h * 4, dtype=np.float32)
                image.pixels.foreach_get(px)
                cur_is_data = "Non-Color" in getattr(getattr(image, "colorspace_settings", None), "name", "")
                tmp = _create_temp_image("__tmp_save__", w, h, is_data=cur_is_data if is_data is None else bool(is_data), alpha=True)
                try:
                    _set_pixels(tmp, px)
                    tmp.filepath_raw = dest
                    tmp.file_format = fmt
                    tmp.save()
                    return True
                finally:
                    _safe_remove_image(tmp)
        except Exception as e_mem:
            warnings.append(f"In-memory pixel export fallback for '{image.name}': {e_mem}")

    old_fp  = image.filepath_raw
    old_fmt = image.file_format
    old_cs  = None
    try:
        # Never touch colorspace_settings on GENERATED/packed images after pixels are set,
        # because Blender's RNA setter frees and zeroes pixel buffers!
        if is_data is not None and not in_memory:
            target_cs = "Non-Color" if is_data else "sRGB"
            try:
                cur_cs = image.colorspace_settings.name
                if cur_cs != target_cs:
                    old_cs = cur_cs
                    image.colorspace_settings.name = target_cs
            except Exception:
                old_cs = None
        image.filepath_raw = dest
        image.file_format  = fmt
        image.save()
        return True
    except Exception as e:
        warnings.append(f"image.save() failed for '{image.name}': {e}. Trying raw pixel fallback.")
        # Avoid save_render view transform corruption on data maps by writing PNG via new buffer
        try:
            w, h = image.size
            if w > 0 and h > 0 and len(image.pixels) == w * h * 4:
                px = np.empty(w * h * 4, dtype=np.float32)
                image.pixels.foreach_get(px)
                tmp = _create_temp_image("__tmp_save__", w, h, is_data=bool(is_data))
                try:
                    _set_pixels(tmp, px)
                    tmp.filepath_raw = dest
                    tmp.file_format = "PNG" if ext == ".png" else image.file_format
                    tmp.save()
                    return True
                finally:
                    _safe_remove_image(tmp)
        except Exception as e2:
            errors.append(f"All save methods failed for '{image.name}': {e2}")
            return False
        errors.append(f"All save methods failed for '{image.name}': {e}")
        return False
    finally:
        image.filepath_raw = old_fp
        image.file_format  = old_fmt
        if old_cs is not None:
            try:
                image.colorspace_settings.name = old_cs
            except Exception:
                pass


def export_texture(image: bpy.types.Image, unity_name: str, out_dir: str,
                   warnings: list[str], errors: list[str],
                   component: int | None = None,
                   is_data: bool | None = None,
                   alpha_image: bpy.types.Image | None = None,
                   alpha_component: int | None = None,
                   alpha_scalar: float = 1.0) -> str | None:
    """Export an image (extracting sub-channel or packing alpha if needed)."""
    os.makedirs(out_dir, exist_ok=True)

    # Channel extraction from a packed texture (e.g. ORM -> single grayscale PNG)
    if component is not None and alpha_image is None and alpha_scalar >= 0.999:
        w, h = image.size
        if w > 0 and h > 0:
            scalar = _extract_scalar_from_ref(
                TextureRef(image=image, channel=unity_name, component=component),
                w, h, warnings, force_raw_data=bool(is_data if is_data is not None else True),
            )
            tmp = _create_temp_image(f"__ch_{unity_name}__", w, h, is_data=True, alpha=False)
            px = np.empty(w * h * 4, dtype=np.float32)
            px[0::4] = scalar; px[1::4] = scalar; px[2::4] = scalar; px[3::4] = 1.0
            _set_pixels(tmp, px)
            dest = os.path.join(out_dir, f"{unity_name}.png")
            try:
                ok = save_image(tmp, dest, warnings, errors, is_data=True)
                if ok:
                    _log(f"  Exported channel '{unity_name}': {os.path.basename(dest)}")
                    return dest
                return None
            finally:
                _safe_remove_image(tmp)

    # Albedo + Opacity alpha packing into PNG
    if alpha_image is not None or alpha_scalar < 0.999:
        w, h = _resolve_resolution([image, alpha_image] if alpha_image is not None else [image], 0)
        rgb_px = _load_pixels(image, w, h, warnings, force_raw_data=False)
        if alpha_image is not None:
            a_ref = TextureRef(image=alpha_image, channel="Opacity", component=alpha_component)
            rgb_px[3::4] = _extract_scalar_from_ref(a_ref, w, h, warnings, force_raw_data=True)
        else:
            rgb_px[3::4] = np.clip(rgb_px[3::4] * float(alpha_scalar), 0.0, 1.0)
        tmp = _create_temp_image(f"__rgba_{unity_name}__", w, h, is_data=False, alpha=True)
        _set_pixels(tmp, rgb_px)
        dest = os.path.join(out_dir, f"{unity_name}.png")
        try:
            ok = save_image(tmp, dest, warnings, errors, is_data=False)
            if ok:
                _log(f"  Exported RGBA '{unity_name}': {os.path.basename(dest)}")
                return dest
            return None
        finally:
            _safe_remove_image(tmp)

    ext = ".png" if image.filepath == "" or image.packed_file and _image_ext(image) == ".png" else _image_ext(image)
    if not getattr(image, "filepath", ""):
        ext = ".png"
    dest = os.path.join(out_dir, f"{unity_name}{ext}")
    ok = save_image(image, dest, warnings, errors, is_data=is_data)
    if ok:
        _log(f"  Exported '{unity_name}': {os.path.basename(dest)}")
        return dest
    return None


# ─────────────────────────────────────────────────────────────────────────────
# CHANNEL PACKING — MetallicGlossMap & MaskMap
# ─────────────────────────────────────────────────────────────────────────────

def pack_metallic_smoothness(
        prefix: str,
        roughness_ref: TextureRef | bpy.types.Image | None,
        metallic_ref: TextureRef | bpy.types.Image | None,
        ao_ref: TextureRef | bpy.types.Image | None,
        default_metallic: float, default_roughness: float,
        pack_res: int, out_dir: str,
        emit_packed: bool, emit_standalone: bool,
        warnings: list[str], errors: list[str]) -> list[str]:

    def _to_ref(val, ch: str) -> TextureRef | None:
        if val is None:
            return None
        if isinstance(val, TextureRef):
            return val
        return TextureRef(image=val, channel=ch, component=None)

    r_ref = _to_ref(roughness_ref, "Roughness")
    m_ref = _to_ref(metallic_ref, "Metallic")
    a_ref = _to_ref(ao_ref, "Occlusion")

    if r_ref is None and m_ref is None and a_ref is None:
        _log(f"  Skipping {prefix}_MetallicSmoothness.png (no Roughness/Metallic/AO maps).")
        return []
    if not emit_packed and not emit_standalone:
        return []

    os.makedirs(out_dir, exist_ok=True)
    imgs = [ref.image for ref in (r_ref, m_ref, a_ref) if ref is not None]
    w, h = _resolve_resolution(imgs, pack_res)
    n    = w * h
    out_files: list[str] = []

    met = (
        _extract_scalar_from_ref(m_ref, w, h, warnings, force_raw_data=True)
        if m_ref else np.full(n, float(default_metallic), dtype=np.float32)
    )
    ao = (
        _extract_scalar_from_ref(a_ref, w, h, warnings, force_raw_data=True)
        if a_ref else np.ones(n, dtype=np.float32)
    )
    if r_ref:
        rough = _extract_scalar_from_ref(r_ref, w, h, warnings, force_raw_data=True)
        smooth = np.clip(1.0 - rough, 0.0, 1.0)
    else:
        smooth = np.full(n, float(1.0 - default_roughness), dtype=np.float32)

    if emit_packed:
        packed = np.empty(n * 4, dtype=np.float32)
        packed[0::4] = met
        packed[1::4] = ao
        packed[2::4] = 0.0
        packed[3::4] = smooth
        name = f"{prefix}_MetallicSmoothness"
        img = _create_temp_image(name, w, h, is_data=True, alpha=True)
        _set_pixels(img, packed)
        out = os.path.join(out_dir, f"{name}.png")
        img.filepath_raw = out
        img.file_format = "PNG"
        try:
            img.save()
            _log(f"  Packed MetallicSmoothness: {os.path.basename(out)} ({w}x{h})")
            out_files.append(out)
        except Exception as e:
            errors.append(f"Failed to save MetallicSmoothness: {e}")
        finally:
            _safe_remove_image(img)

    if emit_standalone:
        sm_name = f"{prefix}_Smoothness"
        sm_img = _create_temp_image(sm_name, w, h, is_data=True, alpha=False)
        sm_px = np.empty(n * 4, dtype=np.float32)
        sm_px[0::4] = smooth; sm_px[1::4] = smooth; sm_px[2::4] = smooth; sm_px[3::4] = 1.0
        _set_pixels(sm_img, sm_px)
        sm_out = os.path.join(out_dir, f"{sm_name}.png")
        sm_img.filepath_raw = sm_out
        sm_img.file_format = "PNG"
        try:
            sm_img.save()
            _log(f"  Standalone Smoothness: {os.path.basename(sm_out)}")
            out_files.append(sm_out)
        except Exception as e:
            warnings.append(f"Could not save standalone Smoothness: {e}")
        finally:
            _safe_remove_image(sm_img)

    return out_files


def pack_rgba_masks(prefix: str, mask_arrays: list[np.ndarray],
                    alpha_array: np.ndarray | None,
                    w: int, h: int, out_dir: str,
                    warnings: list[str], errors: list[str],
                    emit_individual: bool = True) -> tuple[str | None, list[str]]:
    """Pack up to 3 grayscale masks into R,G,B (+ Opacity in A) of <prefix>_MaskMap.png,
    and optionally emit individual <prefix>_Mask_1..3.png files."""
    if not mask_arrays and alpha_array is None:
        return None, []
    os.makedirs(out_dir, exist_ok=True)
    n = w * h
    individual_files: list[str] = []

    if emit_individual:
        for idx, arr in enumerate(mask_arrays[:3], start=1):
            m_name = f"{prefix}_Mask_{idx}"
            m_img = _create_temp_image(m_name, w, h, is_data=True, alpha=False)
            px = np.empty(n * 4, dtype=np.float32)
            clipped = np.clip(arr, 0.0, 1.0)
            px[0::4] = clipped; px[1::4] = clipped; px[2::4] = clipped; px[3::4] = 1.0
            _set_pixels(m_img, px)
            m_path = os.path.join(out_dir, f"{m_name}.png")
            m_img.filepath_raw = m_path
            m_img.file_format = "PNG"
            try:
                m_img.save()
                individual_files.append(m_path)
                _log(f"  Exported Mask {idx}: {os.path.basename(m_path)}")
            except Exception as e:
                warnings.append(f"Failed to save {m_name}.png: {e}")
            finally:
                _safe_remove_image(m_img)

    packed = np.empty(n * 4, dtype=np.float32)
    packed[0::4] = np.clip(mask_arrays[0], 0.0, 1.0) if len(mask_arrays) > 0 else 0.0
    packed[1::4] = np.clip(mask_arrays[1], 0.0, 1.0) if len(mask_arrays) > 1 else 0.0
    packed[2::4] = np.clip(mask_arrays[2], 0.0, 1.0) if len(mask_arrays) > 2 else 0.0
    packed[3::4] = np.clip(alpha_array, 0.0, 1.0) if alpha_array is not None else 1.0

    mm_name = f"{prefix}_MaskMap"
    mm_img = _create_temp_image(mm_name, w, h, is_data=True, alpha=True)
    _set_pixels(mm_img, packed)
    mm_path = os.path.join(out_dir, f"{mm_name}.png")
    mm_img.filepath_raw = mm_path
    mm_img.file_format = "PNG"
    try:
        mm_img.save()
        _log(f"  Packed MaskMap: {os.path.basename(mm_path)} ({w}x{h})")
        return mm_path, individual_files
    except Exception as e:
        errors.append(f"Failed to save {mm_name}.png: {e}")
        return None, individual_files
    finally:
        _safe_remove_image(mm_img)


def pack_clearcoat_map(
        prefix: str,
        coat_weight_img: bpy.types.Image | None,
        coat_rough_img: bpy.types.Image | None,
        default_coat: float, default_coat_rough: float,
        pack_res: int, out_dir: str,
        warnings: list[str], errors: list[str]) -> str | None:
    """Pack R=CoatMask, G=(1-CoatRoughness), B=0, A=1 into <prefix>_CoatMap.png for URP ComplexLit."""
    if coat_weight_img is None and coat_rough_img is None and default_coat <= 0.001:
        return None
    os.makedirs(out_dir, exist_ok=True)
    imgs = [im for im in (coat_weight_img, coat_rough_img) if im is not None]
    w, h = _resolve_resolution(imgs, pack_res, default_res=1024)
    n = w * h

    if coat_weight_img:
        px = _load_pixels(coat_weight_img, w, h, warnings, force_raw_data=True)
        cw = np.clip((px[0::4] + px[1::4] + px[2::4]) / 3.0, 0.0, 1.0)
    else:
        cw = np.full(n, float(default_coat), dtype=np.float32)

    if coat_rough_img:
        px = _load_pixels(coat_rough_img, w, h, warnings, force_raw_data=True)
        cr = np.clip((px[0::4] + px[1::4] + px[2::4]) / 3.0, 0.0, 1.0)
        cs = np.clip(1.0 - cr, 0.0, 1.0)
    else:
        cs = np.full(n, float(1.0 - default_coat_rough), dtype=np.float32)

    packed = np.empty(n * 4, dtype=np.float32)
    packed[0::4] = cw
    packed[1::4] = cs
    packed[2::4] = 0.0
    packed[3::4] = 1.0

    name = f"{prefix}_CoatMap"
    img = _create_temp_image(name, w, h, is_data=True, alpha=True)
    _set_pixels(img, packed)
    out = os.path.join(out_dir, f"{name}.png")
    img.filepath_raw = out
    img.file_format = "PNG"
    try:
        img.save()
        _log(f"  Packed CoatMap: {os.path.basename(out)} ({w}x{h})")
        return out
    except Exception as e:
        errors.append(f"Failed to save CoatMap: {e}")
        return None
    finally:
        _safe_remove_image(img)


# ─────────────────────────────────────────────────────────────────────────────
# GENERALIZED SHADER-GRAPH CHANNEL EVALUATOR & CYCLES BAKER
# ─────────────────────────────────────────────────────────────────────────────

def _const_rgb_socket(tree: bpy.types.NodeTree, rgba: tuple[float, float, float, float]) -> bpy.types.NodeSocket:
    nd = tree.nodes.new("ShaderNodeRGB")
    nd.outputs[0].default_value = (float(rgba[0]), float(rgba[1]), float(rgba[2]), float(rgba[3]) if len(rgba) > 3 else 1.0)
    return nd.outputs[0]


def _const_float_socket(tree: bpy.types.NodeTree, val: float) -> bpy.types.NodeSocket:
    nd = tree.nodes.new("ShaderNodeValue")
    nd.outputs[0].default_value = float(val)
    return nd.outputs[0]


def _copy_or_const_socket(tree: bpy.types.NodeTree, inp: bpy.types.NodeSocket,
                          is_color: bool, fallback) -> bpy.types.NodeSocket:
    if inp is not None and inp.is_linked:
        return inp.links[0].from_socket
    val = inp.default_value if inp is not None else fallback
    if is_color:
        if hasattr(val, "__iter__"):
            return _const_rgb_socket(tree, tuple(float(v) for v in val))
        v = float(val)
        return _const_rgb_socket(tree, (v, v, v, 1.0))
    if hasattr(val, "__iter__"):
        arr = [float(v) for v in val]
        return _const_float_socket(tree, sum(arr[:3]) / max(len(arr[:3]), 1))
    return _const_float_socket(tree, float(val))


def _mix_channel_sockets(tree: bpy.types.NodeTree,
                         sock_a: bpy.types.NodeSocket,
                         sock_b: bpy.types.NodeSocket,
                         fac_inp: bpy.types.NodeSocket | bpy.types.NodeSocket,
                         is_color: bool) -> bpy.types.NodeSocket:
    """Create a Blender 4/5 ShaderNodeMix (with MIX_RGB fallback) blending sock_a and sock_b."""
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA" if is_color else "FLOAT"
    mix.clamp_factor = True
    fac_sock = fac_inp.links[0].from_socket if getattr(fac_inp, "is_linked", False) else (
        fac_inp if isinstance(fac_inp, bpy.types.NodeSocket) and fac_inp.is_output
        else _const_float_socket(tree, float(getattr(fac_inp, "default_value", 0.5)))
    )
    if is_color:
        # In ShaderNodeMix RGBA mode: Factor=0, A=6, B=7, Result=2
        tree.links.new(fac_sock, mix.inputs[0])
        tree.links.new(sock_a, mix.inputs[6])
        tree.links.new(sock_b, mix.inputs[7])
        return mix.outputs[2]
    # In FLOAT mode: Factor=0, A=2, B=3, Result=0
    tree.links.new(fac_sock, mix.inputs[0])
    tree.links.new(sock_a, mix.inputs[2])
    tree.links.new(sock_b, mix.inputs[3])
    return mix.outputs[0]


def _multiply_color_float(tree: bpy.types.NodeTree,
                          col_sock: bpy.types.NodeSocket,
                          float_sock: bpy.types.NodeSocket) -> bpy.types.NodeSocket:
    vm = tree.nodes.new("ShaderNodeVectorMath")
    vm.operation = "SCALE"
    tree.links.new(col_sock, vm.inputs[0])
    tree.links.new(float_sock, vm.inputs["Scale"])
    return vm.outputs[0]


def _add_sockets(tree: bpy.types.NodeTree,
                 sock_a: bpy.types.NodeSocket,
                 sock_b: bpy.types.NodeSocket,
                 is_color: bool) -> bpy.types.NodeSocket:
    if is_color:
        vm = tree.nodes.new("ShaderNodeVectorMath")
        vm.operation = "ADD"
        tree.links.new(sock_a, vm.inputs[0])
        tree.links.new(sock_b, vm.inputs[1])
        return vm.outputs[0]
    m = tree.nodes.new("ShaderNodeMath")
    m.operation = "MAXIMUM"
    tree.links.new(sock_a, m.inputs[0])
    tree.links.new(sock_b, m.inputs[1])
    return m.outputs[0]


def _get_inp(node: bpy.types.Node, names: list[str]) -> bpy.types.NodeSocket | None:
    for n in names:
        s = node.inputs.get(n)
        if s is not None:
            return s
    return None


def _unwrap_group_output(
        node: bpy.types.Node,
        from_sock_name: str,
        channel_tag: str,
        cloned_groups: list[bpy.types.NodeTree],
        group_clone_map: dict[int, bpy.types.NodeTree],
        io_counter: list[int],
        is_color: bool,
        resolve_inner_fn) -> bpy.types.NodeSocket | None:
    """Clone a GROUP node's tree, resolve an internal socket via `resolve_inner_fn`, and expose it as an output."""
    if not getattr(node, "node_tree", None):
        return None
    g_ptr = node.as_pointer()
    gt = group_clone_map.get(g_ptr)
    if gt is None:
        gt = node.node_tree.copy()
        cloned_groups.append(gt)
        group_clone_map[g_ptr] = gt
        node.node_tree = gt
    g_out = next((n for n in gt.nodes if n.type == "GROUP_OUTPUT"), None)
    if not g_out:
        return None
    match_in = (
        next((i for i in g_out.inputs if i.name == from_sock_name and i.is_linked), None)
        or next((i for i in g_out.inputs if i.is_linked), None)
    )
    if not match_in or not match_in.is_linked:
        return None
    inner_res = resolve_inner_fn(gt, match_in.links[0].from_socket)
    if inner_res is None:
        return None
    io_counter[0] += 1
    sock_type = "NodeSocketColor" if is_color else "NodeSocketFloat"
    out_name = f"__1clk_{channel_tag}_{io_counter[0]}__"
    if hasattr(gt, "interface"):
        gt.interface.new_socket(out_name, in_out="OUTPUT", socket_type=sock_type)
    else:
        gt.outputs.new(sock_type, out_name)
    g_out_in = g_out.inputs.get(out_name)
    if g_out_in is None:
        return None
    gt.links.new(inner_res, g_out_in)
    return node.outputs.get(out_name)


def _extract_channel_socket(tree: bpy.types.NodeTree,
                            shader_sock: bpy.types.NodeSocket | None,
                            channel: str,
                            cloned_groups: list[bpy.types.NodeTree],
                            depth: int = 0,
                            gstack: tuple[tuple[bpy.types.Node, bpy.types.NodeTree], ...] = (),
                            group_clone_map: dict[int, bpy.types.NodeTree] | None = None,
                            io_counter: list[int] | None = None) -> bpy.types.NodeSocket | None:
    """Recursively evaluate any Blender shader graph into a scalar/color output socket
    for `channel` ('Albedo','Metallic','Roughness','Alpha','Opacity','Emission','Specular')."""
    if group_clone_map is None:
        group_clone_map = {}
    if io_counter is None:
        io_counter = [0]

    is_color = channel in ("Albedo", "Emission")
    if shader_sock is None or depth > MAX_GROUP_DEPTH:
        return None

    node = shader_sock.node
    nt = node.type

    if nt == "REROUTE":
        if node.inputs and node.inputs[0].is_linked:
            return _extract_channel_socket(
                tree, node.inputs[0].links[0].from_socket, channel,
                cloned_groups, depth + 1, gstack, group_clone_map, io_counter,
            )
        return None

    if nt == "GROUP_INPUT" and gstack:
        parent_group, parent_tree = gstack[-1]
        parent_inp = parent_group.inputs.get(shader_sock.name)
        if not parent_inp or not parent_inp.is_linked:
            return None
        parent_res = _extract_channel_socket(
            parent_tree, parent_inp.links[0].from_socket, channel,
            cloned_groups, depth + 1, gstack[:-1], group_clone_map, io_counter,
        )
        if parent_res is None:
            return None
        io_counter[0] += 1
        in_name = f"__1clk_in_{channel}_{io_counter[0]}__"
        sock_type = "NodeSocketColor" if is_color else "NodeSocketFloat"
        if hasattr(tree, "interface"):
            tree.interface.new_socket(in_name, in_out="INPUT", socket_type=sock_type)
        else:
            tree.inputs.new(sock_type, in_name)
        pg_in = parent_group.inputs.get(in_name)
        if pg_in is not None:
            parent_tree.links.new(parent_res, pg_in)
            return node.outputs.get(in_name)
        return None

    if nt == "BSDF_PRINCIPLED":
        if channel == "Albedo":
            return _copy_or_const_socket(tree, _get_inp(node, ["Base Color", "Color"]), True, (1, 1, 1, 1))
        if channel == "Metallic":
            return _copy_or_const_socket(tree, _get_inp(node, ["Metallic"]), False, 0.0)
        if channel == "Roughness":
            return _copy_or_const_socket(tree, _get_inp(node, ["Roughness"]), False, 0.5)
        if channel in ("Alpha", "Opacity"):
            return _copy_or_const_socket(tree, _get_inp(node, ["Alpha"]), False, 1.0)
        if channel == "Specular":
            return _copy_or_const_socket(tree, _get_inp(node, ["Specular IOR Level", "Specular"]), False, 0.5)
        if channel == "CoatWeight":
            return _copy_or_const_socket(tree, _get_inp(node, ["Coat Weight", "Clearcoat"]), False, 0.0)
        if channel == "CoatRoughness":
            return _copy_or_const_socket(tree, _get_inp(node, ["Coat Roughness", "Clearcoat Roughness"]), False, 0.03)
        if channel == "SubsurfaceWeight":
            return _copy_or_const_socket(tree, _get_inp(node, ["Subsurface Weight", "Subsurface"]), False, 0.0)
        if channel == "SheenWeight":
            return _copy_or_const_socket(tree, _get_inp(node, ["Sheen Weight", "Sheen"]), False, 0.0)
        if channel == "Emission":
            col = _copy_or_const_socket(tree, _get_inp(node, ["Emission Color", "Emission"]), True, (0, 0, 0, 1))
            st_inp = _get_inp(node, ["Emission Strength"])
            if st_inp is None:
                return col
            st = _copy_or_const_socket(tree, st_inp, False, 1.0)
            return _multiply_color_float(tree, col, st)

    if nt in ("BSDF_GLOSSY", "BSDF_ANISOTROPIC"):
        if channel == "Albedo":
            return _copy_or_const_socket(tree, _get_inp(node, ["Color"]), True, (1, 1, 1, 1))
        if channel == "Metallic":
            return _const_float_socket(tree, 1.0)
        if channel == "Roughness":
            return _copy_or_const_socket(tree, _get_inp(node, ["Roughness"]), False, 0.25)
        if channel in ("Alpha", "Opacity"):
            return _const_float_socket(tree, 1.0)
        if channel == "Emission":
            return _const_rgb_socket(tree, (0, 0, 0, 1))
        if channel == "Specular":
            return _const_float_socket(tree, 1.0)
        if channel in ("CoatWeight", "SubsurfaceWeight", "SheenWeight"):
            return _const_float_socket(tree, 0.0)
        if channel == "CoatRoughness":
            return _const_float_socket(tree, 0.03)

    if nt in ("BSDF_DIFFUSE", "BSDF_TOON", "BSDF_SHEEN", "SUBSURFACE_SCATTERING"):
        if channel == "Albedo":
            return _copy_or_const_socket(tree, _get_inp(node, ["Color", "Base Color"]), True, (0.8, 0.8, 0.8, 1))
        if channel == "Metallic":
            return _const_float_socket(tree, 0.0)
        if channel == "Roughness":
            return _copy_or_const_socket(tree, _get_inp(node, ["Roughness"]), False, 0.8)
        if channel in ("Alpha", "Opacity"):
            return _const_float_socket(tree, 1.0)
        if channel == "Emission":
            return _const_rgb_socket(tree, (0, 0, 0, 1))
        if channel in ("CoatWeight", "SubsurfaceWeight", "SheenWeight"):
            return _const_float_socket(tree, 0.0)
        if channel == "CoatRoughness":
            return _const_float_socket(tree, 0.03)

    if nt == "BSDF_TRANSPARENT":
        if channel == "Albedo":
            return _copy_or_const_socket(tree, _get_inp(node, ["Color"]), True, (1, 1, 1, 1))
        if channel == "Metallic":
            return _const_float_socket(tree, 0.0)
        if channel == "Roughness":
            return _const_float_socket(tree, 0.0)
        if channel in ("Alpha", "Opacity"):
            return _const_float_socket(tree, 0.0)
        if channel == "Emission":
            return _const_rgb_socket(tree, (0, 0, 0, 1))
        if channel in ("CoatWeight", "SubsurfaceWeight", "SheenWeight"):
            return _const_float_socket(tree, 0.0)
        if channel == "CoatRoughness":
            return _const_float_socket(tree, 0.03)

    if nt in ("BSDF_GLASS", "BSDF_REFRACTION", "BSDF_TRANSLUCENT"):
        if channel == "Albedo":
            return _copy_or_const_socket(tree, _get_inp(node, ["Color"]), True, (1, 1, 1, 1))
        if channel == "Metallic":
            return _const_float_socket(tree, 0.0)
        if channel == "Roughness":
            return _copy_or_const_socket(tree, _get_inp(node, ["Roughness"]), False, 0.05)
        if channel in ("Alpha", "Opacity"):
            return _const_float_socket(tree, 0.25 if nt == "BSDF_GLASS" else 0.5)
        if channel == "Emission":
            return _const_rgb_socket(tree, (0, 0, 0, 1))
        if channel in ("CoatWeight", "SubsurfaceWeight", "SheenWeight"):
            return _const_float_socket(tree, 0.0)
        if channel == "CoatRoughness":
            return _const_float_socket(tree, 0.03)

    if nt == "EMISSION":
        if channel == "Albedo":
            return _const_rgb_socket(tree, (0, 0, 0, 1))
        if channel == "Metallic":
            return _const_float_socket(tree, 0.0)
        if channel == "Roughness":
            return _const_float_socket(tree, 0.5)
        if channel in ("Alpha", "Opacity"):
            return _const_float_socket(tree, 1.0)
        if channel in ("CoatWeight", "SubsurfaceWeight", "SheenWeight"):
            return _const_float_socket(tree, 0.0)
        if channel == "CoatRoughness":
            return _const_float_socket(tree, 0.03)
        if channel == "Emission":
            col = _copy_or_const_socket(tree, _get_inp(node, ["Color"]), True, (1, 1, 1, 1))
            st = _copy_or_const_socket(tree, _get_inp(node, ["Strength"]), False, 1.0)
            return _multiply_color_float(tree, col, st)

    if nt == "MIX_SHADER":
        fac_inp = node.inputs[0]
        s1 = node.inputs[1].links[0].from_socket if node.inputs[1].is_linked else None
        s2 = node.inputs[2].links[0].from_socket if node.inputs[2].is_linked else None
        a_out = _extract_channel_socket(tree, s1, channel, cloned_groups, depth + 1, gstack, group_clone_map, io_counter)
        b_out = _extract_channel_socket(tree, s2, channel, cloned_groups, depth + 1, gstack, group_clone_map, io_counter)
        if a_out is None and b_out is None:
            return None
        if a_out is None:
            a_out = _const_rgb_socket(tree, (0, 0, 0, 1)) if is_color else b_out
        if b_out is None:
            b_out = _const_rgb_socket(tree, (0, 0, 0, 1)) if is_color else a_out
        return _mix_channel_sockets(tree, a_out, b_out, fac_inp, is_color)

    if nt == "ADD_SHADER":
        s1 = node.inputs[0].links[0].from_socket if node.inputs[0].is_linked else None
        s2 = node.inputs[1].links[0].from_socket if node.inputs[1].is_linked else None
        a_out = _extract_channel_socket(tree, s1, channel, cloned_groups, depth + 1, gstack, group_clone_map, io_counter)
        b_out = _extract_channel_socket(tree, s2, channel, cloned_groups, depth + 1, gstack, group_clone_map, io_counter)
        if a_out and b_out:
            return _add_sockets(tree, a_out, b_out, is_color)
        return a_out or b_out

    if nt == "GROUP":
        return _unwrap_group_output(
            node, shader_sock.name, channel, cloned_groups, group_clone_map, io_counter, is_color,
            lambda gt, inner_sock: _extract_channel_socket(
                gt, inner_sock, channel, cloned_groups, depth + 1,
                gstack + ((node, tree),), group_clone_map, io_counter,
            ),
        )

    return None


def _combine_bump_heights(tree: bpy.types.NodeTree) -> bpy.types.NodeSocket | None:
    """Combine linked Bump.Height sockets in `tree` weighted by Bump.Strength."""
    bump_nodes = [nd for nd in tree.nodes if nd.type == "BUMP" and nd.inputs.get("Height") and nd.inputs["Height"].is_linked]
    if not bump_nodes:
        return None
    if len(bump_nodes) == 1:
        return bump_nodes[0].inputs["Height"].links[0].from_socket

    acc: bpy.types.NodeSocket | None = None
    total_w = 0.0
    for bnd in bump_nodes:
        st_inp = bnd.inputs.get("Strength")
        w = float(st_inp.default_value) if (st_inp and not st_inp.is_linked) else 1.0
        w = max(0.05, min(2.0, w))
        total_w += w
        mul = tree.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        tree.links.new(bnd.inputs["Height"].links[0].from_socket, mul.inputs[0])
        mul.inputs[1].default_value = w
        if acc is None:
            acc = mul.outputs[0]
        else:
            add = tree.nodes.new("ShaderNodeMath")
            add.operation = "ADD"
            tree.links.new(acc, add.inputs[0])
            tree.links.new(mul.outputs[0], add.inputs[1])
            acc = add.outputs[0]

    if acc is not None and total_w > 1e-4:
        norm = tree.nodes.new("ShaderNodeMath")
        norm.operation = "DIVIDE"
        tree.links.new(acc, norm.inputs[0])
        norm.inputs[1].default_value = total_w
        return norm.outputs[0]
    return acc


def _unwrap_displacement_height(
        sock: bpy.types.NodeSocket | None,
        cloned_groups: list[bpy.types.NodeTree],
        group_clone_map: dict[int, bpy.types.NodeTree],
        io_counter: list[int],
        depth: int = 0) -> bpy.types.NodeSocket | None:
    """Recursively unwrap Displacement/Reroute/Group nodes to extract scalar Displacement.Height."""
    if sock is None or depth > MAX_GROUP_DEPTH:
        return None
    src = sock.node
    if src.type == "REROUTE":
        if src.inputs and src.inputs[0].is_linked:
            return _unwrap_displacement_height(
                src.inputs[0].links[0].from_socket, cloned_groups, group_clone_map, io_counter, depth + 1,
            )
        return None
    if src.type == "DISPLACEMENT":
        h_in = src.inputs.get("Height")
        return h_in.links[0].from_socket if (h_in and h_in.is_linked) else None
    if src.type == "GROUP":
        return _unwrap_group_output(
            src, sock.name, "Height", cloned_groups, group_clone_map, io_counter, False,
            lambda _gt, inner_sock: _unwrap_displacement_height(
                inner_sock, cloned_groups, group_clone_map, io_counter, depth + 1,
            ),
        )
    if src.type != "VECTOR_DISPLACEMENT" and sock.type == "VALUE":
        return sock
    return None


def _find_bump_height_in_groups(
        tree: bpy.types.NodeTree,
        cloned_groups: list[bpy.types.NodeTree],
        group_clone_map: dict[int, bpy.types.NodeTree],
        io_counter: list[int],
        depth: int = 0) -> bpy.types.NodeSocket | None:
    """Find weighted Bump.Height in `tree`, descending into GROUP nodes if needed."""
    h = _combine_bump_heights(tree)
    if h is not None:
        return h
    if depth >= MAX_GROUP_DEPTH:
        return None
    for nd in list(tree.nodes):
        if nd.type != "GROUP" or not getattr(nd, "node_tree", None):
            continue
        out_sock = next((o for o in nd.outputs if o.is_linked), None) or (nd.outputs[0] if nd.outputs else None)
        if out_sock is None:
            continue
        res = _unwrap_group_output(
            nd, out_sock.name, "Height", cloned_groups, group_clone_map, io_counter, False,
            lambda gt, _inner: _find_bump_height_in_groups(
                gt, cloned_groups, group_clone_map, io_counter, depth + 1,
            ),
        )
        if res is not None:
            return res
    return None


def _collect_height_socket(tree: bpy.types.NodeTree,
                           out_node: bpy.types.Node,
                           cloned_groups: list[bpy.types.NodeTree]) -> bpy.types.NodeSocket | None:
    """Find Displacement.Height OR combine chained Bump.Height sockets (including inside GROUPs)."""
    group_clone_map: dict[int, bpy.types.NodeTree] = {}
    io_counter = [0]

    disp_in = out_node.inputs.get("Displacement")
    if disp_in and disp_in.is_linked:
        disp_h = _unwrap_displacement_height(
            disp_in.links[0].from_socket, cloned_groups, group_clone_map, io_counter,
        )
        if disp_h is not None:
            return disp_h

    return _find_bump_height_in_groups(tree, cloned_groups, group_clone_map, io_counter)


def _collect_detail_bump_info(tree: bpy.types.NodeTree) -> tuple[bpy.types.Node | None, tuple[float, float]]:
    """Detect the micro-detail Bump stage in a Bump->Bump chain (or high-scale detail Mapping)."""
    for nd in tree.nodes:
        if nd.type == "BUMP":
            n_in = nd.inputs.get("Normal")
            if n_in and n_in.is_linked and n_in.links[0].from_node.type == "BUMP":
                micro_bump = n_in.links[0].from_node
                sc, _ = _extract_uv_mapping(micro_bump.outputs[0])
                return micro_bump, sc
    # Check if any Normal/Bump branch has higher UV tiling scale (> 1.5x)
    for nd in tree.nodes:
        if nd.type in ("BUMP", "NORMAL_MAP"):
            sc, _ = _extract_uv_mapping(nd.outputs[0])
            if abs(sc[0]) > 1.5 or abs(sc[1]) > 1.5:
                return nd, sc
    return None, (1.0, 1.0)


def _ensure_uv_layer(obj: bpy.types.Object, warnings: list[str] | None = None) -> bool:
    """Ensure mesh object has at least one UV map (Smart UV fallback). Returns True if created."""
    if not obj or obj.type != "MESH" or obj.data.uv_layers:
        return False
    ctx = bpy.context
    prev_active = ctx.view_layer.objects.active
    prev_sel = list(ctx.selected_objects)
    prev_mode = prev_active.mode if prev_active else "OBJECT"
    if prev_active and prev_mode != "OBJECT":
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    ctx.view_layer.objects.active = obj
    try:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.02)
        bpy.ops.object.mode_set(mode="OBJECT")
        if warnings is not None:
            warnings.append(f"'{obj.name}' had no UV map — generated Smart UV Project.")
        return True
    finally:
        bpy.ops.object.select_all(action="DESELECT")
        for o in prev_sel:
            if o and o.name in bpy.data.objects:
                o.select_set(True)
        if prev_active and prev_active.name in bpy.data.objects:
            ctx.view_layer.objects.active = prev_active
        if prev_active and prev_mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode=prev_mode)
            except Exception:
                pass


class _BakeSession:
    """Context manager isolating object material slots, UDIM UV repacking, selection, and Cycles settings."""

    def __init__(self, obj: bpy.types.Object, target_mat: bpy.types.Material,
                 resolution: int, repack_udims: bool = False):
        self.obj = obj
        self.target_mat = target_mat
        self.resolution = resolution
        self.repack_udims = repack_udims
        self.tmp_mat: bpy.types.Material | None = None
        self.dummy_mat: bpy.types.Material | None = None
        self.cloned_groups: list[bpy.types.NodeTree] = []
        self.orig_slots: list[bpy.types.Material | None] = []
        self.orig_active = None
        self.orig_selected: list[bpy.types.Object] = []
        self.orig_mode = "OBJECT"
        self.orig_hide_render = False
        self.orig_engine = ""
        self.orig_samples = 16
        self.orig_bake_type = "COMBINED"
        self.orig_margin = 16
        self.orig_use_clear = True
        self.orig_direct = True
        self.orig_indirect = True
        self.orig_color = True
        self._uv_created = False
        self._orig_uv_name: str | None = None
        self._packed_uv_name: str | None = None

    def _setup_udim_uv_repack(self):
        if not self.repack_udims or self.obj.type != "MESH" or not self.obj.data.uv_layers:
            return
        active_uv = self.obj.data.uv_layers.active
        if not active_uv or len(active_uv.data) == 0:
            return
        max_u = max(d.uv[0] for d in active_uv.data)
        max_v = max(d.uv[1] for d in active_uv.data)
        cols = max(1, int(math.floor(max_u - 1e-4)) + 1)
        rows = max(1, int(math.floor(max_v - 1e-4)) + 1)
        if cols <= 1 and rows <= 1:
            return

        self._orig_uv_name = active_uv.name
        packed_uv = self.obj.data.uv_layers.new(name="__1clk_udim_uv0__")
        self._packed_uv_name = packed_uv.name
        for idx, loop_uv in enumerate(active_uv.data):
            packed_uv.data[idx].uv[0] = loop_uv.uv[0] / cols
            packed_uv.data[idx].uv[1] = loop_uv.uv[1] / rows
        self.obj.data.uv_layers.active = packed_uv

        # Point TILED TEX_IMAGE nodes in tmp_mat at the original UDIM UV layer
        if self.tmp_mat and self.tmp_mat.node_tree:
            nt = self.tmp_mat.node_tree
            uv_node = None
            for nd in nt.nodes:
                if nd.type == "TEX_IMAGE" and nd.image and getattr(nd.image, "source", "") == "TILED":
                    v_in = nd.inputs.get("Vector")
                    if v_in and not v_in.is_linked:
                        if uv_node is None:
                            uv_node = nt.nodes.new("ShaderNodeUVMap")
                            uv_node.uv_map = self._orig_uv_name
                        nt.links.new(uv_node.outputs["UV"], v_in)

    def __enter__(self):
        ctx = bpy.context
        scene = ctx.scene
        self.orig_active = ctx.view_layer.objects.active
        self.orig_selected = list(ctx.selected_objects)
        if self.orig_active and self.orig_active.mode != "OBJECT":
            self.orig_mode = self.orig_active.mode
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass

        self.orig_hide_render = bool(self.obj.hide_render)
        self.obj.hide_render = False

        bpy.ops.object.select_all(action="DESELECT")
        self.obj.select_set(True)
        ctx.view_layer.objects.active = self.obj

        if _ensure_uv_layer(self.obj):
            self._uv_created = True

        self.orig_engine = scene.render.engine
        scene.render.engine = "CYCLES"
        self.orig_samples = scene.cycles.samples
        self.orig_bake_type = scene.cycles.bake_type
        bk = scene.render.bake
        self.orig_margin = bk.margin
        self.orig_use_clear = bk.use_clear
        self.orig_direct = bk.use_pass_direct
        self.orig_indirect = bk.use_pass_indirect
        self.orig_color = bk.use_pass_color
        bk.margin = max(4, min(32, self.resolution // 128))
        bk.use_clear = True

        # Isolate material slots so other slots' source textures are NEVER overwritten
        self.tmp_mat = self.target_mat.copy()
        self.dummy_mat = bpy.data.materials.new("__1clk_dummy__")
        if hasattr(self.obj, "material_slots"):
            self.orig_slots = [s.material for s in self.obj.material_slots]
            matched_any = False
            for s in self.obj.material_slots:
                if s.material == self.target_mat:
                    s.material = self.tmp_mat
                    matched_any = True
                else:
                    s.material = self.dummy_mat
            if not matched_any and len(self.obj.material_slots) > 0:
                self.obj.material_slots[0].material = self.tmp_mat

        self._setup_udim_uv_repack()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        ctx = bpy.context
        scene = ctx.scene
        try:
            if self._packed_uv_name and self.obj.type == "MESH":
                uvs = self.obj.data.uv_layers
                if self._orig_uv_name and self._orig_uv_name in uvs:
                    uvs.active = uvs[self._orig_uv_name]
                if self._packed_uv_name in uvs:
                    uvs.remove(uvs[self._packed_uv_name])
        except Exception:
            pass
        try:
            if hasattr(self.obj, "material_slots") and self.orig_slots:
                for s, orig in zip(self.obj.material_slots, self.orig_slots):
                    s.material = orig
        except Exception:
            pass
        try:
            self.obj.hide_render = self.orig_hide_render
        except Exception:
            pass
        if self.tmp_mat and self.tmp_mat.name in bpy.data.materials:
            bpy.data.materials.remove(self.tmp_mat)
        if self.dummy_mat and self.dummy_mat.name in bpy.data.materials:
            bpy.data.materials.remove(self.dummy_mat)
        for cg in self.cloned_groups:
            if cg and cg.name in bpy.data.node_groups:
                try:
                    bpy.data.node_groups.remove(cg)
                except Exception:
                    pass
        try:
            bk = scene.render.bake
            bk.margin = self.orig_margin
            bk.use_clear = self.orig_use_clear
            bk.use_pass_direct = self.orig_direct
            bk.use_pass_indirect = self.orig_indirect
            bk.use_pass_color = self.orig_color
            scene.cycles.bake_type = self.orig_bake_type
            scene.cycles.samples = self.orig_samples
            scene.render.engine = self.orig_engine
        except Exception:
            pass
        try:
            bpy.ops.object.select_all(action="DESELECT")
            for o in self.orig_selected:
                if o and o.name in bpy.data.objects:
                    o.select_set(True)
            if self.orig_active and self.orig_active.name in bpy.data.objects:
                ctx.view_layer.objects.active = self.orig_active
        except Exception:
            pass


def _bake_socket_via_emit(session: _BakeSession,
                          tree: bpy.types.NodeTree,
                          out_node: bpy.types.Node,
                          source_socket: bpy.types.NodeSocket,
                          name: str,
                          is_data: bool,
                          samples: int,
                          float_buffer: bool = False) -> bpy.types.Image | None:
    """Wire `source_socket` into a temporary Emission(1.0) -> Output, bake EMIT, and clean up."""
    orig_links = [lnk.from_socket for lnk in out_node.inputs["Surface"].links]
    emit_node = tree.nodes.new("ShaderNodeEmission")
    emit_node.inputs["Strength"].default_value = 1.0
    temp_tex = tree.nodes.new("ShaderNodeTexImage")
    img = _create_temp_image(name, session.resolution, session.resolution,
                             is_data=is_data, alpha=True, float_buffer=float_buffer)
    temp_tex.image = img

    # Deselect all TEX_IMAGE nodes in tree and make temp_tex active
    for n in tree.nodes:
        n.select = False
    temp_tex.select = True
    tree.nodes.active = temp_tex

    try:
        for lnk in list(out_node.inputs["Surface"].links):
            tree.links.remove(lnk)
        tree.links.new(source_socket, emit_node.inputs["Color"])
        tree.links.new(emit_node.outputs["Emission"], out_node.inputs["Surface"])

        bpy.context.scene.cycles.samples = samples
        bpy.context.scene.cycles.bake_type = "EMIT"
        bpy.ops.object.bake(type="EMIT")
        return img
    except Exception:
        _safe_remove_image(img)
        raise
    finally:
        for lnk in list(out_node.inputs["Surface"].links):
            tree.links.remove(lnk)
        for s in orig_links:
            tree.links.new(s, out_node.inputs["Surface"])
        for n in (emit_node, temp_tex):
            if n and n.name in tree.nodes:
                tree.nodes.remove(n)


def _image_stats(img: bpy.types.Image, uv_valid_mask: np.ndarray | None = None) -> tuple[float, float, float]:
    """Return (min_rgb, max_rgb, range_rgb) across valid mesh UV pixels."""
    w, h = img.size
    if w == 0 or h == 0:
        return 0.0, 0.0, 0.0
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    rgb = px.reshape((-1, 4))[:, :3]
    if uv_valid_mask is not None and len(uv_valid_mask) == len(rgb) and np.any(uv_valid_mask):
        rgb = rgb[uv_valid_mask]
    mn = float(rgb.min())
    mx = float(rgb.max())
    return mn, mx, mx - mn


def iter_bake_complex(obj: bpy.types.Object, material: bpy.types.Material,
                      resolution: int, samples: int,
                      channels: list[str],
                      warnings: list[str], errors: list[str],
                      surface_socket: bpy.types.NodeSocket | None = None,
                      repack_udims: bool = False):
    """Generalized step-by-step Cycles baker for ANY Blender shader graph.

    Yields (idx, total, label, baked_dict_or_None).
    Note: caller is responsible for removing yielded bpy.types.Image datablocks.
    """
    _log(f"  Complex bake '{material.name}' at {resolution}px ({', '.join(channels)})…")
    baked: dict[str, bpy.types.Image] = {}

    if not material.node_tree:
        errors.append(f"Material '{material.name}' has no node tree.")
        yield (1, 1, "Done", baked)
        return

    with _BakeSession(obj, material, resolution, repack_udims=repack_udims) as session:
        if session._uv_created:
            warnings.append(f"'{obj.name}' had no UV map — generated Smart UV Project.")
        tree = session.tmp_mat.node_tree
        out_node = _find_active_material_output(tree)
        if not out_node:
            errors.append(f"Material '{material.name}' has no active Material Output.")
            yield (1, 1, "Done", baked)
            return

        if surface_socket is not None:
            target_in_tmp = _find_socket_equivalent(material.node_tree, tree, surface_socket)
            if target_in_tmp is not None:
                for lnk in list(out_node.inputs["Surface"].links):
                    tree.links.remove(lnk)
                tree.links.new(target_in_tmp, out_node.inputs["Surface"])

        surf_in = out_node.inputs.get("Surface")
        root_shader = surf_in.links[0].from_socket if (surf_in and surf_in.is_linked) else None

        uv_valid_mask: np.ndarray | None = None
        if any(c in ("Height", "Emission", "Opacity", "CoatWeight", "DetailNormal") for c in channels):
            try:
                cov_sock = _const_float_socket(tree, 1.0)
                cov_img = _bake_socket_via_emit(
                    session, tree, out_node, cov_sock,
                    f"__1clk_cov_{sanitize(material.name)}__",
                    is_data=True, samples=1,
                )
                if cov_img:
                    cpx = np.empty(resolution * resolution * 4, dtype=np.float32)
                    cov_img.pixels.foreach_get(cpx)
                    uv_valid_mask = cpx.reshape((-1, 4))[:, 0] > 0.99
                    _safe_remove_image(cov_img)
            except Exception:
                uv_valid_mask = None

        total = len(channels)
        for idx, ch in enumerate(channels):
            yield (idx, total, ch, None)
            is_data = ch not in ("Albedo", "Emission")
            pass_name = f"__1clk_bake_{sanitize(material.name)}_{ch}__"

            if ch in ("Normal", "Occlusion"):
                btype = "NORMAL" if ch == "Normal" else "AO"
                pass_samples = max(samples, 32) if btype == "AO" else samples
                temp_tex = tree.nodes.new("ShaderNodeTexImage")
                img = _create_temp_image(pass_name, resolution, resolution, is_data=True, alpha=False)
                temp_tex.image = img
                for n in tree.nodes:
                    n.select = False
                temp_tex.select = True
                tree.nodes.active = temp_tex
                try:
                    bpy.context.scene.cycles.samples = pass_samples
                    bpy.context.scene.cycles.bake_type = btype
                    bpy.ops.object.bake(type=btype)
                    if ch == "Occlusion":
                        mn, mx, _ = _image_stats(img, uv_valid_mask)
                        if mn >= 0.98 or mx < 0.02:
                            _safe_remove_image(img)
                        else:
                            baked[ch] = img
                            _log(f"  Baked {ch} ({btype}, Non-Color)")
                    else:
                        baked[ch] = img
                        _log(f"  Baked {ch} ({btype}, Non-Color)")
                except Exception as e:
                    warnings.append(f"Bake pass '{ch}' failed: {e}")
                    _safe_remove_image(img)
                finally:
                    if temp_tex.name in tree.nodes:
                        tree.nodes.remove(temp_tex)
                continue

            if ch == "DetailNormal":
                detail_nd, _ = _collect_detail_bump_info(tree)
                if detail_nd is None:
                    continue
                # Isolate micro detail bump onto a temporary Principled BSDF for tangent-space NORMAL bake
                orig_surf = [lnk.from_socket for lnk in out_node.inputs["Surface"].links]
                tmp_bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
                temp_tex = tree.nodes.new("ShaderNodeTexImage")
                img = _create_temp_image(pass_name, resolution, resolution, is_data=True, alpha=False)
                temp_tex.image = img
                for n in tree.nodes:
                    n.select = False
                temp_tex.select = True
                tree.nodes.active = temp_tex
                try:
                    for lnk in list(out_node.inputs["Surface"].links):
                        tree.links.remove(lnk)
                    out_sock = detail_nd.outputs.get("Normal") or detail_nd.outputs[0]
                    tree.links.new(out_sock, tmp_bsdf.inputs["Normal"])
                    tree.links.new(tmp_bsdf.outputs["BSDF"], out_node.inputs["Surface"])
                    bpy.context.scene.cycles.samples = samples
                    bpy.context.scene.cycles.bake_type = "NORMAL"
                    bpy.ops.object.bake(type="NORMAL")
                    baked["DetailNormal"] = img
                    _log("  Baked DetailNormal (NORMAL, Non-Color)")
                except Exception as e:
                    warnings.append(f"Bake pass 'DetailNormal' failed: {e}")
                    _safe_remove_image(img)
                finally:
                    for lnk in list(out_node.inputs["Surface"].links):
                        tree.links.remove(lnk)
                    for s in orig_surf:
                        tree.links.new(s, out_node.inputs["Surface"])
                    for n in (tmp_bsdf, temp_tex):
                        if n and n.name in tree.nodes:
                            tree.nodes.remove(n)
                continue

            if ch == "Height":
                h_sock = _collect_height_socket(tree, out_node, session.cloned_groups)
                if h_sock is None:
                    continue
                try:
                    img = _bake_socket_via_emit(session, tree, out_node, h_sock, pass_name, True, samples)
                    _, _, rng = _image_stats(img, uv_valid_mask)
                    if rng < 0.002:
                        _safe_remove_image(img)
                    else:
                        baked["Height"] = img
                        _log("  Baked Height (Non-Color)")
                except Exception as e:
                    warnings.append(f"Bake pass 'Height' failed: {e}")
                continue

            ch_sock = _extract_channel_socket(tree, root_shader, ch, session.cloned_groups)
            if ch_sock is None:
                continue
            try:
                img = _bake_socket_via_emit(
                    session, tree, out_node, ch_sock, pass_name,
                    is_data=is_data, samples=samples,
                )
                mn, mx, _ = _image_stats(img, uv_valid_mask)
                if ch in ("Emission", "CoatWeight") and mx < 0.002:
                    _safe_remove_image(img)
                elif ch in ("Opacity", "Alpha") and mn > 0.998:
                    _safe_remove_image(img)
                else:
                    baked[ch] = img
                    _log(f"  Baked {ch} ({'Non-Color' if is_data else 'sRGB'})")
            except Exception as e:
                warnings.append(f"Bake pass '{ch}' failed: {e}")

        yield (total, total, "Done", baked)


def _find_socket_equivalent(orig_tree: bpy.types.NodeTree,
                            copy_tree: bpy.types.NodeTree,
                            orig_sock: bpy.types.NodeSocket) -> bpy.types.NodeSocket | None:
    nd = copy_tree.nodes.get(orig_sock.node.name)
    if not nd:
        return None
    for s in nd.outputs:
        if s.identifier == orig_sock.identifier or s.name == orig_sock.name:
            return s
    return None


def iter_bake_procedural(obj: bpy.types.Object, material: bpy.types.Material,
                         resolution: int, warnings: list[str],
                         errors: list[str]):
    """Backwards-compatible entry point delegating to generalized iter_bake_complex."""
    channels = ["Albedo", "Metallic", "Roughness", "Normal", "Occlusion", "Emission", "Height", "Opacity"]
    for idx, tot, label, res in iter_bake_complex(
        obj, material, resolution, 16, channels, warnings, errors
    ):
        yield (idx, tot, label, res)


def bake_procedural(obj: bpy.types.Object, material: bpy.types.Material,
                    resolution: int, warnings: list[str],
                    errors: list[str]) -> dict[str, bpy.types.Image]:
    baked: dict[str, bpy.types.Image] = {}
    for _, _, _, res in iter_bake_procedural(obj, material, resolution, warnings, errors):
        if res is not None:
            baked = res
    return baked


def _bake_arbitrary_socket(obj: bpy.types.Object, material: bpy.types.Material,
                           orig_socket: bpy.types.NodeSocket,
                           resolution: int, samples: int,
                           warnings: list[str],
                           repack_udims: bool = False) -> np.ndarray | None:
    """Bake any arbitrary scalar/color node socket (e.g. Mix Factor mask) to a 1D float32 array."""
    if not material.node_tree:
        return None
    with _BakeSession(obj, material, resolution, repack_udims=repack_udims) as session:
        tree = session.tmp_mat.node_tree
        out_node = _find_active_material_output(tree)
        sock_copy = _find_socket_equivalent(material.node_tree, tree, orig_socket)
        if not out_node or not sock_copy:
            return None
        try:
            img = _bake_socket_via_emit(
                session, tree, out_node, sock_copy,
                f"__1clk_mask_{sanitize(material.name)}__",
                is_data=True, samples=samples,
            )
        except Exception as e:
            warnings.append(f"Mask socket bake failed: {e}")
            return None
        try:
            px = np.empty(resolution * resolution * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
            return np.clip((px[0::4] + px[1::4] + px[2::4]) / 3.0, 0.0, 1.0)
        finally:
            _safe_remove_image(img)


def _is_dynamic_intersection_factor(
        fac_inp: bpy.types.NodeSocket | None,
        obj: bpy.types.Object | None = None,
        layer_cutout_images: set[bpy.types.Image] | None = None) -> bool:
    """Return True if a Mix Factor comes strictly from geometry proximity (AO/Pointiness/GN-Proximity)
    plus optional Layer-1 cutout images already multiplied in Unity Shader Graph."""
    if fac_inp is None or not fac_inp.is_linked:
        return False
    prox_attrs, _ = _collect_proximity_attributes(obj)
    has_depth_node = False
    visited: set[int] = set()
    stack = [fac_inp.links[0].from_node]
    disallowed = (
        "TEX_NOISE", "TEX_VORONOI", "TEX_WAVE", "TEX_MUSGRAVE",
        "TEX_GRADIENT", "TEX_MAGIC", "TEX_CHECKER", "TEX_BRICK",
        "TEX_COORD", "VERTEX_COLOR",
    )
    while stack:
        nd = stack.pop()
        ptr = nd.as_pointer()
        if ptr in visited:
            continue
        visited.add(ptr)
        nt = nd.type
        if nt == "AMBIENT_OCCLUSION":
            has_depth_node = True
        elif nt == "NEW_GEOMETRY":
            for out in nd.outputs:
                if out.is_linked and out.name == "Pointiness":
                    has_depth_node = True
        elif nt == "ATTRIBUTE":
            if getattr(nd, "attribute_name", "") in prox_attrs:
                has_depth_node = True
            else:
                return False
        elif nt == "TEX_IMAGE":
            im = getattr(nd, "image", None)
            if im is not None and layer_cutout_images and im in layer_cutout_images:
                # Allow Layer 1's own cutout texture without scanning its UV mapping chain
                continue
            return False
        if nt in disallowed:
            return False
        if nt == "GROUP" and getattr(nd, "node_tree", None):
            g_out = next((n for n in nd.node_tree.nodes if n.type == "GROUP_OUTPUT"), None)
            if g_out:
                for ginp in g_out.inputs:
                    for lnk in ginp.links:
                        stack.append(lnk.from_node)
        for inp in nd.inputs:
            for lnk in inp.links:
                stack.append(lnk.from_node)
    return has_depth_node


def _eval_factor_array(obj: bpy.types.Object, mat: bpy.types.Material,
                       fac_inp: bpy.types.NodeSocket,
                       res: int, samples: int,
                       warnings: list[str],
                       repack_udims: bool = False) -> np.ndarray:
    """Evaluate any Mix/MixShader Factor socket to a 1D float32 mask array at (res*res)."""
    if fac_inp is not None and fac_inp.is_linked:
        src_sock = fac_inp.links[0].from_socket
        src_nd = src_sock.node
        # Fast direct pixel read only for an un-transformed, single-tile image texture
        if (
            src_nd.type == "TEX_IMAGE"
            and getattr(src_nd, "image", None)
            and getattr(src_nd.image, "source", "") != "TILED"
            and not (src_nd.inputs.get("Vector") and src_nd.inputs["Vector"].is_linked)
        ):
            px = _load_pixels(src_nd.image, res, res, warnings, force_raw_data=True)
            chan = {"Red": 0, "Green": 1, "Blue": 2, "Alpha": 3}.get(src_sock.name)
            if chan is not None:
                return np.clip(px[chan::4], 0.0, 1.0)
            return np.clip((px[0::4] + px[1::4] + px[2::4]) / 3.0, 0.0, 1.0)

        baked = _bake_arbitrary_socket(obj, mat, src_sock, res, samples, warnings, repack_udims=repack_udims)
        if baked is not None:
            return baked

    val = float(getattr(fac_inp, "default_value", 0.5)) if fac_inp is not None else 0.5
    return np.full(res * res, np.clip(val, 0.0, 1.0), dtype=np.float32)


# ─────────────────────────────────────────────────────────────────────────────
# MASK-PRESERVING LAYER & MASK DECOMPOSER
# ─────────────────────────────────────────────────────────────────────────────

def _extract_uv_mapping(shader_socket: bpy.types.NodeSocket | None) -> tuple[tuple[float, float], tuple[float, float]]:
    """Scan upstream for a Mapping node and return ((sx, sy), (ox, oy))."""
    if shader_socket is None:
        return (1.0, 1.0), (0.0, 0.0)
    visited: set[int] = set()
    stack = [shader_socket.node]
    while stack:
        nd = stack.pop()
        if nd.as_pointer() in visited:
            continue
        visited.add(nd.as_pointer())
        if nd.type == "MAPPING":
            try:
                sc = nd.inputs["Scale"].default_value
                loc = nd.inputs["Location"].default_value
                return (float(sc[0]), float(sc[1])), (float(loc[0]), float(loc[1]))
            except Exception:
                pass
        for inp in nd.inputs:
            for lnk in inp.links:
                stack.append(lnk.from_node)
    return (1.0, 1.0), (0.0, 0.0)


def _decompose_mix_shader_tree(out_node: bpy.types.Node) -> tuple[list[tuple[str, bpy.types.NodeSocket]], list[bpy.types.NodeSocket]]:
    """Decompose a binary tree of MIX_SHADER nodes into leaf shader sockets + sequential mask factors.

    Supports arbitrary left/right/balanced Mix Shader nesting up to MAX_LAYERED_LAYERS.
    Returns ([(layer_name, shader_socket), ...], [mask_factor_socket_for_layer1..N]).
    """
    surf = out_node.inputs.get("Surface")
    if not surf or not surf.is_linked:
        return [], []

    # Collect leaves with their symbolic path expressions of (fac_socket, is_branch_b)
    leaves: list[tuple[bpy.types.NodeSocket, list[tuple[bpy.types.NodeSocket, bool]]]] = []

    def _walk_mix(sock: bpy.types.NodeSocket, path: list[tuple[bpy.types.NodeSocket, bool]]):
        nd = sock.node
        if nd.type == "REROUTE" and nd.inputs[0].is_linked:
            _walk_mix(nd.inputs[0].links[0].from_socket, path)
            return
        if nd.type == "MIX_SHADER" and len(leaves) < MAX_LAYERED_LAYERS:
            fac = nd.inputs[0]
            s1 = nd.inputs[1].links[0].from_socket if nd.inputs[1].is_linked else None
            s2 = nd.inputs[2].links[0].from_socket if nd.inputs[2].is_linked else None
            if s1 is not None:
                _walk_mix(s1, path + [(fac, False)])
            if s2 is not None and len(leaves) < MAX_LAYERED_LAYERS:
                _walk_mix(s2, path + [(fac, True)])
            return
        leaves.append((sock, path))

    _walk_mix(surf.links[0].from_socket, [])
    if len(leaves) <= 1:
        return [(s.node.name, s) for s, _ in leaves], []

    # Return leaf sockets and raw factor sockets (for simple chains, factors match directly;
    # for nested trees we store path weights via leaves_info)
    return [(s.node.name, s) for s, _ in leaves], leaves


def _find_mix_factors_with_roles(tree: bpy.types.NodeTree) -> list[tuple[bpy.types.NodeSocket, set[str]]]:
    """Find Mix/MixRGB Factor sockets and trace which BSDF channels each mask drives."""
    groups: dict[int, tuple[bpy.types.NodeSocket, set[str]]] = {}
    for nd in tree.nodes:
        if nd.type not in ("MIX", "MIX_RGB"):
            continue
        fac = nd.inputs.get("Factor") or nd.inputs.get("Fac")
        if not fac or not fac.is_linked:
            continue
        src = fac.links[0].from_socket
        key = src.as_pointer()
        ch, _ = _traverse_graph(nd, ())
        role = ch if ch not in ("Texture", "Mask") else "Albedo"
        if key not in groups:
            groups[key] = (fac, {role})
        else:
            groups[key][1].add(role)
    return list(groups.values())


def _extract_triplanar_flag(shader_socket: bpy.types.NodeSocket | None) -> bool:
    if shader_socket is None:
        return False
    visited: set[int] = set()
    stack = [shader_socket.node]
    while stack:
        nd = stack.pop()
        if nd.as_pointer() in visited:
            continue
        visited.add(nd.as_pointer())
        if nd.type == "TEX_IMAGE" and getattr(nd, "projection", "FLAT") == "BOX":
            return True
        for inp in nd.inputs:
            for lnk in inp.links:
                stack.append(lnk.from_node)
    return False


def _direct_tileable_image_for_socket(sock: bpy.types.NodeSocket | None, allow_blend: bool = False) -> bpy.types.Image | None:
    """Follow transparent/Mapping/NormalMap chains to detect a direct TEX_IMAGE (or pure TEX_IMAGE normal blends)."""
    cur = sock
    for _ in range(12):
        if not cur or not cur.is_linked:
            return None
        nd = cur.links[0].from_node
        if nd.type == "TEX_IMAGE":
            im = getattr(nd, "image", None)
            if im and getattr(im, "source", "") != "TILED":
                return im
            return None
        if nd.type == "NORMAL_MAP":
            cur = nd.inputs.get("Color")
        elif nd.type == "REROUTE":
            cur = nd.inputs[0]
        elif allow_blend and nd.type in ("VECT_MATH", "VECTOR_MATH", "MIX", "MIX_RGB"):
            found: list[bpy.types.Image] = []
            for inp in nd.inputs:
                if inp.name.lower() in ("factor", "fac"):
                    continue
                if inp.is_linked:
                    sub = _direct_tileable_image_for_socket(inp, allow_blend=True)
                    if sub is None:
                        return None
                    found.append(sub)
            return found[0] if found else None
        else:
            return None
    return None


def _collect_direct_layer_images(surface_socket: bpy.types.NodeSocket | None) -> dict[str, bpy.types.Image]:
    """Find direct tileable source images wired to BSDF Albedo/Normal/Roughness/Metallic/Height on a layer."""
    out: dict[str, bpy.types.Image] = {}
    if surface_socket is None:
        return out
    visited: set[int] = set()
    stack = [surface_socket.node]
    while stack:
        nd = stack.pop()
        if not nd or nd.as_pointer() in visited:
            continue
        visited.add(nd.as_pointer())
        if nd.type == "BSDF_PRINCIPLED":
            for ch, aliases in (("Albedo", _BSDF_ALIASES["BaseColor"]), ("Roughness", _BSDF_ALIASES["Roughness"]), ("Metallic", _BSDF_ALIASES["Metallic"]), ("Normal", ("Normal",)), ("Opacity", _BSDF_ALIASES["Alpha"])):
                for al in aliases:
                    im = _direct_tileable_image_for_socket(nd.inputs.get(al), allow_blend=(ch == "Normal"))
                    if im is not None:
                        out[ch] = im
                        break
            return out
        for inp in nd.inputs:
            for lnk in inp.links:
                stack.append(lnk.from_node)
    return out


def _bake_and_export_layer(
        obj: bpy.types.Object,
        mat: bpy.types.Material,
        l_idx: int,
        l_name: str,
        l_prefix: str,
        res: int,
        samples: int,
        out_dir: str,
        warnings: list[str],
        errors: list[str],
        exported: list[str],
        surface_socket: bpy.types.NodeSocket | None = None,
        uv_mapping_socket: bpy.types.NodeSocket | None = None,
        override_mix_factor: tuple[list[str], float] | None = None,
        repack_udims: bool = False) -> LayerDescriptor:
    """Bake and export one material layer (for Mix Shader or Mix-Factor decomposition)."""
    uv_scale, uv_offset = _extract_uv_mapping(uv_mapping_socket or surface_socket)
    branch_anim = _analyze_branch_animations(mat.node_tree, surface_socket) if mat.node_tree else {}
    layer_bsdf = get_bsdf_values(mat, surface_socket=surface_socket)
    layer_desc = LayerDescriptor(
        index=l_idx,
        name=l_name,
        prefix=l_prefix,
        bsdf_values=layer_bsdf,
        uv_scale=uv_scale,
        uv_offset=uv_offset,
        uv_pan_speed=tuple(branch_anim.get("uv_pan_speed", (0.0, 0.0))),
        normal2_pan_speed=tuple(branch_anim.get("normal2_pan_speed", (0.0, 0.0))),
        normal2_uv_scale=tuple(branch_anim.get("normal2_uv_scale", (1.0, 1.0))),
        triplanar=_extract_triplanar_flag(surface_socket),
    )

    # Preserve seamless direct tileable textures when this layer scrolls UVs cleanly
    direct_layer_imgs = _collect_direct_layer_images(surface_socket) if branch_anim.get("has_uv_animation") else {}
    if direct_layer_imgs and branch_anim.get("has_uv_animation"):
        anim_sc = branch_anim.get("uv_scale")
        if anim_sc and (abs(anim_sc[0] - 1.0) > 1e-4 or abs(anim_sc[1] - 1.0) > 1e-4):
            layer_desc.uv_scale = (float(anim_sc[0]), float(anim_sc[1]))
    elif branch_anim.get("has_uv_animation") and not direct_layer_imgs:
        # Baked procedural textures already embed Mapping.Scale into UV space
        layer_desc.uv_scale = (1.0, 1.0)

    layer_alpha = float(layer_bsdf.get("Alpha", 1.0))
    skip_static_occ = (
        (bool(direct_layer_imgs) and bool(branch_anim.get("has_uv_animation")))
        or layer_alpha < 0.98
    )
    bake_chs = [
        ch for ch in ("Albedo", "Metallic", "Roughness", "Normal", "Occlusion", "Emission", "Height", "Opacity")
        if ch not in direct_layer_imgs and not (ch == "Occlusion" and skip_static_occ)
    ]
    baked: dict[str, bpy.types.Image] = {}

    if override_mix_factor is not None:
        node_names, fac_val = override_mix_factor
        tmp_src = mat.copy()
        try:
            if tmp_src.node_tree:
                for nname in node_names:
                    nd = tmp_src.node_tree.nodes.get(nname)
                    if nd and nd.type in ("MIX", "MIX_RGB"):
                        fac = nd.inputs.get("Factor") or nd.inputs.get("Fac")
                        if fac:
                            for lnk in list(fac.links):
                                tmp_src.node_tree.links.remove(lnk)
                            fac.default_value = fac_val
            orig_slots = [s.material for s in obj.material_slots] if hasattr(obj, "material_slots") else []
            try:
                for s in getattr(obj, "material_slots", []):
                    if s.material == mat:
                        s.material = tmp_src
                for _, _, _, bres in iter_bake_complex(
                    obj, tmp_src, res, samples, bake_chs, warnings, errors, repack_udims=repack_udims
                ):
                    if bres is not None:
                        baked = bres
            finally:
                for s, orig in zip(getattr(obj, "material_slots", []), orig_slots):
                    s.material = orig
        finally:
            if tmp_src.name in bpy.data.materials:
                bpy.data.materials.remove(tmp_src)
    elif bake_chs:
        for _, _, _, bres in iter_bake_complex(
            obj, mat, res, samples, bake_chs, warnings, errors,
            surface_socket=surface_socket, repack_udims=repack_udims,
        ):
            if bres is not None:
                baked = bres

    try:
        opacity_src = direct_layer_imgs.get("Opacity") or baked.get("Opacity")
        for ch in ("Albedo", "Normal", "Occlusion", "Emission", "Height"):
            src_img = direct_layer_imgs.get(ch) or baked.get(ch)
            if src_img:
                p = export_texture(
                    src_img, f"{l_prefix}_{ch}", out_dir, warnings, errors,
                    is_data=(ch != "Albedo" and ch != "Emission"),
                    alpha_image=opacity_src if ch == "Albedo" else None,
                    alpha_scalar=(1.0 if opacity_src else layer_alpha) if ch == "Albedo" else 1.0,
                )
                if p:
                    exported.append(p)
                    bn = os.path.basename(p)
                    layer_desc.textures[ch] = bn
                    if ch == "Height":
                        layer_desc.height_map = bn
        pfiles = pack_metallic_smoothness(
            l_prefix,
            direct_layer_imgs.get("Roughness") or baked.get("Roughness"),
            direct_layer_imgs.get("Metallic") or baked.get("Metallic"),
            baked.get("Occlusion"),
            layer_bsdf.get("Metallic", 0.0), layer_bsdf.get("Roughness", 0.5), res, out_dir,
            True, False, warnings, errors,
        )
        for pf in pfiles:
            exported.append(pf)
            layer_desc.textures["MetallicSmoothness"] = os.path.basename(pf)
    finally:
        for img in baked.values():
            _safe_remove_image(img)

    return layer_desc


def _export_mask_preserving(
        obj: bpy.types.Object,
        mat: bpy.types.Material,
        settings: ONECLK_Settings,
        out_dir: str,
        warnings: list[str],
        errors: list[str],
        repack_udims: bool = False,
        opacity_ref: TextureRef | None = None) -> tuple[list[LayerDescriptor], str | None, list[str], dict]:
    """Decompose Mix Shader trees or Orthogonal single-BSDF Mix masks into Layers + MaskMap.

    Returns (layers, mask_map_filename, exported_files, mask_meta_dict).
    """
    exported: list[str] = []
    layers: list[LayerDescriptor] = []
    mask_meta = {"mask_mode": "layered", "orthogonal_channels": {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}}
    prefix = sanitize(mat.name)

    if not mat.node_tree:
        return layers, None, exported, mask_meta
    out_node = _find_active_material_output(mat.node_tree)
    if not out_node:
        return layers, None, exported, mask_meta

    res = settings.pack_resolution if settings.pack_resolution > 0 else settings.bake_resolution
    samples = getattr(settings, "bake_samples", 16)
    minimal_mode = (getattr(settings, "unity_preset", "FULL") == "UNITY_MINIMAL")
    alpha_arr = (
        _extract_scalar_from_ref(opacity_ref, res, res, warnings, force_raw_data=True)
        if opacity_ref is not None else None
    )

    leaf_entries, raw_leaves = _decompose_mix_shader_tree(out_node)

    # Case A: Mix Shader multi-layer tree (2..4 layers)
    if len(leaf_entries) >= 2 and isinstance(raw_leaves, list):
        layer_cutout_imgs: set[bpy.types.Image] = set()
        for _, l_sock in leaf_entries[1:]:
            d_imgs = _collect_direct_layer_images(l_sock)
            for ch_k in ("Albedo", "Opacity"):
                if ch_k in d_imgs and d_imgs[ch_k] is not None:
                    layer_cutout_imgs.add(d_imgs[ch_k])

        fac_cache: dict[int, np.ndarray] = {}
        fac_dynamic: dict[int, bool] = {}
        for _, path in raw_leaves:
            for fac_inp, _ in path:
                fp = fac_inp.as_pointer()
                if fp not in fac_cache:
                    is_dyn = _is_dynamic_intersection_factor(fac_inp, obj=obj, layer_cutout_images=layer_cutout_imgs)
                    fac_dynamic[fp] = is_dyn
                    fac_cache[fp] = (
                        np.zeros(res * res, dtype=np.float32)
                        if is_dyn else
                        _eval_factor_array(obj, mat, fac_inp, res, samples, warnings, repack_udims=repack_udims)
                    )

        weights: list[np.ndarray] = []
        for _, path in raw_leaves:
            w_arr = np.ones(res * res, dtype=np.float32)
            for fac_inp, is_b in path:
                f = fac_cache[fac_inp.as_pointer()]
                w_arr *= f if is_b else (1.0 - f)
            weights.append(w_arr)

        k = len(weights)
        rev_masks: list[np.ndarray] = []
        tail_sum = np.zeros(res * res, dtype=np.float32)
        for idx in range(k - 1, 0, -1):
            denom = np.maximum(1.0 - tail_sum, 1e-5)
            m_arr = np.clip(weights[idx] / denom, 0.0, 1.0)
            rev_masks.append(m_arr)
            tail_sum = tail_sum + weights[idx]
        seq_masks = list(reversed(rev_masks))

        for l_idx, (l_name, l_sock) in enumerate(leaf_entries):
            layers.append(_bake_and_export_layer(
                obj, mat, l_idx, l_name, f"{prefix}_Layer{l_idx}",
                res, samples, out_dir, warnings, errors, exported,
                surface_socket=l_sock, repack_udims=repack_udims,
            ))

        has_static_mask = any(not is_d for is_d in fac_dynamic.values())
        if not has_static_mask and (alpha_arr is None or minimal_mode):
            return layers, None, exported, mask_meta

        mm_path, indiv = pack_rgba_masks(
            prefix, seq_masks, alpha_arr, res, res, out_dir, warnings, errors,
            emit_individual=not minimal_mode,
        )
        exported.extend(indiv)
        if mm_path:
            exported.append(mm_path)
        return layers, (os.path.basename(mm_path) if mm_path else None), exported, mask_meta

    # Case B / B+: Single shader with Mix/MixRGB mask nodes (shared OR orthogonal independent masks!)
    role_groups = _find_mix_factors_with_roles(mat.node_tree)
    if role_groups:
        top_groups = role_groups[:3]
        mask_arrays = [_eval_factor_array(obj, mat, f_inp, res, samples, warnings, repack_udims=repack_udims) for f_inp, _ in top_groups]

        # Collect all Mix nodes in tree so Layer0 forces every mask=0 and Layer1 forces every mask=1
        all_mix_names = [
            nd.name for nd in mat.node_tree.nodes
            if nd.type in ("MIX", "MIX_RGB")
            and ((nd.inputs.get("Factor") or nd.inputs.get("Fac")) is not None)
            and (nd.inputs.get("Factor") or nd.inputs.get("Fac")).is_linked
        ]

        if len(top_groups) >= 2:
            mask_meta["mask_mode"] = "orthogonal"
            ortho = {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}
            for ch_idx_1, (_, roles) in enumerate(top_groups, start=1):
                if "Albedo" in roles:
                    ortho["albedo"] = ch_idx_1
                if "Normal" in roles or "Height" in roles:
                    ortho["normal"] = ch_idx_1
                if "Roughness" in roles:
                    ortho["smoothness"] = ch_idx_1
                if "Metallic" in roles:
                    ortho["metallic"] = ch_idx_1
            mask_meta["orthogonal_channels"] = ortho

        for l_idx, (lname, fval) in enumerate((("Base_Layer", 0.0), ("Masked_Layer", 1.0))):
            layers.append(_bake_and_export_layer(
                obj, mat, l_idx, lname, f"{prefix}_Layer{l_idx}",
                res, samples, out_dir, warnings, errors, exported,
                override_mix_factor=(all_mix_names, fval),
                repack_udims=repack_udims,
            ))
        mm_path, indiv = pack_rgba_masks(
            prefix, mask_arrays, alpha_arr, res, res, out_dir, warnings, errors,
            emit_individual=not minimal_mode,
        )
        exported.extend(indiv)
        if mm_path:
            exported.append(mm_path)
        return layers, (os.path.basename(mm_path) if mm_path else None), exported, mask_meta

    return layers, None, exported, mask_meta


def _export_flipbook_atlases(
        obj: bpy.types.Object,
        mat: bpy.types.Material,
        settings: ONECLK_Settings,
        out_dir: str,
        warnings: list[str],
        errors: list[str],
        repack_udims: bool = False) -> tuple[list[int], list[str], str | None]:
    """Bake/pack N animation frames into a top-row-first Flipbook grid Albedo PNG (+ [cols, rows])."""
    if not mat or not mat.node_tree:
        return [], [], None
    scene = bpy.context.scene
    n_frames = max(4, min(64, int(getattr(settings, "flipbook_frames", 16))))
    res = max(256, int(getattr(settings, "bake_resolution", 1024)))
    samples = max(1, int(getattr(settings, "bake_samples", 4)))
    cols = max(2, int(math.ceil(math.sqrt(n_frames))))
    rows = max(1, int(math.ceil(n_frames / cols)))
    tile = max(64, res // cols)
    atlas_w, atlas_h = cols * tile, rows * tile
    safe = sanitize(mat.name)

    # Check if material has a direct SEQUENCE TEX_IMAGE we can assemble directly
    seq_img = None
    for nd in mat.node_tree.nodes:
        if nd.type == "TEX_IMAGE" and getattr(nd, "image", None) and getattr(nd.image, "source", "") == "SEQUENCE":
            seq_img = nd.image
            break

    atlas_px = np.zeros((atlas_h, atlas_w, 4), dtype=np.float32)
    atlas_px[..., 3] = 1.0
    orig_frame = scene.frame_current
    f_start = scene.frame_start
    f_end = max(f_start + n_frames - 1, scene.frame_end)
    frame_indices = np.linspace(f_start, f_end, n_frames).round().astype(int).tolist()

    try:
        seq_files_used = False
        if seq_img and getattr(seq_img, "filepath", ""):
            raw_fp = bpy.path.abspath(seq_img.filepath)
            m_seq = re.match(r"^(.*?)(\d+)(\.[^.]+)$", raw_fp)
            if m_seq:
                stem, digits, ext = m_seq.group(1), m_seq.group(2), m_seq.group(3)
                width_pad = len(digits)
                start_num = int(digits)
                seq_files_used = True
                for fi in range(n_frames):
                    cand = f"{stem}{str(start_num + fi).zfill(width_pad)}{ext}"
                    if not os.path.isfile(cand):
                        seq_files_used = False
                        break
                    tmp_im = bpy.data.images.load(cand, check_existing=False)
                    try:
                        px = _load_pixels(tmp_im, tile, tile, warnings, force_raw_data=False).reshape((tile, tile, 4))
                    finally:
                        _safe_remove_image(tmp_im)
                    row_top = rows - 1 - (fi // cols)
                    col_x = fi % cols
                    atlas_px[row_top * tile:(row_top + 1) * tile, col_x * tile:(col_x + 1) * tile] = px

        if not seq_files_used:
            for fi, fnum in enumerate(frame_indices):
                scene.frame_set(int(fnum))
                baked_f: dict[str, bpy.types.Image] = {}
                for _, _, _, bres in iter_bake_complex(
                    obj, mat, tile, max(1, min(samples, 4)), ["Albedo"], warnings, errors, repack_udims=repack_udims
                ):
                    if bres is not None:
                        baked_f = bres
                b_alb = baked_f.get("Albedo")
                if b_alb:
                    try:
                        px = np.empty(tile * tile * 4, dtype=np.float32)
                        b_alb.pixels.foreach_get(px)
                        row_top = rows - 1 - (fi // cols)
                        col_x = fi % cols
                        atlas_px[row_top * tile:(row_top + 1) * tile, col_x * tile:(col_x + 1) * tile] = px.reshape((tile, tile, 4))
                    finally:
                        for bi in baked_f.values():
                            _safe_remove_image(bi)
    finally:
        scene.frame_set(orig_frame)

    fb_img = _create_temp_image(f"{safe}_Albedo", atlas_w, atlas_h, is_data=False, alpha=True)
    _set_pixels(fb_img, atlas_px.ravel())
    fb_path = os.path.join(out_dir, f"{safe}_Albedo.png")
    saved = save_image(fb_img, fb_path, warnings, errors, is_data=False)
    _safe_remove_image(fb_img)
    if saved:
        _log(f"  Exported Flipbook Albedo atlas: {os.path.basename(fb_path)} ({cols}x{rows}, {n_frames} frames)")
        return [cols, rows], [fb_path], os.path.basename(fb_path)
    return [], [], None


# ─────────────────────────────────────────────────────────────────────────────
# UDIM MULTI-TILE & BAKE CACHE HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _export_udim_per_tile(image: bpy.types.Image, unity_name: str, out_dir: str,
                          warnings: list[str]) -> tuple[list[str], list[int]]:
    """Copy/export each UDIM tile (1001..100N) for a TILED image."""
    files: list[str] = []
    tiles: list[int] = []
    raw_fp = bpy.path.abspath(image.filepath) if getattr(image, "filepath", "") else ""
    if not raw_fp or "<UDIM>" not in raw_fp:
        warnings.append(f"UDIM image '{image.name}' has no <UDIM> path pattern for per-tile copy.")
        return files, tiles

    os.makedirs(out_dir, exist_ok=True)
    ext = os.path.splitext(raw_fp)[1].lower() or ".png"
    for t in getattr(image, "tiles", []):
        num = int(t.number)
        src = raw_fp.replace("<UDIM>", str(num))
        if os.path.isfile(src):
            dest = os.path.join(out_dir, f"{unity_name}.{num}{ext}")
            try:
                shutil.copy2(src, dest)
                files.append(dest)
                tiles.append(num)
            except OSError as e:
                warnings.append(f"UDIM tile {num} copy failed: {e}")
    return files, tiles


def _get_bake_cache_dir(final_dir: str, graph_hash: str, res: int, samples: int) -> str:
    return os.path.join(final_dir, ".1clk_cache", f"{graph_hash}_{res}_{samples}")


def _try_restore_bake_cache(cache_dir: str, safe_prefix: str, out_dir: str,
                            warnings: list[str]) -> tuple[list[str], dict]:
    """Reuse previously baked maps when node sub-graph hash matches."""
    meta_path = os.path.join(cache_dir, "cache_meta.json")
    if not os.path.isfile(meta_path):
        return [], {}
    try:
        meta = json.load(open(meta_path, "r", encoding="utf-8"))
        restored: list[str] = []
        os.makedirs(out_dir, exist_ok=True)
        for suffix in meta.get("suffixes", []):
            src = os.path.join(cache_dir, f"cached{suffix}")
            if not os.path.isfile(src):
                return [], {}
        for suffix in meta.get("suffixes", []):
            src = os.path.join(cache_dir, f"cached{suffix}")
            dst = os.path.join(out_dir, f"{safe_prefix}{suffix}")
            shutil.copy2(src, dst)
            restored.append(dst)
        _log(f"  Cache HIT ({os.path.basename(cache_dir)}): reused {len(restored)} file(s)")
        return restored, meta
    except Exception as e:
        warnings.append(f"Cache read ignored: {e}")
        return [], {}


def _store_bake_cache(cache_dir: str, safe_prefix: str, files: list[str], meta: dict) -> None:
    try:
        os.makedirs(cache_dir, exist_ok=True)
        suffixes: list[str] = []
        for fpath in files:
            bn = os.path.basename(fpath)
            if bn.startswith(safe_prefix):
                suffix = bn[len(safe_prefix):]
                shutil.copy2(fpath, os.path.join(cache_dir, f"cached{suffix}"))
                suffixes.append(suffix)
        meta_copy = dict(meta)
        meta_copy["suffixes"] = suffixes
        with open(os.path.join(cache_dir, "cache_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta_copy, f, indent=2)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# FBX MESH EXPORT
# ─────────────────────────────────────────────────────────────────────────────

def export_fbx_mesh(obj: bpy.types.Object, out_dir: str,
                    warnings: list[str],
                    export_vertex_colors: bool = True,
                    repack_udims: bool = False) -> str | None:
    """Export obj (and its visible children) as a Unity-aligned .fbx alongside textures."""
    safe = sanitize(obj.name) or "Model"
    fbx_path = os.path.join(out_dir, f"{safe}.fbx")

    prev_active   = bpy.context.view_layer.objects.active
    prev_selected = [o for o in bpy.context.selected_objects]

    orig_uv_snapshot = None
    if repack_udims and obj.type == "MESH" and obj.data.uv_layers and obj.data.uv_layers.active:
        auv = obj.data.uv_layers.active
        if len(auv.data) > 0:
            max_u = max(d.uv[0] for d in auv.data)
            max_v = max(d.uv[1] for d in auv.data)
            cols = max(1, int(math.floor(max_u - 1e-4)) + 1)
            rows = max(1, int(math.floor(max_v - 1e-4)) + 1)
            if cols > 1 or rows > 1:
                orig_uv_snapshot = [(d.uv[0], d.uv[1]) for d in auv.data]
                for d in auv.data:
                    d.uv[0] /= cols
                    d.uv[1] /= rows

    try:
        if bpy.context.active_object and bpy.context.active_object.mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        for child in obj.children_recursive:
            try:
                if child.visible_get():
                    child.select_set(True)
            except Exception:
                pass
        bpy.context.view_layer.objects.active = obj

        fbx_kwargs = dict(
            filepath=fbx_path,
            use_selection=True,
            apply_scale_options="FBX_SCALE_UNITS",
            object_types={"MESH", "ARMATURE"},
            bake_space_transform=True,
        )
        if export_vertex_colors:
            fbx_kwargs["colors_type"] = "SRGB"
        try:
            bpy.ops.export_scene.fbx(**fbx_kwargs)
        except TypeError:
            fbx_kwargs.pop("colors_type", None)
            bpy.ops.export_scene.fbx(**fbx_kwargs)

        _log(f"  Exported FBX: {os.path.basename(fbx_path)}")
        return fbx_path
    except Exception as e:
        warnings.append(f"FBX export failed: {e}")
        return None
    finally:
        if orig_uv_snapshot is not None and obj.type == "MESH" and obj.data.uv_layers.active:
            for d, (u, v) in zip(obj.data.uv_layers.active.data, orig_uv_snapshot):
                d.uv[0] = u
                d.uv[1] = v
        try:
            bpy.ops.object.select_all(action="DESELECT")
            for o in prev_selected:
                if o and o.name in bpy.data.objects:
                    o.select_set(True)
            if prev_active and prev_active.name in bpy.data.objects:
                bpy.context.view_layer.objects.active = prev_active
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# UNITY .MAT YAML, C# SCRIPT & ALIGNMENT GUIDE
# ─────────────────────────────────────────────────────────────────────────────

def write_mat_yaml(mat_name: str, bsdf: dict,
                   has_normal: bool, has_metallic_map: bool,
                   out_dir: str,
                   has_occlusion: bool = False,
                   has_height: bool = False,
                   has_emission: bool = False,
                   alpha_mode: str = "opaque") -> list[str]:
    safe       = sanitize(mat_name)
    color      = bsdf.get("BaseColor", (1, 1, 1, 1))
    metallic   = bsdf.get("Metallic",  0.0)
    roughness  = bsdf.get("Roughness", 0.5)
    smoothness = 1.0 if has_metallic_map else (1.0 - roughness)
    emit       = bsdf.get("EmissionColor", (0, 0, 0, 1))

    is_cutout = alpha_mode == "cutout"
    is_trans  = alpha_mode == "transparent"
    surface   = 1 if is_trans else 0
    clip      = 1 if is_cutout else 0
    zwrite    = 0 if is_trans else 1
    render_type = "Transparent" if is_trans else ("TransparentCutout" if is_cutout else "Opaque")

    kw_urp, kw_std = [], []
    if has_normal:
        kw_urp.append("  - _NORMALMAP"); kw_std.append("  - _NORMALMAP")
    if has_metallic_map:
        kw_urp.append("  - _METALLICSPECGLOSSMAP"); kw_std.append("  - _METALLICGLOSSMAP")
    if has_occlusion:
        kw_urp.append("  - _OCCLUSIONMAP")
    if has_height:
        kw_urp.append("  - _PARALLAXMAP"); kw_std.append("  - _PARALLAXMAP")
    if has_emission:
        kw_urp.append("  - _EMISSION"); kw_std.append("  - _EMISSION")
    if is_cutout:
        kw_urp.append("  - _ALPHATEST_ON"); kw_std.append("  - _ALPHATEST_ON")
    if is_trans:
        kw_urp.append("  - _SURFACE_TYPE_TRANSPARENT"); kw_std.append("  - _ALPHABLEND_ON")

    def _kw(lst): return "\n".join(lst) if lst else "  []"

    urp = f"""%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!21 &2100000
Material:
  serializedVersion: 8
  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_Name: {safe}_URP
  m_Shader: {{fileID: 4800000, guid: 933532a4fcc9baf4fa0491de14d08ed7, type: 3}}
  m_ValidKeywords:
{_kw(kw_urp)}
  m_InvalidKeywords: []
  m_LightmapFlags: 4
  m_EnableInstancingVariants: 0
  m_DoubleSidedGI: 0
  m_CustomRenderQueue: -1
  stringTagMap:
    RenderType: {render_type}
  disabledShaderPasses: []
  m_SavedProperties:
    serializedVersion: 3
    m_TexEnvs:
    - _BaseMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _BumpMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _MetallicGlossMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _OcclusionMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _ParallaxMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _EmissionMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    m_Floats:
    - _Metallic: {metallic:.4f}
    - _Smoothness: {smoothness:.4f}
    - _SmoothnessTextureChannel: 0
    - _BumpScale: 1
    - _Parallax: 0.02
    - _OcclusionStrength: 1
    - _Cutoff: 0.5
    - _WorkflowMode: 1
    - _Surface: {surface}
    - _Cull: 2
    - _AlphaClip: {clip}
    - _Blend: 0
    - _ZWrite: {zwrite}
    - _ReceiveShadows: 1
    - _SpecularHighlights: 1
    m_Colors:
    - _BaseColor: {{r: {color[0]:.4f}, g: {color[1]:.4f}, b: {color[2]:.4f}, a: {color[3]:.4f}}}
    - _EmissionColor: {{r: {emit[0]:.4f}, g: {emit[1]:.4f}, b: {emit[2]:.4f}, a: 1}}
"""

    std = f"""%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!21 &2100000
Material:
  serializedVersion: 8
  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_Name: {safe}_Standard
  m_Shader: {{fileID: 46, guid: 0000000000000000f000000000000000, type: 0}}
  m_ValidKeywords:
{_kw(kw_std)}
  m_InvalidKeywords: []
  m_LightmapFlags: 4
  m_EnableInstancingVariants: 0
  m_DoubleSidedGI: 0
  m_CustomRenderQueue: -1
  stringTagMap:
    RenderType: {render_type}
  disabledShaderPasses: []
  m_SavedProperties:
    serializedVersion: 3
    m_TexEnvs:
    - _MainTex:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _BumpMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _MetallicGlossMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _OcclusionMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _ParallaxMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    - _EmissionMap:
        m_Texture: {{fileID: 0}}
        m_Scale: {{x: 1, y: 1}}
        m_Offset: {{x: 0, y: 0}}
    m_Floats:
    - _Metallic: {metallic:.4f}
    - _Glossiness: {smoothness:.4f}
    - _GlossMapScale: 1
    - _BumpScale: 1
    - _Parallax: 0.02
    - _OcclusionStrength: 1
    - _Cutoff: 0.5
    - _SmoothnessTextureChannel: 0
    - _SpecularHighlights: 1
    - _GlossyReflections: 1
    - _Mode: {3 if is_trans else (1 if is_cutout else 0)}
    m_Colors:
    - _Color: {{r: {color[0]:.4f}, g: {color[1]:.4f}, b: {color[2]:.4f}, a: {color[3]:.4f}}}
    - _EmissionColor: {{r: {emit[0]:.4f}, g: {emit[1]:.4f}, b: {emit[2]:.4f}, a: 1}}
"""
    paths = []
    for content, suffix in [(urp, "_URP"), (std, "_Standard")]:
        p = os.path.join(out_dir, f"{safe}{suffix}.mat")
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        _log(f"  Generated {os.path.basename(p)}")
        paths.append(p)
    return paths


def write_csharp(out_dir: str) -> str:
    cs = r"""// Drop into Assets/Editor/ — right-click texture folder → 1Click / Setup Material
#if UNITY_EDITOR
using UnityEngine;
using UnityEditor;
using System.IO;

public static class Unity1ClickMaterialSetup
{
    [MenuItem("Assets/1Click / Setup Material from Textures")]
    public static void Run()
    {
        string selected = AssetDatabase.GetAssetPath(Selection.activeObject);
        if (!Directory.Exists(selected)) selected = Path.GetDirectoryName(selected);
        if (string.IsNullOrEmpty(selected)) { Debug.LogError("[1Click] Nothing selected."); return; }

        string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { selected });
        if (guids.Length == 0) { Debug.LogWarning("[1Click] No textures in: " + selected); return; }

        string folderName = Path.GetFileName(selected);
        string matPath    = selected + "/" + folderName + "_Material.mat";
        Material mat      = AssetDatabase.LoadAssetAtPath<Material>(matPath);
        if (mat == null)
        {
            Shader sh = Shader.Find("Universal Render Pipeline/Lit")
                     ?? Shader.Find("Lit")
                     ?? Shader.Find("Standard");
            if (sh == null) { Debug.LogError("[1Click] No usable shader found."); return; }
            mat = new Material(sh);
            AssetDatabase.CreateAsset(mat, matPath);
        }

        bool gotNormal = false, gotMetallic = false, gotEmission = false;

        AssetDatabase.StartAssetEditing();
        try
        {
            foreach (string guid in guids)
            {
                string texPath = AssetDatabase.GUIDToAssetPath(guid);
                string stem = Path.GetFileNameWithoutExtension(texPath).ToLowerInvariant();
                if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss"))
                    SetLinear(texPath);
                else if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
                    SetNormal(texPath);
                else if (stem.EndsWith("_occlusion") || stem.EndsWith("_ao") ||
                         stem.EndsWith("_height") || stem.EndsWith("_displacement") ||
                         stem.EndsWith("_opacity") || stem.EndsWith("_alpha") ||
                         stem.EndsWith("_smoothness") || stem.EndsWith("_maskmap") ||
                         stem.Contains("_mask_"))
                    SetLinear(texPath);
            }
        }
        finally
        {
            AssetDatabase.StopAssetEditing();
        }
        AssetDatabase.Refresh();

        foreach (string guid in guids)
        {
            string texPath = AssetDatabase.GUIDToAssetPath(guid);
            Texture2D tex  = AssetDatabase.LoadAssetAtPath<Texture2D>(texPath);
            if (tex == null) continue;
            string stem = Path.GetFileNameWithoutExtension(texPath).ToLowerInvariant();

            if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss"))
            {
                SetProp(mat, "_MetallicGlossMap", tex);
                if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 1.0f);
                if (mat.HasProperty("_GlossMapScale")) mat.SetFloat("_GlossMapScale", 1.0f);
                if (mat.HasProperty("_SmoothnessTextureChannel")) mat.SetFloat("_SmoothnessTextureChannel", 0f);
                if (mat.HasProperty("_WorkflowMode")) mat.SetFloat("_WorkflowMode", 1f);
                mat.EnableKeyword("_METALLICSPECGLOSSMAP");
                mat.EnableKeyword("_METALLICGLOSSMAP");
                gotMetallic = true;
            }
            else if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
            {
                SetProp(mat, "_BumpMap", tex);
                mat.EnableKeyword("_NORMALMAP");
                gotNormal = true;
            }
            else if (stem.EndsWith("_albedo") || stem.EndsWith("_basecolor") ||
                     stem.EndsWith("_diffuse") || stem.EndsWith("_basemap"))
            {
                SetProp(mat, "_BaseMap", tex);
                SetProp(mat, "_MainTex", tex);
            }
            else if (stem.EndsWith("_occlusion") || stem.EndsWith("_ao"))
            {
                SetProp(mat, "_OcclusionMap", tex);
                mat.EnableKeyword("_OCCLUSIONMAP");
            }
            else if (stem.EndsWith("_emission") || stem.EndsWith("_emissive"))
            {
                SetProp(mat, "_EmissionMap", tex);
                if (mat.HasProperty("_EmissionColor")) mat.SetColor("_EmissionColor", Color.white);
                mat.EnableKeyword("_EMISSION");
                mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.BakedEmissive;
                gotEmission = true;
            }
            else if (stem.EndsWith("_height") || stem.EndsWith("_displacement"))
            {
                SetProp(mat, "_ParallaxMap", tex);
                if (mat.HasProperty("_Parallax")) mat.SetFloat("_Parallax", 0.02f);
                mat.EnableKeyword("_PARALLAXMAP");
            }
            else if (stem.EndsWith("_specular"))
            {
                SetProp(mat, "_SpecGlossMap", tex);
            }
        }

        EditorUtility.SetDirty(mat);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        Debug.Log($"[1Click] Done: {matPath}  Normal={gotNormal}  MetallicMap={gotMetallic}  Emission={gotEmission}");
        Selection.activeObject = mat;
    }

    static void SetProp(Material m, string p, Texture2D t) { if (m.HasProperty(p)) m.SetTexture(p, t); }
    static void SetNormal(string p)
    {
        var imp = AssetImporter.GetAtPath(p) as TextureImporter;
        if (imp != null && imp.textureType != TextureImporterType.NormalMap)
        { imp.textureType = TextureImporterType.NormalMap; imp.SaveAndReimport(); }
    }
    static void SetLinear(string p)
    {
        var imp = AssetImporter.GetAtPath(p) as TextureImporter;
        if (imp != null && imp.sRGBTexture) { imp.sRGBTexture = false; imp.SaveAndReimport(); }
    }
}
#endif
"""
    p = os.path.join(out_dir, "Unity1ClickMaterialSetup.cs")
    with open(p, "w", encoding="utf-8") as f:
        f.write(cs)
    _log(f"  Generated {os.path.basename(p)}")
    return p


def write_package_csharp(pkg_dir: str, pkg_label: str) -> str:
    """Write a single Hybrid Unity Editor setup script inside the top-level exported package folder.

    Uses Reflection to delegate to UnityTool (OneClick.OneClickImporter.ImportPackage) when
    installed, or runs a portable URP Lit / texture / transform fallback standalone.
    """
    safe_pkg = sanitize(pkg_label) or "ExportedAsset"
    ident = "".join(c if c.isalnum() else "_" for c in safe_pkg).strip("_") or "ExportedAsset"
    if ident[0].isdigit():
        ident = "Asset_" + ident
    class_name = f"{ident}Setup"
    display_name = pkg_label.replace('"', "")

    cs = f"""// Placed at the root of exported package '{display_name}'.
// Automatically uses 1Click UnityTool via Reflection if installed, or runs standalone URP Lit setup.
#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class {class_name}
{{
    const string PKG_DISPLAY_NAME = "{display_name}";
    const string SCRIPT_CLASS_NAME = "{class_name}";

    [Serializable]
    class FallbackManifest
    {{
        public string material;
        public string @object;
        public string fbx;
        public string alpha_mode;
        public float smoothness = 0.5f;
        public float metallic = 0.0f;
        public float[] base_color;
        public bool needs_shader_graph;
        public float[] position;
        public float[] rotation_euler;
        public float[] scale;
        public string[] layers;
    }}

    [MenuItem("Tools/1Click/Setup Packages/{display_name}")]
    public static void SetupFromToolsMenu()
    {{
        string pkgFolder = FindPackageAssetsFolder();
        if (string.IsNullOrEmpty(pkgFolder))
        {{
            EditorUtility.DisplayDialog("1Click Package Setup",
                "Could not locate '{display_name}' inside Assets/. Move the exported package folder into Assets/ first.", "OK");
            return;
        }}
        SetupPackage(pkgFolder);
    }}

    [MenuItem("Assets/1Click / Setup Package ({display_name})")]
    public static void SetupFromAssetsMenu()
    {{
        string pkgFolder = ResolveSelectedOrScriptFolder();
        if (string.IsNullOrEmpty(pkgFolder))
        {{
            EditorUtility.DisplayDialog("1Click Package Setup",
                "Select the '{display_name}' folder or {class_name}.cs inside Assets/.", "OK");
            return;
        }}
        SetupPackage(pkgFolder);
    }}

    public static void SetupPackage(string pkgAssetsRel)
    {{
        // 1. Prefer full UnityTool importer via Reflection when installed in this Unity project
        Type importerType = FindType("OneClick.OneClickImporter");
        if (importerType != null)
        {{
            MethodInfo importPkg = importerType.GetMethod(
                "ImportPackage",
                BindingFlags.Public | BindingFlags.Static,
                null,
                new[] {{ typeof(string), typeof(string), typeof(bool), typeof(bool), typeof(bool), typeof(bool), typeof(bool) }},
                null);
            if (importPkg != null)
            {{
                importPkg.Invoke(null, new object[] {{ pkgAssetsRel, "Assets/1Click_Imports", true, true, true, true, true }});
                return;
            }}
        }}

        // 2. Portable standalone fallback (no UnityTool installed)
        RunStandaloneFallback(pkgAssetsRel);
    }}

    static Type FindType(string fullName)
    {{
        var t = Type.GetType(fullName, false);
        if (t != null) return t;
        foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
        {{
            t = asm.GetType(fullName, false);
            if (t != null) return t;
        }}
        return null;
    }}

    static string FindPackageAssetsFolder()
    {{
        foreach (string guid in AssetDatabase.FindAssets(SCRIPT_CLASS_NAME + " t:MonoScript"))
        {{
            string p = AssetDatabase.GUIDToAssetPath(guid);
            if (Path.GetFileNameWithoutExtension(p).Equals(SCRIPT_CLASS_NAME, StringComparison.OrdinalIgnoreCase))
                return Path.GetDirectoryName(p)?.Replace('\\\\', '/');
        }}
        return null;
    }}

    static string ResolveSelectedOrScriptFolder()
    {{
        string byScript = FindPackageAssetsFolder();
        if (!string.IsNullOrEmpty(byScript)) return byScript;
        string sel = AssetDatabase.GetAssetPath(Selection.activeObject);
        if (!string.IsNullOrEmpty(sel))
            return Directory.Exists(sel) ? sel.Replace('\\\\', '/') : Path.GetDirectoryName(sel)?.Replace('\\\\', '/');
        return null;
    }}

    static void RunStandaloneFallback(string pkgAssetsRel)
    {{
        string pkgAbs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", pkgAssetsRel));
        if (!Directory.Exists(pkgAbs)) {{ Debug.LogError("[1Click] Package folder missing: " + pkgAssetsRel); return; }}

        var subDirs = new List<string>();
        foreach (string d in Directory.GetDirectories(pkgAbs))
        {{
            string name = Path.GetFileName(d);
            if (name.StartsWith(".")) continue;
            if (Directory.GetFiles(d, "*_manifest.json").Length > 0 || Directory.GetFiles(d, "*.fbx").Length > 0)
                subDirs.Add(pkgAssetsRel.TrimEnd('/') + "/" + name);
        }}
        if (subDirs.Count == 0 && (Directory.GetFiles(pkgAbs, "*_manifest.json").Length > 0 || Directory.GetFiles(pkgAbs, "*.fbx").Length > 0))
            subDirs.Add(pkgAssetsRel);

        Scene scene = SceneManager.GetActiveScene();
        GameObject rootGo = null;
        if (scene.isLoaded && subDirs.Count > 1)
        {{
            rootGo = GameObject.Find(PKG_DISPLAY_NAME) ?? new GameObject(PKG_DISPLAY_NAME);
            Undo.RegisterCreatedObjectUndo(rootGo, "1Click Package Setup");
        }}

        bool notedAdvanced = false;
        foreach (string folderRel in subDirs)
        {{
            FallbackManifest man = LoadFallbackManifest(folderRel);
            if (man != null && (man.needs_shader_graph || (man.layers != null && man.layers.Length >= 2)) && !notedAdvanced)
            {{
                notedAdvanced = true;
                Debug.Log("[1Click] Note: '" + PKG_DISPLAY_NAME + "' contains ShaderGraph/layered materials; running standalone URP Lit fallback (install UnityTool for full ShaderGraph & depth-foam shaders).");
            }}

            ConfigureFolderTextures(folderRel);
            Material mat = BuildFallbackMaterial(folderRel, man);

            string modelRel = FindModelAsset(folderRel, man);
            if (!string.IsNullOrEmpty(modelRel))
            {{
                RemapModelMaterial(modelRel, mat);
                if (scene.isLoaded)
                    PlaceFallbackModel(modelRel, mat, rootGo != null ? rootGo.transform : null, man);
            }}
        }}

        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
        if (rootGo != null) Selection.activeGameObject = rootGo;
        Debug.Log($"[1Click] Standalone package setup complete for '{{PKG_DISPLAY_NAME}}' ({{subDirs.Count}} part(s)).");
    }}

    static FallbackManifest LoadFallbackManifest(string folderRel)
    {{
        string abs = Path.GetFullPath(Path.Combine(Application.dataPath, "..", folderRel));
        if (!Directory.Exists(abs)) return null;
        string[] jsons = Directory.GetFiles(abs, "*_manifest.json");
        if (jsons.Length == 0) return null;
        try {{ return JsonUtility.FromJson<FallbackManifest>(File.ReadAllText(jsons[0])); }}
        catch {{ return null; }}
    }}

    static void ConfigureFolderTextures(string folderRel)
    {{
        string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] {{ folderRel }});
        AssetDatabase.StartAssetEditing();
        try
        {{
            foreach (string guid in guids)
            {{
                string p = AssetDatabase.GUIDToAssetPath(guid);
                var imp = AssetImporter.GetAtPath(p) as TextureImporter;
                if (imp == null) continue;
                string stem = Path.GetFileNameWithoutExtension(p).ToLowerInvariant();
                bool dirty = false;
                if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
                {{
                    if (imp.textureType != TextureImporterType.NormalMap) {{ imp.textureType = TextureImporterType.NormalMap; dirty = true; }}
                }}
                else if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss") ||
                         stem.EndsWith("_occlusion") || stem.EndsWith("_ao") ||
                         stem.EndsWith("_height") || stem.EndsWith("_displacement") ||
                         stem.EndsWith("_opacity") || stem.EndsWith("_alpha") ||
                         stem.EndsWith("_smoothness") || stem.EndsWith("_maskmap") || stem.Contains("_mask_"))
                {{
                    if (imp.sRGBTexture) {{ imp.sRGBTexture = false; dirty = true; }}
                }}
                else if ((stem.EndsWith("_albedo") || stem.EndsWith("_basecolor") || stem.EndsWith("_diffuse") || stem.EndsWith("_basemap")) &&
                         imp.DoesSourceTextureHaveAlpha() && !imp.alphaIsTransparency)
                {{
                    imp.alphaIsTransparency = true;
                    dirty = true;
                }}
                if (dirty) imp.SaveAndReimport();
            }}
        }}
        finally {{ AssetDatabase.StopAssetEditing(); }}
        AssetDatabase.Refresh();
    }}

    static Material BuildFallbackMaterial(string folderRel, FallbackManifest man)
    {{
        string matName = !string.IsNullOrEmpty(man?.material) ? man.material : Path.GetFileName(folderRel);
        string matPath = folderRel.TrimEnd('/') + "/" + matName.Replace(' ', '_') + "_Material.mat";
        Material mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
        if (mat == null)
        {{
            Shader sh = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Lit") ?? Shader.Find("Standard");
            if (sh == null) return null;
            mat = new Material(sh);
            AssetDatabase.CreateAsset(mat, matPath);
        }}

        foreach (string guid in AssetDatabase.FindAssets("t:Texture2D", new[] {{ folderRel }}))
        {{
            string tp = AssetDatabase.GUIDToAssetPath(guid);
            Texture2D tex = AssetDatabase.LoadAssetAtPath<Texture2D>(tp);
            if (tex == null) continue;
            string stem = Path.GetFileNameWithoutExtension(tp).ToLowerInvariant();
            if (stem.Contains("_layer") && !stem.Contains("_layer0_")) continue;

            if (stem.EndsWith("_metallicsmoothness") || stem.EndsWith("_metallicgloss"))
            {{
                if (mat.HasProperty("_MetallicGlossMap")) mat.SetTexture("_MetallicGlossMap", tex);
                if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 1.0f);
                mat.EnableKeyword("_METALLICSPECGLOSSMAP");
            }}
            else if (stem.EndsWith("_normal") || stem.EndsWith("_nrm") || stem.EndsWith("_norm"))
            {{
                if (mat.HasProperty("_BumpMap")) mat.SetTexture("_BumpMap", tex);
                mat.EnableKeyword("_NORMALMAP");
            }}
            else if (stem.EndsWith("_albedo") || stem.EndsWith("_basecolor") || stem.EndsWith("_diffuse") || stem.EndsWith("_basemap"))
            {{
                if (mat.HasProperty("_BaseMap")) mat.SetTexture("_BaseMap", tex);
                if (mat.HasProperty("_MainTex")) mat.SetTexture("_MainTex", tex);
            }}
            else if (stem.EndsWith("_occlusion") || stem.EndsWith("_ao"))
            {{
                if (mat.HasProperty("_OcclusionMap")) mat.SetTexture("_OcclusionMap", tex);
                mat.EnableKeyword("_OCCLUSIONMAP");
            }}
            else if (stem.EndsWith("_emission") || stem.EndsWith("_emissive"))
            {{
                if (mat.HasProperty("_EmissionMap")) mat.SetTexture("_EmissionMap", tex);
                if (mat.HasProperty("_EmissionColor")) mat.SetColor("_EmissionColor", Color.white);
                mat.EnableKeyword("_EMISSION");
            }}
            else if (stem.EndsWith("_height") || stem.EndsWith("_displacement"))
            {{
                if (mat.HasProperty("_ParallaxMap")) mat.SetTexture("_ParallaxMap", tex);
                mat.EnableKeyword("_PARALLAXMAP");
            }}
        }}

        string mode = (man?.alpha_mode ?? "opaque").ToLowerInvariant();
        if (mode == "transparent" && mat.HasProperty("_Surface"))
        {{
            mat.SetFloat("_Surface", 1f);
            mat.SetFloat("_ZWrite", 0f);
            mat.SetOverrideTag("RenderType", "Transparent");
            mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.Transparent;
        }}
        else if (mode == "cutout" && mat.HasProperty("_AlphaClip"))
        {{
            mat.SetFloat("_AlphaClip", 1f);
            mat.SetOverrideTag("RenderType", "TransparentCutout");
            mat.EnableKeyword("_ALPHATEST_ON");
            mat.renderQueue = (int)UnityEngine.Rendering.RenderQueue.AlphaTest;
        }}
        EditorUtility.SetDirty(mat);
        return mat;
    }}

    static string FindModelAsset(string folderRel, FallbackManifest man)
    {{
        if (!string.IsNullOrEmpty(man?.fbx))
        {{
            string p = folderRel.TrimEnd('/') + "/" + man.fbx;
            if (AssetDatabase.LoadAssetAtPath<GameObject>(p) != null) return p;
        }}
        foreach (string guid in AssetDatabase.FindAssets("t:Model", new[] {{ folderRel }}))
            return AssetDatabase.GUIDToAssetPath(guid);
        return null;
    }}

    static void RemapModelMaterial(string modelRel, Material mat)
    {{
        if (mat == null) return;
        var imp = AssetImporter.GetAtPath(modelRel) as ModelImporter;
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRel);
        if (imp == null || prefab == null) return;
        bool changed = false;
        foreach (var r in prefab.GetComponentsInChildren<Renderer>(true))
        {{
            foreach (var sm in r.sharedMaterials)
            {{
                if (sm == null || sm == mat) continue;
                imp.AddRemap(new AssetImporter.SourceAssetIdentifier(sm), mat);
                changed = true;
            }}
        }}
        if (changed) imp.SaveAndReimport();
    }}

    static void PlaceFallbackModel(string modelRel, Material mat, Transform parent, FallbackManifest man)
    {{
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(modelRel);
        if (prefab == null) return;
        GameObject inst = (GameObject)PrefabUtility.InstantiatePrefab(prefab, SceneManager.GetActiveScene());
        if (inst == null) return;
        if (parent != null) inst.transform.SetParent(parent, false);
        if (PrefabUtility.IsPartOfPrefabInstance(inst))
            PrefabUtility.UnpackPrefabInstance(inst, PrefabUnpackMode.Completely, InteractionMode.UserAction);
        bool fbxIdentity = inst.transform.localPosition == Vector3.zero
                        && inst.transform.localRotation == Quaternion.identity;
        if (fbxIdentity)
        {{
            if (man?.position != null && man.position.Length >= 3)
                inst.transform.localPosition = new Vector3(man.position[0], man.position[1], man.position[2]);
            if (man?.rotation_euler != null && man.rotation_euler.Length >= 3)
                inst.transform.localEulerAngles = new Vector3(man.rotation_euler[0], man.rotation_euler[1], man.rotation_euler[2]);
            if (man?.scale != null && man.scale.Length >= 3)
                inst.transform.localScale = new Vector3(man.scale[0], man.scale[1], man.scale[2]);
        }}
        if (mat != null)
        {{
            foreach (var r in inst.GetComponentsInChildren<Renderer>(true))
            {{
                var mats = new Material[Math.Max(1, r.sharedMaterials.Length)];
                for (int i = 0; i < mats.Length; i++) mats[i] = mat;
                r.sharedMaterials = mats;
            }}
        }}
        EditorSceneManager.MarkSceneDirty(SceneManager.GetActiveScene());
    }}
}}
#endif
"""
    p = os.path.join(pkg_dir, f"{class_name}.cs")
    with open(p, "w", encoding="utf-8") as f:
        f.write(cs)
    _log(f"  Generated root setup script: {os.path.basename(p)}")
    return p


def write_guide(mat_name: str, bsdf: dict, channels: list[str],
                warnings: list[str], errors: list[str], out_dir: str,
                mode: str = "direct") -> str:
    safe   = sanitize(mat_name)
    rough  = bsdf.get("Roughness", 0.5)
    smooth = 1.0 - rough
    metal  = bsdf.get("Metallic", 0.0)
    wb = "\n".join(f"- ⚠️ {w}" for w in warnings) if warnings else "_None_"
    eb = "\n".join(f"- 🔴 {e}" for e in errors)   if errors   else "_None_"
    p  = os.path.join(out_dir, "UNITY_ALIGNMENT_GUIDE.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(f"""# Unity PBR Export Guide — `{mat_name}`

**Pipeline Mode:** `{mode}`

## Blender → Unity Conversion

| Blender | Unity | Note |
|---|---|---|
| Roughness `{rough:.3f}` | Smoothness `{smooth:.3f}` | 1 − Roughness |
| Metallic `{metal:.3f}` | Metallic `{metal:.3f}` | Direct |
| Normal (OpenGL +Y) | Normal (OpenGL +Y) | No flip needed |

## Unity Slots

| File | Unity Property | Keyword |
|---|---|---|
| `{safe}_Albedo.*` | `_BaseMap` / `_MainTex` | — |
| `{safe}_MetallicSmoothness.png` | `_MetallicGlossMap` | `_METALLICSPECGLOSSMAP` |
| `{safe}_Normal.*` | `_BumpMap` | `_NORMALMAP` |
| `{safe}_Occlusion.*` | `_OcclusionMap` | `_OCCLUSIONMAP` |
| `{safe}_Emission.*` | `_EmissionMap` | `_EMISSION` |
| `{safe}_Height.*` | `_ParallaxMap` | `_PARALLAXMAP` |
| `{safe}_MaskMap.png` | `_MaskMap` (Layered Shader) | `_MASKMAP` |

**MetallicSmoothness channel packing:**
```
R = Metallic    G = AO    B = 0    A = Smoothness (1 − Roughness)
```
**MaskMap channel packing (Mask-Preserving mode):**
```
R = Mask 1    G = Mask 2    B = Mask 3    A = Opacity
```
Set MetallicSmoothness and MaskMap to **Non-sRGB / Linear** in Unity!

## Detected Channels
{", ".join(channels) if channels else "none"}

## Warnings
{wb}

## Errors
{eb}
""")
    _log(f"  Generated {os.path.basename(p)}")
    return p


# ─────────────────────────────────────────────────────────────────────────────
# MAIN EXPORT PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_alpha_mode(settings: ONECLK_Settings, has_alpha: bool,
                        opacity_ref: TextureRef | None = None,
                        bsdf: dict | None = None,
                        complexity: dict | None = None) -> str:
    mode = getattr(settings, "alpha_mode", "AUTO")
    if mode == "CUTOUT":
        return "cutout"
    if mode == "TRANSPARENT":
        return "transparent"
    if mode == "OPAQUE":
        return "opaque"
    if not has_alpha:
        return "opaque"
    if opacity_ref is not None and getattr(opacity_ref, "image", None) is not None:
        try:
            w, h = opacity_ref.image.size
            if w > 0 and h > 0:
                arr = _extract_scalar_from_ref(opacity_ref, min(w, 128), min(h, 128), [], force_raw_data=True)
                mid = np.count_nonzero((arr > 0.05) & (arr < 0.95))
                if mid > max(16, int(arr.size * 0.005)):
                    return "transparent"
        except Exception:
            pass
    if complexity and complexity.get("has_partial_alpha"):
        return "transparent"
    if bsdf is not None:
        a = float(bsdf.get("Alpha", 1.0))
        if 0.02 < a < 0.99:
            return "transparent"
    return "cutout"


def _iter_export_object(
        obj: bpy.types.Object,
        settings: ONECLK_Settings,
        out_dir: str,
        cache_root: str,
        warnings: list[str],
        errors: list[str],
        exported: list[str],
        pkg_name: str = ""):
    """Generator exporting one object (materials, textures, optional FBX & manifest) into out_dir."""
    unity_textures: list[str] = []

    mats_to_export = get_object_materials(obj)
    if not mats_to_export:
        warnings.append(f"Skipped '{obj.name}': no materials.")
        yield (100.0, f"Skipped '{obj.name}'", None)
        return

    main_mat   = mats_to_export[0]
    safe_main  = sanitize(main_mat.name) or "Material"
    os.makedirs(out_dir, exist_ok=True)

    _log("=" * 60)
    _log(f"Unity Export → {out_dir}")

    all_ch: list[str] = []
    seen_orig: set[str] = set()
    total_mats = len(mats_to_export)
    req_mode = getattr(settings, "export_mode", "AUTO")
    minimal_mode = (getattr(settings, "unity_preset", "FULL") == "UNITY_MINIMAL")
    bake_samples = int(getattr(settings, "bake_samples", 16))
    pack_base_alpha = bool(getattr(settings, "pack_base_alpha", True))
    udim_mode = getattr(settings, "udim_mode", "REPACK_UV0")
    use_cache = bool(getattr(settings, "use_bake_cache", True))
    any_repack_udims = False

    channel_map = [
        ("exp_albedo",    "Albedo",    "Albedo"),
        ("exp_normal",    "Normal",    "Normal"),
        ("exp_height",    "Height",    "Height"),
        ("exp_occlusion", "Occlusion", "Occlusion"),
        ("exp_emission",  "Emission",  "Emission"),
        ("exp_specular",  "Specular",  "Specular"),
        ("exp_opacity",   "Opacity",   "Opacity"),
    ]

    if obj.type == "MESH" and not obj.data.uv_layers and (getattr(settings, "exp_fbx", False) or mats_to_export):
        _ensure_uv_layer(obj, warnings)

    manifest_materials_meta: list[dict] = []
    resolved_global_mode = "direct"

    for m_idx, mat in enumerate(mats_to_export):
        base_pct = 8.0 + (m_idx / total_mats) * 76.0
        span_pct = 76.0 / total_mats
        safe     = sanitize(mat.name) or f"Material_{m_idx}"
        bsdf     = get_bsdf_values(mat)
        complexity = analyze_material_complexity(mat, obj)

        yield (base_pct, f"Analyzing '{mat.name}'…", None)
        refs = collect_material_texture_refs(mat, warnings)

        # Determine effective mode for this material
        use_bake = False
        use_mask_preserving = False
        pure_anim_uv = bool(not complexity["is_complex"] and complexity["has_uv_animation"] and refs)
        if req_mode == "BAKE_DOWN":
            use_bake = True
        elif req_mode == "MASK_PRESERVING":
            use_mask_preserving = not pure_anim_uv
            use_bake = not pure_anim_uv  # Preserve tileable textures for pure animated-UV slots
        elif req_mode == "BOTH":
            use_bake = not pure_anim_uv
            use_mask_preserving = not pure_anim_uv
        else:  # AUTO
            wants_udim_bake = complexity["has_udim"] and udim_mode == "REPACK_UV0"
            use_bake = (complexity["is_complex"] or wants_udim_bake) and bool(settings.auto_bake)
            if complexity["is_complex"] and (complexity["has_depth_intersection"] or (complexity["has_masks"] and complexity["has_uv_animation"])):
                use_mask_preserving = True
            if complexity["is_complex"] and not settings.auto_bake and not refs:
                warnings.append(f"'{mat.name}' is procedural/complex but Auto-Bake is disabled.")

        if use_mask_preserving:
            resolved_global_mode = "both" if (req_mode == "BOTH" or (use_bake and not minimal_mode)) else "mask_preserving"
        elif use_bake and resolved_global_mode == "direct":
            resolved_global_mode = "bake_down"

        mat_repack_udims = bool(complexity["has_udim"] and udim_mode == "REPACK_UV0")
        if mat_repack_udims:
            any_repack_udims = True

        detail_scale_val = 1.0
        if mat.node_tree and complexity["has_detail_bump"]:
            _, d_sc = _collect_detail_bump_info(mat.node_tree)
            detail_scale_val = max(1.0, abs(float(d_sc[0])), abs(float(d_sc[1])))

        wants_coat = bool(getattr(settings, "exp_clearcoat", True) and complexity["has_clearcoat"])
        wants_detail = bool(getattr(settings, "exp_detail_maps", True) and complexity["has_detail_bump"])
        wants_flipbook = bool(getattr(settings, "exp_flipbook", True) and complexity["has_flipbook"])
        wants_sg = bool(
            getattr(settings, "generate_shader_graph", True)
            and (
                complexity["has_uv_animation"]
                or complexity["has_triplanar"]
                or complexity["has_procedural"]
                or complexity["has_depth_intersection"]
                or wants_flipbook
            )
        )
        # In Unity Minimal preset, avoid baking redundant composite maps when clean layers are decomposed
        skip_composite_bake = bool(minimal_mode and use_mask_preserving and not wants_flipbook)
        if skip_composite_bake:
            use_bake = False

        cache_sig = (
            f"{_hash_material_graph(mat)}|{req_mode}|{settings.pack_resolution}|"
            f"{int(pack_base_alpha)}|{getattr(settings, 'alpha_mode', 'AUTO')}|{udim_mode}|"
            f"{int(wants_coat)}|{int(wants_detail)}|{int(wants_flipbook)}|{int(getattr(settings, 'flipbook_frames', 16))}|min={int(minimal_mode)}|maskv4"
        )
        cache_hash = hashlib.sha256(cache_sig.encode("utf-8")).hexdigest()[:16]
        cache_dir = _get_bake_cache_dir(cache_root, cache_hash, settings.bake_resolution, bake_samples)

        _log(
            f"Object: '{obj.name}'  Material [{m_idx+1}/{total_mats}]: '{mat.name}' "
            f"(complex={complexity['is_complex']}, reasons={complexity['reasons']}, "
            f"bake={use_bake}, mask_preserving={use_mask_preserving}, cache={cache_hash})"
        )

        # ── Fast Bake Cache Check ──
        if use_cache and (use_bake or use_mask_preserving):
            restored_files, cached_meta = _try_restore_bake_cache(cache_dir, safe, out_dir, warnings)
            if restored_files and cached_meta.get("cache_sig") == cache_sig:
                yield (base_pct + span_pct * 0.88, f"Cache hit for '{mat.name}' — reused baked maps", None)
                exported.extend(restored_files)
                for ch_item in cached_meta.get("channels", []):
                    if ch_item not in all_ch:
                        all_ch.append(ch_item)

                mat_tex_files = []
                mask_files = []
                for rf in restored_files:
                    bn = os.path.basename(rf)
                    unity_textures.append(bn)
                    if "_Layer" not in bn and "_Mask" not in bn:
                        mat_tex_files.append(bn)
                    if "_Mask_" in bn:
                        mask_files.append(bn)

                def _from_suffix(sfx: str) -> str:
                    return f"{safe}{sfx}" if sfx else ""

                restored_layers = []
                for ld_c in cached_meta.get("layers", []):
                    l_tex = [_from_suffix(ts) for ts in ld_c.get("texture_suffixes", [])]
                    restored_layers.append({
                        "index": ld_c.get("index", 0),
                        "name": ld_c.get("name", "Layer"),
                        "prefix": _from_suffix(ld_c.get("prefix_suffix", "")),
                        "uv_scale": ld_c.get("uv_scale", [1.0, 1.0]),
                        "uv_offset": ld_c.get("uv_offset", [0.0, 0.0]),
                        "uv_pan_speed": ld_c.get("uv_pan_speed", [0.0, 0.0]),
                        "metallic": ld_c.get("metallic", 0.0),
                        "smoothness": ld_c.get("smoothness", 0.5),
                        "base_color": ld_c.get("base_color", [1.0, 1.0, 1.0, 1.0]),
                        "triplanar": ld_c.get("triplanar", False),
                        "height_map": _from_suffix(ld_c.get("height_map_suffix", "")),
                        "textures": l_tex,
                    })

                coat_bn = _from_suffix(cached_meta.get("coat_map_suffix", ""))
                dnorm_bn = _from_suffix(cached_meta.get("detail_normal_suffix", ""))
                mm_bn = _from_suffix(cached_meta.get("mask_map_suffix", ""))
                has_h_blend = bool(restored_layers and any(l.get("height_map") for l in restored_layers))
                cached_ch = set(cached_meta.get("channels", []))
                cached_alpha_mode = cached_meta.get("alpha_mode", _resolve_alpha_mode(settings, complexity["has_alpha"]))

                if settings.exp_unity_mat:
                    try:
                        mats_yaml = write_mat_yaml(
                            mat.name, bsdf,
                            settings.exp_normal and ("Normal" in cached_ch),
                            bool(cached_meta.get("packed_ok", True)), out_dir,
                            has_occlusion=settings.exp_occlusion and ("Occlusion" in cached_ch),
                            has_height=settings.exp_height and ("Height" in cached_ch),
                            has_emission=settings.exp_emission and ("Emission" in cached_ch),
                            alpha_mode=cached_alpha_mode,
                        )
                        exported.extend(mats_yaml)
                    except Exception:
                        warnings.append(f".mat YAML failed:\n{traceback.format_exc()}")

                manifest_materials_meta.append({
                    "name": mat.name,
                    "safe_name": safe,
                    "alpha_mode": cached_alpha_mode,
                    "metallic": bsdf["Metallic"],
                    "smoothness": 1.0 - bsdf["Roughness"],
                    "base_color": list(bsdf["BaseColor"]),
                    "mask_map": mm_bn,
                    "masks": mask_files,
                    "mask_mode": cached_meta.get("mask_mode", "layered"),
                    "orthogonal_channels": cached_meta.get("orthogonal_channels", {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}),
                    "height_blend": has_h_blend,
                    "triplanar": cached_meta.get("triplanar", False),
                    "triplanar_blend": complexity["triplanar_blend"],
                    "slope_mask": complexity["has_slope_mask"],
                    "vertex_color_mask": complexity["has_vertex_color"],
                    "has_clearcoat": bool(coat_bn or complexity["has_clearcoat"]),
                    "coat_map": coat_bn,
                    "coat_mask": bsdf.get("CoatWeight", 0.0),
                    "coat_smoothness": 1.0 - bsdf.get("CoatRoughness", 0.03),
                    "detail_albedo": "",
                    "detail_normal": dnorm_bn,
                    "detail_scale": cached_meta.get("detail_scale", detail_scale_val),
                    "has_uv_animation": complexity["has_uv_animation"],
                    "uv_pan_speed": complexity["uv_pan_speed"],
                    "normal2_pan_speed": cached_meta.get("normal2_pan_speed", complexity["normal2_pan_speed"]),
                    "normal2_uv_scale": cached_meta.get("normal2_uv_scale", complexity["normal2_uv_scale"]),
                    "has_depth_intersection": complexity["has_depth_intersection"],
                    "intersection_distance": complexity["intersection_distance"],
                    "flipbook_grid": cached_meta.get("flipbook_grid", []),
                    "flipbook_fps": cached_meta.get("flipbook_fps", float(getattr(settings, "flipbook_fps", 12.0))),
                    "needs_shader_graph": wants_sg,
                    "udim_mode": udim_mode if complexity["has_udim"] else "",
                    "udim_tiles": cached_meta.get("udim_tiles", []),
                    "textures": mat_tex_files,
                    "layers": restored_layers,
                })
                continue

        # ── 1) Bake-Down or Direct Channel Collection ──
        baked_imgs: dict[str, bpy.types.Image] = {}
        active_refs: dict[str, TextureRef] = dict(refs)
        mat_all_exported: list[str] = []
        mat_udim_tiles: list[int] = []
        flipbook_grid: list[int] = []
        flipbook_fps = float(getattr(settings, "flipbook_fps", 12.0))
        flipbook_albedo_bn: str | None = None

        if wants_flipbook:
            yield (base_pct + span_pct * 0.15, f"Packing {mat.name} Flipbook atlas…", None)
            try:
                flipbook_grid, fb_paths, flipbook_albedo_bn = _export_flipbook_atlases(
                    obj, mat, settings, out_dir, warnings, errors, repack_udims=mat_repack_udims
                )
                for fbp in fb_paths:
                    exported.append(fbp)
                    mat_all_exported.append(fbp)
                    unity_textures.append(os.path.basename(fbp))
            except Exception:
                warnings.append(f"Flipbook generation failed on '{mat.name}':\n{traceback.format_exc()}")

        if use_bake:
            bake_channels = ["Albedo", "Metallic", "Roughness", "Normal", "Occlusion", "Emission", "Height"]
            if flipbook_albedo_bn:
                bake_channels = [c for c in bake_channels if c != "Albedo"]
            if complexity["has_alpha"] or getattr(settings, "alpha_mode", "AUTO") in ("CUTOUT", "TRANSPARENT"):
                bake_channels.append("Opacity")
            if wants_coat:
                bake_channels.extend(["CoatWeight", "CoatRoughness"])
            if wants_detail:
                bake_channels.append("DetailNormal")
            try:
                for p_idx, p_tot, p_name, bres in iter_bake_complex(
                    obj, mat, settings.bake_resolution, bake_samples,
                    bake_channels, warnings, errors,
                    repack_udims=mat_repack_udims,
                ):
                    if bres is not None:
                        baked_imgs = bres
                    else:
                        sub_pct = base_pct + (p_idx / max(p_tot, 1)) * (span_pct * 0.40)
                        yield (sub_pct, f"Baking {mat.name}: {p_name}…", None)
            except Exception:
                errors.append(f"Complex bake crashed on '{mat.name}':\n{traceback.format_exc()}")

            # Prefer baked images for channels evaluated from shader graph,
            # keeping direct Height/Normal/AO fallback if bake skipped them
            for ch, bimg in baked_imgs.items():
                active_refs[ch] = TextureRef(image=bimg, channel=ch, component=None, node_name=f"Baked_{ch}")

        try:
            mat_local_ch: list[str] = []
            for ch in active_refs:
                if ch not in ("Texture", "Mask", "CoatWeight", "CoatRoughness", "DetailNormal"):
                    if ch not in mat_local_ch:
                        mat_local_ch.append(ch)
                    if ch not in all_ch:
                        all_ch.append(ch)

            has_alpha = ("Opacity" in active_refs) or bool(complexity["has_alpha"])
            mat_alpha_mode = _resolve_alpha_mode(settings, has_alpha, opacity_ref=active_refs.get("Opacity"), bsdf=bsdf, complexity=complexity)

            # Export individual textures (or per-tile UDIM sets) unless skipped by Unity Minimal preset
            opacity_ref = active_refs.get("Opacity")
            mat_tex_files: list[str] = []
            packed_ok = False
            coat_map_bn = ""
            detail_normal_bn = ""

            if not skip_composite_bake:
                skip_standalone_opacity = bool(
                    minimal_mode and settings.exp_albedo and pack_base_alpha
                    and ("Albedo" in active_refs) and not flipbook_albedo_bn
                )
                active_channels = [
                    (ch, uname)
                    for prop, ch, uname in channel_map
                    if getattr(settings, prop) and ch in active_refs
                    and not (flipbook_albedo_bn and ch == "Albedo")
                    and not (skip_standalone_opacity and ch == "Opacity")
                ]
                total_ch = max(len(active_channels), 1)

                if flipbook_albedo_bn:
                    mat_tex_files.append(flipbook_albedo_bn)
                    if "Albedo" not in mat_local_ch:
                        mat_local_ch.append("Albedo")
                    if "Albedo" not in all_ch:
                        all_ch.append("Albedo")
                for c_idx, (ch, uname) in enumerate(active_channels):
                    sub_pct = base_pct + span_pct * (0.42 + 0.25 * (c_idx / total_ch))
                    yield (sub_pct, f"Exporting {mat.name}: {uname}…", None)
                    ref = active_refs[ch]
                    if (
                        not use_bake
                        and complexity["has_udim"]
                        and udim_mode == "PER_TILE"
                        and getattr(ref.image, "source", "") == "TILED"
                    ):
                        ufiles, utiles = _export_udim_per_tile(ref.image, f"{safe}_{uname}", out_dir, warnings)
                        if ufiles:
                            exported.extend(ufiles)
                            mat_all_exported.extend(ufiles)
                            for uf in ufiles:
                                bn = os.path.basename(uf)
                                unity_textures.append(bn)
                                mat_tex_files.append(bn)
                            for tn in utiles:
                                if tn not in mat_udim_tiles:
                                    mat_udim_tiles.append(tn)
                            continue
                    is_data = ch not in ("Albedo", "Emission")
                    alpha_img = opacity_ref.image if (ch == "Albedo" and pack_base_alpha and opacity_ref) else None
                    alpha_comp = opacity_ref.component if alpha_img else None
                    alpha_sc = float(bsdf.get("Alpha", 1.0)) if (ch == "Albedo" and pack_base_alpha and alpha_img is None and mat_alpha_mode in ("cutout", "transparent")) else 1.0
                    p = export_texture(
                        ref.image, f"{safe}_{uname}", out_dir, warnings, errors,
                        component=ref.component, is_data=is_data,
                        alpha_image=alpha_img, alpha_component=alpha_comp,
                        alpha_scalar=alpha_sc,
                    )
                    if p:
                        exported.append(p)
                        mat_all_exported.append(p)
                        bn = os.path.basename(p)
                        unity_textures.append(bn)
                        mat_tex_files.append(bn)

                # Also copy per-tile Metallic/Roughness UDIM sources when PER_TILE + non-baked
                if not use_bake and complexity["has_udim"] and udim_mode == "PER_TILE":
                    for u_ch, u_name in (("Roughness", "Roughness"), ("Metallic", "Metallic")):
                        uref = active_refs.get(u_ch)
                        if uref and getattr(uref.image, "source", "") == "TILED":
                            ufiles, utiles = _export_udim_per_tile(uref.image, f"{safe}_{u_name}", out_dir, warnings)
                            for uf in ufiles:
                                exported.append(uf)
                                mat_all_exported.append(uf)
                                bn = os.path.basename(uf)
                                unity_textures.append(bn)
                                mat_tex_files.append(bn)
                            for tn in utiles:
                                if tn not in mat_udim_tiles:
                                    mat_udim_tiles.append(tn)

                # Pack MetallicSmoothness + optional standalone Smoothness
                if settings.exp_metallic_smooth or settings.exp_smooth_standalone:
                    yield (base_pct + span_pct * 0.72, f"Packing {mat.name} Metallic-Smoothness…", None)
                    pfiles = pack_metallic_smoothness(
                        safe,
                        active_refs.get("Roughness"),
                        active_refs.get("Metallic"),
                        active_refs.get("Occlusion"),
                        bsdf["Metallic"], bsdf["Roughness"],
                        settings.pack_resolution, out_dir,
                        settings.exp_metallic_smooth,
                        settings.exp_smooth_standalone,
                        warnings, errors,
                    )
                    exported.extend(pfiles)
                    mat_all_exported.extend(pfiles)
                    for pf in pfiles:
                        bn = os.path.basename(pf)
                        unity_textures.append(bn)
                        mat_tex_files.append(bn)
                    packed_ok = any("_MetallicSmoothness." in pf for pf in pfiles)

                # Clear Coat Map (R=CoatMask, G=CoatSmoothness) -> URP Complex Lit
                if wants_coat:
                    yield (base_pct + span_pct * 0.76, f"Packing {mat.name} Clear Coat map…", None)
                    cw_img = active_refs["CoatWeight"].image if "CoatWeight" in active_refs else None
                    cr_img = active_refs["CoatRoughness"].image if "CoatRoughness" in active_refs else None
                    coat_path = pack_clearcoat_map(
                        safe, cw_img, cr_img,
                        bsdf.get("CoatWeight", 0.0), bsdf.get("CoatRoughness", 0.03),
                        settings.pack_resolution, out_dir, warnings, errors,
                    )
                    if coat_path:
                        exported.append(coat_path)
                        mat_all_exported.append(coat_path)
                        coat_map_bn = os.path.basename(coat_path)
                        unity_textures.append(coat_map_bn)
                        mat_tex_files.append(coat_map_bn)

                # Chained Micro Detail Normal -> URP _DetailNormalMap
                if wants_detail and "DetailNormal" in active_refs:
                    yield (base_pct + span_pct * 0.79, f"Exporting {mat.name} Detail Normal…", None)
                    d_img = active_refs["DetailNormal"].image
                    dp = export_texture(d_img, f"{safe}_DetailNormal", out_dir, warnings, errors, is_data=True)
                    if dp:
                        exported.append(dp)
                        mat_all_exported.append(dp)
                        detail_normal_bn = os.path.basename(dp)
                        unity_textures.append(detail_normal_bn)
                        mat_tex_files.append(detail_normal_bn)

            # ── 2) Optional Mask-Preserving Layer & Mask Extraction ──
            mat_layers_meta: list[dict] = []
            mask_map_name: str | None = None
            mask_files: list[str] = []
            mask_meta: dict = {
                "mask_mode": "layered",
                "orthogonal_channels": {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1},
            }
            n2_pan_speed = list(complexity["normal2_pan_speed"])
            n2_uv_scale = list(complexity["normal2_uv_scale"])
            if use_mask_preserving:
                yield (base_pct + span_pct * 0.82, f"Extracting masks & layers for {mat.name}…", None)
                layers_desc, mask_map_name, mp_files, mask_meta = _export_mask_preserving(
                    obj, mat, settings, out_dir, warnings, errors,
                    repack_udims=mat_repack_udims,
                    opacity_ref=opacity_ref if (has_alpha and mat_alpha_mode in ("cutout", "transparent")) else None,
                )
                if layers_desc:
                    n2_pan_speed = list(layers_desc[0].normal2_pan_speed)
                    n2_uv_scale = list(layers_desc[0].normal2_uv_scale)
                for mf in mp_files:
                    exported.append(mf)
                    mat_all_exported.append(mf)
                    bn = os.path.basename(mf)
                    unity_textures.append(bn)
                    if "_Mask_" in bn:
                        mask_files.append(bn)
                for ld in layers_desc:
                    mat_layers_meta.append({
                        "index": ld.index,
                        "name": ld.name,
                        "prefix": ld.prefix,
                        "uv_scale": [ld.uv_scale[0], ld.uv_scale[1]],
                        "uv_offset": [ld.uv_offset[0], ld.uv_offset[1]],
                        "uv_pan_speed": [ld.uv_pan_speed[0], ld.uv_pan_speed[1]],
                        "metallic": ld.bsdf_values.get("Metallic", 0.0),
                        "smoothness": 1.0 - ld.bsdf_values.get("Roughness", 0.5),
                        "base_color": list(ld.bsdf_values.get("BaseColor", (1.0, 1.0, 1.0, 1.0))),
                        "triplanar": ld.triplanar,
                        "height_map": getattr(ld, "height_map", ""),
                        "textures": list(ld.textures.values()),
                    })

            has_height_blend = bool(mat_layers_meta and any(l.get("height_map") for l in mat_layers_meta))
            mat_triplanar_flag = bool(complexity["has_triplanar"] and "Albedo" not in baked_imgs)

            # Store to bake cache for reuse on identical graphs
            if use_cache and (use_bake or use_mask_preserving) and mat_all_exported:
                def _to_suffix(bn_val: str) -> str:
                    return bn_val[len(safe):] if bn_val and bn_val.startswith(safe) else ""
                cached_layers = []
                for lm in mat_layers_meta:
                    cached_layers.append({
                        "index": lm["index"],
                        "name": lm["name"],
                        "prefix_suffix": _to_suffix(lm["prefix"]),
                        "uv_scale": lm["uv_scale"],
                        "uv_offset": lm["uv_offset"],
                        "uv_pan_speed": lm.get("uv_pan_speed", [0.0, 0.0]),
                        "metallic": lm["metallic"],
                        "smoothness": lm["smoothness"],
                        "base_color": lm["base_color"],
                        "triplanar": lm["triplanar"],
                        "height_map_suffix": _to_suffix(lm["height_map"]),
                        "texture_suffixes": [_to_suffix(t) for t in lm["textures"]],
                    })
                _store_bake_cache(cache_dir, safe, mat_all_exported, {
                    "cache_sig": cache_sig,
                    "channels": mat_local_ch,
                    "alpha_mode": mat_alpha_mode,
                    "packed_ok": packed_ok,
                    "mask_map_suffix": _to_suffix(mask_map_name or ""),
                    "mask_mode": mask_meta.get("mask_mode", "layered"),
                    "orthogonal_channels": mask_meta.get("orthogonal_channels", {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}),
                    "triplanar": mat_triplanar_flag,
                    "flipbook_grid": flipbook_grid,
                    "flipbook_fps": flipbook_fps,
                    "normal2_pan_speed": n2_pan_speed,
                    "normal2_uv_scale": n2_uv_scale,
                    "coat_map_suffix": _to_suffix(coat_map_bn),
                    "detail_normal_suffix": _to_suffix(detail_normal_bn),
                    "detail_scale": detail_scale_val,
                    "udim_tiles": mat_udim_tiles,
                    "layers": cached_layers,
                })

            # Original source copies
            if settings.exp_original_files:
                for _, ref in refs.items():
                    fp = bpy.path.abspath(getattr(ref.image, "filepath", "") or "")
                    if fp and os.path.isfile(fp) and fp not in seen_orig:
                        seen_orig.add(fp)
                        dest = os.path.join(out_dir, os.path.basename(fp))
                        if not os.path.isfile(dest) and os.path.abspath(fp) != os.path.abspath(dest):
                            try:
                                shutil.copy2(fp, dest)
                                exported.append(dest)
                            except OSError as e:
                                warnings.append(f"Could not copy '{os.path.basename(fp)}': {e}")

            # Unity .mat YAML
            if settings.exp_unity_mat:
                yield (base_pct + span_pct * 0.90, f"Writing {mat.name} .mat YAML…", None)
                try:
                    mats_yaml = write_mat_yaml(
                        mat.name, bsdf,
                        settings.exp_normal and ("Normal" in active_refs),
                        packed_ok, out_dir,
                        has_occlusion=settings.exp_occlusion and ("Occlusion" in active_refs),
                        has_height=settings.exp_height and ("Height" in active_refs),
                        has_emission=settings.exp_emission and ("Emission" in active_refs),
                        alpha_mode=mat_alpha_mode,
                    )
                    exported.extend(mats_yaml)
                except Exception:
                    warnings.append(f".mat YAML failed:\n{traceback.format_exc()}")

            manifest_materials_meta.append({
                "name": mat.name,
                "safe_name": safe,
                "alpha_mode": mat_alpha_mode,
                "metallic": bsdf["Metallic"],
                "smoothness": 1.0 - bsdf["Roughness"],
                "base_color": list(bsdf["BaseColor"]),
                "mask_map": mask_map_name or "",
                "masks": mask_files,
                "mask_mode": mask_meta.get("mask_mode", "layered"),
                "orthogonal_channels": mask_meta.get("orthogonal_channels", {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}),
                "height_blend": has_height_blend,
                "triplanar": mat_triplanar_flag,
                "triplanar_blend": complexity["triplanar_blend"],
                "slope_mask": complexity["has_slope_mask"],
                "vertex_color_mask": complexity["has_vertex_color"],
                "has_clearcoat": bool(coat_map_bn or complexity["has_clearcoat"]),
                "coat_map": coat_map_bn,
                "coat_mask": bsdf.get("CoatWeight", 0.0),
                "coat_smoothness": 1.0 - bsdf.get("CoatRoughness", 0.03),
                "detail_albedo": "",
                "detail_normal": detail_normal_bn,
                "detail_scale": detail_scale_val,
                "has_uv_animation": complexity["has_uv_animation"],
                "uv_pan_speed": complexity["uv_pan_speed"],
                "normal2_pan_speed": n2_pan_speed,
                "normal2_uv_scale": n2_uv_scale,
                "has_depth_intersection": complexity["has_depth_intersection"],
                "intersection_distance": complexity["intersection_distance"],
                "flipbook_grid": flipbook_grid,
                "flipbook_fps": flipbook_fps,
                "needs_shader_graph": wants_sg,
                "udim_mode": udim_mode if complexity["has_udim"] else "",
                "udim_tiles": mat_udim_tiles,
                "textures": mat_tex_files,
                "layers": mat_layers_meta,
            })
        finally:
            # Never leak temporary Cycles bake images in bpy.data.images
            for bimg in baked_imgs.values():
                _safe_remove_image(bimg)

    # ── Optional FBX mesh export ──
    fbx_name = ""
    if getattr(settings, "exp_fbx", False):
        yield (88.0, f"Exporting {obj.name}.fbx…", None)
        fbx_path = export_fbx_mesh(
            obj, out_dir, warnings,
            export_vertex_colors=bool(getattr(settings, "export_vertex_colors", True)),
            repack_udims=any_repack_udims,
        )
        if fbx_path:
            exported.append(fbx_path)
            fbx_name = os.path.basename(fbx_path)

    # ── Optional Alignment guide ──
    if settings.exp_guide:
        yield (95.0, "Writing alignment guide…", None)
        try:
            exported.append(write_guide(
                main_mat.name, get_bsdf_values(main_mat),
                all_ch, warnings, errors, out_dir, mode=resolved_global_mode
            ))
        except Exception:
            warnings.append(f"Guide failed:\n{traceback.format_exc()}")

    # ── Manifest JSON ──
    primary_meta = manifest_materials_meta[0] if manifest_materials_meta else {}
    tf = _blender_to_unity_transform(obj)
    manifest = {
        "material": main_mat.name,
        "materials": [m.name for m in mats_to_export],
        "object": obj.name,
        "parent_name": pkg_name,
        "position": tf["position"],
        "rotation_euler": tf["rotation_euler"],
        "scale": tf["scale"],
        "fbx": fbx_name,
        "blender": ".".join(str(v) for v in bpy.app.version),
        "export_mode": resolved_global_mode,
        "alpha_mode": primary_meta.get("alpha_mode", "opaque"),
        "channels_found": all_ch,
        "unity_textures": list(dict.fromkeys(unity_textures)),
        "mask_map": primary_meta.get("mask_map", ""),
        "masks": primary_meta.get("masks", []),
        "mask_mode": primary_meta.get("mask_mode", "layered"),
        "orthogonal_channels": primary_meta.get("orthogonal_channels", {"albedo": 1, "normal": 1, "smoothness": 1, "metallic": 1}),
        "height_blend": primary_meta.get("height_blend", False),
        "triplanar": primary_meta.get("triplanar", False),
        "triplanar_blend": primary_meta.get("triplanar_blend", 0.25),
        "slope_mask": primary_meta.get("slope_mask", False),
        "vertex_color_mask": primary_meta.get("vertex_color_mask", False),
        "has_clearcoat": primary_meta.get("has_clearcoat", False),
        "coat_map": primary_meta.get("coat_map", ""),
        "coat_mask": primary_meta.get("coat_mask", 0.0),
        "coat_smoothness": primary_meta.get("coat_smoothness", 0.97),
        "detail_albedo": primary_meta.get("detail_albedo", ""),
        "detail_normal": primary_meta.get("detail_normal", ""),
        "detail_scale": primary_meta.get("detail_scale", 1.0),
        "has_uv_animation": primary_meta.get("has_uv_animation", False),
        "uv_pan_speed": primary_meta.get("uv_pan_speed", [0.0, 0.0]),
        "normal2_pan_speed": primary_meta.get("normal2_pan_speed", [0.0, 0.0]),
        "normal2_uv_scale": primary_meta.get("normal2_uv_scale", [1.0, 1.0]),
        "has_depth_intersection": primary_meta.get("has_depth_intersection", False),
        "intersection_distance": primary_meta.get("intersection_distance", 0.5),
        "flipbook_grid": primary_meta.get("flipbook_grid", []),
        "flipbook_fps": primary_meta.get("flipbook_fps", 12.0),
        "needs_shader_graph": any(m.get("needs_shader_graph", False) for m in manifest_materials_meta),
        "udim_mode": primary_meta.get("udim_mode", ""),
        "udim_tiles": primary_meta.get("udim_tiles", []),
        "layers": primary_meta.get("layers", []),
        "material_details": manifest_materials_meta,
        "files": [os.path.basename(p) for p in exported],
        "unity_packing": {"R": "Metallic", "G": "AO", "B": "0", "A": "1-Roughness"},
        "mask_packing": {"R": "Mask1", "G": "Mask2", "B": "Mask3", "A": "Opacity"},
        "warnings": warnings,
        "errors": errors,
    }
    mfp = os.path.join(out_dir, f"{safe_main}_manifest.json")
    with open(mfp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    exported.append(mfp)

    _log(f"DONE — {len(exported)} file(s) in {out_dir}, {len(warnings)} warnings, {len(errors)} errors")
    _log("=" * 60)

    yield (100.0, f"Finished {obj.name}", {"object": obj.name, "dir": out_dir})


def iter_export_steps(settings: ONECLK_Settings, context: bpy.types.Context):
    """Generator yielding (percent, status_text, final_result_or_None) across all selected objects."""
    warnings: list[str] = []
    errors:   list[str] = []
    exported: list[str] = []

    final_dir = bpy.path.abspath(settings.output_dir)
    if not final_dir:
        yield (100.0, "Error", {"status": "error", "message": "Output folder is not set."})
        return
    os.makedirs(final_dir, exist_ok=True)

    yield (2.0, "Resolving selected objects & materials…", None)

    targets, skipped_no_mat = get_target_objects(context)
    if skipped_no_mat:
        warnings.append(f"Skipped mesh(es) with no materials: {', '.join(skipped_no_mat[:5])}")
    if not targets:
        yield (100.0, "Error", {"status": "error", "message": "No suitable object(s) with materials found."})
        return

    raw_pkg = (getattr(settings, "package_name", "") or "").strip()
    pkg_safe = sanitize(raw_pkg)
    if not pkg_safe and len(targets) > 1:
        pkg_safe = sanitize(context.scene.name) or "UnityPackage"
    pkg_dir = os.path.join(final_dir, pkg_safe) if pkg_safe else final_dir
    os.makedirs(pkg_dir, exist_ok=True)

    use_sub = bool(getattr(settings, "subfolder_per_object", True))
    total_objs = len(targets)

    for o_idx, obj in enumerate(targets):
        safe_obj = sanitize(obj.name) or f"Object_{o_idx}"
        out_dir = os.path.join(pkg_dir, safe_obj) if use_sub else pkg_dir
        obj_exported: list[str] = []
        base_o = (o_idx / total_objs) * 92.0
        span_o = 92.0 / total_objs
        for local_pct, msg, _ in _iter_export_object(
            obj, settings, out_dir, final_dir,
            warnings, errors, obj_exported,
            pkg_name=(raw_pkg or pkg_safe or safe_obj),
        ):
            pct = 2.0 + base_o + (local_pct / 100.0) * span_o
            prefix = f"[{o_idx+1}/{total_objs}] {obj.name}: " if total_objs > 1 else ""
            yield (pct, f"{prefix}{msg}", None)
        exported.extend(obj_exported)

    if getattr(settings, "exp_csharp", False):
        yield (96.0, "Writing Unity root setup script…", None)
        try:
            pkg_label = raw_pkg or pkg_safe or sanitize(targets[0].name) or "ExportedAsset"
            exported.append(write_package_csharp(pkg_dir, pkg_label))
        except Exception:
            warnings.append(f"Root C# setup script failed:\n{traceback.format_exc()}")

    _log(f"PACKAGE DONE — {len(exported)} file(s) across {total_objs} object(s) in {pkg_dir}, {len(warnings)} warnings, {len(errors)} errors")
    _log("=" * 60)

    yield (100.0, "Done", {
        "status":   "success" if not errors else "partial",
        "count":    len(exported),
        "objects":  total_objs,
        "package_dir": pkg_dir,
        "warnings": len(warnings),
        "errors":   len(errors),
        "files":    exported,
        "warn_txt": " | ".join(warnings[:3]),
        "err_txt":  " | ".join(errors[:3]),
    })


def run_export(settings: ONECLK_Settings, context: bpy.types.Context) -> dict:
    res = {"status": "error", "message": "Export did not complete."}
    for _, _, step_res in iter_export_steps(settings, context):
        if step_res is not None:
            res = step_res
    return res


# ─────────────────────────────────────────────────────────────────────────────
# OPERATORS
# ─────────────────────────────────────────────────────────────────────────────

class ONECLK_OT_ExportUnity(Operator):
    """Export the active object's materials and masks to Unity-aligned PBR textures"""
    bl_idname  = "oneclk.export_unity"
    bl_label   = "Export for Unity"
    bl_options = {"REGISTER"}

    _timer = None
    _gen   = None

    def _redraw(self, context):
        if context.screen:
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()

    def _cleanup_gen(self):
        if self._gen is not None:
            try:
                self._gen.close()
            except Exception:
                pass
            self._gen = None

    def _finish(self, context, s, res):
        wm = context.window_manager
        if self._timer is not None:
            wm.event_timer_remove(self._timer)
            self._timer = None
        self._cleanup_gen()
        wm.progress_end()
        s.is_exporting = False
        s.progress = 100.0

        if res["status"] == "error":
            self.report({"ERROR"}, res.get("message", "Export failed"))
            s.last_status = f"❌ {res.get('message', 'failed')}"
            self._redraw(context)
            return {"CANCELLED"}

        n = res["count"];  w = res["warnings"];  e = res["errors"]
        o = int(res.get("objects", 1))
        s.last_status = (
            f"✔ {n} file(s)" + (f" ({o} objs)" if o > 1 else "") + " exported"
            + (f"  ⚠ {w} warning(s)" if w else "")
            + (f"  🔴 {e} error(s)"   if e else "")
        )
        s.last_warnings = res.get("warn_txt", "")
        s.last_errors   = res.get("err_txt",  "")
        self.report({"INFO"}, s.last_status)
        self._redraw(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if bpy.app.background or not context.window:
            return self.execute(context)

        s = context.scene.oneclk_settings
        if s.is_exporting:
            return {"CANCELLED"}

        s.is_exporting  = True
        s.progress      = 0.0
        s.last_status   = "⏳ Starting export…"
        s.last_warnings = ""
        s.last_errors   = ""
        self._gen = iter_export_steps(s, context)

        wm = context.window_manager
        wm.progress_begin(0, 100)
        self._timer = wm.event_timer_add(0.02, window=context.window)
        wm.modal_handler_add(self)
        self._redraw(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        s  = context.scene.oneclk_settings
        wm = context.window_manager

        if event.type == "ESC":
            if self._timer is not None:
                wm.event_timer_remove(self._timer)
                self._timer = None
            self._cleanup_gen()
            wm.progress_end()
            s.is_exporting = False
            s.last_status  = "⚠ Export cancelled"
            self._redraw(context)
            return {"CANCELLED"}

        if event.type == "TIMER":
            try:
                pct, msg, res = next(self._gen)
                s.progress    = pct
                s.last_status = f"⏳ {msg}"
                wm.progress_update(pct)
                self._redraw(context)
                if res is not None:
                    return self._finish(context, s, res)
            except StopIteration:
                return self._finish(context, s, {"status": "error", "message": "Export stopped unexpectedly."})
            except Exception:
                msg = traceback.format_exc()
                if self._timer is not None:
                    wm.event_timer_remove(self._timer)
                    self._timer = None
                self._cleanup_gen()
                wm.progress_end()
                s.is_exporting = False
                s.last_status  = "❌ Crashed — see System Console"
                s.last_errors  = msg[:200]
                self.report({"ERROR"}, msg)
                self._redraw(context)
                return {"CANCELLED"}

        return {"PASS_THROUGH"}

    def execute(self, context):
        s = context.scene.oneclk_settings
        s.is_exporting  = True
        s.progress      = 0.0
        s.last_status   = "Running…"
        s.last_warnings = ""
        s.last_errors   = ""
        self._redraw(context)

        try:
            res = run_export(s, context)
        except Exception:
            msg = traceback.format_exc()
            self.report({"ERROR"}, msg)
            s.is_exporting = False
            s.last_status  = "❌ Crashed — see System Console"
            s.last_errors  = msg[:200]
            return {"CANCELLED"}

        return self._finish(context, s, res)


class ONECLK_OT_OpenFolder(Operator):
    """Open the output/package folder in the file manager"""
    bl_idname = "oneclk.open_folder"
    bl_label  = "Open Folder"

    def execute(self, context):
        s = context.scene.oneclk_settings
        base = bpy.path.abspath(s.output_dir)
        pkg_safe = sanitize((getattr(s, "package_name", "") or "").strip())
        pkg_path = os.path.join(base, pkg_safe) if pkg_safe else base
        path = pkg_path if os.path.isdir(pkg_path) else base
        if os.path.isdir(path):
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        else:
            self.report({"WARNING"}, f"Folder does not exist: {path}")
        return {"FINISHED"}


# ─────────────────────────────────────────────────────────────────────────────
# N-PANEL
# ─────────────────────────────────────────────────────────────────────────────

class ONECLK_PT_Main(Panel):
    bl_label       = "1Click Unity Export"
    bl_idname      = "ONECLK_PT_main"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = "1Click"

    def draw(self, context):
        layout  = self.layout
        s       = context.scene.oneclk_settings
        targets, skipped_no_mat = get_target_objects(context)
        obj     = targets[0] if targets else get_target_object(context)
        mat     = get_main_material(obj) if obj else None

        # ── Selected Objects & Material info box ──
        info = layout.box()
        row  = info.row()
        if len(targets) > 1:
            preview = ", ".join(o.name for o in targets[:4])
            if len(targets) > 4:
                preview += f" (+{len(targets) - 4})"
            row.label(text=f"{len(targets)} Objects: {preview}", icon="OUTLINER_OB_MESH")
        else:
            row.label(text=obj.name if obj else "No object", icon="OBJECT_DATA")
        if skipped_no_mat:
            info.label(text=f"No mat skipped: {', '.join(skipped_no_mat[:3])}", icon="INFO")

        row  = info.row()
        row.label(text=mat.name if mat else "No material", icon="MATERIAL")
        if mat:
            comp = analyze_material_complexity(mat, obj)
            if comp["is_complex"]:
                tags = []
                if comp["has_masks"] or comp["has_mix_shaders"]:
                    tags.append("Masked")
                if comp["has_clearcoat"]:
                    tags.append("ClearCoat")
                if comp["has_triplanar"]:
                    tags.append("Triplanar")
                if comp["has_detail_bump"]:
                    tags.append("DetailBump")
                if comp["has_udim"]:
                    tags.append("UDIM")
                if comp["has_uv_animation"]:
                    tags.append("AnimUV")
                if comp["has_depth_intersection"]:
                    tags.append("DepthFoam")
                badge = ", ".join(tags) if tags else "Procedural / Graph"
                info.label(text=f"Detected: {badge}", icon="NODE_COMPOSITING")

        layout.separator(factor=0.5)

        # ── 1) Destination package folder, Preset & Pipeline Mode ──
        dest_box = layout.box()
        dest_box.label(text="① Package & Preset", icon="FILE_FOLDER")
        dest_box.prop(s, "package_name", text="Name")
        dest_box.prop(s, "output_dir", text="")
        dest_box.prop(s, "unity_preset", text="Preset")
        dest_box.prop(s, "export_mode", text="Mode")
        dest_box.prop(s, "alpha_mode", text="Alpha")
        dest_box.prop(s, "udim_mode", text="UDIM")
        dest_box.prop(s, "exp_csharp", text="Include Root C# Setup Script")
        row = dest_box.row(align=True)
        row.operator("oneclk.open_folder", text="Open in Explorer", icon="FILEBROWSER")

        layout.separator(factor=0.5)

        # ── 2) Export options collapsible ──
        opt_box = layout.box()
        row = opt_box.row()
        row.prop(s, "options_expanded", icon="TRIA_DOWN" if s.options_expanded else "TRIA_RIGHT",
                 text="② What to Export", emboss=False)

        if s.options_expanded:
            col = opt_box.column(align=True)

            col.label(text="Textures:", icon="IMAGE_DATA")
            sub = col.column(align=True)
            sub.prop(s, "exp_albedo")
            sub.prop(s, "exp_normal")
            sub.prop(s, "exp_metallic_smooth")
            sub.prop(s, "exp_smooth_standalone")
            sub.prop(s, "exp_height")
            sub.prop(s, "exp_occlusion")
            sub.prop(s, "exp_emission")
            sub.prop(s, "exp_specular")
            sub.prop(s, "exp_opacity")
            sub.prop(s, "exp_clearcoat")
            sub.prop(s, "exp_detail_maps")
            sub.prop(s, "pack_base_alpha")

            col.separator(factor=0.5)
            col.label(text="Extra Files & Unity Features:", icon="FILE_BLANK")
            sub2 = col.column(align=True)
            sub2.prop(s, "exp_fbx")
            sub2.prop(s, "export_vertex_colors")
            sub2.prop(s, "generate_shader_graph")
            sub2.prop(s, "exp_flipbook")
            sub2.prop(s, "subfolder_per_object")
            sub2.prop(s, "exp_original_files")
            sub2.prop(s, "exp_unity_mat")
            sub2.prop(s, "exp_guide")

        layout.separator(factor=0.5)

        # ── Quality settings collapsible ──
        q_box = layout.box()
        row = q_box.row()
        row.prop(s, "quality_expanded", icon="TRIA_DOWN" if s.quality_expanded else "TRIA_RIGHT",
                 text="Quality & Bake Settings", emboss=False)
        if s.quality_expanded:
            q_box.prop(s, "auto_bake")
            q_box.prop(s, "use_bake_cache")
            q_box.prop(s, "bake_resolution")
            q_box.prop(s, "pack_resolution")
            q_box.prop(s, "bake_samples")
            if s.exp_flipbook:
                q_box.prop(s, "flipbook_frames")
                q_box.prop(s, "flipbook_fps")

        layout.separator(factor=0.5)

        # ── 3) Single Export button ──
        big = layout.row()
        big.scale_y = 1.8
        big.enabled = not s.is_exporting
        big.operator(
            "oneclk.export_unity",
            text="Exporting…" if s.is_exporting else "③  Export for Unity",
            icon="TIME" if s.is_exporting else "EXPORT",
        )

        # ── Loading bar / Status display ──
        if s.is_exporting:
            lb = layout.box()
            lb.label(text="Exporting for Unity (ESC to cancel)", icon="INFO")
            lb.progress(factor=max(0.0, min(1.0, s.progress / 100.0)),
                        type="BAR", text=s.last_status or f"{int(s.progress)}%")
        elif s.last_status:
            sb = layout.box()
            sb.label(text=s.last_status,
                     icon="CHECKMARK" if s.last_status.startswith("✔")
                     else ("ERROR" if "❌" in s.last_status else "INFO"))
            if s.last_warnings:
                sb.label(text=s.last_warnings, icon="ERROR")
            if s.last_errors:
                sb.label(text=s.last_errors, icon="CANCEL")


# ─────────────────────────────────────────────────────────────────────────────
# REGISTRATION
# ─────────────────────────────────────────────────────────────────────────────

_CLASSES = (
    ONECLK_Settings,
    ONECLK_OT_ExportUnity,
    ONECLK_OT_OpenFolder,
    ONECLK_PT_Main,
)


def register():
    if hasattr(bpy.types.Scene, "oneclk_settings"):
        try:
            del bpy.types.Scene.oneclk_settings
        except Exception:
            pass
    for cls in reversed(_CLASSES):
        existing = getattr(bpy.types, cls.__name__, None)
        if existing is not None:
            try:
                bpy.utils.unregister_class(existing)
            except Exception:
                pass
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass
    bpy.types.Scene.oneclk_settings = PointerProperty(type=ONECLK_Settings)
    _log("1Click Unity Material Exporter registered.")


def unregister():
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
    if hasattr(bpy.types.Scene, "oneclk_settings"):
        del bpy.types.Scene.oneclk_settings
    _log("1Click Unity Material Exporter unregistered.")


if __name__ == "__main__":
    register()
